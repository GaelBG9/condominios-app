"""Tests for the logo of each Administradora in the page headers (task 1.14b).

The logo is data of each client (white label): it comes from the
Administradora, never from the code. All names are invented test data.
"""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from app.administradoras.models import Administradora, Usuario
from app.condominios.models import Condominio, Unidad

pytestmark = pytest.mark.django_db

PNG_MINIMO = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
CLAVE = "clave-de-prueba-123"


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def con_logo():
    administradora = Administradora.objects.create(nombre="Administradora Alfa")
    administradora.logo = SimpleUploadedFile("logo.png", PNG_MINIMO)
    administradora.save()
    return administradora


@pytest.fixture
def sin_logo():
    return Administradora.objects.create(nombre="Administradora Beta")


def unidad_de(administradora):
    condominio = Condominio.objects.create(
        administradora=administradora, nombre="Torres de Prueba", domicilio="Calle 1"
    )
    return Unidad.objects.create(condominio=condominio, identificador="101")


def test_the_logo_is_served_without_login(client, con_logo):
    response = client.get(reverse("logo_administradora", args=[con_logo.pk]))

    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert b"".join(response.streaming_content) == PNG_MINIMO


def test_the_logo_is_kept_only_by_the_browser(client, con_logo):
    # Review of phase 1B: no shared cache (a proxy) keeps it.
    response = client.get(reverse("logo_administradora", args=[con_logo.pk]))

    assert response["Cache-Control"] == "private, max-age=3600"


def test_an_administradora_without_logo_gives_404(client, sin_logo):
    response = client.get(reverse("logo_administradora", args=[sin_logo.pk]))

    assert response.status_code == 404


def test_an_unknown_administradora_gives_404(client):
    response = client.get(reverse("logo_administradora", args=[999]))

    assert response.status_code == 404


def test_a_missing_logo_file_gives_404(client, con_logo):
    con_logo.logo.storage.delete(con_logo.logo.name)

    response = client.get(reverse("logo_administradora", args=[con_logo.pk]))

    assert response.status_code == 404


def test_the_panel_header_shows_the_logo_of_the_users_administradora(
    client, con_logo, sin_logo
):
    Usuario.objects.create_user(username="ana", password=CLAVE, administradora=con_logo)
    client.login(username="ana", password=CLAVE)

    contenido = client.get(reverse("panel_inicio")).content.decode()

    assert reverse("logo_administradora", args=[con_logo.pk]) in contenido
    assert reverse("logo_administradora", args=[sin_logo.pk]) not in contenido


def test_a_user_without_administradora_sees_the_logo_of_the_site(client, con_logo):
    # A superuser has no administradora; with a lone administradora (the
    # pilot) the header shows its logo instead of the product name.
    Usuario.objects.create_superuser(username="admin", password=CLAVE)
    client.login(username="admin", password=CLAVE)

    contenido = client.get(reverse("panel_inicio")).content.decode()

    assert reverse("logo_administradora", args=[con_logo.pk]) in contenido


def test_without_logo_the_panel_header_shows_the_name(client, sin_logo):
    Usuario.objects.create_user(username="ana", password=CLAVE, administradora=sin_logo)
    client.login(username="ana", password=CLAVE)

    contenido = client.get(reverse("panel_inicio")).content.decode()

    assert 'class="marca-nombre">Administradora Beta<' in contenido
    assert "/logo/" not in contenido


def test_the_upload_page_shows_the_logo_of_its_administradora(client, con_logo):
    unidad = unidad_de(con_logo)

    contenido = client.get(
        reverse("comprobantes:subir", args=[unidad.codigo_enlace])
    ).content.decode()

    assert reverse("logo_administradora", args=[con_logo.pk]) in contenido


def test_public_pages_never_show_the_administradora_name(client, con_logo, sin_logo):
    # R18: the logo has a neutral alternative text; without a logo the
    # header stays empty (task 1B.10), never the name.
    for administradora in (con_logo, sin_logo):
        unidad = unidad_de(administradora)
        contenido = client.get(
            reverse("comprobantes:subir", args=[unidad.codigo_enlace])
        ).content.decode()
        assert administradora.nombre not in contenido
    assert "marca-nombre" not in contenido


def test_the_upload_page_by_condominio_shows_the_logo_too(client, con_logo):
    unidad = unidad_de(con_logo)

    contenido = client.get(
        reverse("comprobantes:subir_eligiendo", args=[unidad.condominio.pk])
    ).content.decode()

    assert reverse("logo_administradora", args=[con_logo.pk]) in contenido


def test_the_general_pages_show_the_sites_logo_but_never_its_name(client, con_logo):
    # Task 1B.10: one administradora per domain; with a single one, the
    # general pages show its logo, still with a neutral alternative text.
    unidad_de(con_logo)

    for nombre in ("inicio", "comprobantes:elegir_condominio"):
        contenido = client.get(reverse(nombre)).content.decode()
        assert reverse("logo_administradora", args=[con_logo.pk]) in contenido
        assert "Administradora Alfa" not in contenido
