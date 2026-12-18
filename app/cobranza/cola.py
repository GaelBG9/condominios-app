"""Filters, colors and rows of the validation queue (task 1B.4).

The queue is designed for ~500 proofs a month: it is filtered by
condominio, state and month paid, and shown 50 rows per page. Everything
here works from a queryset already limited to the user's Administradora
(`comprobantes_del_usuario`): the filters only narrow it down.
"""

import datetime

from django import forms
from django.db.models import Exists, OuterRef, Prefetch, Q, Subquery
from django.db.models.functions import TruncDate
from django.utils import timezone

from app.administradoras.formularios import SinDosPuntos
from app.cobranza.models import Comprobante, Recibo
from app.cobranza.periodo import mes_texto, meses_alrededor
from app.condominios.models import Condominio, Condomino

POR_PAGINA = 50

# Months offered by the month filter: two years back (late payments and
# history) and two ahead (payments in advance), most recent first.
MESES_ATRAS = 24
MESES_ADELANTE = 2

TODOS = "todos"
ESTADOS = (
    # The first one is the default view: what the staff has to do.
    (Comprobante.Estado.PENDIENTE, "Pendientes"),
    (Comprobante.Estado.VALIDADO, "Validados"),
    (Comprobante.Estado.RECHAZADO, "Rechazados"),
    (TODOS, "Todos"),
)

# One color per condominio, only as an extra visual cue: the name is always
# written next to it. All of them are dark enough to stand out on white
# (contrast of at least 4.5 to 1) and none is the yellow, green or red of
# the states. The CSS classes .color-condominio-0 to -9 hold the colors.
NUM_COLORES = 10


def color_de(posicion):
    """CSS class number of the condominio at `posicion` (0, 1, 2...)."""
    return posicion % NUM_COLORES


def colores_de_condominios(usuario):
    """{condominio pk: color number} for every condominio of the user.

    The position is the order of creation inside the Administradora
    (deactivated ones included), so a condominio keeps its color forever
    and the first ten get ten different colors. One small query.
    """
    pks = Condominio.objects.para_usuario(usuario).order_by("pk")
    return {pk: color_de(i) for i, pk in enumerate(pks.values_list("pk", flat=True))}


def texto_a_mes(valor):
    """ "2026-12" -> date(2026, 12, 1)."""
    anio, mes = valor.split("-")
    return datetime.date(int(anio), int(mes), 1)


class FiltrosCola(SinDosPuntos, forms.Form):
    """The GET filters of the queue. Every field is optional.

    A wrong value (another administradora's condominio, a made-up state or
    month) is ignored instead of showing an error: the queue then shows
    what it would show without that filter.
    """

    condominio = forms.ModelChoiceField(
        queryset=Condominio.objects.none(),
        required=False,
        empty_label="Todos",
    )
    estado = forms.ChoiceField(choices=ESTADOS, required=False)
    mes = forms.ChoiceField(label="Mes pagado", required=False)

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        # Only the user's own active condominios (R21, CA26).
        self.fields["condominio"].queryset = (
            Condominio.objects.para_usuario(usuario).activos().order_by("nombre")
        )
        meses = meses_alrededor(timezone.localdate(), MESES_ATRAS, MESES_ADELANTE)
        self.fields["mes"].choices = [("", "Todos")] + [
            (f"{mes:%Y-%m}", mes_texto(mes)) for mes in reversed(meses)
        ]

    def valor(self, campo):
        """The cleaned value of a field, or None if it is empty or wrong."""
        if not hasattr(self, "cleaned_data"):
            self.is_valid()
        return self.cleaned_data.get(campo) or None

    @property
    def estado_elegido(self):
        return self.valor("estado") or Comprobante.Estado.PENDIENTE

    @property
    def mes_elegido(self):
        valor = self.valor("mes")
        return texto_a_mes(valor) if valor else None

    @property
    def filtra_algo(self):
        """True if the user chose anything other than the default view."""
        return bool(
            self.valor("condominio")
            or self.valor("mes")
            or self.estado_elegido != Comprobante.Estado.PENDIENTE
        )


