"""Taking the next receipt number (folio) without duplicates (R1-R3).

How two simultaneous validations never get the same folio (R3, CA13):
`reservar_folio` reads the counter with `select_for_update()`, which in
PostgreSQL is `SELECT ... FOR UPDATE`. That locks the counter's row until the
current transaction ends. A second validation that asks for a folio at the
same moment waits on that lock, and when the first one commits it reads the
already increased value.

The caller must already be inside `transaction.atomic()`, and must create the
receipt in that same transaction (task 1.11). If anything fails afterwards
(the PDF, a database error), the whole transaction is rolled back, the
counter included: the folio is not lost and no gap appears in the numbering.
"""

from django.db import transaction

from .models import ContadorFolios


class FueraDeTransaccion(RuntimeError):
    """`reservar_folio` was called outside `transaction.atomic()`."""


def reservar_folio(administradora):
    """Consume and return the next folio of this Administradora.

    The counter is created on the first request, starting at 1, so a new
    Administradora never uses the numbers of another one (CA24).
    """
    if not transaction.get_connection().in_atomic_block:
        raise FueraDeTransaccion(
            "reservar_folio debe llamarse dentro de transaction.atomic(), "
            "junto con la creación del recibo."
        )
    # If two sessions create the counter at the same time, the unique
    # constraint lets only one of them insert it; get_or_create then reads
    # the one that was created.
    ContadorFolios.objects.get_or_create(administradora=administradora)
    contador = ContadorFolios.objects.select_for_update().get(
        administradora=administradora
    )
    contador.ultimo_folio += 1
    contador.save(update_fields=["ultimo_folio"])
    return contador.ultimo_folio
