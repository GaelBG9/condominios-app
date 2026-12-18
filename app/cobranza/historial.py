"""Payment history of one unit, shown on its page in the panel (task 1B.11).

The months paid come from the receipts issued (never from the proofs): a
receipt is what the staff decided, and it is never deleted (R5). The text
of each receipt's month is the same one the validation queue shows
(`Recibo.mes_texto`, see `cola.preparar_fila`).

The unit given here was already found through `para_usuario`, so every
receipt and proof read from it belongs to the user's Administradora (R21).
Each list is a single query, whatever the number of receipts.
"""

from app.cobranza.models import Comprobante, Recibo

# About three years of monthly receipts (more if the owner pays several
# months at once). Older ones stay in the database and in /admin/; the
# page says how many there are in all.
LIMITE_RECIBOS = 36

# Pending proofs are a few at a time; rejected ones may pile up over the
# years, and only the recent ones are useful to follow up.
LIMITE_COMPROBANTES = 20


def recibos_de_unidad(unidad, limite=LIMITE_RECIBOS):
    """(receipts, total): the `limite` most recent receipts and how many exist.

    Most recent first (issue date, then folio). The special fee of a
    separate receipt comes in the same query (select_related).
    """
    recibos = (
        Recibo.objects.filter(unidad=unidad)
        .select_related("cuota_extraordinaria")
        .order_by("-fecha_emision", "-folio")
    )
    lista = list(recibos[:limite])
    total = len(lista) if len(lista) < limite else recibos.count()
    return lista, total


def comprobantes_abiertos(unidad, limite=LIMITE_COMPROBANTES):
    """(proofs, total): the pending or rejected proofs, most recent first.

    The validated ones already appear through their receipts.
    """
    comprobantes = Comprobante.objects.filter(
        unidad=unidad,
        estado__in=(Comprobante.Estado.PENDIENTE, Comprobante.Estado.RECHAZADO),
    ).order_by("-fecha_subida", "-pk")
    lista = list(comprobantes[:limite])
    total = len(lista) if len(lista) < limite else comprobantes.count()
    return lista, total
