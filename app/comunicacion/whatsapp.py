"""The "Enviar por WhatsApp" button of a receipt (H4, CA19, CA20, CA22).

No WhatsApp API: the button opens `https://wa.me/<phone>?text=<message>`,
an official WhatsApp link that opens the chat with that number (in the app
or in WhatsApp Web) with the message already written. The staff member
then presses "send" inside WhatsApp.

The message and the link are built by pure functions, tested on their own.
"""

from urllib.parse import quote

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from app.cobranza.models import Recibo

from .models import Envio


def condomino_del_recibo(recibo):
    """The Condomino registered in the unit when the receipt was issued.

    Its phone is read **now**, not copied into the receipt: if a wrong number
    is corrected later, a resend goes to the right one. None if the unit had
    no owner registered on that date.
    """
    return recibo.unidad.condomino_vigente(timezone.localdate(recibo.fecha_emision))


def telefono_del_recibo(recibo):
    """The WhatsApp phone to send the receipt to, or "" if there is none."""
    condomino = condomino_del_recibo(recibo)
    return condomino.telefono_whatsapp if condomino else ""


def puede_subir(unidad):
    """Whether the unit's direct upload link still works (CA26)."""
    return unidad.activa and unidad.condominio.activo


def ruta_subida(unidad):
    """Path of the unit's direct upload link (H1, entry A)."""
    return reverse("comprobantes:subir", args=[unidad.codigo_enlace])


def formato_pesos(monto):
    """5229.4 → "$5,229.40"."""
    return f"${monto:,.2f}"


def mensaje(recibo, enlace_pdf, enlace_subida, firma):
    """The text of the WhatsApp message (CA20).

    `enlace_subida` may be "" when the unit no longer accepts proofs (the
    unit or its condominio was deactivated): then the message leaves it out.
    """
    # A corrected receipt (R4) says so: the owner may keep the first one.
    que = "corregido su recibo" if recibo.version > 1 else "su recibo"
    saludo = (
        f"Hola, {recibo.nombre_condomino}. Le enviamos {que} de "
        f"{recibo.nombre_condominio}, depto. {recibo.depto}, folio {recibo.folio} "
        f"({recibo.mes_texto}), por {formato_pesos(recibo.total)}:\n{enlace_pdf}"
    )
    partes = [saludo]
    if recibo.version > 1:
        partes.append("Sustituye al recibo anterior con el mismo folio.")
    if enlace_subida:
        partes.append(
            f"Para enviar su próximo comprobante de pago, use este enlace:\n{enlace_subida}"
        )
    partes.append(firma)
    return "\n\n".join(partes)


def enlace_wa_me(telefono, texto):
    """The wa.me link that opens the chat with `telefono` and `texto` written.

    `telefono` has only digits with the country code (validated on the
    Condomino), which is the format wa.me expects. The text is
    percent-encoded entirely (spaces, line breaks, accents, "&", "?").
    """
    return f"https://wa.me/{telefono}?text={quote(texto, safe='')}"


def registrar_envio(recibo, usuario, telefono):
    """Record one press of the button and mark the receipt as sent (CA22)."""
    with transaction.atomic():
        envio = Envio.objects.create(
            recibo=recibo, enviado_por=usuario, telefono=telefono
        )
        # Only the version this message was written for: one corrected in the
        # meantime still has to be sent.
        Recibo.objects.filter(pk=recibo.pk, version=recibo.version).update(
            estado_envio=Recibo.EstadoEnvio.ENVIADO
        )
    recibo.estado_envio = Recibo.EstadoEnvio.ENVIADO
    return envio
