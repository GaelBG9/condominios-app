"""Tests for the amounts of a validation (task 1.8, H2).

Criteria: CA7 and CA8, R6 (total) and R13 (late fee on the maintenance fee
only). `calcular_montos` reads no database, so the models here are never
saved. All amounts are invented test data, except those of CA7 and CA8.
"""

from decimal import Decimal

import pytest

from app.cobranza.montos import a_centavos, calcular_montos, moratorio_propuesto
from app.condominios.models import Condominio, CuotaExtraordinaria

D = Decimal


MES = "recargo_mes"
SIGUIENTE = "recargo_mes_siguiente"


def condominio(tipo="monto_fijo", valor=None):
    """A condominio whose surcharge for late in the month follows this rule."""
    return Condominio(
        nombre="Prueba",
        recargo_mes_tipo=tipo,
        recargo_mes=None if valor is None else D(valor),
    )


def extraordinaria(monto, modo, descripcion="Cuota inventada"):
    return CuotaExtraordinaria(
        descripcion=descripcion, monto_parcialidad=D(monto), modo=modo
    )


SUMADA = CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL
SEPARADO = CuotaExtraordinaria.Modo.RECIBO_SEPARADO


def test_ca7_ten_percent_late_fee():
    # CA7: Tecamachalco 109, fee 4,754, late payment.
    tecamachalco = condominio("porcentaje", "10")

    montos = calcular_montos(tecamachalco, D("4754"), recargo=MES)

    assert montos.moratorio == D("475.40")
    assert montos.total == D("5229.40")


def test_ca8_late_fee_ignores_the_special_fee():
    # CA8 and R13: 20 % of 2,200 is 440, the 300 added are not counted.
    montpellier = condominio("porcentaje", "20")
    sumada = extraordinaria("300", SUMADA)

    montos = calcular_montos(montpellier, D("2200"), [sumada], recargo=MES)

    assert montos.extraordinaria_sumada == D("300.00")
    assert montos.moratorio == D("440.00")
    assert montos.total == D("2940.00")


def test_no_late_fee_without_late_payment():
    montos = calcular_montos(condominio("porcentaje", "20"), D("2200"))

    assert montos.moratorio == D("0.00")
    assert montos.moratorio_propuesto == D("0.00")
    assert montos.total == D("2200.00")


def test_typed_late_fee_wins_over_the_proposed_one():
    # The staff may lower or forgive it (H2: "monto editable").
    regla = condominio("porcentaje", "20")

    rebajado = calcular_montos(regla, D("2200"), recargo=MES, moratorio=D("100"))
    perdonado = calcular_montos(regla, D("2200"), recargo=MES, moratorio=D("0"))

    assert rebajado.moratorio == D("100.00")
    assert rebajado.total == D("2300.00")
    assert perdonado.moratorio == D("0.00")
    assert perdonado.total == D("2200.00")


def test_typed_late_fee_is_ignored_without_late_payment():
    montos = calcular_montos(
        condominio("porcentaje", "20"), D("2200"), recargo=None, moratorio=D("50")
    )

    assert montos.moratorio == D("0.00")


def test_fixed_late_fee_does_not_depend_on_the_fee():
    # Like the $400 seen in Diagonal San Antonio (open question 3).
    fijo = condominio("monto_fijo", "400")

    assert calcular_montos(fijo, D("1000"), recargo=MES).moratorio == D("400.00")
    assert calcular_montos(fijo, D("9000"), recargo=MES).moratorio == D("400.00")


def test_condominio_without_rule_has_no_late_fee():
    montos = calcular_montos(condominio(), D("1500"), recargo=MES)

    assert montos.moratorio == D("0.00")
    assert montos.total == D("1500.00")


def test_separate_special_fee_is_not_in_the_total():
    # R6: only special fees added to the monthly fee are in the total.
    # The separate one is its own receipt (CA16, task 1.11).
    sumada = extraordinaria("300", SUMADA)
    separada = extraordinaria("3100", SEPARADO, "Separada inventada")

    montos = calcular_montos(
        condominio("porcentaje", "20"), D("2200"), [sumada, separada], recargo=MES
    )

    assert montos.total == D("2940.00")
    assert [(r.cuota, r.monto) for r in montos.recibos_separados] == [
        (separada, D("3100.00"))
    ]


def test_several_added_special_fees_are_summed():
    montos = calcular_montos(
        condominio(),
        D("1000"),
        [extraordinaria("300", SUMADA), extraordinaria("150.50", SUMADA)],
    )

    assert montos.extraordinaria_sumada == D("450.50")
    assert montos.total == D("1450.50")


@pytest.mark.parametrize(
    ("mantenimiento", "porcentaje", "esperado"),
    [
        (D("1234.50"), D("10"), D("123.45")),
        (D("1234.55"), D("10"), D("123.46")),  # 123.455 rounds half up
        (D("999.99"), D("12.5"), D("125.00")),  # 124.99875
        (D("0"), D("20"), D("0.00")),
    ],
)
def test_percentage_is_rounded_to_centavos_half_up(mantenimiento, porcentaje, esperado):
    regla = condominio("porcentaje", porcentaje)

    assert moratorio_propuesto(regla, mantenimiento, MES) == esperado


def test_a_centavos_always_has_two_decimals():
    assert str(a_centavos(D("5"))) == "5.00"
    assert str(a_centavos(D("0.005"))) == "0.01"


@pytest.mark.parametrize(
    ("recargo", "total"), [(None, "2200"), (MES, "2640"), (SIGUIENTE, "2800")]
)
def test_ca28_the_second_surcharge_replaces_the_first(recargo, total):
    regla = Condominio(recargo_mes=D("440"), recargo_mes_siguiente=D("600"))

    assert calcular_montos(regla, D("2200"), recargo=recargo).total == D(total)


def test_each_surcharge_has_its_own_type():
    regla = Condominio(
        recargo_mes=D("150"),
        recargo_mes_siguiente=D("10"),
        recargo_mes_siguiente_tipo="porcentaje",
    )

    assert moratorio_propuesto(regla, D("2200"), MES) == D("150.00")
    assert moratorio_propuesto(regla, D("2200"), SIGUIENTE) == D("220.00")


def test_a_surcharge_turned_off_is_not_replaced_by_the_other():
    assert moratorio_propuesto(condominio(valor="440"), D("2200"), SIGUIENTE) == 0
