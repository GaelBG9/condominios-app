"""The receipt total written in words (task 1.10, R7).

"4754.00" -> "CUATRO MIL SETECIENTOS CINCUENTA Y CUATRO PESOS 00/100 M.N."

Our own small function instead of a library (see docs/decisiones.md): the
amount is always followed by a noun (PESOS, MIL, MILLONES), so Spanish uses
the short forms "UN" and "VEINTIÚN" ("VEINTIÚN PESOS", "CIENTO UN MIL"),
which general-purpose libraries write as "UNO" and "VEINTIUNO".

The text keeps the Spanish accents (VEINTIDÓS, DIECISÉIS, MILLÓN).
"""

from decimal import ROUND_HALF_UP, Decimal

CENTAVO = Decimal("0.01")
# Receipts never get near this; above it the text would need "MIL MILLONES".
MAXIMO = Decimal(1_000_000_000)

# 0 to 29 are single words in Spanish; 1 and 21 in their short form.
HASTA_29 = [
    "",
    "UN",
    "DOS",
    "TRES",
    "CUATRO",
    "CINCO",
    "SEIS",
    "SIETE",
    "OCHO",
    "NUEVE",
    "DIEZ",
    "ONCE",
    "DOCE",
    "TRECE",
    "CATORCE",
    "QUINCE",
    "DIECISÉIS",
    "DIECISIETE",
    "DIECIOCHO",
    "DIECINUEVE",
    "VEINTE",
    "VEINTIÚN",
    "VEINTIDÓS",
    "VEINTITRÉS",
    "VEINTICUATRO",
    "VEINTICINCO",
    "VEINTISÉIS",
    "VEINTISIETE",
    "VEINTIOCHO",
    "VEINTINUEVE",
]
DECENAS = {
    3: "TREINTA",
    4: "CUARENTA",
    5: "CINCUENTA",
    6: "SESENTA",
    7: "SETENTA",
    8: "OCHENTA",
    9: "NOVENTA",
}
CENTENAS = [
    "",
    "CIENTO",
    "DOSCIENTOS",
    "TRESCIENTOS",
    "CUATROCIENTOS",
    "QUINIENTOS",
    "SEISCIENTOS",
    "SETECIENTOS",
    "OCHOCIENTOS",
    "NOVECIENTOS",
]


def _hasta_999(numero):
    """1 to 999 in words: 100 is "CIEN", 101 is "CIENTO UN"."""
    if numero == 100:
        return "CIEN"
    centenas, resto = divmod(numero, 100)
    partes = [CENTENAS[centenas]] if centenas else []
    if resto >= 30:
        decenas, unidades = divmod(resto, 10)
        partes.append(DECENAS[decenas])
        if unidades:
            partes += ["Y", HASTA_29[unidades]]
    elif resto:
        partes.append(HASTA_29[resto])
    return " ".join(partes)


def _entero(numero):
    """0 to 999,999,999 in words: 1,000 is "MIL", never "UN MIL"."""
    if numero == 0:
        return "CERO"
    millones, resto = divmod(numero, 1_000_000)
    miles, unidades = divmod(resto, 1000)
    partes = []
    if millones == 1:
        partes.append("UN MILLÓN")
    elif millones:
        partes.append(f"{_hasta_999(millones)} MILLONES")
    if miles == 1:
        partes.append("MIL")
    elif miles:
        partes.append(f"{_hasta_999(miles)} MIL")
    if unidades:
        partes.append(_hasta_999(unidades))
    return " ".join(partes)


def total_en_letra(monto):
    """The amount in the receipt format "<MONTO> PESOS <centavos>/100 M.N." (R7).

    `monto` is a Decimal (or an int or a text such as "4754.00"). It is
    rounded to centavos half up, like the rest of the amounts.
    """
    monto = Decimal(monto)
    if not monto.is_finite() or monto < 0:
        raise ValueError(f"Monto no válido para el total en letra: {monto}")
    monto = monto.quantize(CENTAVO, rounding=ROUND_HALF_UP)
    if monto >= MAXIMO:
        raise ValueError(f"Monto demasiado grande para el total en letra: {monto}")

    pesos = int(monto)
    centavos = int((monto - pesos) * 100)
    if pesos == 1:
        moneda = "PESO"
    elif pesos and pesos % 1_000_000 == 0:
        # "UN MILLÓN DE PESOS", but "UN MILLÓN DOSCIENTOS MIL PESOS".
        moneda = "DE PESOS"
    else:
        moneda = "PESOS"
    return f"{_entero(pesos)} {moneda} {centavos:02d}/100 M.N."
