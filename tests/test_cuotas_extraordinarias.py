"""Tests for the special fees of a condominio (task 1.3, R11, R12).

Criterion: a special fee can be created and deactivated in any condominio,
and the current installment is shown as "n/m". Installments follow the
calendar: installment 1 is `primer_mes`, then one per month.
All names and amounts are invented test data.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.condominios.models import Condominio, CuotaExtraordinaria

pytestmark = pytest.mark.django_db


@pytest.fixture
def administradora_a():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def administradora_b():
    return Administradora.objects.create(nombre="Administradora Beta")


@pytest.fixture
def cliente_a(client, administradora_a):
    usuario = Usuario.objects.create_user(
        username="ana", password="clave-de-prueba-123", administradora=administradora_a
    )
    client.force_login(usuario)
    return client


@pytest.fixture
def condominio_a(administradora_a):
    return Condominio.objects.create(
        administradora=administradora_a,
        nombre="Torre Prueba",
        domicilio="Calle Inventada 1, Col. Ficticia",
    )


@pytest.fixture
def condominio_b(administradora_b):
    return Condominio.objects.create(
        administradora=administradora_b,
        nombre="Torre Ajena",
        domicilio="Calle Inventada 2, Col. Ficticia",
    )


def _cuota(condominio, **cambios):
    datos = {
        "condominio": condominio,
        "descripcion": "Impermeabilización de prueba",
        "monto_parcialidad": Decimal("3100.00"),
        "num_parcialidades": 5,
        "modo": CuotaExtraordinaria.Modo.RECIBO_SEPARADO,
        "primer_mes": date(2026, 11, 1),
    }
    datos.update(cambios)
    return CuotaExtraordinaria.objects.create(**datos)


def _datos_formulario(**cambios):
    datos = {
        "descripcion": "Pintura de fachada",
        "monto_parcialidad": "2000.00",
        "num_parcialidades": "6",
        "modo": "recibo_separado",
        "primer_mes": "2026-09",
    }
    datos.update(cambios)
    return datos


# --- Installment "n/m" --------------------------------------------------------


@pytest.mark.parametrize(
    ("fecha", "esperado"),
    [
        (date(2026, 10, 31), ""),  # before the first month
        (date(2026, 11, 1), "1/5"),
        (date(2026, 11, 30), "1/5"),
        (date(2026, 12, 14), "2/5"),
        (date(2027, 3, 1), "5/5"),  # last installment, across the new year
        (date(2027, 4, 1), ""),  # after the last one
    ],
)
def test_installment_follows_the_calendar(condominio_a, fecha, esperado):
    cuota = _cuota(condominio_a)

    assert cuota.parcialidad_texto(fecha) == esperado


def test_finished_only_after_the_last_installment(condominio_a):
    cuota = _cuota(condominio_a, num_parcialidades=1)

    assert not cuota.ha_terminado(date(2026, 10, 15))  # not started yet
    assert not cuota.ha_terminado(date(2026, 11, 30))
    assert cuota.ha_terminado(date(2026, 12, 1))


def test_database_rejects_a_first_month_that_is_not_day_1(condominio_a):
    with pytest.raises(IntegrityError), transaction.atomic():
        _cuota(condominio_a, primer_mes=date(2026, 11, 15))


@pytest.mark.parametrize(
    "cambios", [{"monto_parcialidad": Decimal(0)}, {"num_parcialidades": 0}]
)
def test_database_rejects_invalid_amounts(condominio_a, cambios):
    with pytest.raises(IntegrityError), transaction.atomic():
        _cuota(condominio_a, **cambios)


def test_a_condominio_may_have_several_active_fees(condominio_a):
    _cuota(condominio_a, modo="sumada_al_mensual", monto_parcialidad=300)
    _cuota(condominio_a)

    assert condominio_a.cuotas_extraordinarias.activas().count() == 2


# --- Screens ----------------------------------------------------------------


def test_create_special_fee(cliente_a, condominio_a):
    response = cliente_a.post(
        reverse("condominios:extraordinaria_crear", args=[condominio_a.pk]),
        _datos_formulario(),
    )

    assert response.url == condominio_a.get_absolute_url()
    cuota = condominio_a.cuotas_extraordinarias.get()
    assert cuota.primer_mes == date(2026, 9, 1)
    assert cuota.num_parcialidades == 6
    assert cuota.modo == CuotaExtraordinaria.Modo.RECIBO_SEPARADO
    assert cuota.activa


def test_condominio_sent_in_the_form_is_ignored(cliente_a, condominio_a, condominio_b):
    cliente_a.post(
        reverse("condominios:extraordinaria_crear", args=[condominio_a.pk]),
        _datos_formulario(condominio=condominio_b.pk),
    )

    assert CuotaExtraordinaria.objects.get().condominio == condominio_a


@pytest.mark.parametrize(
    "cambios",
    [
        {"monto_parcialidad": "0"},
        {"num_parcialidades": "0"},
        {"primer_mes": "2026-13"},
        {"primer_mes": "noviembre"},
        {"modo": "otro"},
        {"descripcion": ""},
    ],
)
def test_invalid_data_is_rejected_with_the_form(cliente_a, condominio_a, cambios):
    response = cliente_a.post(
        reverse("condominios:extraordinaria_crear", args=[condominio_a.pk]),
        _datos_formulario(**cambios),
    )

    assert response.status_code == 200
    assert response.context["form"].errors
    assert not CuotaExtraordinaria.objects.exists()


def test_cannot_add_special_fees_to_a_deactivated_condominio(cliente_a, condominio_a):
    condominio_a.fecha_baja = date(2026, 1, 1)
    condominio_a.save()

    response = cliente_a.post(
        reverse("condominios:extraordinaria_crear", args=[condominio_a.pk]),
        _datos_formulario(),
    )

    assert response.status_code == 404


def test_detail_shows_the_current_installment(cliente_a, condominio_a):
    hoy = timezone.localdate()
    _cuota(condominio_a, primer_mes=hoy.replace(day=1), num_parcialidades=3)

    contenido = cliente_a.get(condominio_a.get_absolute_url()).content.decode()

    assert "Impermeabilización de prueba" in contenido
    assert "Parcialidad 1/3" in contenido


def test_deactivate_and_reactivate(cliente_a, condominio_a):
    cuota = _cuota(condominio_a)

    response = cliente_a.post(
        reverse("condominios:extraordinaria_desactivar", args=[cuota.pk])
    )
    cuota.refresh_from_db()
    assert response.url == condominio_a.get_absolute_url()
    assert not cuota.activa
    assert not condominio_a.cuotas_extraordinarias.activas().exists()

    cliente_a.post(reverse("condominios:extraordinaria_reactivar", args=[cuota.pk]))
    cuota.refresh_from_db()
    assert cuota.activa


@pytest.mark.parametrize(
    "nombre", ["extraordinaria_desactivar", "extraordinaria_reactivar"]
)
def test_activation_by_get_is_refused(cliente_a, condominio_a, nombre):
    cuota = _cuota(condominio_a, activa=nombre == "extraordinaria_desactivar")

    response = cliente_a.get(reverse(f"condominios:{nombre}", args=[cuota.pk]))

    assert response.status_code == 405
    activa_antes = nombre == "extraordinaria_desactivar"
    cuota.refresh_from_db()
    assert cuota.activa == activa_antes


def test_cannot_reactivate_in_a_deactivated_condominio(cliente_a, condominio_a):
    cuota = _cuota(condominio_a, activa=False)
    condominio_a.fecha_baja = date(2026, 1, 1)
    condominio_a.save()

    response = cliente_a.post(
        reverse("condominios:extraordinaria_reactivar", args=[cuota.pk])
    )

    assert response.status_code == 404
    cuota.refresh_from_db()
    assert not cuota.activa


def test_special_fees_have_no_edit_screen():
    with pytest.raises(NoReverseMatch):
        reverse("condominios:extraordinaria_editar", args=[1])


# --- R21 --------------------------------------------------------------------


def test_special_fees_of_another_administradora_answer_404(cliente_a, condominio_b):
    cuota = _cuota(condominio_b)

    urls = [
        reverse("condominios:extraordinaria_crear", args=[condominio_b.pk]),
        reverse("condominios:extraordinaria_desactivar", args=[cuota.pk]),
        reverse("condominios:extraordinaria_reactivar", args=[cuota.pk]),
    ]

    for url in urls:
        assert cliente_a.post(url, _datos_formulario()).status_code == 404
    cuota.refresh_from_db()
    assert cuota.activa
    assert CuotaExtraordinaria.objects.count() == 1


def test_para_usuario_only_returns_own_special_fees(
    cliente_a, condominio_a, condominio_b
):
    propia = _cuota(condominio_a)
    _cuota(condominio_b)
    usuario = Usuario.objects.get(username="ana")

    assert list(CuotaExtraordinaria.objects.para_usuario(usuario)) == [propia]
