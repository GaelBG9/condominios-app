"""Tests for uploading a payment proof by the unit's direct link (task 1.4).

Criteria: CA1, CA2, CA4, CA5; only JPG, PNG, HEIC and PDF up to 10 MB (R19);
the page shows no names or amounts (R18).
All names, amounts and files are invented test data.
"""

import hashlib
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.cobranza.archivos import TAMANO_MAXIMO, formato_por_contenido
from app.cobranza.models import Comprobante
from app.condominios.models import Condominio, Condomino, CuotaUnidad, Unidad

pytestmark = pytest.mark.django_db

# Minimal files: only the first bytes matter for the type check.
JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"0" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100
PDF = b"%PDF-1.7\n" + b"0" * 100
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00" + b"0" * 100
DOCX = b"PK\x03\x04" + b"0" * 100  # a .docx is a zip file


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    # Uploaded files go to a temporary folder, never to the real media/.
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def administradora():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def condominio(administradora):
    return Condominio.objects.create(
        administradora=administradora,
        nombre="Torre Prueba",
        domicilio="Calle Inventada 1, Col. Ficticia",
    )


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


def url_subir(unidad):
    return reverse("comprobantes:subir", args=[unidad.codigo_enlace])


def archivo(nombre, contenido, tipo="application/octet-stream"):
    return SimpleUploadedFile(nombre, contenido, content_type=tipo)


def mes_actual():
    return f"{timezone.localdate():%Y-%m}"


def subir(client, unidad, nombre="comprobante.jpg", contenido=JPG, **datos):
    # The month is always sent, as the page always has one chosen.
    datos.setdefault("mes_declarado", mes_actual())
    return client.post(
        url_subir(unidad), {"archivo": archivo(nombre, contenido), **datos}
    )


# --- CA1 and R18: the page --------------------------------------------------


def test_direct_link_shows_condominio_and_unit_without_choosing(client, unidad):
    response = client.get(url_subir(unidad))

    contenido = response.content.decode()
    assert response.status_code == 200
    assert "Torre Prueba – Depto 404" in contenido
    assert 'type="file"' in contenido
    # The only list is the month: the unit is never chosen here.
    assert 'name="unidad"' not in contenido


def test_upload_page_needs_no_login(client, unidad):
    # No session at all: the page must not redirect to the login.
    assert client.get(url_subir(unidad)).status_code == 200


def test_upload_page_shows_no_names_or_amounts(client, unidad):
    contenido = client.get(url_subir(unidad)).content.decode()

    assert "Persona Inventada" not in contenido
    assert "5215550000000" not in contenido
    assert "2345" not in contenido
    assert "Calle Inventada" not in contenido
    assert "Administradora Alfa" not in contenido


def test_upload_page_asks_search_engines_not_to_list_it(client, unidad):
    assert 'content="noindex' in client.get(url_subir(unidad)).content.decode()


# --- CA2: links that must not work -----------------------------------------


def assert_enlace_invalido(response):
    contenido = response.content.decode()
    assert response.status_code == 404
    assert "Este enlace no es válido" in contenido
    assert "<form" not in contenido


def test_unknown_code_shows_an_error_and_no_form(client):
    response = client.get(reverse("comprobantes:subir", args=["codigo-inventado"]))

    assert_enlace_invalido(response)


def test_regenerated_code_stops_working(client, unidad):
    url_anterior = url_subir(unidad)
    unidad.regenerar_codigo_enlace()

    assert_enlace_invalido(client.get(url_anterior))
    assert client.get(url_subir(unidad)).status_code == 200


def test_old_code_cannot_upload_anything(client, unidad):
    codigo_anterior = unidad.codigo_enlace
    unidad.regenerar_codigo_enlace()

    response = client.post(
        reverse("comprobantes:subir", args=[codigo_anterior]),
        {"archivo": archivo("comprobante.jpg", JPG)},
    )

    assert_enlace_invalido(response)
    assert Comprobante.objects.count() == 0


def test_inactive_unit_link_does_not_work(client, unidad):
    unidad.activa = False
    unidad.save()

    assert_enlace_invalido(client.get(url_subir(unidad)))
    assert_enlace_invalido(subir(client, unidad))
    assert Comprobante.objects.count() == 0


def test_link_of_a_deactivated_condominio_does_not_work(client, unidad, condominio):
    condominio.fecha_baja = date(2026, 12, 1)
    condominio.save()

    assert_enlace_invalido(client.get(url_subir(unidad)))
    assert_enlace_invalido(subir(client, unidad))
    assert Comprobante.objects.count() == 0


