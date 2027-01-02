"""Tests for the staff access screens of the directora (H9, task 2.3).

Criteria: only a directora gets in; she gives access (always role Personal,
always her own Administradora) and removes it without deleting the account,
which stops working at once; users of another Administradora do not exist
for her (R21, CA23).
All names and passwords are invented test data.
"""

import pytest
from django.test import Client
from django.urls import reverse

from app.administradoras.models import Administradora, Usuario

pytestmark = pytest.mark.django_db

CLAVE = "clave-de-prueba-123"
LISTA = "/panel/usuarios/"
CREAR = "/panel/usuarios/nuevo/"


def _usuario(username, administradora, rol=Usuario.Rol.PERSONAL, **datos):
    return Usuario.objects.create_user(
        username=username,
        password=CLAVE,
        administradora=administradora,
        rol=rol,
        **datos,
    )


@pytest.fixture
def alfa():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def beta():
    return Administradora.objects.create(nombre="Administradora Beta")


@pytest.fixture
def directora(alfa):
    return _usuario("dora", alfa, Usuario.Rol.DIRECTORA, first_name="Dora")


@pytest.fixture
def empleado(alfa):
    return _usuario("ana", alfa, first_name="Ana", last_name="Prueba")


@pytest.fixture
def ajeno(beta):
    return _usuario("berta", beta, first_name="Berta")


@pytest.fixture
def cliente(client, directora):
    client.force_login(directora)
    return client


def _url(accion, usuario):
    return reverse(f"usuarios:{accion}", args=[usuario.pk])


def _datos(**cambios):
    datos = {
        "first_name": "Carla",
        "last_name": "Inventada",
        "username": "carla",
        "password1": CLAVE,
        "password2": CLAVE,
    }
    datos.update(cambios)
    return datos


# --- Who gets in ------------------------------------------------------------


def _todas_las_respuestas(client, usuario):
    return [
        client.get(LISTA),
        client.get(CREAR),
        client.post(CREAR, _datos()),
        client.post(_url("desactivar", usuario)),
        client.post(_url("reactivar", usuario)),
    ]


def test_without_session_every_page_asks_for_login(client, empleado):
    for response in _todas_las_respuestas(client, empleado):
        assert response.status_code == 302
        assert response.url.startswith(reverse("login"))

    empleado.refresh_from_db()
    assert empleado.is_active
    assert Usuario.objects.count() == 1


def test_staff_gets_403_everywhere_and_no_menu_link(client, alfa, empleado):
    otro = _usuario("otro", alfa)
    client.force_login(empleado)

    for response in _todas_las_respuestas(client, otro):
        assert response.status_code == 403

    otro.refresh_from_db()
    assert otro.is_active
    assert not Usuario.objects.filter(username="carla").exists()
    assert LISTA not in client.get(reverse("panel_inicio")).content.decode()


@pytest.mark.parametrize("superusuario", [False, True])
def test_a_directora_without_administradora_gets_403(client, empleado, superusuario):
    soporte = _usuario(
        "soporte", None, Usuario.Rol.DIRECTORA, is_superuser=superusuario
    )
    client.force_login(soporte)

    for response in _todas_las_respuestas(client, empleado):
        assert response.status_code == 403
    assert LISTA not in client.get(reverse("panel_inicio")).content.decode()


def test_the_directora_sees_the_menu_link(cliente):
    assert f'href="{LISTA}"' in cliente.get(reverse("panel_inicio")).content.decode()


# --- List -------------------------------------------------------------------


def test_the_list_only_has_users_of_her_administradora(
    cliente, directora, empleado, ajeno
):
    response = cliente.get(LISTA)

    assert set(response.context["usuarios"]) == {directora, empleado}
    assert "berta" not in response.content.decode().lower()


def test_only_staff_accounts_have_a_button(cliente, alfa, directora, empleado):
    otra = _usuario("olga", alfa, Usuario.Rol.DIRECTORA)
    inactivo = _usuario("ivan", alfa, is_active=False)

    contenido = cliente.get(LISTA).content.decode()

    assert "olga" in contenido
    assert _url("desactivar", empleado) in contenido
    assert _url("reactivar", inactivo) in contenido
    for usuario in (directora, otra):
        assert _url("desactivar", usuario) not in contenido
        assert _url("reactivar", usuario) not in contenido


# --- Giving access ----------------------------------------------------------


