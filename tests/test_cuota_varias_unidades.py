"""Tests for the same fee for several units of a condominio (task 1B.6).

Criterion: one fee in each checked unit and none in the unchecked ones; a
unit that already has a fee that day comes back unchecked with a warning and
is not touched; it does not work with condominios of another Administradora
or deactivated ones. R14 does not change: each fee is still a CuotaUnidad.
All names and addresses are invented test data.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.condominios.models import Condominio, CuotaUnidad, Unidad

pytestmark = pytest.mark.django_db


@pytest.fixture
def administradora_a():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def cliente_a(client, administradora_a):
    usuario = Usuario.objects.create_user(
        username="ana", password="clave-de-prueba-123", administradora=administradora_a
    )
    client.force_login(usuario)
    return client


@pytest.fixture
def condominio(administradora_a):
    return Condominio.objects.create(
        administradora=administradora_a,
        nombre="Torre Prueba",
        domicilio="Calle Inventada 1, Col. Ficticia",
    )


@pytest.fixture
def unidades(condominio):
    return [
        Unidad.objects.create(condominio=condominio, identificador=nombre)
        for nombre in ("101", "102", "103")
    ]


@pytest.fixture
def condominio_ajeno():
    otra = Administradora.objects.create(nombre="Administradora Beta")
    return Condominio.objects.create(
        administradora=otra, nombre="Torre Ajena", domicilio="Calle Inventada 2"
    )


def _url(condominio):
    return reverse("condominios:cuota_varias_unidades", args=[condominio.pk])


def _datos(unidades, **cambios):
    datos = {
        "monto": "2500.00",
        "vigente_desde": "2027-01-01",
        "unidades": [str(u.pk) for u in unidades],
    }
    datos.update(cambios)
    return datos


def test_the_form_lists_active_units_all_checked(cliente_a, condominio, unidades):
    inactiva = Unidad.objects.create(
        condominio=condominio, identificador="999", activa=False
    )

    response = cliente_a.get(_url(condominio))

    assert response.status_code == 200
    campo = response.context["form"]["unidades"]
    assert {int(v) for v in campo.value()} == {u.pk for u in unidades}
    html = response.content.decode()
    assert html.count('type="checkbox"') == 3
    assert html.count("checked") == 3
    assert f'value="{inactiva.pk}"' not in html


def test_creates_one_fee_per_checked_unit(cliente_a, condominio, unidades):
    marcadas = unidades[:2]

    response = cliente_a.post(_url(condominio), _datos(marcadas))

    assert response.status_code == 302
    assert response.url == condominio.get_absolute_url()
    for unidad in marcadas:
        cuota = unidad.cuotas.get()
        assert cuota.monto == Decimal("2500.00")
        assert cuota.vigente_desde == date(2027, 1, 1)
    assert not unidades[2].cuotas.exists()
    mensajes = [str(m) for m in get_messages(response.wsgi_request)]
    assert any("2 unidades" in m for m in mensajes)


def test_the_new_fee_keeps_the_previous_one(cliente_a, condominio, unidades):
    CuotaUnidad.objects.create(
        unidad=unidades[0], monto=Decimal("2000.00"), vigente_desde=date(2026, 1, 1)
    )

    cliente_a.post(_url(condominio), _datos(unidades))

    assert unidades[0].cuota_vigente(date(2026, 12, 31)).monto == Decimal("2000.00")
    assert unidades[0].cuota_vigente(date(2027, 1, 1)).monto == Decimal("2500.00")


def test_no_unit_checked_is_an_error(cliente_a, condominio, unidades):
    response = cliente_a.post(_url(condominio), _datos([]))

    assert response.status_code == 200
    assert "Marca al menos una unidad." in response.content.decode()
    assert not CuotaUnidad.objects.exists()


@pytest.mark.parametrize("monto", ["0", "-100", "abc", ""])
def test_amount_must_be_positive(cliente_a, condominio, unidades, monto):
    response = cliente_a.post(_url(condominio), _datos(unidades, monto=monto))

    assert response.status_code == 200
    assert response.context["form"].errors["monto"]
    assert not CuotaUnidad.objects.exists()


def test_date_is_required(cliente_a, condominio, unidades):
    response = cliente_a.post(_url(condominio), _datos(unidades, vigente_desde=""))

    assert response.status_code == 200
    assert response.context["form"].errors["vigente_desde"]
    assert not CuotaUnidad.objects.exists()


def test_a_unit_with_a_fee_that_day_comes_back_unchecked(
    cliente_a, condominio, unidades
):
    CuotaUnidad.objects.create(
        unidad=unidades[1], monto=Decimal("2000.00"), vigente_desde=date(2027, 1, 1)
    )

    response = cliente_a.post(_url(condominio), _datos(unidades))

    # All or nothing: no fee is saved, not even in the other units.
    assert response.status_code == 200
    assert CuotaUnidad.objects.count() == 1
    assert unidades[1].cuotas.get().monto == Decimal("2000.00")
    html = response.content.decode()
    assert "Ya tienen una cuota que empieza ese día: 102" in html
    campo = response.context["form"]["unidades"]
    assert {int(v) for v in campo.value()} == {unidades[0].pk, unidades[2].pk}

    # Saving again what the form now shows works for the other units.
    response = cliente_a.post(_url(condominio), _datos([unidades[0], unidades[2]]))

    assert response.status_code == 302
    assert CuotaUnidad.objects.count() == 3
    assert unidades[1].cuotas.get().monto == Decimal("2000.00")


def test_a_unit_of_another_condominio_is_refused(
    cliente_a, administradora_a, condominio, unidades
):
    otro = Condominio.objects.create(
        administradora=administradora_a, nombre="Torre Dos", domicilio="Calle 3"
    )
    intrusa = Unidad.objects.create(condominio=otro, identificador="201")

    response = cliente_a.post(_url(condominio), _datos([unidades[0], intrusa]))

    assert response.status_code == 200
    assert response.context["form"].errors["unidades"]
    assert not CuotaUnidad.objects.exists()


def test_an_inactive_unit_is_refused(cliente_a, condominio, unidades):
    inactiva = Unidad.objects.create(
        condominio=condominio, identificador="999", activa=False
    )

    response = cliente_a.post(_url(condominio), _datos([unidades[0], inactiva]))

    assert response.status_code == 200
    assert not CuotaUnidad.objects.exists()


def test_a_condominio_of_another_administradora_gives_404(cliente_a, condominio_ajeno):
    ajena = Unidad.objects.create(condominio=condominio_ajeno, identificador="101")

    assert cliente_a.get(_url(condominio_ajeno)).status_code == 404
    response = cliente_a.post(_url(condominio_ajeno), _datos([ajena]))
    assert response.status_code == 404
    assert not CuotaUnidad.objects.exists()


def test_a_deactivated_condominio_gives_404(cliente_a, condominio, unidades):
    condominio.fecha_baja = timezone.localdate()
    condominio.save()

    assert cliente_a.get(_url(condominio)).status_code == 404
    assert cliente_a.post(_url(condominio), _datos(unidades)).status_code == 404
    assert not CuotaUnidad.objects.exists()


def test_all_or_nothing_if_saving_fails(cliente_a, condominio, unidades, monkeypatch):
    def fallar(*args, **kwargs):
        raise RuntimeError("fallo simulado")

    original = CuotaUnidad.objects.bulk_create

    def crear_y_fallar(objetos, *args, **kwargs):
        original(list(objetos)[:1], *args, **kwargs)
        fallar()

    monkeypatch.setattr(CuotaUnidad.objects, "bulk_create", crear_y_fallar)

    with pytest.raises(RuntimeError):
        cliente_a.post(_url(condominio), _datos(unidades))

    assert not CuotaUnidad.objects.exists()


def test_the_condominio_page_links_to_the_form(cliente_a, condominio, unidades):
    html = cliente_a.get(condominio.get_absolute_url()).content.decode()

    assert _url(condominio) in html
    assert "Nueva cuota de mantenimiento" in html


def test_both_fee_buttons_are_in_the_fees_section(cliente_a, condominio, unidades):
    html = cliente_a.get(condominio.get_absolute_url()).content.decode()

    unidades_html, cuotas_html = html.split("Cuotas y cuotas extraordinarias")
    assert _url(condominio) not in unidades_html
    assert _url(condominio) in cuotas_html
    assert "Nueva cuota extraordinaria" in cuotas_html


def test_the_condominio_page_groups_the_fees_by_amount(cliente_a, condominio, unidades):
    hoy = timezone.localdate()
    for unidad in unidades[:2]:
        CuotaUnidad.objects.create(
            unidad=unidad, monto=Decimal(1500), vigente_desde=hoy
        )
    Unidad.objects.create(condominio=condominio, identificador="999", activa=False)

    html = cliente_a.get(condominio.get_absolute_url()).content.decode()

    assert "$1500.00" in html
    assert "2 unidades: 101, 102" in html
    assert "Sin cuota" in html
    assert "1 unidad: 103" in html
    assert "999" not in html.split("Cuota de mantenimiento")[1]


def test_no_link_without_units(cliente_a, condominio):
    html = cliente_a.get(condominio.get_absolute_url()).content.decode()

    assert _url(condominio) not in html


def test_without_active_units_the_page_says_so(cliente_a, condominio):
    Unidad.objects.create(condominio=condominio, identificador="999", activa=False)

    response = cliente_a.get(_url(condominio))

    assert "no tiene unidades activas" in response.content.decode()
    assert "<form" not in response.content.decode().split("pagina-formulario")[1]


def test_the_units_are_a_table_with_their_current_fee(
    cliente_a, condominio, unidades, django_assert_max_num_queries
):
    """Same layout as a new special fee: one row per unit (after 1B.7)."""
    hoy = timezone.localdate()
    CuotaUnidad.objects.create(
        unidad=unidades[0], monto=Decimal("1500.00"), vigente_desde=date(2020, 1, 1)
    )
    CuotaUnidad.objects.create(
        unidad=unidades[0], monto=Decimal("1800.00"), vigente_desde=date(2024, 1, 1)
    )
    CuotaUnidad.objects.create(
        unidad=unidades[1],
        monto=Decimal("9999.00"),
        vigente_desde=hoy.replace(year=hoy.year + 1),
    )

    response = cliente_a.get(_url(condominio))

    html = response.content.decode()
    assert "<th>Cambia de cuota</th>" in html
    assert "$1800.00" in html
    assert "$1500.00" not in html
    assert "$9999.00" not in html  # not in force yet
    assert html.count("Sin cuota") == 2
    with django_assert_max_num_queries(2):
        filas = response.context["form"].filas_unidades()
    assert [fila.unidad.identificador for fila in filas] == ["101", "102", "103"]
