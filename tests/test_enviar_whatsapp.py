"""Tests for the "Enviar por WhatsApp" button of a receipt (task 1.13, H4).

Criteria: CA19 (the chat of the registered phone opens with the message
written), CA20 (the message has the PDF link and the unit's upload link),
CA22 (the receipt is marked as sent with date and user, and can be resent).
All names, phones and files are invented test data.
"""

import datetime
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
from django.core.files.base import ContentFile
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.cobranza.models import Comprobante, Recibo
from app.comunicacion import whatsapp
from app.comunicacion.models import Envio
from app.condominios.models import Condominio, Condomino, Unidad

pytestmark = pytest.mark.django_db

TELEFONO = "5215512345678"


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def alfa():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def ana(alfa):
    return Usuario.objects.create_user(
        username="ana", first_name="Ana", last_name="Prueba", administradora=alfa
    )


@pytest.fixture
def unidad(alfa):
    condominio = Condominio.objects.create(
        administradora=alfa, nombre="Condominio Inventado", domicilio="Calle 1"
    )
    return Unidad.objects.create(condominio=condominio, identificador="404")


@pytest.fixture
def condomino(unidad):
    return Condomino.objects.create(
        unidad=unidad,
        nombre="Persona Inventada",
        telefono_whatsapp=TELEFONO,
        fecha_inicio=datetime.date(2020, 1, 1),
    )


def crear_recibo(unidad, usuario, folio=1, total=Decimal("5229.40")):
    comprobante = Comprobante.objects.create(
        unidad=unidad,
        archivo=ContentFile(b"\xff\xd8\xff", name="c.jpg"),
        huella=f"{folio:064d}",
        estado=Comprobante.Estado.VALIDADO,
    )
    return Recibo.objects.create(
        administradora=unidad.condominio.administradora,
        comprobante=comprobante,
        unidad=unidad,
        tipo=Recibo.Tipo.MANTENIMIENTO,
        folio=folio,
        emitido_por=usuario,
        nombre_condomino="Persona Inventada",
        nombre_condominio="Condominio Inventado",
        domicilio="Calle 1",
        depto="404",
        mantenimiento=total,
        extraordinaria=Decimal(0),
        moratorio=Decimal(0),
        total=total,
        total_en_letra="CINCO MIL DOSCIENTOS VEINTINUEVE PESOS 40/100 M.N.",
        meses=[datetime.date(2026, 12, 1)],
        pdf=ContentFile(b"%PDF-1.4", name="r.pdf"),
    )


@pytest.fixture
def recibo(unidad, ana, condomino):
    return crear_recibo(unidad, ana)


@pytest.fixture
def cliente_ana(client, ana):
    client.force_login(ana)
    return client


def url_enviar(recibo):
    return reverse("validacion:recibo_whatsapp", args=[recibo.pk])


def texto_de(enlace):
    """The message written in a wa.me link, decoded."""
    return parse_qs(urlsplit(enlace).query)["text"][0]


# --- The message and the link (pure functions) ---------------------------


def test_the_message_has_the_receipt_and_both_links(recibo):
    texto = whatsapp.mensaje(
        recibo,
        enlace_pdf="https://ejemplo.test/recibo/abc/",
        enlace_subida="https://ejemplo.test/subir/xyz/",
        firma="Administradora Alfa",
    )

    assert texto == (
        "Hola, Persona Inventada. Le enviamos su recibo de Condominio Inventado, "
        "depto. 404, folio 1 (Diciembre de 2026), por $5,229.40:\n"
        "https://ejemplo.test/recibo/abc/\n\n"
        "Para enviar su próximo comprobante de pago, use este enlace:\n"
        "https://ejemplo.test/subir/xyz/\n\n"
        "Administradora Alfa"
    )


def test_without_upload_link_the_message_leaves_that_part_out(recibo):
    texto = whatsapp.mensaje(
        recibo, enlace_pdf="https://ejemplo.test/r/", enlace_subida="", firma="Alfa"
    )

    assert "comprobante" not in texto
    assert texto.endswith("https://ejemplo.test/r/\n\nAlfa")


def test_the_wa_me_link_encodes_the_whole_text():
    texto = "Hola, José & María?\nhttps://ejemplo.test/a?b=1"

    enlace = whatsapp.enlace_wa_me(TELEFONO, texto)

    assert enlace.startswith(f"https://wa.me/{TELEFONO}?text=")
    assert " " not in enlace and "\n" not in enlace
    assert "&" not in urlsplit(enlace).query  # one single "text" parameter
    assert texto_de(enlace) == texto


# --- CA19 and CA20: the button opens the chat with the message ----------


def test_the_button_opens_whatsapp_with_the_registered_phone(cliente_ana, recibo):
    respuesta = cliente_ana.post(url_enviar(recibo))

    assert respuesta.status_code == 302
    enlace = respuesta["Location"]
    assert urlsplit(enlace).netloc == "wa.me"
    assert urlsplit(enlace).path == f"/{TELEFONO}"


def test_the_message_has_the_full_pdf_and_upload_links(cliente_ana, recibo, unidad):
    texto = texto_de(cliente_ana.post(url_enviar(recibo))["Location"])

    assert f"http://testserver/recibo/{recibo.codigo_descarga}/" in texto
    assert f"http://testserver/subir/{unidad.codigo_enlace}/" in texto
    assert texto.endswith("Administradora Alfa")


def test_the_phone_is_read_now_so_a_corrected_number_is_used(
    cliente_ana, recibo, condomino
):
    condomino.telefono_whatsapp = "5215599998888"
    condomino.save()

    enlace = cliente_ana.post(url_enviar(recibo))["Location"]

    assert urlsplit(enlace).path == "/5215599998888"


