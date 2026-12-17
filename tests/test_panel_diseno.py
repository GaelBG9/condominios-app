"""Tests for the redesign of the staff panel (task 1B.2).

Criteria that a test can check: no panel action is a loose text link (every
link of the panel pages is a button, a tab, the link of a clickable row or
the proof's image); the panel says "unidad", never "departamento"; the
payment options of a condominio are labels; "dados de baja" is a tab; the
user menu holds the logout. How it looks at 360 px is checked by hand.
All names and data are invented.
"""

import datetime
import re
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.cobranza.models import Comprobante
from app.condominios.models import Condominio, Condomino, CuotaUnidad, Unidad

CARPETA_APP = Path(settings.BASE_DIR) / "app"
PLANTILLAS_PANEL = sorted(
    [
        *(CARPETA_APP / "templates" / "panel").glob("*.html"),
        CARPETA_APP / "templates" / "registration" / "login.html",
        *(CARPETA_APP / "condominios" / "templates" / "condominios").glob("*.html"),
        *(CARPETA_APP / "cobranza" / "templates" / "cobranza" / "panel").glob("*.html"),
    ]
)
# The only kinds of link allowed inside the pages of the panel.
# "indicador": the counters of the panel home (1B.3), a whole card that is a link.
CLASES_DE_ENLACE = {"boton", "pestana", "enlace-fila", "enlace-imagen", "indicador"}

JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"0" * 100


def nombre(plantilla):
    return str(plantilla.relative_to(CARPETA_APP))


def test_the_panel_templates_are_found():
    assert len(PLANTILLAS_PANEL) >= 8


@pytest.mark.parametrize("plantilla", PLANTILLAS_PANEL, ids=nombre)
def test_no_panel_action_is_a_loose_text_link(plantilla):
    contenido = plantilla.read_text(encoding="utf-8")

    for enlace in re.findall(r"<a\s[^>]*>", contenido):
        clases = re.search(r'class="([^"]*)"', enlace)
        assert clases, f"Enlace sin clase: {enlace}"
        assert CLASES_DE_ENLACE & set(clases.group(1).split()), enlace


@pytest.mark.parametrize("plantilla", PLANTILLAS_PANEL, ids=nombre)
def test_panel_templates_say_unidad_not_departamento(plantilla):
    contenido = plantilla.read_text(encoding="utf-8").lower()

    assert "departamento" not in contenido
    assert "depto" not in contenido


def test_the_panel_script_is_published_and_loaded():
    base = (CARPETA_APP / "templates" / "base_panel.html").read_text(encoding="utf-8")

    assert finders.find("js/panel.js")
    assert "{% static_v 'js/panel.js' %}" in base


# --- Rendered pages --------------------------------------------------------------


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    # Uploaded files go to a temporary folder, never to the real media/.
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
def condominio(alfa):
    return Condominio.objects.create(
        administradora=alfa,
        nombre="Torre Prueba",
        domicilio="Calle Inventada 1",
        permite_anual=True,
        permite_parcial=True,
    )


@pytest.fixture
def unidad(condominio):
    unidad = Unidad.objects.create(condominio=condominio, identificador="101")
    CuotaUnidad.objects.create(
        unidad=unidad, monto=Decimal("1500.00"), vigente_desde=datetime.date(2020, 1, 1)
    )
    Condomino.objects.create(
        unidad=unidad,
        nombre="Persona Inventada",
        fecha_inicio=datetime.date(2020, 1, 1),
    )
    return unidad


@pytest.fixture
def comprobante(client, unidad):
    client.post(
        reverse("comprobantes:subir", args=[unidad.codigo_enlace]),
        {
            "archivo": SimpleUploadedFile("comprobante.jpg", JPG),
            "mes_declarado": f"{timezone.localdate():%Y-%m}",
        },
    )
    return Comprobante.objects.get(unidad=unidad)


@pytest.fixture
def ana_conectada(client, ana):
    client.force_login(ana)
    return client


def pagina(client, url):
    response = client.get(url)
    assert response.status_code == 200
    return response.content.decode()


@pytest.mark.django_db
def test_no_panel_page_says_departamento(ana_conectada, comprobante):
    unidad = comprobante.unidad
    urls = [
        reverse("panel_inicio"),
        reverse("validacion:cola"),
        reverse("validacion:detalle", args=[comprobante.pk]),
        reverse("condominios:lista"),
        reverse("condominios:lista") + "?bajas=1",
        unidad.condominio.get_absolute_url(),
        reverse("condominios:editar", args=[unidad.condominio.pk]),
        unidad.get_absolute_url(),
        reverse("condominios:unidad_crear", args=[unidad.condominio.pk]),
    ]

    for url in urls:
        contenido = pagina(ana_conectada, url).lower()
        assert "departamento" not in contenido, url
        assert "depto" not in contenido, url


@pytest.mark.django_db
def test_the_detail_of_a_proof_names_the_unidad(ana_conectada, comprobante):
    contenido = pagina(
        ana_conectada, reverse("validacion:detalle", args=[comprobante.pk])
    )

    assert "Torre Prueba – Unidad 101" in contenido
    assert 'class="boton boton-volver"' in contenido


