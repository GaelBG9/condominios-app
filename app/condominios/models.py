"""Condominios, their units, owners and maintenance fees (H5).

Ownership chain: Administradora -> Condominio -> Unidad -> CuotaUnidad and
Condomino. Only Condominio stores `administradora`; the other models reach it
through their relations, so there is a single source of truth, and their
`para_usuario` filters follow that path (R21).
"""

import secrets
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import (
    PerteneceAAdministradora,
    PerteneceAAdministradoraQuerySet,
)

LONGITUD_CODIGO_ENLACE = 22  # secrets.token_urlsafe(16) gives 22 characters


def generar_codigo_enlace():
    """A random, URL-safe code that cannot be guessed from other codes."""
    return secrets.token_urlsafe(16)


@dataclass(frozen=True)
class Recargo:
    """One late-payment surcharge of a condominio, with its rule (R25)."""

    tipo: str
    valor: Decimal

    def __str__(self):
        if self.tipo == Condominio.TipoRecargo.PORCENTAJE:
            return f"{self.valor.normalize():f} % del mantenimiento"
        return f"${self.valor:.2f}"


def _recargo_valido(campo):
    """Empty (turned off), pesos above zero, or a percentage up to 100."""
    return models.CheckConstraint(
        condition=(
            Q(**{f"{campo}__isnull": True})
            | Q(**{f"{campo}_tipo": "monto_fijo", f"{campo}__gt": 0})
            | Q(
                **{
                    f"{campo}_tipo": "porcentaje",
                    f"{campo}__gt": 0,
                    f"{campo}__lte": 100,
                }
            )
        ),
        name=f"condominio_{campo}_valido",
    )


class CondominioQuerySet(PerteneceAAdministradoraQuerySet):
    def activos(self):
        return self.filter(fecha_baja__isnull=True)

    def dados_de_baja(self):
        return self.filter(fecha_baja__isnull=False)


class Condominio(PerteneceAAdministradora):
    """A building or complex managed by an Administradora.

    Holds the payment options and the two late-payment surcharges (section
    7.3, R25): they are configured here, never hard-coded. `recargo_mes` is
    for a payment late within its month, `recargo_mes_siguiente` for one made
    from the next month on. An empty one is turned off. Each is in pesos (the
    default) or a percentage, always of the maintenance fee only (R13).
    """

    class TipoRecargo(models.TextChoices):
        MONTO_FIJO = "monto_fijo", "Pesos ($)"
        PORCENTAJE = "porcentaje", "Porcentaje del mantenimiento (%)"

    nombre = models.CharField(max_length=200)
    domicilio = models.CharField(
        max_length=300, help_text="Domicilio tal como aparece en el recibo."
    )
    fecha_baja = models.DateField(
        null=True,
        blank=True,
        help_text="Vacía mientras el condominio está activo.",
    )

    permite_varios_meses = models.BooleanField(default=False)
    permite_anual = models.BooleanField(default=False)
    permite_parcial = models.BooleanField(default=False)
    permite_complemento_atrasados = models.BooleanField(default=False)

    recargo_mes = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    recargo_mes_tipo = models.CharField(
        max_length=20, choices=TipoRecargo.choices, default=TipoRecargo.MONTO_FIJO
    )
    recargo_mes_siguiente = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    recargo_mes_siguiente_tipo = models.CharField(
        max_length=20, choices=TipoRecargo.choices, default=TipoRecargo.MONTO_FIJO
    )

    objects = CondominioQuerySet.as_manager()

    class Meta:
        ordering = ("nombre",)
        verbose_name = "condominio"
        verbose_name_plural = "condominios"
        constraints = (
            models.UniqueConstraint(
                fields=["administradora", "nombre"],
                name="condominio_nombre_unico_por_administradora",
            ),
            _recargo_valido("recargo_mes"),
            _recargo_valido("recargo_mes_siguiente"),
        )

    def __str__(self):
        return self.nombre

    def get_absolute_url(self):
        return reverse("condominios:detalle", args=[self.pk])

    @property
    def activo(self):
        return self.fecha_baja is None

    @property
    def recargos(self):
        """The surcharges that are turned on, by field name (R25)."""
        return {
            campo: Recargo(getattr(self, f"{campo}_tipo"), getattr(self, campo))
            for campo in ("recargo_mes", "recargo_mes_siguiente")
            if getattr(self, campo) is not None
        }


