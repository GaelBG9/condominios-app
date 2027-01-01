"""Amounts of a validation (task 1.8, H2): late fee and totals.

Pure functions: they read only the values they receive and never the
database, so they are easy to test. The validation form uses them, and the
small script of the detail page repeats the same arithmetic only as a
preview: the amounts that count are always the ones computed here.

Money is always `Decimal`, never `float`: a float cannot store 0.10 exactly,
and centavos would drift.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.condominios.models import Condominio, CuotaExtraordinaria

from .letra import total_en_letra

CENTAVO = Decimal("0.01")
CERO = Decimal("0.00")


def a_centavos(monto):
    """Rounds to centavos, half up (475.405 -> 475.41), like on paper."""
    return Decimal(monto).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def moratorio_propuesto(condominio, mantenimiento, recargo):
    """Amount proposed for one surcharge of the condominio (R25).

    `recargo` is "recargo_mes" or "recargo_mes_siguiente"; None, or one that
    is turned off, is no surcharge. A percentage is computed on the
    maintenance fee only, never on a special fee (R13): 20 % of 2,200 is 440
    even if 300 of special fee are added.
    """
    regla = condominio.recargos.get(recargo)
    if regla is None:
        return CERO
    if regla.tipo == Condominio.TipoRecargo.PORCENTAJE:
        return a_centavos(mantenimiento * regla.valor / 100)
    return a_centavos(regla.valor)


@dataclass(frozen=True)
class ReciboSeparado:
    """A special fee paid on its own receipt, with its own folio (CA16)."""

    cuota: CuotaExtraordinaria
    monto: Decimal


@dataclass(frozen=True)
class Montos:
    """The amounts of the maintenance receipt, plus the separate receipts.

    `total` is the maintenance receipt only (R6): mantenimiento + special
    fees added to the monthly fee + late fee. A special fee in
    `recibo_separado` mode is never part of it.
    """

    mantenimiento: Decimal
    extraordinaria_sumada: Decimal
    moratorio: Decimal
    moratorio_propuesto: Decimal
    total: Decimal
    recibos_separados: tuple[ReciboSeparado, ...]

    @property
    def total_en_letra(self):
        """The total as the receipt writes it (R7, task 1.10)."""
        return total_en_letra(self.total)


def calcular_montos(
    condominio,
    mantenimiento,
    extraordinarias=(),
    recargo=None,
    moratorio=None,
    montos_unidad=None,
):
    """All the amounts of a validation.

    - `extraordinarias`: the special fees the staff kept checked.
    - `montos_unidad`: the installment of each special fee for the unit of
      the proof, by fee pk (task 1B.7, `CuotaExtraordinaria.monto_para`).
      A fee missing from it uses its common amount.
    - `recargo`: which surcharge applies, "recargo_mes" or
      "recargo_mes_siguiente" (R25: never both). None is a payment on time,
      with no late fee at all.
    - `moratorio`: the amount the staff typed; None means "use the proposed
      one". It is editable because the staff may forgive or adjust it (H2).
    """
    mantenimiento = a_centavos(mantenimiento)
    propuesto = moratorio_propuesto(condominio, mantenimiento, recargo)
    if recargo is None:
        moratorio = CERO
    elif moratorio is None:
        moratorio = propuesto
    else:
        moratorio = a_centavos(moratorio)

    montos_unidad = montos_unidad or {}

    def monto(cuota):
        return a_centavos(montos_unidad.get(cuota.pk, cuota.monto_parcialidad))

    sumadas = [
        cuota
        for cuota in extraordinarias
        if cuota.modo == CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL
    ]
    separadas = [
        cuota
        for cuota in extraordinarias
        if cuota.modo == CuotaExtraordinaria.Modo.RECIBO_SEPARADO
    ]
    extraordinaria_sumada = a_centavos(sum((monto(cuota) for cuota in sumadas), CERO))

    return Montos(
        mantenimiento=mantenimiento,
        extraordinaria_sumada=extraordinaria_sumada,
        moratorio=moratorio,
        moratorio_propuesto=propuesto,
        total=mantenimiento + extraordinaria_sumada + moratorio,
        recibos_separados=tuple(
            ReciboSeparado(cuota, monto(cuota)) for cuota in separadas
        ),
    )
