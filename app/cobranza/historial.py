"""Payment history of one unit, shown on its page in the panel (task 1B.11).

The months paid come from the receipts issued (never from the proofs): a
receipt is what the staff decided, and it is never deleted (R5). The text
of each receipt's month is the same one the validation queue shows
(`Recibo.mes_texto`, see `cola.preparar_fila`).

The unit given here was already found through `para_usuario`, so every
receipt and proof read from it belongs to the user's Administradora (R21).
Each list is paginated: two queries per list, whatever the number of rows.
"""

from django.core.paginator import Paginator

from app.cobranza.models import Comprobante, Recibo

# One page of receipts is two years of monthly payments; the older ones are
# on the next pages ("Siguiente ›"), never cut.
RECIBOS_POR_PAGINA = 24

# Pending or rejected proofs, also by pages.
COMPROBANTES_POR_PAGINA = 20

# The page number of each list travels in its own parameter of the address,
# so moving through one list keeps the page of the other one.
PARAMETRO_RECIBOS = "pagina_recibos"
PARAMETRO_COMPROBANTES = "pagina_comprobantes"


def _pagina(consulta, por_pagina, numero):
    """The page `numero` of `consulta`, as the validation queue does.

    A page past the end shows the last one, and one that is not a number
    the first one (`Paginator.get_page`). Two queries: the rows of the page
    and the count of all of them.
    """
    return Paginator(consulta, por_pagina).get_page(numero)


def recibos_de_unidad(unidad, numero=1):
    """One page of the receipts of `unidad`, most recent first.

    Issue date, then folio. The special fee of a separate receipt comes in
    the same query (select_related).
    """
    recibos = (
        Recibo.objects.filter(unidad=unidad)
        .select_related("cuota_extraordinaria")
        .order_by("-fecha_emision", "-folio")
    )
    return _pagina(recibos, RECIBOS_POR_PAGINA, numero)


def comprobantes_abiertos(unidad, numero=1):
    """One page of the pending or rejected proofs, most recent first.

    The validated ones already appear through their receipts.
    """
    comprobantes = Comprobante.objects.filter(
        unidad=unidad,
        estado__in=(Comprobante.Estado.PENDIENTE, Comprobante.Estado.RECHAZADO),
    ).order_by("-fecha_subida", "-pk")
    return _pagina(comprobantes, COMPROBANTES_POR_PAGINA, numero)
