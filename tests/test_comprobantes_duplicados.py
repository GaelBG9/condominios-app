"""Tests for duplicate payment proofs detected by their fingerprint (task 1.6).

Criteria: CA11 and R22. A duplicate is saved as pending and flagged to the
staff; the owner is told only about their own unit (R18), and nothing is
compared with another administradora (R21).
All names and files are invented test data.
"""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.cobranza.models import Comprobante
from app.cobranza.views import MENSAJE_DUPLICADO
from app.condominios.models import Condominio, Unidad

pytestmark = pytest.mark.django_db

JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"0" * 100
OTRO_JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"1" * 100
PDF = b"%PDF-1.7\n" + b"0" * 100
# The month being paid, always chosen on the public page (task 1B.1).
MES = f"{timezone.localdate():%Y-%m}"


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    # Uploaded files go to a temporary folder, never to the real media/.
    settings.MEDIA_ROOT = tmp_path / "media"


def crear_unidad(nombre_administradora, nombre_condominio, identificador):
    administradora, _ = Administradora.objects.get_or_create(
        nombre=nombre_administradora
    )
    condominio, _ = Condominio.objects.get_or_create(
        administradora=administradora,
        nombre=nombre_condominio,
        defaults={"domicilio": "Calle Inventada 1"},
    )
    return Unidad.objects.create(condominio=condominio, identificador=identificador)


@pytest.fixture
def unidad():
    return crear_unidad("Administradora Alfa", "Torre Prueba", "404")


@pytest.fixture
def vecina():
    """Another unit of the same administradora."""
    return crear_unidad("Administradora Alfa", "Edificio Vecino", "101")


@pytest.fixture
def ajena():
    """A unit of another administradora."""
    return crear_unidad("Administradora Beta", "Torre Ajena", "404")


def subir_por_enlace(client, unidad, contenido=JPG, nombre="comprobante.jpg"):
    return client.post(
        reverse("comprobantes:subir", args=[unidad.codigo_enlace]),
        {"archivo": SimpleUploadedFile(nombre, contenido), "mes_declarado": MES},
        follow=True,
    )


def subir_eligiendo(client, unidad, contenido=JPG):
    return client.post(
        reverse("comprobantes:subir_eligiendo", args=[unidad.condominio.pk]),
        {
            "unidad": unidad.pk,
            "archivo": SimpleUploadedFile("comprobante.jpg", contenido),
            "mes_declarado": MES,
        },
        follow=True,
    )


def ultimo_de(unidad):
    return Comprobante.objects.filter(unidad=unidad).latest("pk")


# --- The staff side: Comprobante.duplicados() ---------------------------------


def test_same_file_twice_in_the_same_unit_is_a_duplicate(client, unidad):
    subir_por_enlace(client, unidad)
    subir_por_enlace(client, unidad)

    primero, segundo = Comprobante.objects.order_by("pk")
    assert list(segundo.duplicados()) == [primero]
    assert list(primero.duplicados()) == [segundo]


def test_both_copies_are_saved_as_pending(client, unidad):
    subir_por_enlace(client, unidad)
    subir_por_enlace(client, unidad)

    estados = list(Comprobante.objects.values_list("estado", flat=True))
    assert estados == [Comprobante.Estado.PENDIENTE] * 2


def test_same_file_in_another_unit_is_a_duplicate(client, unidad, vecina):
    subir_por_enlace(client, unidad)
    subir_por_enlace(client, vecina)

    assert list(ultimo_de(vecina).duplicados()) == [ultimo_de(unidad)]


def test_same_file_in_another_administradora_is_not_a_duplicate(client, unidad, ajena):
    subir_por_enlace(client, unidad)
    subir_por_enlace(client, ajena)

    assert not ultimo_de(ajena).duplicados().exists()
    assert not ultimo_de(unidad).duplicados().exists()


def test_a_different_file_is_not_a_duplicate(client, unidad):
    subir_por_enlace(client, unidad, JPG)
    subir_por_enlace(client, unidad, OTRO_JPG)

    assert not ultimo_de(unidad).duplicados().exists()


