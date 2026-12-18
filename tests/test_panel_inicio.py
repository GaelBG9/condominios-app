"""Tests for the panel home (task 1B.3) and the versioned static URLs.

Criterion: on entering, the staff sees how many proofs wait for validation
and reaches the queue in one click. The home also lists the oldest pending
proofs (with the owner's name) and the active condominios.
All names are invented test data.
"""

import datetime
import hashlib

import pytest
from django.core.files.base import ContentFile
from django.db import connection
from django.template import Context, Template
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.administradoras.views import PENDIENTES_EN_INICIO
from app.cobranza.models import Comprobante
from app.condominios.models import Condominio, Condomino, Unidad

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def alfa():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def beta():
    return Administradora.objects.create(nombre="Administradora Beta")


@pytest.fixture
def ana(alfa):
    return Usuario.objects.create_user(username="ana", administradora=alfa)


def crear_unidad(administradora, condominio, identificador, nombre=None):
    condominio, _ = Condominio.objects.get_or_create(
        administradora=administradora,
        nombre=condominio,
        defaults={"domicilio": "Calle Inventada 1"},
    )
    unidad = Unidad.objects.create(condominio=condominio, identificador=identificador)
    if nombre:
        Condomino.objects.create(
            unidad=unidad, nombre=nombre, fecha_inicio=datetime.date(2020, 1, 1)
        )
    return unidad


def crear_comprobante(unidad, horas_atras=1, contenido=None):
    contenido = contenido or f"{unidad.pk}-{horas_atras}".encode()
    comprobante = Comprobante(
        unidad=unidad,
        huella=hashlib.sha256(contenido).hexdigest(),
        entrada=Comprobante.Entrada.ENLACE_DIRECTO,
        fecha_subida=timezone.now() - datetime.timedelta(hours=horas_atras),
    )
    comprobante.archivo.save("prueba.png", ContentFile(contenido), save=False)
    comprobante.save()
    return comprobante


def test_home_shows_pending_count_and_links_to_the_queue(client, ana, alfa):
    unidad = crear_unidad(alfa, "Torre Prueba", "101", "Laura Inventada")
    crear_comprobante(unidad, 1)
    crear_comprobante(unidad, 2)
    client.force_login(ana)

    response = client.get(reverse("panel_inicio"))

    assert response.context["total_pendientes"] == 2
    contenido = response.content.decode()
    assert "comprobantes por validar" in contenido
    assert f'href="{reverse("validacion:cola")}"' in contenido


def test_home_lists_oldest_pending_first_with_owner_name(client, ana, alfa):
    reciente = crear_unidad(alfa, "Torre Prueba", "101", "Laura Inventada")
    antigua = crear_unidad(alfa, "Torre Prueba", "102", "Jorge Inventado")
    crear_comprobante(reciente, 1)
    crear_comprobante(antigua, 30)
    client.force_login(ana)

    response = client.get(reverse("panel_inicio"))

    pendientes = response.context["pendientes"]
    assert [c.unidad for c in pendientes] == [antigua, reciente]
    contenido = response.content.decode()
    assert contenido.index("Jorge Inventado") < contenido.index("Laura Inventada")


def test_home_shows_the_owner_of_the_upload_date_like_the_queue(client, ana, alfa):
    # Review of phase 1B: the home showed today's owner and the queue the
    # owner on the upload date. Both now show the upload date's one.
    unidad = crear_unidad(alfa, "Torre Prueba", "101")
    hoy = timezone.localdate()
    Condomino.objects.create(
        unidad=unidad,
        nombre="Antes Inventada",
        fecha_inicio=datetime.date(2020, 1, 1),
        fecha_fin=hoy - datetime.timedelta(days=5),
    )
    Condomino.objects.create(
        unidad=unidad,
        nombre="Ahora Inventado",
        fecha_inicio=hoy - datetime.timedelta(days=4),
    )
    crear_comprobante(unidad, horas_atras=24 * 10)
    client.force_login(ana)

    contenido = client.get(reverse("panel_inicio")).content.decode()
    assert "Antes Inventada" in contenido
    assert "Ahora Inventado" not in contenido
    cola = client.get(reverse("validacion:cola")).content.decode()
    assert "Antes Inventada" in cola


