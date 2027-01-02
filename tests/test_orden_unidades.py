"""Units are listed in natural order: 101, 102, 1001 (task 2.8).

All names and identifiers are invented test data.
"""

import re
from datetime import date

import pytest
from django.urls import reverse

from app.administradoras.models import Administradora, Usuario
from app.condominios.models import Condominio, CuotaUnidad, Unidad

pytestmark = pytest.mark.django_db

ORDENADAS = ["9", "101", "101-A", "102", "1001", "Oficina C", "PH2", "PH10", "PHC"]


@pytest.fixture
def condominio():
    """A condominio whose units were created in the wrong order."""
    condominio = Condominio.objects.create(
        administradora=Administradora.objects.create(nombre="Administradora Alfa"),
        nombre="Torre Prueba",
        domicilio="Calle Inventada 1",
    )
    for identificador in reversed(ORDENADAS):
        Unidad.objects.create(condominio=condominio, identificador=identificador)
    return condominio


@pytest.fixture
def conectada(client, condominio):
    client.force_login(
        Usuario.objects.create_user(
            username="ana", administradora=condominio.administradora
        )
    )
    return client


def test_the_general_page_lists_the_units_in_order(client, condominio):
    url = reverse("comprobantes:subir_eligiendo", args=[condominio.pk])
    opciones = client.get(url).context["form"].fields["unidad"].queryset

    assert [unidad.identificador for unidad in opciones] == ORDENADAS


def test_the_condominio_page_lists_the_units_in_order(conectada, condominio):
    html = conectada.get(condominio.get_absolute_url()).content.decode()

    enlaces = re.findall(r'class="enlace-fila" href="[^"]*">([^<]*)</a>', html)
    assert enlaces == ORDENADAS


def test_the_default_order_is_natural_too(condominio):
    identificadores = Unidad.objects.values_list("identificador", flat=True)
    assert list(identificadores) == ORDENADAS


def test_the_notice_of_repeated_fees_names_the_units_in_order(conectada, condominio):
    unidades = list(condominio.unidades.all())
    hoy = date(2026, 1, 1)
    for unidad in unidades:
        CuotaUnidad.objects.create(unidad=unidad, monto=1000, vigente_desde=hoy)

    respuesta = conectada.post(
        reverse("condominios:cuota_varias_unidades", args=[condominio.pk]),
        {
            "monto": "1200",
            "vigente_desde": "2026-01-01",
            "unidades": [unidad.pk for unidad in unidades],
        },
    )

    assert f"ese día: {', '.join(ORDENADAS)}." in respuesta.content.decode()


def test_only_the_order_changes_not_the_comparison(condominio):
    # "0101" sorts next to "101" but is another unit.
    otra = Unidad.objects.create(condominio=condominio, identificador="0101")

    assert condominio.unidades.get(identificador="0101") == otra
    assert condominio.unidades.get(identificador="101") != otra