class UnidadQuerySet(PerteneceAAdministradoraQuerySet):
    ruta_administradora = "condominio__administradora"

    def activas(self):
        """Active units, by identifier: the lists of the fee forms."""
        return self.filter(activa=True).order_by("identificador")


class Unidad(models.Model):
    """A unit (apartment, office...) of a Condominio.

    `codigo_enlace` identifies the unit in its direct upload link (H1, entry
    A). Regenerating it invalidates the old link (CA2).
    """

    condominio = models.ForeignKey(
        Condominio, on_delete=models.PROTECT, related_name="unidades"
    )
    identificador = models.CharField(
        max_length=50, help_text='Como aparece en el recibo: "101", "PHC", "Oficina C".'
    )
    codigo_enlace = models.CharField(
        max_length=LONGITUD_CODIGO_ENLACE,
        unique=True,
        default=generar_codigo_enlace,
        editable=False,
    )
    activa = models.BooleanField(default=True)

    objects = UnidadQuerySet.as_manager()

    class Meta:
        ordering = ("condominio__nombre", "identificador")
        verbose_name = "unidad"
        verbose_name_plural = "unidades"
        constraints = (
            models.UniqueConstraint(
                fields=["condominio", "identificador"],
                name="unidad_identificador_unico_por_condominio",
            ),
        )

    def __str__(self):
        return f"{self.condominio} – {self.identificador}"

    def get_absolute_url(self):
        return reverse("condominios:unidad_detalle", args=[self.pk])

    def regenerar_codigo_enlace(self):
        """Give the unit a new link code; the old link stops working."""
        self.codigo_enlace = generar_codigo_enlace()
        self.save(update_fields=["codigo_enlace"])

    def cuota_vigente(self, fecha):
        """The CuotaUnidad in force on `fecha`, or None if there was none yet."""
        return (
            self.cuotas.filter(vigente_desde__lte=fecha)
            .order_by("-vigente_desde")
            .first()
        )

    def condomino_vigente(self, fecha):
        """The Condomino of the unit on `fecha`, or None if there was none.

        If two periods overlap by mistake, the one that started last wins.
        """
        return self.condominos.vigentes_en(fecha).first()


class CuotaUnidadQuerySet(PerteneceAAdministradoraQuerySet):
    ruta_administradora = "unidad__condominio__administradora"


class CuotaUnidad(models.Model):
    """The maintenance fee of a unit from a given date on (R14).

    A fee change is a new row, never an edit of an old one: the history
    tells which fee applied on any past date (base of CA18).
    """

    unidad = models.ForeignKey(Unidad, on_delete=models.PROTECT, related_name="cuotas")
    monto = models.DecimalField(max_digits=10, decimal_places=2)
    vigente_desde = models.DateField()

    objects = CuotaUnidadQuerySet.as_manager()

    class Meta:
        ordering = ("unidad", "-vigente_desde")
        verbose_name = "cuota de unidad"
        verbose_name_plural = "cuotas de unidad"
        constraints = (
            models.UniqueConstraint(
                fields=["unidad", "vigente_desde"],
                name="cuota_una_por_unidad_y_fecha",
            ),
            models.CheckConstraint(
                condition=Q(monto__gt=0), name="cuota_monto_positivo"
            ),
        )

    def __str__(self):
        return f"{self.unidad}: ${self.monto} desde {self.vigente_desde}"


def cuotas_vigentes(unidades, fecha):
    """{unit pk: CuotaUnidad in force on `fecha`} for `unidades`, in one query.

    A unit without a fee on that date is missing from the result.
    """
    vigentes = {}
    for cuota in CuotaUnidad.objects.filter(
        unidad__in=unidades, vigente_desde__lte=fecha
    ).order_by("vigente_desde"):
        vigentes[cuota.unidad_id] = cuota  # the latest one stays
    return vigentes


