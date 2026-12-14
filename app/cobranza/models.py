"""Payment proofs uploaded by owners (H1), later receipts and folios.

A Comprobante belongs to a Unidad and reaches its Administradora through it
(Unidad -> Condominio -> Administradora), like the models of `condominios`.
"""

import uuid
from pathlib import PurePath

from django.db import models
from django.utils import timezone

from app.administradoras.models import PerteneceAAdministradoraQuerySet
from app.condominios.models import Unidad


def ruta_comprobante(instancia, nombre_original):
    """Where the file is stored: a random name, never the original one.

    The original name may contain the owner's name or bank data, and a
    random name cannot be guessed. The files live under MEDIA_ROOT and are
    not published by any URL: only a protected staff view will show them.
    """
    extension = PurePath(nombre_original).suffix.lower()
    fecha = timezone.localdate()
    return f"comprobantes/{fecha:%Y/%m}/{uuid.uuid4().hex}{extension}"


class ComprobanteQuerySet(PerteneceAAdministradoraQuerySet):
    ruta_administradora = "unidad__condominio__administradora"

    def pendientes(self):
        return self.filter(estado=Comprobante.Estado.PENDIENTE)


class Comprobante(models.Model):
    """A payment proof (photo or PDF) waiting for the staff to review it (H2)."""

    class Entrada(models.TextChoices):
        ENLACE_DIRECTO = "enlace_directo", "Enlace directo"
        SELECCION_MANUAL = "seleccion_manual", "Selección manual"

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        VALIDADO = "validado", "Validado"
        RECHAZADO = "rechazado", "Rechazado"

    unidad = models.ForeignKey(
        Unidad, on_delete=models.PROTECT, related_name="comprobantes"
    )
    archivo = models.FileField(upload_to=ruta_comprobante, max_length=200)
    huella = models.CharField(
        max_length=64,
        db_index=True,
        help_text="SHA-256 del contenido, para detectar duplicados (tarea 1.6).",
    )
    telefono = models.CharField(
        max_length=15,
        blank=True,
        help_text="Teléfono que escribió quien subió el comprobante (opcional).",
    )
    entrada = models.CharField(max_length=20, choices=Entrada.choices)
    fecha_subida = models.DateTimeField(default=timezone.now)
    estado = models.CharField(
        max_length=20, choices=Estado.choices, default=Estado.PENDIENTE
    )
    motivo_rechazo = models.TextField(blank=True)

    objects = ComprobanteQuerySet.as_manager()

    class Meta:
        ordering = ("-fecha_subida",)
        verbose_name = "comprobante"
        verbose_name_plural = "comprobantes"
        constraints = (
            models.CheckConstraint(
                condition=models.Q(telefono="")
                | models.Q(telefono__regex=r"^[0-9]{10,15}$"),
                name="comprobante_telefono_solo_digitos",
            ),
            models.CheckConstraint(
                condition=models.Q(huella__regex=r"^[0-9a-f]{64}$"),
                name="comprobante_huella_sha256",
            ),
        )

    def __str__(self):
        return f"Comprobante {self.pk} de {self.unidad} ({self.get_estado_display()})"

    def duplicados(self):
        """Other proofs with exactly the same file, in the same administradora.

        Same fingerprint (huella) = same file, byte by byte (CA11, R22). The
        search covers every unit and every state: the same proof used for two
        units, or one already validated or rejected, must be seen by the
        staff. It never looks at other administradoras (R21).
        """
        return (
            Comprobante.objects.filter(
                huella=self.huella,
                unidad__condominio__administradora_id=(
                    self.unidad.condominio.administradora_id
                ),
            )
            .exclude(pk=self.pk)
            .select_related("unidad__condominio")
        )

    def repite_uno_de_su_unidad(self):
        """True if its unit already sent this same file, pending or validated.

        This is what the owner is told on the public page: only about their
        own unit (R18). A rejected one does not count, so that re-sending a
        rejected file does not show a confusing "already received" message.
        """
        return (
            self.duplicados()
            .filter(unidad=self.unidad)
            .exclude(estado=Comprobante.Estado.RECHAZADO)
            .exists()
        )