@pytest.mark.django_db
def test_queue_rows_open_with_a_real_link_in_the_first_cell(ana_conectada, comprobante):
    contenido = pagina(ana_conectada, reverse("validacion:cola"))
    detalle = reverse("validacion:detalle", args=[comprobante.pk])

    assert '<tr class="fila-enlace">' in contenido
    assert (
        f'<td><a class="enlace-fila" href="{detalle}">Torre Prueba – 101</a></td>'
        in (contenido)
    )


@pytest.mark.django_db
def test_an_empty_queue_shows_a_message_instead_of_a_table(ana_conectada):
    contenido = pagina(ana_conectada, reverse("validacion:cola"))

    assert "No hay comprobantes pendientes." in contenido
    assert "<table" not in contenido


@pytest.mark.django_db
def test_payment_options_are_labels(ana_conectada, condominio):
    contenido = pagina(ana_conectada, condominio.get_absolute_url())

    opciones = re.search(
        r'<ul class="etiquetas opciones-pago">(.*?)</ul>', contenido, re.DOTALL
    ).group(1)
    etiquetas = re.findall(r'<li class="etiqueta">([^<]*)</li>', opciones)
    # Only the accepted options; monthly payments are always accepted.
    assert etiquetas == ["Mensual", "Anual", "Parcial"]
    assert "Varios meses" not in opciones
    assert ": sí" not in contenido
    assert ": no" not in contenido


@pytest.mark.django_db
def test_a_condominio_with_only_monthly_payments_shows_one_label(ana_conectada, alfa):
    solo_mensual = Condominio.objects.create(
        administradora=alfa, nombre="Rosedal Prueba", domicilio="Calle Inventada 2"
    )

    contenido = pagina(ana_conectada, solo_mensual.get_absolute_url())

    assert re.findall(r'<li class="etiqueta">([^<]*)</li>', contenido) == ["Mensual"]


@pytest.mark.django_db
def test_deactivated_condominios_are_a_tab(ana_conectada, condominio):
    lista = reverse("condominios:lista")

    activos = pagina(ana_conectada, lista)
    bajas = pagina(ana_conectada, lista + "?bajas=1")

    assert f'<a class="pestana" href="{lista}" aria-current="page">Activos</a>' in (
        activos
    )
    assert f'<a class="pestana" href="{lista}?bajas=1">Dados de baja</a>' in activos
    assert (
        f'<a class="pestana" href="{lista}?bajas=1" aria-current="page">Dados de baja</a>'
        in bajas
    )
    assert "No hay condominios dados de baja." in bajas


@pytest.mark.django_db
def test_units_of_a_condominio_are_clickable_rows(ana_conectada, unidad):
    contenido = pagina(ana_conectada, unidad.condominio.get_absolute_url())

    assert (
        f'<td><a class="enlace-fila" href="{unidad.get_absolute_url()}">101</a></td>'
        in contenido
    )


@pytest.mark.django_db
def test_the_unit_shows_its_current_owner_with_an_edit_button(ana_conectada, unidad):
    condomino = unidad.condominos.get()
    editar = reverse("condominios:condomino_editar", args=[condomino.pk])

    contenido = pagina(ana_conectada, unidad.get_absolute_url())

    assert "Persona Inventada" in contenido
    assert f'<a class="boton" href="{editar}">Editar condómino</a>' in contenido
    # No "Nuevo condómino": the owner is written when creating the unit.
    assert "Nuevo condómino" not in contenido
    assert "Condóminos anteriores" not in contenido


@pytest.mark.django_db
def test_the_user_and_the_logout_are_in_a_discreet_menu(ana_conectada):
    contenido = pagina(ana_conectada, reverse("panel_inicio"))

    menu = re.search(
        r'<details class="menu-usuario">(.*?)</details>', contenido, re.DOTALL
    ).group(1)
    assert "Ana Prueba" in menu
    assert f'action="{reverse("logout")}"' in menu
    assert ">Cerrar sesión</button>" in menu


@pytest.mark.django_db
def test_the_cancel_of_a_form_is_a_button(ana_conectada, condominio):
    contenido = pagina(
        ana_conectada, reverse("condominios:editar", args=[condominio.pk])
    )

    assert f'<a class="boton" href="{condominio.get_absolute_url()}">Cancelar</a>' in (
        contenido
    )


@pytest.mark.django_db
def test_public_pages_keep_saying_depto(client, unidad):
    # Only the panel changes: the owner's page is unchanged (R18).
    contenido = pagina(
        client, reverse("comprobantes:subir", args=[unidad.codigo_enlace])
    )

    assert "Torre Prueba – Depto 101" in contenido
    assert "panel.js" not in contenido


def test_red_buttons_are_never_small():
    # Round 2 of 1B.2: every red button has the same size.
    for plantilla in PLANTILLAS_PANEL:
        texto = plantilla.read_text(encoding="utf-8")
        assert "boton-peligro boton-chico" not in texto, plantilla