validar_telefono_whatsapp = RegexValidator(
    r"^[0-9]{10,15}$",
    "Escribe solo dígitos, con la lada del país (ej. 52 y los 10 dígitos).",
)


class CondominoQuerySet(PerteneceAAdministradoraQuerySet):
    ruta_administradora = "unidad__condominio__administradora"

    def vigentes_en(self, fecha):
        """Owners whose period includes `fecha`, latest start first.

        `fecha` may be a date or a database expression (for example the
        upload date of each proof in a subquery), so lists can show the
        owner of every row in a single query (task 1B.4).
        """
        return (
            self.filter(fecha_inicio__lte=fecha)
            .filter(Q(fecha_fin__isnull=True) | Q(fecha_fin__gte=fecha))
            .order_by("-fecha_inicio", "-pk")
        )


class Condomino(models.Model):
    """The person who pays for a unit during a period (R17).

    The receipt copies the name when issued, so later changes here never
    alter receipts already issued.
    """

    unidad = models.ForeignKey(
        Unidad, on_delete=models.PROTECT, related_name="condominos"
    )
    nombre = models.CharField(max_length=200, help_text="Como aparece en el recibo.")
    telefono_whatsapp = models.CharField(
        max_length=15,
        blank=True,
        validators=[validar_telefono_whatsapp],
        help_text="Solo dígitos, con lada del país. Puede quedar vacío.",
    )
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField(null=True, blank=True)

    objects = CondominoQuerySet.as_manager()

    class Meta:
        ordering = ("unidad", "-fecha_inicio")
        verbose_name = "condómino"
        verbose_name_plural = "condóminos"
        constraints = (
            models.CheckConstraint(
                condition=Q(fecha_fin__isnull=True)
                | Q(fecha_fin__gte=models.F("fecha_inicio")),
                name="condomino_fecha_fin_posterior_a_inicio",
            ),
            models.CheckConstraint(
                condition=Q(telefono_whatsapp="")
                | Q(telefono_whatsapp__regex=r"^[0-9]{10,15}$"),
                name="condomino_telefono_solo_digitos",
            ),
        )

    def __str__(self):
        return f"{self.nombre} ({self.unidad})"


class CuotaExtraordinariaQuerySet(PerteneceAAdministradoraQuerySet):
    ruta_administradora = "condominio__administradora"

    def activas(self):
        return self.filter(activa=True)


