"""Tests for the proof shown inside its detail page (task 1B.5).

JPG and PNG go in an <img>, PDF in an <object>, both through the protected
file view; HEIC gets a notice and a download link. The file view answers
"inline" and lets only this same site embed it. The owner name is at the
top and the old "Abrir el comprobante" button is gone.
All names and files are invented test data.
"""

import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.cobranza.models import Comprobante
from app.condominios.models import Condominio, Condomino, CuotaUnidad, Unidad

pytestmark = pytest.mark.django_db

JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"0" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100
PDF = b"%PDF-1.7\n" + b"0" * 100
HEIC = b"\x00\x00\x00\x18ftypheic" + b"0" * 100

HOY = timezone.localdate()


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    # Uploaded files go to a temporary folder, never to the real media/.
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def alfa():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def ana(alfa):
    return Usuario.objects.create_user(username="ana", administradora=alfa)


@pytest.fixture
def bruno():
    beta = Administradora.objects.create(nombre="Administradora Beta")
    return Usuario.objects.create_user(username="bruno", administradora=beta)


@pytest.fixture
def unidad(alfa):
    condominio = Condominio.objects.create(
        administradora=alfa, nombre="Rosedal Prueba", domicilio="Calle Inventada 1"
    )
    unidad = Unidad.objects.create(condominio=condominio, identificador="404")
    CuotaUnidad.objects.create(
        unidad=unidad, monto="1500.00", vigente_desde=datetime.date(2020, 1, 1)
    )
    return unidad


@pytest.fixture
def con_condomino(unidad):
    Condomino.objects.create(
        unidad=unidad,
        nombre="Persona Inventada",
        fecha_inicio=datetime.date(2020, 1, 1),
    )
    return unidad


def subir(client, unidad, contenido, nombre):
    """Upload through the public direct link, like an owner would."""
    client.post(
        reverse("comprobantes:subir", args=[unidad.codigo_enlace]),
        {
            "archivo": SimpleUploadedFile(nombre, contenido),
            "mes_declarado": f"{HOY:%Y-%m}",
        },
    )
    return Comprobante.objects.filter(unidad=unidad).latest("pk")


def ver_detalle(client, usuario, comprobante):
    client.force_login(usuario)
    response = client.get(reverse("validacion:detalle", args=[comprobante.pk]))
    assert response.status_code == 200
    return response.content.decode()


def url_archivo(comprobante):
    return reverse("validacion:archivo", args=[comprobante.pk])


# --- The file inside the page -------------------------------------------------


@pytest.mark.parametrize(
    ("contenido", "nombre"), [(JPG, "pago.jpg"), (PNG, "pago.png")]
)
def test_image_is_shown_with_the_protected_url(
    client, ana, con_condomino, contenido, nombre
):
    comprobante = subir(client, con_condomino, contenido, nombre)

    html = ver_detalle(client, ana, comprobante)

    assert f'<img src="{url_archivo(comprobante)}"' in html
    # A click opens it at full size in a new tab.
    assert f'href="{url_archivo(comprobante)}" target="_blank"' in html
    assert "<object" not in html


def test_pdf_is_embedded_with_the_protected_url(client, ana, con_condomino):
    comprobante = subir(client, con_condomino, PDF, "pago.pdf")

    html = ver_detalle(client, ana, comprobante)

    assert (
        f'<object class="pdf-comprobante" data="{url_archivo(comprobante)}" '
        'type="application/pdf"'
    ) in html
    assert "imagen-comprobante" not in html


def test_heic_gets_a_notice_and_a_download_link(client, ana, con_condomino):
    comprobante = subir(client, con_condomino, HEIC, "foto.heic")

    html = ver_detalle(client, ana, comprobante)

    assert "Es una foto HEIC" in html
    assert f'href="{url_archivo(comprobante)}" download' in html
    assert "imagen-comprobante" not in html
    assert "<object" not in html


@pytest.mark.parametrize(
    ("contenido", "nombre"), [(JPG, "pago.jpg"), (PDF, "pago.pdf"), (HEIC, "f.heic")]
)
def test_open_proof_button_is_gone(client, ana, con_condomino, contenido, nombre):
    comprobante = subir(client, con_condomino, contenido, nombre)

    html = ver_detalle(client, ana, comprobante)

    assert "Abrir el comprobante" not in html


# --- Owner name -----------------------------------------------------------------


def test_owner_name_is_at_the_top(client, ana, con_condomino):
    comprobante = subir(client, con_condomino, JPG, "pago.jpg")

    html = ver_detalle(client, ana, comprobante)

    nombre = html.index("Condómino: <strong>Persona Inventada</strong>")
    # Above the proof and the forms.
    assert nombre < html.index("imagen-comprobante")
    assert nombre < html.index('id="form-validar"')


def test_unit_without_owner_says_so(client, ana, unidad):
    comprobante = subir(client, unidad, JPG, "pago.jpg")

    html = ver_detalle(client, ana, comprobante)

    assert "Condómino: <strong>sin condómino registrado</strong>" in html


# --- The protected file view ------------------------------------------------------


def test_file_is_sent_inline_and_embeddable_by_the_same_site(
    client, ana, con_condomino
):
    comprobante = subir(client, con_condomino, PDF, "pago.pdf")
    client.force_login(ana)

    response = client.get(url_archivo(comprobante))

    assert response.status_code == 200
    assert response["Content-Disposition"].startswith("inline")
    assert response["X-Frame-Options"] == "SAMEORIGIN"
    # The other protections stay.
    assert response["X-Content-Type-Options"] == "nosniff"
    assert "no-store" in response["Cache-Control"]


@pytest.mark.parametrize(
    ("contenido", "nombre"), [(PDF, "pago.pdf"), (JPG, "foto.jpg"), (HEIC, "foto.heic")]
)
def test_file_is_sandboxed(client, ana, con_condomino, contenido, nombre):
    # Review of phase 1B: even if a file hid a script, the browser runs it
    # in a sandbox, never as a page of this site. The <object> of the PDF
    # still shows it (checked by hand in Chromium).
    comprobante = subir(client, con_condomino, contenido, nombre)
    client.force_login(ana)

    response = client.get(url_archivo(comprobante))

    assert response.status_code == 200
    assert response["Content-Security-Policy"] == "sandbox"


def test_other_pages_still_forbid_frames(client, ana, con_condomino):
    comprobante = subir(client, con_condomino, PDF, "pago.pdf")
    client.force_login(ana)

    response = client.get(reverse("validacion:detalle", args=[comprobante.pk]))

    assert response["X-Frame-Options"] == "DENY"


def test_file_of_another_administradora_is_still_not_found(
    client, bruno, con_condomino
):
    comprobante = subir(client, con_condomino, PDF, "pago.pdf")
    client.force_login(bruno)

    response = client.get(url_archivo(comprobante))

    assert response.status_code == 404
