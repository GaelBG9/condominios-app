"""Tests for the general upload page, choosing condominio and unit (task 1.5).

Criteria: CA3; same behavior as entry A (task 1.4) once the unit is chosen;
only active condominios and active units are offered (CA26); no names or
amounts on the pages (R18).
All names, amounts and files are invented test data.
"""

import hashlib
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora
from app.cobranza.models import Comprobante
from app.condominios.models import Condominio, Condomino, CuotaUnidad, Unidad

pytestmark = pytest.mark.django_db

JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"0" * 100
DOCX = b"PK\x03\x04" + b"0" * 100

URL_LISTA = reverse("comprobantes:elegir_condominio")


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    # Uploaded files go to a temporary folder, never to the real media/.
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def administradora():
    return Administradora.objects.create(nombre="Administradora Alfa")


def crear_condominio(administradora, nombre, **campos):
    return Condominio.objects.create(
        administradora=administradora,
        nombre=nombre,
        domicilio="Calle Inventada 1, Col. Ficticia",
        **campos,
    )


@pytest.fixture
def condominio(administradora):
    return crear_condominio(administradora, "Torre Prueba")


@pytest.fixture
def unidad(condominio):
    unidad = Unidad.objects.create(condominio=condominio, identificador="404")
    Condomino.objects.create(
        unidad=unidad,
        nombre="Persona Inventada",
        telefono_whatsapp="5215550000000",
        fecha_inicio=date(2026, 1, 1),
    )
    CuotaUnidad.objects.create(
        unidad=unidad, monto=Decimal("2345.67"), vigente_desde=date(2026, 1, 1)
    )
    return unidad


def url_condominio(condominio):
    return reverse("comprobantes:subir_eligiendo", args=[condominio.pk])


def subir(
    client, condominio, unidad_pk, nombre="comprobante.jpg", contenido=JPG, **datos
):
    archivo = SimpleUploadedFile(nombre, contenido)
    datos.setdefault("mes_declarado", f"{timezone.localdate():%Y-%m}")
    return client.post(
        url_condominio(condominio),
        {"unidad": unidad_pk, "archivo": archivo, **datos},
    )


def assert_no_disponible(response):
    contenido = response.content.decode()
    assert response.status_code == 404
    assert "no está disponible" in contenido
    assert "<form" not in contenido


# --- Step 1: the list of condominios (CA3) ----------------------------------


def test_list_needs_no_login_and_shows_active_condominios(client, unidad):
    response = client.get(URL_LISTA)

    contenido = response.content.decode()
    assert response.status_code == 200
    assert "Torre Prueba" in contenido
    assert url_condominio(unidad.condominio) in contenido


def test_list_does_not_include_a_deactivated_condominio(client, administradora, unidad):
    # CA3
    baja = crear_condominio(
        administradora, "Edificio Cerrado", fecha_baja=date(2026, 11, 30)
    )
    Unidad.objects.create(condominio=baja, identificador="101")

    contenido = client.get(URL_LISTA).content.decode()

    assert "Torre Prueba" in contenido
    assert "Edificio Cerrado" not in contenido


def test_list_does_not_include_condominios_without_active_units(
    client, administradora, unidad
):
    vacio = crear_condominio(administradora, "Edificio Vacio")
    Unidad.objects.create(condominio=vacio, identificador="101", activa=False)
    crear_condominio(administradora, "Edificio Sin Unidades")

    contenido = client.get(URL_LISTA).content.decode()

    assert "Edificio Vacio" not in contenido
    assert "Edificio Sin Unidades" not in contenido


def test_list_is_sorted_by_name(client, administradora, unidad):
    otro = crear_condominio(administradora, "Arboleda Prueba")
    Unidad.objects.create(condominio=otro, identificador="1")

    contenido = client.get(URL_LISTA).content.decode()

    assert contenido.index("Arboleda Prueba") < contenido.index("Torre Prueba")


def test_empty_list_shows_a_message(client):
    response = client.get(URL_LISTA)

    assert response.status_code == 200
    assert "no hay condominios disponibles" in response.content.decode()


def test_list_shows_no_administradora_or_address(client, unidad):
    contenido = client.get(URL_LISTA).content.decode()

    assert "Administradora Alfa" not in contenido
    assert "Calle Inventada" not in contenido
    assert 'content="noindex' in contenido


# --- Step 2: choosing the unit -----------------------------------------------


def test_unit_page_offers_only_active_units_of_the_condominio(
    client, administradora, condominio, unidad
):
    Unidad.objects.create(condominio=condominio, identificador="505", activa=False)
    otro = crear_condominio(administradora, "Otro Edificio")
    Unidad.objects.create(condominio=otro, identificador="606")

    response = client.get(url_condominio(condominio))

    contenido = response.content.decode()
    assert response.status_code == 200
    assert "Torre Prueba" in contenido
    assert "<select" in contenido
    assert f'value="{unidad.pk}">404</option>' in contenido
    assert "505" not in contenido
    assert "606" not in contenido


def test_unit_page_shows_no_names_amounts_or_link_codes(client, unidad):
    contenido = client.get(url_condominio(unidad.condominio)).content.decode()

    assert "Persona Inventada" not in contenido
    assert "5215550000000" not in contenido
    assert "2345" not in contenido
    assert "Calle Inventada" not in contenido
    assert "Administradora Alfa" not in contenido
    assert unidad.codigo_enlace not in contenido


