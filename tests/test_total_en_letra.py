"""Tests for the receipt total in words (task 1.10, R7).

Criteria: CA14 and CA15, plus the Spanish cases a receipt can meet: the short
forms "UN" and "VEINTIÚN", "CIEN" against "CIENTO", "MIL" without "UN", and
"DE PESOS" after exact millions.
"""

from decimal import Decimal

import pytest

from app.cobranza.letra import total_en_letra


def test_ca14_total_without_centavos():
    assert (
        total_en_letra(Decimal("4754.00"))
        == "CUATRO MIL SETECIENTOS CINCUENTA Y CUATRO PESOS 00/100 M.N."
    )


def test_ca15_total_with_centavos():
    assert (
        total_en_letra(Decimal("5229.40"))
        == "CINCO MIL DOSCIENTOS VEINTINUEVE PESOS 40/100 M.N."
    )


@pytest.mark.parametrize(
    ("monto", "esperado"),
    [
        ("0", "CERO PESOS 00/100 M.N."),
        ("0.50", "CERO PESOS 50/100 M.N."),
        ("1", "UN PESO 00/100 M.N."),
        ("1.05", "UN PESO 05/100 M.N."),
        ("2", "DOS PESOS 00/100 M.N."),
        ("10", "DIEZ PESOS 00/100 M.N."),
        ("15", "QUINCE PESOS 00/100 M.N."),
        ("16", "DIECISÉIS PESOS 00/100 M.N."),
        ("20", "VEINTE PESOS 00/100 M.N."),
        ("21", "VEINTIÚN PESOS 00/100 M.N."),
        ("22", "VEINTIDÓS PESOS 00/100 M.N."),
        ("30", "TREINTA PESOS 00/100 M.N."),
        ("31", "TREINTA Y UN PESOS 00/100 M.N."),
        ("99", "NOVENTA Y NUEVE PESOS 00/100 M.N."),
        ("100", "CIEN PESOS 00/100 M.N."),
        ("101", "CIENTO UN PESOS 00/100 M.N."),
        ("115", "CIENTO QUINCE PESOS 00/100 M.N."),
        ("500", "QUINIENTOS PESOS 00/100 M.N."),
        ("999", "NOVECIENTOS NOVENTA Y NUEVE PESOS 00/100 M.N."),
        ("1000", "MIL PESOS 00/100 M.N."),
        ("1001", "MIL UN PESOS 00/100 M.N."),
        ("2200", "DOS MIL DOSCIENTOS PESOS 00/100 M.N."),
        ("21000", "VEINTIÚN MIL PESOS 00/100 M.N."),
        ("100000", "CIEN MIL PESOS 00/100 M.N."),
        ("101000", "CIENTO UN MIL PESOS 00/100 M.N."),
        ("1000000", "UN MILLÓN DE PESOS 00/100 M.N."),
        ("1200000", "UN MILLÓN DOSCIENTOS MIL PESOS 00/100 M.N."),
        ("2000000", "DOS MILLONES DE PESOS 00/100 M.N."),
        (
            "999999999.99",
            (
                "NOVECIENTOS NOVENTA Y NUEVE MILLONES NOVECIENTOS NOVENTA Y NUEVE "
                "MIL NOVECIENTOS NOVENTA Y NUEVE PESOS 99/100 M.N."
            ),
        ),
    ],
)
def test_spanish_cases(monto, esperado):
    assert total_en_letra(Decimal(monto)) == esperado


def test_centavos_are_rounded_half_up():
    # Same rounding as the amounts of the validation (montos.py).
    assert total_en_letra(Decimal("10.005")) == "DIEZ PESOS 01/100 M.N."
    assert total_en_letra(Decimal("0.999")) == "UN PESO 00/100 M.N."


def test_accepts_int_and_text():
    assert total_en_letra(2940) == "DOS MIL NOVECIENTOS CUARENTA PESOS 00/100 M.N."
    assert total_en_letra("2940.00") == total_en_letra(2940)


@pytest.mark.parametrize("monto", ["-1", "NaN", "Infinity", "1000000000"])
def test_rejects_amounts_a_receipt_cannot_have(monto):
    with pytest.raises(ValueError):
        total_en_letra(Decimal(monto))