def test_code_is_case_sensitive(client, unidad):
    # The code is random text: another capitalization is another code.
    otro = unidad.codigo_enlace.swapcase()
    if otro == unidad.codigo_enlace:
        pytest.skip("code without letters")

    assert_enlace_invalido(client.get(reverse("comprobantes:subir", args=[otro])))


# --- CA5: a successful upload -----------------------------------------------


def test_upload_creates_a_pending_proof_for_the_unit(client, unidad):
    mes_pasado = (timezone.localdate().replace(day=1) - timedelta(days=1)).replace(
        day=1
    )

    response = subir(client, unidad, mes_declarado=f"{mes_pasado:%Y-%m}")

    assert response.status_code == 302
    assert response.url == reverse("comprobantes:recibido", args=[unidad.codigo_enlace])
    comprobante = Comprobante.objects.get()
    assert comprobante.unidad == unidad
    assert comprobante.estado == Comprobante.Estado.PENDIENTE
    assert comprobante.entrada == Comprobante.Entrada.ENLACE_DIRECTO
    assert comprobante.mes_declarado == mes_pasado
    assert comprobante.huella == hashlib.sha256(JPG).hexdigest()
    assert Comprobante.objects.pendientes().count() == 1


def test_stored_file_has_a_random_name_and_same_content(client, unidad):
    subir(client, unidad, nombre="Persona Inventada BBVA.JPG")

    comprobante = Comprobante.objects.get()
    assert "Persona" not in comprobante.archivo.name
    assert comprobante.archivo.name.startswith("comprobantes/")
    assert comprobante.archivo.name.endswith(".jpg")
    with comprobante.archivo.open("rb") as f:
        assert f.read() == JPG


def test_confirmation_page_shows_the_unit_and_a_link_to_upload_again(client, unidad):
    response = subir(client, unidad)

    pagina = client.get(response.url)

    contenido = pagina.content.decode()
    assert pagina.status_code == 200
    assert "Comprobante recibido" in contenido
    assert "Torre Prueba – Depto 404" in contenido
    assert url_subir(unidad) in contenido
    assert "Persona Inventada" not in contenido


# --- Task 1B.1: the month being paid, no phone ------------------------------


def test_upload_page_asks_the_month_and_no_phone(client, unidad):
    contenido = client.get(url_subir(unidad)).content.decode()

    assert "¿Qué mes estás pagando?" in contenido
    assert 'name="mes_declarado"' in contenido
    assert "teléfono" not in contenido.lower()
    assert 'name="telefono"' not in contenido


@pytest.mark.parametrize(
    ("hoy", "elegido", "primero", "ultimo"),
    [
        # December: the list reaches into the next year.
        ("2026-12-16", "2026-12", "2026-06", "2027-02"),
        # January: the list starts in the year before.
        ("2027-01-01", "2027-01", "2026-07", "2027-03"),
    ],
)
def test_current_month_is_chosen_by_default_across_years(
    client, unidad, monkeypatch, hoy, elegido, primero, ultimo
):
    monkeypatch.setattr(timezone, "localdate", lambda *args: date.fromisoformat(hoy))

    form = client.get(url_subir(unidad)).context["form"]

    campo = form["mes_declarado"]
    valores = [valor for valor, _ in campo.field.choices]
    assert campo.value() == elegido
    assert valores[0] == primero
    assert valores[-1] == ultimo
    assert len(valores) == 9


def test_months_are_written_in_spanish(client, unidad, monkeypatch):
    monkeypatch.setattr(timezone, "localdate", lambda *args: date(2026, 12, 16))

    contenido = client.get(url_subir(unidad)).content.decode()

    assert '<option value="2026-12" selected>Diciembre de 2026</option>' in contenido
    assert '<option value="2027-01">Enero de 2027</option>' in contenido


def test_the_chosen_month_is_saved_as_its_first_day(client, unidad, monkeypatch):
    monkeypatch.setattr(timezone, "localdate", lambda *args: date(2027, 1, 10))

    subir(client, unidad, mes_declarado="2026-12")

    assert Comprobante.objects.get().mes_declarado == date(2026, 12, 1)


@pytest.mark.parametrize("mes", ["", "2020-01", "2026-13", "diciembre"])
def test_a_month_outside_the_list_is_refused(client, unidad, mes):
    response = subir(client, unidad, mes_declarado=mes)

    assert response.status_code == 200
    contenido = response.content.decode()
    assert "Elige el mes que estás pagando." in contenido or (
        "Elige un mes de la lista." in contenido
    )
    assert Comprobante.objects.count() == 0


