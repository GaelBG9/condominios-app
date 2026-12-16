"""Validating a proof: folios, receipts and PDFs in one transaction (H3).

`emitir_recibos` does everything or nothing. Inside one
`transaction.atomic()` block it:

1. locks the proof row (`select_for_update`) and checks it is still
   pending, so two people validating it at the same time cannot issue two
   sets of receipts: the second one waits, then finds it validated;
2. issues the maintenance receipt (if its total is above zero) and one more
   receipt per special fee in `recibo_separado` mode (CA16), each with the
   next folio of the Administradora (`reservar_folio`, task 1.9);
3. marks the proof as validated.

If anything fails, the database rolls everything back, the folio counter
included, so no folio is lost. The PDF files are not part of the database:
the ones already written are deleted by hand before the error goes on.
"""

from dataclasses import dataclass, field

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from .folios import reservar_folio
from .letra import total_en_letra
from .models import Comprobante, Recibo
from .periodo import meses_seguidos
from .recibo_pdf import generar_pdf


class ComprobanteNoPendiente(Exception):
    """Someone else validated or rejected the proof a moment ago."""


class NadaQueEmitir(ValueError):
    """Every amount is zero: there is no receipt to issue."""


@dataclass(frozen=True)
class DatosValidacion:
    """What the staff confirmed in the validation form."""

    condomino: str
    mes: object  # datetime.date, 1st day of the first month paid
    montos: object  # app.cobranza.montos.Montos
    num_meses: int = 1
    nota: str = ""
    parcialidades: dict = field(default_factory=dict)  # cuota pk -> "2/5"


def _recibos_a_emitir(comprobante, usuario, datos):
    """The receipts of this validation, without folio or PDF yet."""
    unidad = comprobante.unidad
    condominio = unidad.condominio
    comunes = {
        "administradora": condominio.administradora,
        "comprobante": comprobante,
        "unidad": unidad,
        "emitido_por": usuario,
        "fecha_emision": timezone.now(),
        "nombre_condomino": datos.condomino,
        "nombre_condominio": condominio.nombre,
        "domicilio": condominio.domicilio,
        "depto": unidad.identificador,
    }
    montos = datos.montos
    recibos = []
    if montos.total > 0:
        recibos.append(
            Recibo(
                tipo=Recibo.Tipo.MANTENIMIENTO,
                mantenimiento=montos.mantenimiento,
                extraordinaria=montos.extraordinaria_sumada,
                moratorio=montos.moratorio,
                total=montos.total,
                total_en_letra=montos.total_en_letra,
                meses=meses_seguidos(datos.mes, datos.num_meses),
                nota=datos.nota,
                **comunes,
            )
        )
    for separado in sorted(montos.recibos_separados, key=lambda s: s.cuota.pk):
        recibos.append(
            Recibo(
                tipo=Recibo.Tipo.EXTRAORDINARIA,
                cuota_extraordinaria=separado.cuota,
                mantenimiento=0,
                extraordinaria=separado.monto,
                moratorio=0,
                total=separado.monto,
                total_en_letra=total_en_letra(separado.monto),
                meses=[datos.mes],
                parcialidad=datos.parcialidades.get(separado.cuota.pk, ""),
                **comunes,
            )
        )
    return recibos


def emitir_recibos(comprobante, usuario, datos):
    """Validate `comprobante` and issue its receipts; returns them.

    Raises ComprobanteNoPendiente or NadaQueEmitir without changing
    anything.
    """
    escritos = []
    try:
        with transaction.atomic():
            bloqueado = Comprobante.objects.select_for_update().get(pk=comprobante.pk)
            if bloqueado.estado != Comprobante.Estado.PENDIENTE:
                raise ComprobanteNoPendiente
            recibos = _recibos_a_emitir(comprobante, usuario, datos)
            if not recibos:
                raise NadaQueEmitir

            for recibo in recibos:
                recibo.folio = reservar_folio(recibo.administradora)
                recibo.pdf.save(
                    "recibo.pdf", ContentFile(generar_pdf(recibo)), save=False
                )
                escritos.append(recibo.pdf.name)
                recibo.save()

            bloqueado.estado = Comprobante.Estado.VALIDADO
            bloqueado.revisado_por = usuario
            bloqueado.fecha_revision = timezone.now()
            bloqueado.save(update_fields=["estado", "revisado_por", "fecha_revision"])
    except Exception:
        for nombre in escritos:
            Recibo._meta.get_field("pdf").storage.delete(nombre)
        raise

    comprobante.estado = bloqueado.estado
    comprobante.revisado_por = bloqueado.revisado_por
    comprobante.fecha_revision = bloqueado.fecha_revision
    return recibos
