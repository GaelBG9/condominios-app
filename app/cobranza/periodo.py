"""Months as the receipt writes them: "Diciembre de 2026" (task 1.11).

Pure functions on `datetime.date`. A month is always stored as the 1st day
of that month. Django's own date formatting would write "diciembre" in
lowercase; the receipt capitalizes it, so the names are listed here.
"""

import datetime

MESES = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)


def texto_a_mes(valor):
    """ "2026-12" (the browser month field) -> date(2026, 12, 1).

    Raises ValueError if `valor` is not a month written as AAAA-MM.
    """
    return datetime.datetime.strptime(valor.strip(), "%Y-%m").date()


def primer_dia(fecha):
    """The month of `fecha`, as its 1st day."""
    return fecha.replace(day=1)


def meses_seguidos(primer_mes, cantidad):
    """`cantidad` consecutive months starting at `primer_mes` (1st days)."""
    meses = []
    anio, mes = primer_mes.year, primer_mes.month
    for _ in range(cantidad):
        meses.append(datetime.date(anio, mes, 1))
        anio, mes = (anio + 1, 1) if mes == 12 else (anio, mes + 1)
    return meses


def meses_alrededor(fecha, antes, despues):
    """The month of `fecha` with `antes` months before and `despues` after.

    Oldest first, as 1st days. Crosses years: around January 2027 with one
    month on each side gives December 2026, January 2027, February 2027.
    """
    indice = fecha.year * 12 + (fecha.month - 1) - antes
    primero = datetime.date(indice // 12, indice % 12 + 1, 1)
    return meses_seguidos(primero, antes + 1 + despues)


def fin_de_mes(primer_dia):
    """The last day of the month that starts on `primer_dia`."""
    siguiente = (primer_dia + datetime.timedelta(days=31)).replace(day=1)
    return siguiente - datetime.timedelta(days=1)


def mes_texto(fecha):
    """The month as "Diciembre de 2026"."""
    return f"{MESES[fecha.month - 1]} de {fecha.year}"


def opciones_de_meses(fecha, antes, despues, recientes_primero=False):
    """Choices of a month drop-down around `fecha` (see `meses_alrededor`).

    Each one is ("2026-12", "Diciembre de 2026"): the value is what
    `texto_a_mes` reads back. Oldest first, unless `recientes_primero`.
    """
    meses = meses_alrededor(fecha, antes, despues)
    if recientes_primero:
        meses.reverse()
    return [(f"{mes:%Y-%m}", mes_texto(mes)) for mes in meses]


def periodo_texto(meses):
    """The MES text of a receipt from its list of months.

    One month: "Diciembre de 2026". Several months of the same year:
    "Octubre a Diciembre de 2026". Across years: "Noviembre de 2026 a Enero
    de 2027". The list is expected sorted and without gaps.
    """
    if not meses:
        return ""
    primero, ultimo = meses[0], meses[-1]
    if primero == ultimo:
        return mes_texto(primero)
    if primero.year == ultimo.year:
        return f"{MESES[primero.month - 1]} a {mes_texto(ultimo)}"
    return f"{mes_texto(primero)} a {mes_texto(ultimo)}"