def test_a_phone_sent_anyway_is_ignored(client, unidad):
    # An old page still open on a phone could send it: it is not stored.
    assert subir(client, unidad, telefono="5512345678").status_code == 302
    assert not hasattr(Comprobante.objects.get(), "telefono")


def test_two_uploads_create_two_proofs(client, unidad):
    # Duplicates are detected in task 1.6, not refused here.
    subir(client, unidad)
    subir(client, unidad)

    assert Comprobante.objects.filter(unidad=unidad).count() == 2


def test_proof_is_visible_only_to_its_administradora(client, unidad, administradora):
    subir(client, unidad)
    otra = Administradora.objects.create(nombre="Administradora Beta")
    usuario_a = Usuario.objects.create_user(
        username="ana", password="clave-de-prueba-123", administradora=administradora
    )
    usuario_b = Usuario.objects.create_user(
        username="beto", password="clave-de-prueba-123", administradora=otra
    )

    assert Comprobante.objects.para_usuario(usuario_a).count() == 1
    assert Comprobante.objects.para_usuario(usuario_b).count() == 0


# --- R19 and CA4: allowed files ---------------------------------------------


@pytest.mark.parametrize(
    ("nombre", "contenido"),
    [
        ("foto.jpg", JPG),
        ("foto.JPEG", JPG),
        ("captura.png", PNG),
        ("foto.heic", HEIC),
        ("estado.pdf", PDF),
    ],
)
def test_allowed_types_are_accepted(client, unidad, nombre, contenido):
    response = subir(client, unidad, nombre=nombre, contenido=contenido)

    assert response.status_code == 302
    assert Comprobante.objects.count() == 1


@pytest.mark.parametrize(
    ("nombre", "contenido"),
    [
        ("documento.docx", DOCX),  # CA4
        ("documento.jpg", DOCX),  # wrong content behind an allowed extension
        ("foto.pdf", JPG),  # allowed content with the wrong extension
        ("foto", JPG),  # no extension
        ("foto.gif", b"GIF89a" + b"0" * 100),
        ("pagina.html", b"<html><script></script></html>"),
    ],
)
def test_other_types_are_refused_with_a_clear_message(
    client, unidad, nombre, contenido
):
    response = subir(client, unidad, nombre=nombre, contenido=contenido)

    assert response.status_code == 200
    assert "Solo se aceptan fotos (JPG, PNG o HEIC) y archivos PDF" in (
        response.content.decode()
    )
    assert Comprobante.objects.count() == 0


def test_empty_file_is_refused(client, unidad):
    response = subir(client, unidad, contenido=b"")

    assert response.status_code == 200
    assert Comprobante.objects.count() == 0


def test_file_over_10_mb_is_refused(client, unidad):
    contenido = JPG + b"0" * (TAMANO_MAXIMO - len(JPG) + 1)

    response = subir(client, unidad, contenido=contenido)

    assert response.status_code == 200
    assert "más de 10 MB" in response.content.decode()
    assert Comprobante.objects.count() == 0


def test_file_of_exactly_10_mb_is_accepted(client, unidad):
    contenido = JPG + b"0" * (TAMANO_MAXIMO - len(JPG))

    assert subir(client, unidad, contenido=contenido).status_code == 302


def test_missing_file_is_refused(client, unidad):
    response = client.post(url_subir(unidad), {"mes_declarado": mes_actual()})

    assert response.status_code == 200
    assert Comprobante.objects.count() == 0


@pytest.mark.parametrize(
    ("cabecera", "formato"),
    [
        (JPG[:16], "jpg"),
        (PNG[:16], "png"),
        (PDF[:16], "pdf"),
        (HEIC[:16], "heic"),
        (b"\x00\x00\x00\x18ftypmif1\x00\x00\x00\x00", "heic"),
        (b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00", None),  # an MP4 video
        (DOCX[:16], None),
        (b"", None),
    ],
)
def test_format_is_detected_from_the_first_bytes(cabecera, formato):
    assert formato_por_contenido(cabecera) == formato


# --- Staff panel -------------------------------------------------------------


def test_unit_page_of_the_panel_shows_the_full_upload_link(client, unidad):
    usuario = Usuario.objects.create_user(
        username="ana",
        password="clave-de-prueba-123",
        administradora=unidad.condominio.administradora,
    )
    client.force_login(usuario)

    response = client.get(reverse("condominios:unidad_detalle", args=[unidad.pk]))

    assert f"http://testserver{url_subir(unidad)}" in response.content.decode()
