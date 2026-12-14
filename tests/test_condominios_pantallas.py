"""Tests for the staff screens of condominios, units, owners and fees (task 1.2).

Criterion: CA25 (a condominio with its units can be created without technical
help) and a deactivated condominio no longer appears in the active lists
(part of CA26). Every screen also follows R21: data of another
Administradora answers 404.
All names, addresses and phone numbers are invented test data.
"""

from datetime import date

import pytest
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.condominios.models import Condominio, Unidad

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


def _datos_condominio(**cambios):
    datos = {
        "nombre": "Residencial Ejemplo",
        "domicilio": "Avenida Falsa 123, Col. Prueba",
        "moratorio_tipo": "ninguno",
        "moratorio_valor": "0",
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
            moratorio_tipo="porcentaje",
            moratorio_valor="20",
        ),
    )

    condominio = Condominio.objects.get(nombre="Residencial Ejemplo")
    assert response.url == condominio.get_absolute_url()
    assert condominio.administradora == administradora_a
    assert condominio.permite_varios_meses
    assert not condominio.permite_anual
    assert condominio.moratorio_valor == 20
    assert condominio.activo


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
def test_incoherent_late_fee_is_rejected_with_a_message(
    cliente_a, tipo, valor, mensaje
):
    response = cliente_a.post(
        reverse("condominios:crear"),
        _datos_condominio(moratorio_tipo=tipo, moratorio_valor=valor),
    )

    assert response.status_code == 200
    assert mensaje in response.content.decode()
    assert not Condominio.objects.exists()


def test_late_fee_value_is_ignored_when_there_is_no_late_fee(cliente_a):
    cliente_a.post(
        reverse("condominios:crear"),
        _datos_condominio(moratorio_tipo="ninguno", moratorio_valor="400"),
    )

    assert Condominio.objects.get().moratorio_valor == 0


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