def test_home_reads_the_owners_without_one_query_per_row(client, ana, alfa):
    for numero in range(3):
        unidad = crear_unidad(alfa, "Torre Prueba", f"10{numero}", "Laura Inventada")
        crear_comprobante(unidad, numero + 1)
    client.force_login(ana)
    client.get(reverse("panel_inicio"))  # warm up the session
    with CaptureQueriesContext(connection) as con_tres:
        client.get(reverse("panel_inicio"))
    for numero in range(3, PENDIENTES_EN_INICIO):
        unidad = crear_unidad(alfa, "Torre Prueba", f"10{numero}", "Laura Inventada")
        crear_comprobante(unidad, numero + 1)
    with CaptureQueriesContext(connection) as con_ocho:
        client.get(reverse("panel_inicio"))
    assert len(con_ocho) == len(con_tres)


def test_home_shows_at_most_a_few_pending_and_a_button_for_all(client, ana, alfa):
    unidad = crear_unidad(alfa, "Torre Prueba", "101")
    total = PENDIENTES_EN_INICIO + 2
    for horas in range(total):
        crear_comprobante(unidad, horas + 1)
    client.force_login(ana)

    response = client.get(reverse("panel_inicio"))

    assert len(response.context["pendientes"]) == PENDIENTES_EN_INICIO
    assert f"Ver los {total}" in response.content.decode()


def test_home_lists_active_condominios_with_their_pending(client, ana, alfa):
    unidad = crear_unidad(alfa, "Torre Prueba", "101")
    crear_unidad(alfa, "Torre Prueba", "102")
    crear_comprobante(unidad, 1)
    baja = crear_unidad(alfa, "Edificio Cerrado", "1").condominio
    baja.fecha_baja = datetime.date(2026, 1, 1)
    baja.save()
    client.force_login(ana)

    response = client.get(reverse("panel_inicio"))

    condominios = list(response.context["condominios"])
    assert [c.nombre for c in condominios] == ["Torre Prueba"]
    assert condominios[0].num_unidades == 2
    assert condominios[0].num_pendientes == 1


def test_home_ignores_validated_proofs_and_other_administradoras(
    client, ana, alfa, beta
):
    propia = crear_unidad(alfa, "Torre Prueba", "101")
    validado = crear_comprobante(propia, 1)
    validado.estado = Comprobante.Estado.VALIDADO
    validado.save()
    crear_comprobante(crear_unidad(beta, "Torre Ajena", "101", "Nombre Ajeno"), 1)
    client.force_login(ana)

    response = client.get(reverse("panel_inicio"))

    assert response.context["total_pendientes"] == 0
    contenido = response.content.decode()
    assert "Torre Ajena" not in contenido
    assert "Nombre Ajeno" not in contenido
    assert "No hay comprobantes por validar" in contenido


def test_home_without_condominios_offers_to_create_one(client, ana):
    client.force_login(ana)

    contenido = client.get(reverse("panel_inicio")).content.decode()

    assert "Todavía no hay condominios" in contenido
    assert f'href="{reverse("condominios:crear")}"' in contenido


def test_home_with_condominios_has_no_create_button(client, ana, alfa):
    # Creating a condominio is rare: it lives on the Condominios page only.
    crear_unidad(alfa, "Torre Prueba", "101")
    client.force_login(ana)

    contenido = client.get(reverse("panel_inicio")).content.decode()

    assert "Torre Prueba" in contenido
    assert f'href="{reverse("condominios:crear")}"' not in contenido


def test_static_urls_carry_a_version_so_browsers_reload_new_styles():
    # Without it the browser kept the old CSS after task 1B.2.
    html = Template("{% load estaticos %}{% static_v 'css/sitio.css' %}").render(
        Context()
    )

    assert html.startswith("/static/css/sitio.css?v=")
    assert html.split("?v=")[1].isdigit()


def test_unknown_static_file_keeps_its_plain_url():
    html = Template("{% load estaticos %}{% static_v 'no/existe.css' %}").render(
        Context()
    )

    assert html == "/static/no/existe.css"