def test_the_phone_is_of_the_owner_when_issued_not_a_later_one(
    cliente_ana, recibo, condomino, unidad
):
    ayer = timezone.localdate() - datetime.timedelta(days=1)
    recibo.fecha_emision = timezone.now() - datetime.timedelta(days=2)
    recibo.save()
    condomino.fecha_fin = ayer
    condomino.save()
    Condomino.objects.create(
        unidad=unidad,
        nombre="Dueño Nuevo",
        telefono_whatsapp="5215500001111",
        fecha_inicio=timezone.localdate(),
    )

    enlace = cliente_ana.post(url_enviar(recibo))["Location"]

    assert urlsplit(enlace).path == f"/{TELEFONO}"


def test_a_deactivated_unit_gets_no_upload_link(cliente_ana, recibo, unidad):
    unidad.activa = False
    unidad.save()

    texto = texto_de(cliente_ana.post(url_enviar(recibo))["Location"])

    assert unidad.codigo_enlace not in texto
    assert recibo.codigo_descarga in texto


def test_a_deactivated_condominio_gets_no_upload_link(cliente_ana, recibo, unidad):
    condominio = unidad.condominio
    condominio.fecha_baja = timezone.localdate()
    condominio.save()

    texto = texto_de(cliente_ana.post(url_enviar(recibo))["Location"])

    assert unidad.codigo_enlace not in texto


# --- CA22: marked as sent, with date and user, and resendable ------------


def test_a_new_receipt_is_pending(recibo):
    assert recibo.estado_envio == Recibo.EstadoEnvio.PENDIENTE
    assert not recibo.envios.exists()


def test_sending_marks_the_receipt_with_date_and_user(cliente_ana, recibo, ana):
    antes = timezone.now()

    cliente_ana.post(url_enviar(recibo))

    recibo.refresh_from_db()
    assert recibo.estado_envio == Recibo.EstadoEnvio.ENVIADO
    envio = recibo.envios.get()
    assert envio.enviado_por == ana
    assert envio.telefono == TELEFONO
    assert envio.fecha >= antes


def test_each_resend_is_kept_in_the_history(cliente_ana, recibo):
    cliente_ana.post(url_enviar(recibo))
    cliente_ana.post(url_enviar(recibo))

    assert recibo.envios.count() == 2


def test_the_page_shows_the_last_send_and_the_resend_button(cliente_ana, recibo):
    detalle = reverse("validacion:detalle", args=[recibo.comprobante_id])
    pagina = cliente_ana.get(detalle).content.decode()
    assert "Enviar por WhatsApp" in pagina
    assert "Envío: pendiente" in pagina

    cliente_ana.post(url_enviar(recibo))

    pagina = cliente_ana.get(detalle).content.decode()
    assert "Reenviar por WhatsApp" in pagina
    assert "Envío: enviado, por Ana Prueba el " in pagina


# --- Without a phone ----------------------------------------------------


def test_without_phone_the_button_is_disabled_with_a_link_to_fix_it(
    cliente_ana, recibo, condomino
):
    condomino.telefono_whatsapp = ""
    condomino.save()

    pagina = cliente_ana.get(
        reverse("validacion:detalle", args=[recibo.comprobante_id])
    ).content.decode()

    assert '<button type="button" disabled>Enviar por WhatsApp</button>' in pagina
    assert reverse("condominios:condomino_editar", args=[condomino.pk]) in pagina


def test_without_phone_nothing_is_sent_nor_recorded(cliente_ana, recibo, condomino):
    condomino.telefono_whatsapp = ""
    condomino.save()

    respuesta = cliente_ana.post(url_enviar(recibo), follow=True)

    assert respuesta.redirect_chain[-1][0] == reverse(
        "validacion:detalle", args=[recibo.comprobante_id]
    )
    assert "no tiene teléfono de WhatsApp registrado" in respuesta.content.decode()
    recibo.refresh_from_db()
    assert recibo.estado_envio == Recibo.EstadoEnvio.PENDIENTE
    assert not Envio.objects.exists()


def test_without_owner_on_the_issue_date_nothing_is_sent(cliente_ana, unidad, ana):
    recibo = crear_recibo(unidad, ana)  # no Condomino at all

    pagina = cliente_ana.get(
        reverse("validacion:detalle", args=[recibo.comprobante_id])
    ).content.decode()
    cliente_ana.post(url_enviar(recibo))

    assert "no tenía condómino registrado" in pagina
    assert not Envio.objects.exists()


# --- Safety -------------------------------------------------------------


def test_a_get_does_not_send(cliente_ana, recibo):
    respuesta = cliente_ana.get(url_enviar(recibo))

    assert respuesta.status_code == 405
    assert not Envio.objects.exists()


def test_without_session_it_redirects_to_login(client, recibo):
    respuesta = client.post(url_enviar(recibo))

    assert respuesta.status_code == 302
    assert respuesta["Location"].startswith(reverse("login"))
    assert not Envio.objects.exists()


def test_staff_of_another_administradora_cannot_send_it(client, recibo):
    beta = Administradora.objects.create(nombre="Administradora Beta")
    client.force_login(
        Usuario.objects.create_user(username="beto", administradora=beta)
    )

    respuesta = client.post(url_enviar(recibo))

    assert respuesta.status_code == 404
    assert not Envio.objects.exists()


def test_envios_are_limited_to_the_users_administradora(cliente_ana, recibo, ana):
    cliente_ana.post(url_enviar(recibo))
    beta = Administradora.objects.create(nombre="Administradora Beta")
    beto = Usuario.objects.create_user(username="beto", administradora=beta)

    assert Envio.objects.para_usuario(ana).count() == 1
    assert Envio.objects.para_usuario(beto).count() == 0
