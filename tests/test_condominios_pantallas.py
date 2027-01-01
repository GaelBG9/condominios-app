"""Tests for the staff screens of condominios, units, owners and fees (task 1.2).

Criterion: CA25 (a condominio with its units can be created without technical
help) and a deactivated condominio no longer appears in the active lists
(part of CA26). Every screen also follows R21: data of another
Administradora answers 404.
All names, addresses and phone numbers are invented test data.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.condominios.models import Condominio, Condomino, CuotaUnidad, Unidad

pytestmark = pytest.mark.django_db


@pytest.fixture
def administradora_a():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def administradora_b():
    return Administradora.objects.create(nombre="Administradora Beta")


@pytest.fixture
def usuario_a(administradora_a):
    return Usuario.objects.create_user(
        username="ana", password="clave-de-prueba-123", administradora=administradora_a
    )


@pytest.fixture
def cliente_a(client, usuario_a):
    client.force_login(usuario_a)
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


@pytest.fixture
def unidad_a(condominio_a):
    return Unidad.objects.create(condominio=condominio_a, identificador="101")


@pytest.fixture
def unidad_b(condominio_b):
    return Unidad.objects.create(condominio=condominio_b, identificador="101")


@pytest.fixture
def condomino_b(unidad_b):
    return Condomino.objects.create(
        unidad=unidad_b, nombre="Persona Ajena", fecha_inicio=date(2026, 1, 1)
    )


def _datos_condominio(**cambios):
    datos = {
        "nombre": "Residencial Ejemplo",
        "domicilio": "Avenida Falsa 123, Col. Prueba",
        "recargo_mes": "",
        "recargo_mes_tipo": "monto_fijo",
        "recargo_mes_siguiente": "",
        "recargo_mes_siguiente_tipo": "monto_fijo",
    }
    datos.update(cambios)
    return datos


def _lista(cliente, bajas=False):
    """The condominios shown by the list page (not the whole page text)."""
    url = reverse("condominios:lista") + ("?bajas=1" if bajas else "")
    return cliente.get(url).context["condominios"]


# --- Access -----------------------------------------------------------------


def test_condominio_list_without_session_redirects_to_login(client):
    url = reverse("condominios:lista")

    response = client.get(url)

    assert response.status_code == 302
    assert response.url == f"{reverse('login')}?next={url}"


def test_panel_menu_links_to_condominios(cliente_a):
    contenido = cliente_a.get(reverse("panel_inicio")).content.decode()

    assert reverse("condominios:lista") in contenido


# --- Condominio: list and deactivation (part of CA26) -------------------------


def test_list_shows_own_active_condominios_only(
    cliente_a, condominio_a, condominio_b, administradora_a
):
    Condominio.objects.create(
        administradora=administradora_a,
        nombre="Torre Antigua",
        domicilio="Calle Vieja 9",
        fecha_baja=date(2026, 1, 31),
    )

    contenido = cliente_a.get(reverse("condominios:lista")).content.decode()

    assert "Torre Prueba" in contenido
    assert "Torre Antigua" not in contenido
    assert "Torre Ajena" not in contenido


def test_deactivated_list_shows_only_deactivated(cliente_a, condominio_a):
    condominio_a.fecha_baja = date(2026, 1, 31)
    condominio_a.save()

    contenido = cliente_a.get(
        reverse("condominios:lista") + "?bajas=1"
    ).content.decode()

    assert "Torre Prueba" in contenido
    assert "31/01/2026" in contenido


def test_deactivating_hides_condominio_from_active_list(cliente_a, condominio_a):
    response = cliente_a.post(reverse("condominios:baja", args=[condominio_a.pk]))

    condominio_a.refresh_from_db()
    assert response.url == condominio_a.get_absolute_url()
    assert condominio_a.fecha_baja == timezone.localdate()
    assert list(_lista(cliente_a)) == []
    assert list(_lista(cliente_a, bajas=True)) == [condominio_a]


def test_deactivating_twice_keeps_the_first_date(cliente_a, condominio_a):
    condominio_a.fecha_baja = date(2026, 1, 31)
    condominio_a.save()

    cliente_a.post(reverse("condominios:baja", args=[condominio_a.pk]))

    condominio_a.refresh_from_db()
    assert condominio_a.fecha_baja == date(2026, 1, 31)


def test_deactivation_by_get_is_refused(cliente_a, condominio_a):
    response = cliente_a.get(reverse("condominios:baja", args=[condominio_a.pk]))

    condominio_a.refresh_from_db()
    assert response.status_code == 405
    assert condominio_a.activo


def test_reactivating_brings_condominio_back(cliente_a, condominio_a):
    condominio_a.fecha_baja = date(2026, 1, 31)
    condominio_a.save()

    cliente_a.post(reverse("condominios:reactivar", args=[condominio_a.pk]))

    condominio_a.refresh_from_db()
    assert condominio_a.activo
    assert list(_lista(cliente_a)) == [condominio_a]


# --- Condominio: create and edit --------------------------------------------


def test_create_condominio_for_own_administradora(cliente_a, administradora_a):
    response = cliente_a.post(
        reverse("condominios:crear"),
        _datos_condominio(
            permite_varios_meses="on",
            recargo_mes="440",
            recargo_mes_siguiente="20",
            recargo_mes_siguiente_tipo="porcentaje",
        ),
    )

    condominio = Condominio.objects.get(nombre="Residencial Ejemplo")
    assert response.url == condominio.get_absolute_url()
    assert condominio.administradora == administradora_a
    assert condominio.permite_varios_meses
    assert not condominio.permite_anual
    assert condominio.activo
    html = cliente_a.get(condominio.get_absolute_url()).content.decode()
    assert "<dd>$440.00</dd>" in html
    assert "<dd>20 % del mantenimiento</dd>" in html


def test_surcharges_are_in_pesos_by_default(cliente_a):
    form = cliente_a.get(reverse("condominios:crear")).context["form"]

    assert form["recargo_mes_tipo"].value() == "monto_fijo"
    assert form["recargo_mes_siguiente_tipo"].value() == "monto_fijo"


def test_administradora_sent_in_the_form_is_ignored(
    cliente_a, administradora_a, administradora_b
):
    cliente_a.post(
        reverse("condominios:crear"),
        _datos_condominio(administradora=administradora_b.pk),
    )

    condominio = Condominio.objects.get(nombre="Residencial Ejemplo")
    assert condominio.administradora == administradora_a


def test_condominio_name_must_be_unique_in_the_administradora(cliente_a, condominio_a):
    response = cliente_a.post(
        reverse("condominios:crear"), _datos_condominio(nombre="torre prueba")
    )

    assert response.status_code == 200
    assert "Ya existe un condominio con ese nombre" in response.content.decode()
    assert Condominio.objects.count() == 1


def test_same_name_is_allowed_in_another_administradora(cliente_a, condominio_b):
    cliente_a.post(
        reverse("condominios:crear"), _datos_condominio(nombre="Torre Ajena")
    )

    assert Condominio.objects.filter(nombre="Torre Ajena").count() == 2


@pytest.mark.parametrize(
    ("tipo", "valor", "mensaje"),
    [
        ("porcentaje", "0", "mayor que cero"),
        ("porcentaje", "120", "no puede pasar de 100"),
        ("monto_fijo", "-5", "mayor que cero"),
    ],
)
@pytest.mark.parametrize("campo", ["recargo_mes", "recargo_mes_siguiente"])
def test_incoherent_surcharge_is_rejected_with_a_message(
    cliente_a, campo, tipo, valor, mensaje
):
    response = cliente_a.post(
        reverse("condominios:crear"),
        _datos_condominio(**{campo: valor, f"{campo}_tipo": tipo}),
    )

    assert response.status_code == 200
    assert mensaje in response.content.decode()
    assert not Condominio.objects.exists()


def test_emptying_a_surcharge_turns_it_off(cliente_a, condominio_a):
    condominio_a.recargo_mes = Decimal(400)
    condominio_a.recargo_mes_siguiente = Decimal(600)
    condominio_a.save()

    cliente_a.post(
        reverse("condominios:editar", args=[condominio_a.pk]),
        _datos_condominio(recargo_mes_siguiente="600"),
    )

    condominio_a.refresh_from_db()
    assert list(condominio_a.recargos) == ["recargo_mes_siguiente"]


def test_edit_condominio_keeps_its_administradora(
    cliente_a, condominio_a, administradora_a
):
    response = cliente_a.post(
        reverse("condominios:editar", args=[condominio_a.pk]),
        _datos_condominio(nombre="Torre Prueba", domicilio="Nuevo domicilio 5"),
    )

    condominio_a.refresh_from_db()
    assert response.url == condominio_a.get_absolute_url()
    assert condominio_a.domicilio == "Nuevo domicilio 5"
    assert condominio_a.administradora == administradora_a


def test_user_without_administradora_cannot_create_condominios(client):
    soporte = Usuario.objects.create_user(username="soporte", password="x-123456")
    client.force_login(soporte)

    assert client.get(reverse("condominios:crear")).status_code == 403
    assert (
        client.post(reverse("condominios:crear"), _datos_condominio()).status_code
        == 403
    )
    assert not Condominio.objects.exists()


def test_user_without_administradora_sees_an_empty_list(client, condominio_a):
    soporte = Usuario.objects.create_user(username="soporte", password="x-123456")
    client.force_login(soporte)

    contenido = client.get(reverse("condominios:lista")).content.decode()

    assert "Torre Prueba" not in contenido


# --- R21: another Administradora's condominio is not found -------------------


@pytest.mark.parametrize("nombre_url", ["detalle", "editar"])
def test_condominio_pages_of_another_administradora_answer_404(
    cliente_a, condominio_b, nombre_url
):
    url = reverse(f"condominios:{nombre_url}", args=[condominio_b.pk])

    assert cliente_a.get(url).status_code == 404


@pytest.mark.parametrize("nombre_url", ["editar", "baja", "reactivar"])
def test_condominio_actions_of_another_administradora_answer_404(
    cliente_a, condominio_b, nombre_url
):
    url = reverse(f"condominios:{nombre_url}", args=[condominio_b.pk])

    response = cliente_a.post(url, _datos_condominio(nombre="Robado"))

    condominio_b.refresh_from_db()
    assert response.status_code == 404
    assert condominio_b.nombre == "Torre Ajena"
    assert condominio_b.activo


# --- Unidades ---------------------------------------------------------------


def test_create_unit_in_own_condominio(cliente_a, condominio_a):
    response = cliente_a.post(
        reverse("condominios:unidad_crear", args=[condominio_a.pk]),
        {"identificador": "PHC", "activa": "on"},
    )

    unidad = Unidad.objects.get(identificador="PHC")
    assert response.url == unidad.get_absolute_url()
    assert unidad.condominio == condominio_a
    assert unidad.activa
    assert len(unidad.codigo_enlace) == 22


def test_condominio_detail_lists_its_units(cliente_a, unidad_a):
    contenido = cliente_a.get(unidad_a.condominio.get_absolute_url()).content.decode()

    assert unidad_a.get_absolute_url() in contenido


def test_unit_identifier_must_be_unique_in_the_condominio(cliente_a, unidad_a):
    response = cliente_a.post(
        reverse("condominios:unidad_crear", args=[unidad_a.condominio.pk]),
        {"identificador": "101", "activa": "on"},
    )

    assert response.status_code == 200
    assert "Ya existe una unidad con ese identificador" in response.content.decode()
    assert Unidad.objects.count() == 1


def test_same_unit_identifier_is_allowed_in_another_condominio(
    cliente_a, unidad_a, administradora_a
):
    otro = Condominio.objects.create(
        administradora=administradora_a, nombre="Torre Dos", domicilio="Calle 2"
    )

    cliente_a.post(
        reverse("condominios:unidad_crear", args=[otro.pk]),
        {"identificador": "101", "activa": "on"},
    )

    assert Unidad.objects.filter(identificador="101").count() == 2


def test_cannot_add_units_to_a_deactivated_condominio(cliente_a, condominio_a):
    condominio_a.fecha_baja = date(2026, 1, 31)
    condominio_a.save()

    response = cliente_a.post(
        reverse("condominios:unidad_crear", args=[condominio_a.pk]),
        {"identificador": "102", "activa": "on"},
    )

    assert response.status_code == 404
    assert not Unidad.objects.exists()


def test_edit_unit_to_deactivate_it(cliente_a, unidad_a):
    response = cliente_a.post(
        reverse("condominios:unidad_editar", args=[unidad_a.pk]),
        {"identificador": "101"},  # unchecked box: not sent by the browser
    )

    unidad_a.refresh_from_db()
    assert response.url == unidad_a.get_absolute_url()
    assert not unidad_a.activa


def test_link_code_cannot_be_set_from_the_edit_form(cliente_a, unidad_a):
    codigo = unidad_a.codigo_enlace

    response = cliente_a.post(
        reverse("condominios:unidad_editar", args=[unidad_a.pk]),
        {"identificador": "101", "activa": "on", "codigo_enlace": "inventado"},
    )

    unidad_a.refresh_from_db()
    assert response.status_code == 302
    assert unidad_a.codigo_enlace == codigo


def test_regenerating_the_link_code_changes_it(cliente_a, unidad_a):
    codigo_anterior = unidad_a.codigo_enlace

    response = cliente_a.post(
        reverse("condominios:unidad_regenerar_codigo", args=[unidad_a.pk])
    )

    unidad_a.refresh_from_db()
    assert response.url == unidad_a.get_absolute_url()
    assert unidad_a.codigo_enlace != codigo_anterior
    contenido = cliente_a.get(unidad_a.get_absolute_url()).content.decode()
    assert unidad_a.codigo_enlace in contenido


def test_regenerating_by_get_is_refused(cliente_a, unidad_a):
    codigo = unidad_a.codigo_enlace

    response = cliente_a.get(
        reverse("condominios:unidad_regenerar_codigo", args=[unidad_a.pk])
    )

    unidad_a.refresh_from_db()
    assert response.status_code == 405
    assert unidad_a.codigo_enlace == codigo


@pytest.mark.parametrize("nombre_url", ["unidad_detalle", "unidad_editar"])
def test_unit_pages_of_another_administradora_answer_404(
    cliente_a, unidad_b, nombre_url
):
    url = reverse(f"condominios:{nombre_url}", args=[unidad_b.pk])

    assert cliente_a.get(url).status_code == 404


def test_unit_actions_of_another_administradora_answer_404(
    cliente_a, unidad_b, condominio_b
):
    codigo = unidad_b.codigo_enlace
    respuestas = [
        cliente_a.post(
            reverse("condominios:unidad_crear", args=[condominio_b.pk]),
            {"identificador": "999", "activa": "on"},
        ),
        cliente_a.post(
            reverse("condominios:unidad_editar", args=[unidad_b.pk]),
            {"identificador": "Robada"},
        ),
        cliente_a.post(
            reverse("condominios:unidad_regenerar_codigo", args=[unidad_b.pk])
        ),
    ]

    unidad_b.refresh_from_db()
    assert [r.status_code for r in respuestas] == [404, 404, 404]
    assert Unidad.objects.count() == 1
    assert unidad_b.identificador == "101"
    assert unidad_b.codigo_enlace == codigo


# --- Condóminos -------------------------------------------------------------


def test_add_condomino_cleaning_the_phone_number(cliente_a, unidad_a):
    response = cliente_a.post(
        reverse("condominios:condomino_crear", args=[unidad_a.pk]),
        {
            "nombre": "Persona De Prueba",
            "telefono_whatsapp": "+52 (55) 1234-5678",
            "fecha_inicio": "2026-01-01",
        },
    )

    condomino = Condomino.objects.get()
    assert response.url == unidad_a.get_absolute_url()
    assert condomino.unidad == unidad_a
    assert condomino.telefono_whatsapp == "525512345678"
    assert condomino.fecha_fin is None


def test_condomino_phone_may_stay_empty(cliente_a, unidad_a):
    cliente_a.post(
        reverse("condominios:condomino_crear", args=[unidad_a.pk]),
        {"nombre": "Sin Teléfono", "fecha_inicio": "2026-01-01"},
    )

    assert Condomino.objects.get().telefono_whatsapp == ""


@pytest.mark.parametrize("telefono", ["55-ABC-1234", "123456", "5" * 16])
def test_invalid_phone_is_rejected_with_a_message(cliente_a, unidad_a, telefono):
    response = cliente_a.post(
        reverse("condominios:condomino_crear", args=[unidad_a.pk]),
        {
            "nombre": "Persona De Prueba",
            "telefono_whatsapp": telefono,
            "fecha_inicio": "2026-01-01",
        },
    )

    assert response.status_code == 200
    assert "Escribe solo dígitos" in response.content.decode()
    assert not Condomino.objects.exists()


def test_end_date_before_start_date_is_rejected(cliente_a, unidad_a):
    response = cliente_a.post(
        reverse("condominios:condomino_crear", args=[unidad_a.pk]),
        {
            "nombre": "Persona De Prueba",
            "fecha_inicio": "2026-03-01",
            "fecha_fin": "2026-02-28",
        },
    )

    assert response.status_code == 200
    assert "No puede ser anterior" in response.content.decode()
    assert not Condomino.objects.exists()


def test_setting_an_end_date_removes_the_condomino_without_deleting(
    cliente_a, unidad_a
):
    condomino = Condomino.objects.create(
        unidad=unidad_a, nombre="Persona De Prueba", fecha_inicio=date(2026, 1, 1)
    )

    response = cliente_a.post(
        reverse("condominios:condomino_editar", args=[condomino.pk]),
        {
            "nombre": "Persona De Prueba",
            "fecha_inicio": "2026-01-01",
            "fecha_fin": "2026-06-30",
        },
    )

    condomino.refresh_from_db()
    assert response.url == unidad_a.get_absolute_url()
    assert condomino.fecha_fin == date(2026, 6, 30)
    assert condomino.unidad == unidad_a


def test_edit_form_shows_dates_in_the_browser_date_format(cliente_a, unidad_a):
    condomino = Condomino.objects.create(
        unidad=unidad_a, nombre="Persona De Prueba", fecha_inicio=date(2026, 1, 5)
    )

    contenido = cliente_a.get(
        reverse("condominios:condomino_editar", args=[condomino.pk])
    ).content.decode()

    assert 'value="2026-01-05"' in contenido


# --- Cuotas -----------------------------------------------------------------


def test_new_fee_keeps_the_previous_one_for_earlier_dates(cliente_a, unidad_a):
    CuotaUnidad.objects.create(
        unidad=unidad_a, monto=Decimal("2000.00"), vigente_desde=date(2026, 1, 1)
    )

    response = cliente_a.post(
        reverse("condominios:cuota_crear", args=[unidad_a.pk]),
        {"monto": "2200.00", "vigente_desde": "2026-07-01"},
    )

    assert response.url == unidad_a.get_absolute_url()
    assert unidad_a.cuotas.count() == 2
    assert unidad_a.cuota_vigente(date(2026, 6, 30)).monto == Decimal("2000.00")
    assert unidad_a.cuota_vigente(date(2026, 7, 1)).monto == Decimal("2200.00")


def test_two_fees_cannot_start_the_same_day(cliente_a, unidad_a):
    CuotaUnidad.objects.create(
        unidad=unidad_a, monto=Decimal("2000.00"), vigente_desde=date(2026, 1, 1)
    )

    response = cliente_a.post(
        reverse("condominios:cuota_crear", args=[unidad_a.pk]),
        {"monto": "2100.00", "vigente_desde": "2026-01-01"},
    )

    assert response.status_code == 200
    assert "ya tiene una cuota que empieza ese día" in response.content.decode()
    assert unidad_a.cuotas.get().monto == Decimal("2000.00")


@pytest.mark.parametrize("monto", ["0", "-100", "abc"])
def test_fee_amount_must_be_positive(cliente_a, unidad_a, monto):
    response = cliente_a.post(
        reverse("condominios:cuota_crear", args=[unidad_a.pk]),
        {"monto": monto, "vigente_desde": "2026-01-01"},
    )

    assert response.status_code == 200
    assert not CuotaUnidad.objects.exists()


def test_fees_have_no_edit_screen():
    with pytest.raises(NoReverseMatch):
        reverse("condominios:cuota_editar", args=[1])


def test_unit_detail_shows_current_fee_history_and_owners(cliente_a, unidad_a):
    hoy = timezone.localdate()
    CuotaUnidad.objects.create(
        unidad=unidad_a, monto=Decimal("1800.00"), vigente_desde=date(2025, 1, 1)
    )
    CuotaUnidad.objects.create(
        unidad=unidad_a, monto=Decimal("1950.00"), vigente_desde=hoy
    )
    Condomino.objects.create(
        unidad=unidad_a, nombre="Persona De Prueba", fecha_inicio=date(2026, 1, 1)
    )

    response = cliente_a.get(unidad_a.get_absolute_url())

    assert response.context["cuota_vigente"].monto == Decimal("1950.00")
    assert len(response.context["cuotas"]) == 2
    assert "Persona De Prueba" in response.content.decode()


# --- R21 for condóminos and fees ----------------------------------------------


def test_condomino_and_fee_screens_of_another_administradora_answer_404(
    cliente_a, unidad_b, condomino_b
):
    urls_get = [
        reverse("condominios:condomino_crear", args=[unidad_b.pk]),
        reverse("condominios:condomino_editar", args=[condomino_b.pk]),
        reverse("condominios:cuota_crear", args=[unidad_b.pk]),
    ]
    respuestas_post = [
        cliente_a.post(
            reverse("condominios:condomino_crear", args=[unidad_b.pk]),
            {"nombre": "Intruso", "fecha_inicio": "2026-01-01"},
        ),
        cliente_a.post(
            reverse("condominios:condomino_editar", args=[condomino_b.pk]),
            {"nombre": "Robado", "fecha_inicio": "2026-01-01"},
        ),
        cliente_a.post(
            reverse("condominios:cuota_crear", args=[unidad_b.pk]),
            {"monto": "1", "vigente_desde": "2026-01-01"},
        ),
    ]

    condomino_b.refresh_from_db()
    assert [cliente_a.get(url).status_code for url in urls_get] == [404, 404, 404]
    assert [r.status_code for r in respuestas_post] == [404, 404, 404]
    assert Condomino.objects.count() == 1
    assert condomino_b.nombre == "Persona Ajena"
    assert not CuotaUnidad.objects.exists()


# --- CA25: the whole set-up from the screens ----------------------------------


def test_ca25_create_a_condominio_with_its_units_from_the_screens(
    cliente_a, administradora_a
):
    cliente_a.post(
        reverse("condominios:crear"),
        _datos_condominio(permite_anual="on", recargo_mes="400"),
    )
    condominio = Condominio.objects.get()
    for identificador in ("101", "102", "PHC"):
        cliente_a.post(
            reverse("condominios:unidad_crear", args=[condominio.pk]),
            {"identificador": identificador, "activa": "on"},
        )
    unidad = condominio.unidades.get(identificador="101")
    cliente_a.post(
        reverse("condominios:condomino_crear", args=[unidad.pk]),
        {
            "nombre": "Persona De Prueba",
            "telefono_whatsapp": "5215512345678",
            "fecha_inicio": "2026-01-01",
        },
    )
    cliente_a.post(
        reverse("condominios:cuota_crear", args=[unidad.pk]),
        {"monto": "2200", "vigente_desde": "2026-01-01"},
    )

    assert condominio.administradora == administradora_a
    assert condominio.recargo_mes == 400
    assert sorted(condominio.unidades.values_list("identificador", flat=True)) == [
        "101",
        "102",
        "PHC",
    ]
    assert unidad.condominos.get().nombre == "Persona De Prueba"
    assert unidad.cuota_vigente(date(2026, 3, 1)).monto == Decimal("2200.00")
    assert list(_lista(cliente_a)) == [condominio]


# --- Owner written when creating the unit (round 2 of task 1B.2) -------------


def test_create_unit_with_its_owner_in_one_step(cliente_a, condominio_a):
    cliente_a.post(
        reverse("condominios:unidad_crear", args=[condominio_a.pk]),
        {
            "identificador": "201",
            "condomino_nombre": "Persona Nueva",
            "condomino_telefono": "+52 55 1234-5678",
        },
    )

    unidad = Unidad.objects.get(identificador="201")
    condomino = unidad.condominos.get()
    assert condomino.nombre == "Persona Nueva"
    assert condomino.telefono_whatsapp == "525512345678"
    assert condomino.fecha_inicio == timezone.localdate()
    assert condomino.fecha_fin is None


def test_create_unit_without_owner_leaves_it_empty(cliente_a, condominio_a):
    cliente_a.post(
        reverse("condominios:unidad_crear", args=[condominio_a.pk]),
        {"identificador": "202", "condomino_nombre": "  "},
    )

    unidad = Unidad.objects.get(identificador="202")
    assert not unidad.condominos.exists()
    contenido = cliente_a.get(unidad.get_absolute_url()).content.decode()
    assert "Registrar condómino" in contenido


def test_phone_without_owner_name_is_refused(cliente_a, condominio_a):
    response = cliente_a.post(
        reverse("condominios:unidad_crear", args=[condominio_a.pk]),
        {"identificador": "203", "condomino_telefono": "5512345678"},
    )

    assert response.status_code == 200
    assert "Escribe el nombre de la persona" in response.content.decode()
    assert not Unidad.objects.exists()


def test_invalid_owner_phone_creates_neither_unit_nor_owner(cliente_a, condominio_a):
    response = cliente_a.post(
        reverse("condominios:unidad_crear", args=[condominio_a.pk]),
        {
            "identificador": "204",
            "condomino_nombre": "Persona Nueva",
            "condomino_telefono": "12-34",
        },
    )

    assert response.status_code == 200
    assert not Unidad.objects.exists()
    assert not Condomino.objects.exists()


def test_unit_page_shows_earlier_owners_as_history(cliente_a, unidad_a):
    Condomino.objects.create(
        unidad=unidad_a,
        nombre="Dueña Anterior",
        fecha_inicio=date(2020, 1, 1),
        fecha_fin=date(2024, 12, 31),
    )
    Condomino.objects.create(
        unidad=unidad_a, nombre="Dueño Actual", fecha_inicio=date(2025, 1, 1)
    )

    contenido = cliente_a.get(unidad_a.get_absolute_url()).content.decode()

    assert "Condóminos anteriores" in contenido
    assert contenido.index("Dueño Actual") < contenido.index("Dueña Anterior")
    assert "Cambio de dueño" in contenido


def test_a_future_owner_is_not_listed_as_an_earlier_one(cliente_a, unidad_a):
    # Review of phase 1B: an owner registered from a later date (a sale
    # already signed) is not "anterior"; it gets its own list.
    hoy = timezone.localdate()
    Condomino.objects.create(
        unidad=unidad_a,
        nombre="Dueña Anterior",
        fecha_inicio=date(2020, 1, 1),
        fecha_fin=date(2024, 12, 31),
    )
    Condomino.objects.create(
        unidad=unidad_a,
        nombre="Dueño Actual",
        fecha_inicio=date(2025, 1, 1),
        fecha_fin=hoy + timedelta(days=9),
    )
    Condomino.objects.create(
        unidad=unidad_a,
        nombre="Dueño Futuro",
        fecha_inicio=hoy + timedelta(days=10),
    )

    response = cliente_a.get(unidad_a.get_absolute_url())

    anteriores = [c.nombre for c in response.context["condominos_anteriores"]]
    assert anteriores == ["Dueña Anterior"]
    assert [c.nombre for c in response.context["condominos_proximos"]] == [
        "Dueño Futuro"
    ]
    contenido = response.content.decode()
    assert contenido.index("Próximos condóminos") < contenido.index("Dueño Futuro")
    assert contenido.index("Dueño Futuro") < contenido.index("Condóminos anteriores")


def test_panel_form_labels_have_no_colon(cliente_a, condominio_a):
    contenido = cliente_a.get(
        reverse("condominios:unidad_crear", args=[condominio_a.pk])
    ).content.decode()

    assert ">Identificador</label>" in contenido
    assert ">Identificador:</label>" not in contenido


def test_condominio_page_reads_the_fees_in_one_query(cliente_a, condominio_a):
    # Review of phase 1B: cuotas_vigentes() reads the fee in force of every
    # unit at once, so more units do not mean more queries.
    def agregar(desde, hasta):
        for numero in range(desde, hasta):
            unidad = Unidad.objects.create(
                condominio=condominio_a, identificador=f"{numero:03}"
            )
            CuotaUnidad.objects.create(
                unidad=unidad, monto=Decimal(1500), vigente_desde=date(2020, 1, 1)
            )

    agregar(1, 3)
    cliente_a.get(condominio_a.get_absolute_url())
    with CaptureQueriesContext(connection) as con_dos:
        cliente_a.get(condominio_a.get_absolute_url())
    agregar(3, 12)
    with CaptureQueriesContext(connection) as con_once:
        respuesta = cliente_a.get(condominio_a.get_absolute_url())

    assert len(con_once) == len(con_dos)
    assert respuesta.context["cuotas_de_mantenimiento"] == [
        {"monto": Decimal(1500), "unidades": [f"{n:03}" for n in range(1, 12)]}
    ]
