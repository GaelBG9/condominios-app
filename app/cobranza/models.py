"""Payment proofs uploaded by owners (H1), later receipts and folios.

A Comprobante belongs to a Unidad and reaches its Administradora through it
(Unidad -> Condominio -> Administradora), like the models of `condominios`.
"""

import uuid
from pathlib import PurePath

from django.conf import settings
from django.db import models
from django.utils import timezone

from app.administradoras.models import Administradora, PerteneceAAdministradoraQuerySet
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

    def en_cola(self):
        """Pending proofs of active condominios: the validation queue (CA26)."""
        return self.pendientes().filter(unidad__condominio__fecha_baja__isnull=True)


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
    revisado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="Quién lo validó o rechazó.",
    )
    fecha_revision = models.DateTimeField(null=True, blank=True)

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
            # A rejection always keeps its reason (CA10).
            models.CheckConstraint(
                condition=~models.Q(estado="rechazado") | ~models.Q(motivo_rechazo=""),
                name="comprobante_rechazo_con_motivo",
            ),
        )

    def __str__(self):
        return f"Comprobante {self.pk} de {self.unidad} ({self.get_estado_display()})"

    def rechazar(self, usuario, motivo):
        """Mark the proof as rejected with its reason; True if it was done.

        Only a pending proof can be rejected. The change is a single
        conditional UPDATE ("only if still pending"), so if two people act on
        the same proof at the same time, only one of them wins. A rejection
        never touches the folio counter (CA10).
        """
        motivo = motivo.strip()
        if not motivo:
            raise ValueError("Un rechazo necesita un motivo.")
        ahora = timezone.now()
        cambiados = Comprobante.objects.filter(
            pk=self.pk, estado=Comprobante.Estado.PENDIENTE
        ).update(
            estado=Comprobante.Estado.RECHAZADO,
            motivo_rechazo=motivo,
            revisado_por=usuario,
            fecha_revision=ahora,
        )
        if cambiados:
            self.estado = Comprobante.Estado.RECHAZADO
            self.motivo_rechazo = motivo
            self.revisado_por = usuario
            self.fecha_revision = ahora
        return bool(cambiados)

    def es_imagen_visible(self):
        """True for JPG and PNG, which every browser shows inside the page.

        HEIC is only shown by some browsers, so it is offered as a link, like
        a PDF.
        """
        return PurePath(self.archivo.name).suffix.lower() in {".jpg", ".jpeg", ".png"}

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


class ContadorFolios(models.Model):
    """The receipt number (folio) counter of one Administradora (R1).

    One row per Administradora: every condominio of that company shares it,
    it never restarts, and another company never touches it (CA24). It keeps
    the *last* folio issued (0 = none yet), as the Excel does: the import
    (task 1.14) will set it to 14725 so that the first receipt is 14726
    (R2, CA12). Never change it by hand outside the support /admin/: new
    folios are only taken with `app.cobranza.folios.reservar_folio`.
    """

    administradora = models.OneToOneField(
        Administradora, on_delete=models.PROTECT, related_name="contador_folios"
    )
    ultimo_folio = models.PositiveIntegerField(
        default=0,
        help_text="Último folio emitido (0 = ninguno). El siguiente recibo "
        "lleva este número + 1.",
    )

    class Meta:
        verbose_name = "contador de folios"
        verbose_name_plural = "contadores de folios"

    def __str__(self):
        return f"Folios de {self.administradora}: último {self.ultimo_folio}"
