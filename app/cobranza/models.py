"""Payment proofs uploaded by owners (H1), later receipts and folios.

A Comprobante belongs to a Unidad and reaches its Administradora through it
(Unidad -> Condominio -> Administradora), like the models of `condominios`.
"""

import secrets
import uuid
from pathlib import PurePath

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, PerteneceAAdministradoraQuerySet
from app.condominios.models import Unidad

from .periodo import mes_texto, periodo_texto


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
    mes_declarado = models.DateField(
        null=True,
        blank=True,
        help_text="Mes que dice pagar quien subió el comprobante, como su día 1. "
        "Vacío en los comprobantes subidos antes de la tarea 1B.1.",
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
            # A month is always stored as its 1st day (see periodo.py).
            models.CheckConstraint(
                condition=models.Q(mes_declarado__isnull=True)
                | models.Q(mes_declarado__day=1),
                name="comprobante_mes_declarado_dia_1",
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

    @property
    def mes_declarado_texto(self):
        """The declared month as "Diciembre de 2026", or "" if there is none."""
        return mes_texto(self.mes_declarado) if self.mes_declarado else ""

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

    def forma_de_ver(self):
        """How the detail page shows the file: "imagen", "pdf" or "descarga".

        JPG and PNG go in an <img> and PDF in an <object>, which every
        browser shows inside the page. HEIC (iPhone photos) is only shown by
        Safari: converting it needs a new library, so it is offered as a
        download (task 1B.5).
        """
        extension = PurePath(self.archivo.name).suffix.lower()
        if extension in {".jpg", ".jpeg", ".png"}:
            return "imagen"
        if extension == ".pdf":
            return "pdf"
        return "descarga"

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


def ruta_recibo(instancia, nombre_original):
    """Where a receipt PDF is stored: a random name, never published.

    The owner's private link uses `codigo_descarga`, never this name; it
    only has to be unique and not reveal anything.
    """
    fecha = timezone.localdate()
    return f"recibos/{fecha:%Y/%m}/{uuid.uuid4().hex}.pdf"


def generar_codigo_descarga():
    """The secret of a receipt's private link (R20): 43 random characters.

    `secrets.token_urlsafe(32)` uses 32 random bytes (256 bits): guessing a
    valid code is impossible in practice, and changing one character gives
    a code that belongs to no receipt (CA21).
    """
    return secrets.token_urlsafe(32)


class ReciboQuerySet(PerteneceAAdministradoraQuerySet):
    """A receipt keeps its own `administradora` (see the model)."""


class Recibo(models.Model):
    """A receipt issued when a proof is validated (H3).

    Everything printed on it is **copied when it is issued** (owner,
    condominio, address, unit, amounts, total in words), so later changes to
    the fee, the owner or the condominio never change it (CA18). The PDF is
    generated once and stored, for the same reason. A receipt is never
    deleted (R5): every relation is PROTECT. Only a correction changes it
    (`correccion.py`), and the previous version is kept in VersionRecibo (R4).

    It stores its `administradora` itself, although the unit leads to it:
    that lets the database refuse two receipts with the same folio in the
    same company (R1), even if the counter were ever misused.
    """

    class Tipo(models.TextChoices):
        MANTENIMIENTO = "mantenimiento", "Mantenimiento"
        EXTRAORDINARIA = "extraordinaria", "Cuota extraordinaria (recibo separado)"

    class EstadoEnvio(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        ENVIADO = "enviado", "Enviado"
        ENTREGADO = "entregado", "Entregado"
        FALLIDO = "fallido", "Fallido"

    administradora = models.ForeignKey(
        Administradora, on_delete=models.PROTECT, related_name="recibos"
    )
    comprobante = models.ForeignKey(
        Comprobante, on_delete=models.PROTECT, related_name="recibos"
    )
    unidad = models.ForeignKey(Unidad, on_delete=models.PROTECT, related_name="recibos")
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    cuota_extraordinaria = models.ForeignKey(
        "condominios.CuotaExtraordinaria",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="recibos",
        help_text="Solo en un recibo separado de cuota extraordinaria.",
    )
    folio = models.PositiveIntegerField()
    fecha_emision = models.DateTimeField(default=timezone.now)
    emitido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    # Copied when issued (CA18).
    nombre_condomino = models.CharField(max_length=200)
    nombre_condominio = models.CharField(max_length=200)
    domicilio = models.CharField(max_length=300)
    depto = models.CharField(max_length=50)

    mantenimiento = models.DecimalField(max_digits=12, decimal_places=2)
    extraordinaria = models.DecimalField(max_digits=12, decimal_places=2)
    moratorio = models.DecimalField(max_digits=12, decimal_places=2)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    total_en_letra = models.CharField(max_length=300)

    meses = ArrayField(
        models.DateField(),
        help_text="Meses que cubre el pago, cada uno como su día 1.",
    )
    parcialidad = models.CharField(
        max_length=20,
        blank=True,
        help_text='Parcialidad de la cuota extraordinaria separada, ej. "2/5".',
    )
    nota = models.CharField(
        max_length=100,
        blank=True,
        help_text='Texto libre tras el mes, ej. "COMPLEMENTO".',
    )

    pdf = models.FileField(upload_to=ruta_recibo, max_length=200)
    version = models.PositiveSmallIntegerField(default=1)
    estado_envio = models.CharField(
        max_length=20, choices=EstadoEnvio.choices, default=EstadoEnvio.PENDIENTE
    )
    codigo_descarga = models.CharField(
        max_length=64,
        unique=True,
        default=generar_codigo_descarga,
        editable=False,
        help_text="Secreto del enlace privado del PDF para el condómino (R20).",
    )

    objects = ReciboQuerySet.as_manager()

    class Meta:
        ordering = ("-folio",)
        verbose_name = "recibo"
        verbose_name_plural = "recibos"
        constraints = (
            models.UniqueConstraint(
                fields=["administradora", "folio"],
                name="recibo_folio_unico_por_administradora",
            ),
            models.CheckConstraint(
                condition=models.Q(folio__gte=1), name="recibo_folio_positivo"
            ),
            models.CheckConstraint(
                condition=models.Q(mantenimiento__gte=0)
                & models.Q(extraordinaria__gte=0)
                & models.Q(moratorio__gte=0)
                & models.Q(total__gt=0),
                name="recibo_montos_positivos",
            ),
            # R6: the total is always the sum of its parts.
            models.CheckConstraint(
                condition=models.Q(
                    total=models.F("mantenimiento")
                    + models.F("extraordinaria")
                    + models.F("moratorio")
                ),
                name="recibo_total_es_la_suma",
            ),
            models.CheckConstraint(
                condition=models.Q(meses__len__gte=1),
                name="recibo_al_menos_un_mes",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    tipo="mantenimiento", cuota_extraordinaria__isnull=True
                )
                | models.Q(tipo="extraordinaria", cuota_extraordinaria__isnull=False),
                name="recibo_separado_con_su_cuota",
            ),
        )

    def __str__(self):
        return f"Recibo {self.folio} – {self.nombre_condominio} {self.depto}"

    def ruta_descarga(self):
        """Path of the owner's private link to the PDF: /recibo/<codigo>/.

        Not the id nor the file name: ids follow each other, so they could
        be guessed. Build the full URL with `request.build_absolute_uri`.
        """
        return reverse("recibo_descarga", args=[self.codigo_descarga])

    @property
    def fecha_texto(self):
        """FECHA of the receipt: the month it was issued, "Diciembre de 2026"."""
        return mes_texto(timezone.localdate(self.fecha_emision))

    @property
    def meses_texto(self):
        """The months the receipt covers: "Octubre a Diciembre de 2026"."""
        return periodo_texto(self.meses)

    @property
    def mes_texto(self):
        """MES of the receipt.

        A maintenance receipt shows its months ("Diciembre de 2026"); a
        separate special-fee receipt shows its installment ("CUOTA
        EXTRAORDINARIA 2/5"), as the current receipts do. The note follows.
        """
        if self.tipo == Recibo.Tipo.EXTRAORDINARIA:
            texto = f"CUOTA EXTRAORDINARIA {self.parcialidad}".strip()
        else:
            texto = self.meses_texto
        if self.nota:
            texto = f"{texto} – {self.nota}"
        return texto


class VersionReciboQuerySet(PerteneceAAdministradoraQuerySet):
    ruta_administradora = "recibo__administradora"


class VersionRecibo(models.Model):
    """What a receipt said before a correction (R4, task 2.2).

    The `Recibo` row is always the version in force; each correction first
    copies here everything that may change, and keeps the old PDF file. It
    also says who replaced this version, when and why. Like a receipt, it is
    never edited nor deleted (R5).
    """

    recibo = models.ForeignKey(
        Recibo, on_delete=models.PROTECT, related_name="versiones"
    )
    numero = models.PositiveSmallIntegerField(help_text="1 es el recibo original.")

    nombre_condomino = models.CharField(max_length=200)
    mantenimiento = models.DecimalField(max_digits=12, decimal_places=2)
    extraordinaria = models.DecimalField(max_digits=12, decimal_places=2)
    moratorio = models.DecimalField(max_digits=12, decimal_places=2)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    total_en_letra = models.CharField(max_length=300)
    meses = ArrayField(models.DateField())
    parcialidad = models.CharField(max_length=20, blank=True)
    nota = models.CharField(max_length=100, blank=True)
    pdf = models.FileField(upload_to=ruta_recibo, max_length=200)

    motivo = models.CharField(
        max_length=300, help_text="Por qué se sustituyó esta versión."
    )
    corregido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    fecha_correccion = models.DateTimeField(default=timezone.now)

    objects = VersionReciboQuerySet.as_manager()

    # Copied as they are from the receipt.
    CAMPOS_COPIADOS = (
        "nombre_condomino",
        "mantenimiento",
        "extraordinaria",
        "moratorio",
        "total",
        "total_en_letra",
        "meses",
        "parcialidad",
        "nota",
    )

    class Meta:
        ordering = ("-numero",)
        verbose_name = "versión anterior de un recibo"
        verbose_name_plural = "versiones anteriores de recibos"
        constraints = (
            models.UniqueConstraint(
                fields=["recibo", "numero"], name="version_unica_por_recibo"
            ),
        )

    def __str__(self):
        return f"Recibo {self.recibo.folio}, versión {self.numero}"

    @classmethod
    def archivar(cls, recibo, usuario, motivo):
        """Keep the current data and PDF of `recibo` before correcting it."""
        return cls.objects.create(
            recibo=recibo,
            numero=recibo.version,
            pdf=recibo.pdf.name,
            motivo=motivo,
            corregido_por=usuario,
            **{campo: getattr(recibo, campo) for campo in cls.CAMPOS_COPIADOS},
        )