def filtrar(comprobantes, filtros):
    """Apply the filters and the order of the queue to `comprobantes`."""
    # Deactivated condominios never appear in the queue (CA26).
    comprobantes = comprobantes.filter(unidad__condominio__fecha_baja__isnull=True)

    condominio = filtros.valor("condominio")
    if condominio:
        comprobantes = comprobantes.filter(unidad__condominio=condominio)

    estado = filtros.estado_elegido
    if estado != TODOS:
        comprobantes = comprobantes.filter(estado=estado)

    mes = filtros.mes_elegido
    if mes:
        # "Month paid": a validated proof pays the months of its receipts
        # (what the staff decided); any other proof, the month the owner
        # declared when uploading it (task 1B.1).
        recibo_del_mes = Recibo.objects.filter(
            comprobante=OuterRef("pk"), meses__contains=[mes]
        )
        comprobantes = comprobantes.filter(
            Q(estado=Comprobante.Estado.VALIDADO) & Exists(recibo_del_mes)
            | ~Q(estado=Comprobante.Estado.VALIDADO) & Q(mes_declarado=mes)
        )

    # Pending: oldest first, they are waiting. Any other view is history:
    # most recent first.
    if estado == Comprobante.Estado.PENDIENTE:
        return comprobantes.order_by("fecha_subida", "pk")
    return comprobantes.order_by("-fecha_subida", "-pk")


def con_datos_de_fila(comprobantes):
    """Add what each row shows, without one query per row.

    - es_duplicado: another proof of the same Administradora has the same
      file (R22), asked with Exists() in the same query.
    - nombre_condomino_subida: the owner of the unit on the upload date, the
      same one the validation form proposes, as a subquery.
    - recibos_cola: the receipts of the proof (maintenance first), in one
      extra query for the whole page.
    """
    mismo_archivo = Comprobante.objects.filter(
        huella=OuterRef("huella"),
        unidad__condominio__administradora_id=OuterRef(
            "unidad__condominio__administradora_id"
        ),
    ).exclude(pk=OuterRef("pk"))
    # The upload date in local time, computed first: a subquery can compare
    # with it through OuterRef (TruncDate cannot wrap an OuterRef).
    condomino = Condomino.objects.filter(unidad=OuterRef("unidad")).vigentes_en(
        OuterRef("dia_subida")
    )
    recibos = Recibo.objects.only(
        "comprobante_id",
        "tipo",
        "folio",
        "meses",
        "parcialidad",
        "nota",
        "nombre_condomino",
    ).order_by("-tipo", "folio")  # "mantenimiento" before "extraordinaria"
    return (
        comprobantes.select_related("unidad__condominio")
        .annotate(dia_subida=TruncDate("fecha_subida"))
        .annotate(
            es_duplicado=Exists(mismo_archivo),
            nombre_condomino_subida=Subquery(condomino.values("nombre")[:1]),
        )
        .prefetch_related(Prefetch("recibos", queryset=recibos, to_attr="recibos_cola"))
    )


def nombre_condomino_de(comprobante, recibos):
    """The owner name shown for a proof, everywhere in the panel.

    Once validated, the name printed on its receipts (`recibos`: the staff
    may have corrected it). Before, the owner of the unit on the upload
    date, the same one that pre-fills the validation form (decision of
    1.7). Empty if the unit had none. A proof read through
    `con_datos_de_fila` already carries that owner, so no query is made.
    """
    if recibos:
        return recibos[0].nombre_condomino
    if hasattr(comprobante, "nombre_condomino_subida"):
        return comprobante.nombre_condomino_subida or ""
    fecha = timezone.localdate(comprobante.fecha_subida)
    condomino = comprobante.unidad.condomino_vigente(fecha)
    return condomino.nombre if condomino else ""


def preparar_fila(comprobante, colores=None):
    """Set the texts of one row: owner, month paid and condominio color.

    `comprobante` comes from `con_datos_de_fila`.
    """
    recibos = comprobante.recibos_cola
    comprobante.nombre_condomino = nombre_condomino_de(comprobante, recibos)
    if recibos:
        comprobante.mes_pagado = recibos[0].mes_texto
    else:
        comprobante.mes_pagado = comprobante.mes_declarado_texto
    colores = colores or {}
    comprobante.color_condominio = colores.get(comprobante.unidad.condominio_id, 0)
    return comprobante