def test_the_new_employee_can_log_in(cliente, alfa):
    response = cliente.post(CREAR, _datos(), follow=True)

    assert response.redirect_chain == [(LISTA, 302)]
    contenido = response.content.decode()
    assert "Acceso creado para «carla»" in contenido
    assert CLAVE not in contenido
    carla = Usuario.objects.get(username="carla")
    assert carla.administradora == alfa
    assert carla.rol == Usuario.Rol.PERSONAL
    assert carla.get_full_name() == "Carla Inventada"
    assert carla.password != CLAVE

    nuevo = Client()
    response = nuevo.post(reverse("login"), {"username": "carla", "password": CLAVE})
    assert response.url == reverse("panel_inicio")


def test_submitted_role_company_and_permissions_are_ignored(cliente, alfa, beta):
    cliente.post(
        CREAR,
        _datos(
            rol="directora",
            administradora=beta.pk,
            is_staff="on",
            is_superuser="on",
        ),
    )

    carla = Usuario.objects.get(username="carla")
    assert carla.administradora == alfa
    assert carla.rol == Usuario.Rol.PERSONAL
    assert not carla.is_staff
    assert not carla.is_superuser


@pytest.mark.parametrize(
    ("cambios", "campo"),
    [
        ({"password1": "corta1", "password2": "corta1"}, "password2"),
        ({"password1": "password", "password2": "password"}, "password2"),
        ({"password1": "9182736450", "password2": "9182736450"}, "password2"),
        (
            {
                "username": "carlota99",
                "password1": "carlota99",
                "password2": "carlota99",
            },
            "password2",
        ),
        ({"password2": "otra-clave-456"}, "password2"),
        ({"password1": "", "password2": ""}, "password1"),
        ({"first_name": "  "}, "first_name"),
        ({"username": ""}, "username"),
        ({"username": "con espacio"}, "username"),
        ({"username": "ANA"}, "username"),
    ],
)
def test_invalid_data_creates_nothing(cliente, empleado, cambios, campo):
    response = cliente.post(CREAR, _datos(**cambios))

    assert response.status_code == 200
    assert campo in response.context["form"].errors
    assert Usuario.objects.count() == 2


# --- Removing and giving back access ------------------------------------------


def test_removing_access_ends_the_open_session_at_once(cliente, empleado):
    sesion = Client()
    sesion.post(reverse("login"), {"username": "ana", "password": CLAVE})
    assert sesion.get(reverse("panel_inicio")).status_code == 200

    response = cliente.post(_url("desactivar", empleado), follow=True)

    assert "«ana» ya no tiene acceso." in response.content.decode()
    empleado.refresh_from_db()  # Still there: deactivated, not deleted.
    assert not empleado.is_active
    response = sesion.get(reverse("panel_inicio"))
    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))
    sesion.post(reverse("login"), {"username": "ana", "password": CLAVE})
    assert sesion.get(reverse("panel_inicio")).status_code == 302


def test_a_reactivated_employee_logs_in_with_the_same_password(cliente, empleado):
    cliente.post(_url("desactivar", empleado))

    response = cliente.post(_url("reactivar", empleado), follow=True)

    assert "«ana» vuelve a tener acceso" in response.content.decode()
    assert Client().login(username="ana", password=CLAVE)


def test_repeating_an_action_changes_nothing(cliente, empleado):
    response = cliente.post(_url("reactivar", empleado), follow=True)

    assert response.status_code == 200
    assert not list(response.context["messages"])
    empleado.refresh_from_db()
    assert empleado.is_active


def test_a_user_of_another_administradora_is_404(cliente, ajeno):
    for accion in ("desactivar", "reactivar"):
        assert cliente.post(_url(accion, ajeno)).status_code == 404
    assert cliente.post("/panel/usuarios/999999/desactivar/").status_code == 404

    ajeno.refresh_from_db()
    assert ajeno.is_active


def test_she_cannot_change_herself_another_directora_or_support(
    cliente, alfa, directora
):
    otra = _usuario("olga", alfa, Usuario.Rol.DIRECTORA)
    tecnico = _usuario("tecnico", alfa, is_staff=True)
    superusuario = _usuario("super", alfa, is_superuser=True)

    for usuario in (directora, otra, tecnico, superusuario):
        assert cliente.post(_url("desactivar", usuario)).status_code == 403
        usuario.refresh_from_db()
        assert usuario.is_active


@pytest.mark.parametrize("accion", ["desactivar", "reactivar"])
def test_changes_need_post_and_csrf(cliente, directora, empleado, accion):
    empleado.is_active = accion == "desactivar"
    empleado.save()
    estricto = Client(enforce_csrf_checks=True)
    estricto.force_login(directora)

    assert cliente.get(_url(accion, empleado)).status_code == 405
    assert estricto.post(_url(accion, empleado)).status_code == 403
    assert estricto.post(CREAR, _datos()).status_code == 403

    empleado.refresh_from_db()
    assert empleado.is_active == (accion == "desactivar")
    assert not Usuario.objects.filter(username="carla").exists()