def test_the_name_of_the_file_does_not_matter(client, unidad):
    subir_por_enlace(client, unidad, PDF, nombre="pago.pdf")
    subir_por_enlace(client, unidad, PDF, nombre="otro nombre.pdf")

    assert ultimo_de(unidad).duplicados().count() == 1


def test_rejected_and_validated_copies_are_still_shown_to_the_staff(client, unidad):
    subir_por_enlace(client, unidad)
    subir_por_enlace(client, unidad)
    Comprobante.objects.filter(pk=Comprobante.objects.earliest("pk").pk).update(
        estado=Comprobante.Estado.RECHAZADO, motivo_rechazo="Ilegible"
    )
    subir_por_enlace(client, unidad)

    assert ultimo_de(unidad).duplicados().count() == 2


# --- The owner side: message on the confirmation page -------------------------


def test_first_upload_shows_no_duplicate_message(client, unidad):
    response = subir_por_enlace(client, unidad)

    assert "Comprobante recibido" in response.content.decode()
    assert MENSAJE_DUPLICADO not in response.content.decode()


def test_second_upload_by_link_warns_about_the_duplicate(client, unidad):
    subir_por_enlace(client, unidad)

    response = subir_por_enlace(client, unidad)

    contenido = response.content.decode()
    assert "Comprobante recibido" in contenido
    assert MENSAJE_DUPLICADO in contenido


def test_second_upload_by_general_page_warns_about_the_duplicate(client, unidad):
    subir_eligiendo(client, unidad)

    response = subir_eligiendo(client, unidad)

    assert MENSAJE_DUPLICADO in response.content.decode()


def test_same_file_by_both_entries_warns_about_the_duplicate(client, unidad):
    subir_por_enlace(client, unidad)

    response = subir_eligiendo(client, unidad)

    assert MENSAJE_DUPLICADO in response.content.decode()


def test_duplicate_message_is_shown_only_once(client, unidad):
    subir_por_enlace(client, unidad)
    response = subir_por_enlace(client, unidad)

    recarga = client.get(response.request["PATH_INFO"])

    assert MENSAJE_DUPLICADO not in recarga.content.decode()


def test_owner_is_not_told_about_another_unit(client, unidad, vecina):
    # R18: the page must not reveal that another unit sent the same file.
    subir_por_enlace(client, unidad)

    response = subir_por_enlace(client, vecina)

    contenido = response.content.decode()
    assert MENSAJE_DUPLICADO not in contenido
    assert "Torre Prueba" not in contenido


def test_owner_is_not_told_when_the_earlier_copy_was_rejected(client, unidad):
    subir_por_enlace(client, unidad)
    Comprobante.objects.update(
        estado=Comprobante.Estado.RECHAZADO, motivo_rechazo="Ilegible"
    )

    response = subir_por_enlace(client, unidad)

    assert MENSAJE_DUPLICADO not in response.content.decode()
    assert ultimo_de(unidad).duplicados().exists()


def test_owner_is_told_when_the_earlier_copy_was_validated(client, unidad):
    subir_por_enlace(client, unidad)
    Comprobante.objects.update(estado=Comprobante.Estado.VALIDADO)

    response = subir_por_enlace(client, unidad)

    assert MENSAJE_DUPLICADO in response.content.decode()


def test_a_refused_upload_is_not_compared(client, unidad):
    subir_por_enlace(client, unidad)

    response = subir_por_enlace(client, unidad, nombre="comprobante.docx")

    assert MENSAJE_DUPLICADO not in response.content.decode()
    assert Comprobante.objects.count() == 1


# --- Technical support: Django admin ------------------------------------------


def test_admin_links_to_the_other_copies(client, unidad, vecina):
    subir_por_enlace(client, unidad)
    subir_por_enlace(client, vecina)
    soporte = Usuario.objects.create_superuser("soporte", password="prueba-123")
    client.force_login(soporte)
    primero = ultimo_de(unidad)

    lista = client.get(reverse("admin:cobranza_comprobante_changelist"))
    ficha = client.get(
        reverse("admin:cobranza_comprobante_change", args=[ultimo_de(vecina).pk])
    )

    assert lista.status_code == 200
    assert "Duplicado" in lista.content.decode()
    url_primero = reverse("admin:cobranza_comprobante_change", args=[primero.pk])
    assert url_primero in ficha.content.decode()
