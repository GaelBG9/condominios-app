"""Tests for task 1B.10: one administradora per domain.

The public pages show only the administradora's logo, centered, without the
text "Comprobantes de pago". The administradora comes from the domain of the
address; with a single administradora, that one is used even without a
domain. Entry B lists only the condominios of the site's administradora.
All names and domains are invented test data.
"""

import re

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import RequestFactory
from django.urls import reverse

from app.administradoras.models import Administradora
from app.administradoras.sitio import administradora_del_sitio
from app.condominios.models import Condominio, Unidad

pytestmark = pytest.mark.django_db

PNG_MINIMO = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"0" * 100

DOMINIO_ALFA = "alfa.localhost"
DOMINIO_BETA = "beta.localhost"


@pytest.fixture(autouse=True)
def media_y_dominios(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.ALLOWED_HOSTS = [
        DOMINIO_ALFA,
        DOMINIO_BETA,
        "otro.localhost",
        "testserver",
    ]


def crear_administradora(nombre, dominio="", logo=True):
    administradora = Administradora.objects.create(nombre=nombre, dominio=dominio)
    if logo:
        administradora.logo = SimpleUploadedFile("logo.png", PNG_MINIMO)
        administradora.save()
    return administradora


def crear_unidad(administradora, nombre_condominio, identificador="101"):
    condominio = Condominio.objects.create(
        administradora=administradora,
        nombre=nombre_condominio,
        domicilio="Calle Inventada 1",
    )
    return Unidad.objects.create(condominio=condominio, identificador=identificador)


@pytest.fixture
def alfa():
    return crear_administradora("Administradora Alfa", DOMINIO_ALFA)


@pytest.fixture
def beta():
    return crear_administradora("Administradora Beta", DOMINIO_BETA)


@pytest.fixture
def unidad_alfa(alfa):
    return crear_unidad(alfa, "Torre Alfa")


@pytest.fixture
def unidad_beta(beta):
    return crear_unidad(beta, "Torre Beta")


def cabecera(contenido):
    """The HTML of the public header only."""
    return re.search(r'<header class="cabecera">(.*?)</header>', contenido, re.DOTALL)[
        1
    ]


def pagina(client, url, host=None, **extra):
    if host:
        extra["HTTP_HOST"] = host
    return client.get(url, **extra).content.decode()


def url_logo(administradora):
    return reverse("logo_administradora", args=[administradora.pk])


# --- Which administradora the site belongs to -------------------------------


def test_each_domain_shows_its_own_logo_on_the_home(client, alfa, beta):
    en_alfa = cabecera(pagina(client, reverse("inicio"), DOMINIO_ALFA))
    en_beta = cabecera(pagina(client, reverse("inicio"), DOMINIO_BETA))

    assert url_logo(alfa) in en_alfa and url_logo(beta) not in en_alfa
    assert url_logo(beta) in en_beta and url_logo(alfa) not in en_beta


def test_the_port_and_the_case_of_the_address_do_not_matter(client, alfa, beta):
    contenido = pagina(client, reverse("inicio"), "ALFA.localhost:8000")

    assert url_logo(alfa) in cabecera(contenido)


def test_a_single_administradora_is_used_even_without_domain(client):
    unica = crear_administradora("Administradora Única")

    contenido = pagina(client, reverse("inicio"), "otro.localhost")

    assert url_logo(unica) in cabecera(contenido)


def test_several_administradoras_and_an_unknown_domain_show_no_brand(
    client, alfa, beta
):
    contenido = cabecera(pagina(client, reverse("inicio"), "otro.localhost"))

    assert "<img" not in contenido
    assert "marca-nombre" not in contenido


def test_the_site_administradora_is_looked_up_once_per_request(
    alfa, beta, django_assert_num_queries
):
    request = RequestFactory().get("/", HTTP_HOST=DOMINIO_BETA)

    with django_assert_num_queries(1):
        assert administradora_del_sitio(request) == beta
        assert administradora_del_sitio(request) == beta


# --- The public header -------------------------------------------------------


def test_public_header_has_only_the_logo_with_a_neutral_text(client, unidad_alfa):
    contenido = cabecera(
        pagina(client, reverse("comprobantes:subir", args=[unidad_alfa.codigo_enlace]))
    )

    assert url_logo(unidad_alfa.condominio.administradora) in contenido
    assert 'alt="Logo de la administración"' in contenido
    assert "Comprobantes de pago" not in contenido
    assert "Administradora Alfa" not in contenido


def test_without_logo_the_public_header_is_empty(client):
    administradora = crear_administradora("Administradora Sin Logo", logo=False)
    unidad = crear_unidad(administradora, "Torre Gris")
    urls = [
        reverse("inicio"),
        reverse("comprobantes:elegir_condominio"),
        reverse("comprobantes:subir", args=[unidad.codigo_enlace]),
        reverse("comprobantes:subir_eligiendo", args=[unidad.condominio.pk]),
        reverse("comprobantes:subir", args=["codigo-que-no-existe"]),
    ]

    for url in urls:
        contenido = cabecera(pagina(client, url))
        assert "<img" not in contenido, url
        assert "marca-nombre" not in contenido, url
        assert "Comprobantes de pago" not in contenido, url
        assert "Administradora Sin Logo" not in contenido, url


def test_the_panel_header_still_shows_the_name_without_logo(client):
    # The panel keeps its brand (name of the administradora): only the
    # public header changed.
    from app.administradoras.models import Usuario

    administradora = crear_administradora("Administradora Gamma", logo=False)
    Usuario.objects.create_user(
        username="ana", password="clave-de-prueba-123", administradora=administradora
    )
    client.login(username="ana", password="clave-de-prueba-123")

    contenido = pagina(client, reverse("panel_inicio"))

    assert 'class="marca-nombre">Administradora Gamma<' in contenido


# --- Entry B: only the condominios of the site ------------------------------


def test_entry_b_lists_only_the_condominios_of_the_domain(
    client, unidad_alfa, unidad_beta
):
    url = reverse("comprobantes:elegir_condominio")
    en_alfa = pagina(client, url, DOMINIO_ALFA)
    en_beta = pagina(client, url, DOMINIO_BETA)

    assert "Torre Alfa" in en_alfa and "Torre Beta" not in en_alfa
    assert "Torre Beta" in en_beta and "Torre Alfa" not in en_beta
    assert url_logo(unidad_alfa.condominio.administradora) in cabecera(en_alfa)


def test_entry_b_lists_nothing_when_the_site_is_unknown(
    client, unidad_alfa, unidad_beta
):
    contenido = pagina(
        client, reverse("comprobantes:elegir_condominio"), "otro.localhost"
    )

    assert "Torre Alfa" not in contenido
    assert "Torre Beta" not in contenido
    assert "no hay condominios disponibles" in contenido


def test_a_condominio_of_another_administradora_is_refused_on_entry_b(
    client, unidad_alfa, unidad_beta
):
    condominio_beta = unidad_beta.condominio
    url = reverse("comprobantes:subir_eligiendo", args=[condominio_beta.pk])

    assert client.get(url, HTTP_HOST=DOMINIO_ALFA).status_code == 404
    assert client.get(url, HTTP_HOST=DOMINIO_BETA).status_code == 200


def test_uploading_to_a_condominio_of_another_administradora_is_refused(
    client, unidad_alfa, unidad_beta
):
    condominio_beta = unidad_beta.condominio
    archivo = SimpleUploadedFile("comprobante.jpg", JPG)

    response = client.post(
        reverse("comprobantes:subir_eligiendo", args=[condominio_beta.pk]),
        {"unidad": unidad_beta.pk, "archivo": archivo, "mes_declarado": "2026-12"},
        HTTP_HOST=DOMINIO_ALFA,
    )

    assert response.status_code == 404
    assert not unidad_beta.comprobantes.exists()


def test_confirmation_of_another_administradoras_condominio_is_refused(
    client, unidad_alfa, unidad_beta
):
    url = reverse("comprobantes:recibido_eligiendo", args=[unidad_beta.condominio.pk])

    assert client.get(url, HTTP_HOST=DOMINIO_ALFA).status_code == 404


# --- Entry A: the direct link works on any domain ---------------------------


def test_a_direct_link_works_on_any_domain_with_the_logo_of_its_unit(
    client, unidad_alfa, unidad_beta
):
    url = reverse("comprobantes:subir", args=[unidad_beta.codigo_enlace])

    for host in (DOMINIO_ALFA, DOMINIO_BETA, "otro.localhost"):
        response = client.get(url, HTTP_HOST=host)
        contenido = cabecera(response.content.decode())
        assert response.status_code == 200, host
        assert url_logo(unidad_beta.condominio.administradora) in contenido, host
        assert url_logo(unidad_alfa.condominio.administradora) not in contenido, host


# --- The domain field --------------------------------------------------------


def test_the_domain_is_saved_lowercase_without_final_dot():
    administradora = Administradora.objects.create(
        nombre="Administradora Delta", dominio=" Pagos.Ejemplo.MX. "
    )

    assert administradora.dominio == "pagos.ejemplo.mx"


def test_two_administradoras_cannot_share_a_domain(alfa):
    with pytest.raises(IntegrityError):
        Administradora.objects.create(nombre="Otra", dominio=DOMINIO_ALFA.upper())


def test_several_administradoras_may_have_no_domain_yet():
    Administradora.objects.create(nombre="Sin dominio 1")
    Administradora.objects.create(nombre="Sin dominio 2")

    assert Administradora.objects.filter(dominio="").count() == 2


@pytest.mark.parametrize(
    "valor", ["https://pagos.ejemplo.mx", "pagos.ejemplo.mx/subir", "pagos:8000", "a b"]
)
def test_a_domain_with_scheme_path_port_or_spaces_is_refused(valor):
    administradora = Administradora(nombre="Administradora Épsilon", dominio=valor)

    with pytest.raises(ValidationError) as error:
        administradora.full_clean()

    assert "dominio" in error.value.message_dict


def test_a_duplicated_domain_is_refused_with_a_clear_message(alfa):
    administradora = Administradora(nombre="Otra", dominio=DOMINIO_ALFA)

    with pytest.raises(ValidationError) as error:
        administradora.full_clean()

    assert "Otra administradora ya usa este dominio." in str(error.value)