class CuotaExtraordinaria(models.Model):
    """A special fee of a Condominio, paid in monthly installments (R11, R12).

    The installments follow the calendar: installment 1 is `primer_mes`,
    installment 2 the next month, and so on. A late payment uses the
    installment of the month being paid, so "n/m" depends only on that month.

    A condominio may have several active ones at the same time (Montpellier
    has one added to the monthly fee and another one on a separate receipt).

    Units and amounts (task 1B.7): without rows in CuotaExtraordinariaUnidad
    the fee applies to every unit of the condominio with `monto_parcialidad`
    (the "common amount"), as before that task, so the fees created earlier
    keep working unchanged. With rows, it applies only to the units listed
    there, each with its own amount. Use `monto_para(unidad)`.
    """

    class Modo(models.TextChoices):
        SUMADA_AL_MENSUAL = "sumada_al_mensual", "Sumada al mensual (mismo recibo)"
        RECIBO_SEPARADO = "recibo_separado", "Recibo separado (folio propio)"

    condominio = models.ForeignKey(
        Condominio, on_delete=models.PROTECT, related_name="cuotas_extraordinarias"
    )
    descripcion = models.CharField(
        max_length=200, help_text='Por ejemplo "Impermeabilización 2027".'
    )
    monto_parcialidad = models.DecimalField(max_digits=10, decimal_places=2)
    num_parcialidades = models.PositiveSmallIntegerField()
    modo = models.CharField(max_length=20, choices=Modo.choices)
    primer_mes = models.DateField(
        help_text="Mes de la parcialidad 1, guardado como el día 1 de ese mes."
    )
    activa = models.BooleanField(default=True)
    # When the staff created it. Remembering the payment shape of a unit
    # (task 1B.8) needs it: a fee created after the last receipt was not a
    # choice of the staff then. Fees that existed before this field got the
    # date of its migration, so they count as new: proposed checked.
    creada = models.DateTimeField(default=timezone.now, editable=False)

    objects = CuotaExtraordinariaQuerySet.as_manager()

    class Meta:
        ordering = ("condominio__nombre", "-activa", "primer_mes", "descripcion")
        verbose_name = "cuota extraordinaria"
        verbose_name_plural = "cuotas extraordinarias"
        constraints = (
            models.CheckConstraint(
                condition=Q(monto_parcialidad__gt=0),
                name="cuota_extraordinaria_monto_positivo",
            ),
            models.CheckConstraint(
                condition=Q(num_parcialidades__gte=1),
                name="cuota_extraordinaria_al_menos_una_parcialidad",
            ),
            models.CheckConstraint(
                condition=Q(primer_mes__day=1),
                name="cuota_extraordinaria_primer_mes_dia_1",
            ),
        )

    def __str__(self):
        return f"{self.condominio}: {self.descripcion}"

    def parcialidad(self, fecha):
        """Installment number of the month of `fecha`, or None out of range."""
        meses = (fecha.year - self.primer_mes.year) * 12 + (
            fecha.month - self.primer_mes.month
        )
        numero = meses + 1
        if 1 <= numero <= self.num_parcialidades:
            return numero
        return None

    def parcialidad_texto(self, fecha):
        """The installment as printed on the receipt, e.g. "2/5"; "" if none."""
        numero = self.parcialidad(fecha)
        if numero is None:
            return ""
        return f"{numero}/{self.num_parcialidades}"

    def ha_terminado(self, fecha):
        """True once the month of `fecha` is after the last installment."""
        return fecha >= self.primer_mes and self.parcialidad(fecha) is None

    def monto_para(self, unidad):
        """The installment amount of `unidad`, or None if the fee skips it.

        Reads `montos_por_unidad.all()`, so a `prefetch_related` of it
        avoids one query per fee.
        """
        filas = list(self.montos_por_unidad.all())
        if not filas:
            return self.monto_parcialidad
        for fila in filas:
            if fila.unidad_id == unidad.pk:
                return fila.monto
        return None


class CuotaExtraordinariaUnidad(models.Model):
    """One unit a special fee applies to, with its own amount (task 1B.7).

    For example, a unit that owes money pays a different amount. The unit
    must belong to the condominio of the fee: the creation form only offers
    those, and `clean()` checks it for /admin/.
    """

    cuota = models.ForeignKey(
        CuotaExtraordinaria, on_delete=models.CASCADE, related_name="montos_por_unidad"
    )
    unidad = models.ForeignKey(
        Unidad, on_delete=models.PROTECT, related_name="montos_extraordinarios"
    )
    monto = models.DecimalField(
        max_digits=10, decimal_places=2, help_text="Monto de cada parcialidad."
    )

    class Meta:
        ordering = ("cuota", "unidad__identificador")
        verbose_name = "unidad de cuota extraordinaria"
        verbose_name_plural = "unidades de cuota extraordinaria"
        constraints = (
            models.UniqueConstraint(
                fields=["cuota", "unidad"],
                name="cuota_extraordinaria_una_vez_por_unidad",
            ),
            models.CheckConstraint(
                condition=Q(monto__gt=0),
                name="cuota_extraordinaria_unidad_monto_positivo",
            ),
        )

    def __str__(self):
        return f"{self.cuota.descripcion} – {self.unidad.identificador}: ${self.monto}"

    def clean(self):
        if (
            self.cuota_id
            and self.unidad_id
            and self.unidad.condominio_id != self.cuota.condominio_id
        ):
            raise ValidationError(
                {"unidad": "La unidad no es del condominio de la cuota."}
            )