def test_deactivated_condominio_page_does_not_work(client, condominio, unidad):
    condominio.fecha_baja = date(2026, 12, 1)
    condominio.save()

    assert_no_disponible(client.get(url_condominio(condominio)))
    assert_no_disponible(subir(client, condominio, unidad.pk))
    assert Comprobante.objects.count() == 0


def test_unknown_condominio_page_does_not_work(client):
    response = client.get(reverse("comprobantes:subir_eligiendo", args=[999999]))

    assert_no_disponible(response)


def test_condominio_without_active_units_page_does_not_work(client, unidad):
    unidad.activa = False
    unidad.save()

    assert_no_disponible(client.get(url_condominio(unidad.condominio)))


# --- Uploading: same behavior as entry A -------------------------------------


def test_upload_creates_a_pending_proof_for_the_chosen_unit(client, unidad):
    mes_pasado = (timezone.localdate().replace(day=1) - timedelta(days=1)).replace(
        day=1
    )

    response = subir(
        client, unidad.condominio, unidad.pk, mes_declarado=f"{mes_pasado:%Y-%m}"
    )

    assert response.status_code == 302
    assert response.url == reverse(
        "comprobantes:recibido_eligiendo", args=[unidad.condominio.pk]
    )
    comprobante = Comprobante.objects.get()
    assert comprobante.unidad == unidad
    assert comprobante.estado == Comprobante.Estado.PENDIENTE
    assert comprobante.entrada == Comprobante.Entrada.SELECCION_MANUAL
    assert comprobante.mes_declarado == mes_pasado
    assert comprobante.huella == hashlib.sha256(JPG).hexdigest()


def test_unit_is_required(client, unidad):
    response = subir(client, unidad.condominio, "")

    assert response.status_code == 200
    assert "Elige tu departamento." in response.content.decode()
    assert Comprobante.objects.count() == 0


def test_unit_of_another_condominio_is_refused(client, administradora, unidad):
    otro = crear_condominio(administradora, "Otro Edificio")
    ajena = Unidad.objects.create(condominio=otro, identificador="606")

    response = subir(client, unidad.condominio, ajena.pk)

    assert response.status_code == 200
    assert "Elige un departamento de la lista." in response.content.decode()
    assert Comprobante.objects.count() == 0


def test_inactive_unit_is_refused(client, condominio, unidad):
    inactiva = Unidad.objects.create(
        condominio=condominio, identificador="505", activa=False
    )

    response = subir(client, condominio, inactiva.pk)

    assert response.status_code == 200
    assert Comprobante.objects.count() == 0


@pytest.mark.parametrize("valor", ["abc", "-1", "999999"])
def test_tampered_unit_values_are_refused(client, unidad, valor):
    response = subir(client, unidad.condominio, valor)

    assert response.status_code == 200
    assert Comprobante.objects.count() == 0


def test_docx_is_refused_with_a_clear_message(client, unidad):
    # CA4, through entry B
    response = subir(
        client, unidad.condominio, unidad.pk, nombre="documento.docx", contenido=DOCX
    )

    assert response.status_code == 200
    assert "Solo se aceptan fotos (JPG, PNG o HEIC) y archivos PDF" in (
        response.content.decode()
    )
    assert Comprobante.objects.count() == 0


def test_chosen_unit_stays_selected_after_an_error(client, unidad):
    response = subir(client, unidad.condominio, unidad.pk, contenido=DOCX)

    assert f'value="{unidad.pk}" selected' in response.content.decode()


# --- Confirmation --------------------------------------------------------------


def test_confirmation_shows_the_unit_without_revealing_its_link(client, unidad):
    response = subir(client, unidad.condominio, unidad.pk)

    pagina = client.get(response.url)

    contenido = pagina.content.decode()
    assert pagina.status_code == 200
    assert "Comprobante recibido" in contenido
    assert "Torre Prueba – Depto 404" in contenido
    assert url_condominio(unidad.condominio) in contenido
    assert unidad.codigo_enlace not in contenido
    assert "Persona Inventada" not in contenido


def test_confirmation_without_session_shows_only_the_condominio(client, unidad):
    url = reverse("comprobantes:recibido_eligiendo", args=[unidad.condominio.pk])

    contenido = client.get(url).content.decode()

    assert "Torre Prueba" in contenido
    assert "Depto" not in contenido


def test_confirmation_ignores_a_unit_of_another_condominio_in_the_session(
    client, administradora, unidad
):
    subir(client, unidad.condominio, unidad.pk)
    otro = crear_condominio(administradora, "Otro Edificio")
    Unidad.objects.create(condominio=otro, identificador="606")

    url = reverse("comprobantes:recibido_eligiendo", args=[otro.pk])
    contenido = client.get(url).content.decode()

    assert "Otro Edificio" in contenido
    assert "404" not in contenido


def test_unit_page_asks_the_month_and_no_phone(client, unidad):
    """Task 1B.1 on the general page too, not only on the direct link."""
    contenido = client.get(url_condominio(unidad.condominio)).content.decode()

    assert "¿Qué mes estás pagando?" in contenido
    assert 'name="mes_declarado"' in contenido
    assert f'value="{timezone.localdate():%Y-%m}" selected' in contenido
    assert "teléfono" not in contenido.lower()
    assert 'name="telefono"' not in contenido


@pytest.mark.parametrize("mes", ["", "2020-01", "2026-13", "diciembre"])
def test_a_month_outside_the_list_is_refused(client, unidad, mes):
    response = subir(client, unidad.condominio, unidad.pk, mes_declarado=mes)

    assert response.status_code == 200
    assert Comprobante.objects.count() == 0
