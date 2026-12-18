"""The payment "shape" of a unit's last validation (task 1B.8).

When a new proof of a unit is validated, the form starts with the options
the staff used the last time for that same unit: several months, annual,
partial, complemento, special fees included or left out. Nothing is asked
to the owner, and nothing new is stored: everything is read back from the
receipts already issued.

What a receipt keeps, and how each option is read back from it:

- several months / annual: the number of months of the maintenance
  receipt (`Recibo.meses`). Twelve months is "annual" if the condominio
  allows it (the form issues exactly 12 months for "anual").
- partial: not stored as such (the checkbox only marks the payment). It is
  deduced from a one-month maintenance receipt whose amount is below the
  fee the form proposed then (the fee in force on the upload date of that
  proof). With several months the staff types the total by hand and may
  apply a discount, so it is not deduced there.
- complemento / overdue fees: not stored either. It is deduced from the
  note printed on the receipt ("COMPLEMENTO", "CUOTAS ATRASADAS").
- special fees: a separate receipt keeps its fee; an added one only leaves
  its amount in `Recibo.extraordinaria` of the maintenance receipt.

Amounts are never copied: the maintenance amount still comes from the fee in
force (decision of 1.7), even after a partial payment.
"""

from dataclasses import dataclass, field

from django.utils import timezone

from app.condominios.models import CuotaExtraordinaria

from .models import Recibo
from .periodo import periodo_texto

# Words of the note that mean "complemento o cuotas atrasadas".
PALABRAS_COMPLEMENTO = ("COMPLEMENTO", "ATRASAD")


@dataclass(frozen=True)
class FormaPagoAnterior:
    """What the staff chose in the last validation of a unit."""

    folio: int
    periodo: str  # "Diciembre de 2026", the months of that receipt
    mes: object  # datetime.date, 1st month paid then
    fecha_emision: object  # datetime, when that receipt was issued
    num_meses: int = 1
    parcial: bool = False
    complemento: bool = False
    # Special fees of that validation, by pk: included, and whether added to
    # the monthly fee were included at all (their own pk is not stored, so
    # with several added fees the form does not pre-fill them).
    separadas_incluidas: frozenset = field(default_factory=frozenset)
    sumadas_incluidas: bool = False

    @property
    def anual(self):
        return self.num_meses == 12

    def incluyo(self, cuota):
        """True unless `cuota` applied last time and was left out.

        A special fee that had no installment in the month paid then (it had
        not started yet), or that was created after that receipt, was not a
        choice of the staff: it is proposed, as it is today.
        """
        if not cuota.parcialidad_texto(self.mes):
            return True
        if cuota.creada > self.fecha_emision:
            return True
        if cuota.modo == CuotaExtraordinaria.Modo.RECIBO_SEPARADO:
            return cuota.pk in self.separadas_incluidas
        return self.sumadas_incluidas


def forma_de_pago_anterior(unidad):
    """The shape of the last validation of `unidad`, or None if it has none.

    "Last" is the proof of the most recent receipt of that unit. A receipt
    is never cancelled (R5), so every receipt counts. Only receipts of the
    unit's own administradora are read (R21).
    """
    recibos = Recibo.objects.filter(
        unidad=unidad, administradora_id=unidad.condominio.administradora_id
    )
    ultimo = recibos.order_by("-fecha_emision", "-folio").first()
    if ultimo is None:
        return None
    del_comprobante = list(
        recibos.filter(comprobante_id=ultimo.comprobante_id).select_related(
            "comprobante"
        )
    )
    mantenimiento = next(
        (r for r in del_comprobante if r.tipo == Recibo.Tipo.MANTENIMIENTO), None
    )
    principal = mantenimiento or ultimo
    num_meses = len(principal.meses)

    parcial = False
    if mantenimiento and num_meses == 1 and mantenimiento.mantenimiento > 0:
        fecha = timezone.localdate(mantenimiento.comprobante.fecha_subida)
        cuota = unidad.cuota_vigente(fecha)
        parcial = cuota is not None and mantenimiento.mantenimiento < cuota.monto

    nota = (mantenimiento.nota if mantenimiento else "").upper()
    return FormaPagoAnterior(
        folio=principal.folio,
        periodo=periodo_texto(principal.meses),
        mes=principal.meses[0],
        fecha_emision=ultimo.fecha_emision,
        num_meses=num_meses,
        parcial=parcial,
        complemento=any(palabra in nota for palabra in PALABRAS_COMPLEMENTO),
        separadas_incluidas=frozenset(
            r.cuota_extraordinaria_id
            for r in del_comprobante
            if r.tipo == Recibo.Tipo.EXTRAORDINARIA
        ),
        sumadas_incluidas=bool(mantenimiento and mantenimiento.extraordinaria > 0),
    )
