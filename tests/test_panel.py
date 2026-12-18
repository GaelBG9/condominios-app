"""Tests for staff login and the protected panel (task 0.4).

Criterion: without a session, any panel page redirects to the login; with a
session, the user sees the name of their Administradora.
All names and passwords are invented test data.
"""

import pytest
from django.urls import URLPattern, get_resolver, reverse

from app.administradoras.models import Administradora, Usuario

pytestmark = pytest.mark.django_db

CLAVE = "clave-de-prueba-123"


@pytest.fixture
def administradora_a():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def administradora_b():
    return Administradora.objects.create(nombre="Administradora Beta")


@pytest.fixture
def usuario_a(administradora_a):
    return Usuario.objects.create_user(
        username="ana", password=CLAVE, administradora=administradora_a
    )


def test_panel_without_session_redirects_to_login_keeping_next(client):
    response = client.get(reverse("panel_inicio"))

    assert response.status_code == 302
    assert response.url == f"{reverse('login')}?next={reverse('panel_inicio')}"


def test_only_the_expected_pages_are_public():
    # LoginRequiredMiddleware skips the views marked with login_not_required
    # (attribute login_required = False). If a new page becomes public, this
    # test fails, so making a page public is always a deliberate choice.
    # The admin (/admin/) has its own login and is not listed here.
    # URLs coming from include() are walked too, with their namespace.
    def nombres_publicos(patrones, espacio=""):
        for patron in patrones:
            if isinstance(patron, URLPattern):
                if not getattr(patron.callback, "login_required", True):
                    yield f"{espacio}{patron.name}"
            elif patron.app_name != "admin":
                prefijo = f"{patron.namespace}:" if patron.namespace else ""
                yield from nombres_publicos(patron.url_patterns, espacio + prefijo)

    publicas = set(nombres_publicos(get_resolver().url_patterns))

    assert publicas == {
        "inicio",
        "login",
        "comprobantes:subir",
        "comprobantes:recibido",
        "comprobantes:elegir_condominio",
        "comprobantes:subir_eligiendo",
        "comprobantes:recibido_eligiendo",
        "recibo_descarga",
        "logo_administradora",
    }


def test_login_page_is_public(client):
    response = client.get(reverse("login"))

    assert response.status_code == 200
    assert "Iniciar sesión" in response.content.decode()


def test_home_page_stays_public(client):
    response = client.get(reverse("inicio"))

    assert response.status_code == 200


def test_correct_login_goes_to_the_panel(client, usuario_a):
    response = client.post(
        reverse("login"), {"username": "ana", "password": CLAVE}, follow=True
    )

    assert response.redirect_chain[-1][0] == reverse("panel_inicio")
    assert "Administradora Alfa" in response.content.decode()


def test_login_returns_to_the_page_asked_for(client, usuario_a):
    response = client.post(
        reverse("login"),
        {"username": "ana", "password": CLAVE, "next": reverse("panel_inicio")},
    )

    assert response.url == reverse("panel_inicio")


def test_wrong_password_shows_error_and_does_not_log_in(client, usuario_a):
    response = client.post(
        reverse("login"), {"username": "ana", "password": "otra-clave"}
    )

    assert response.status_code == 200
    assert "Usuario o contraseña incorrectos" in response.content.decode()
    assert "_auth_user_id" not in client.session


def test_inactive_user_cannot_log_in(client, usuario_a):
    usuario_a.is_active = False
    usuario_a.save()

    response = client.post(reverse("login"), {"username": "ana", "password": CLAVE})

    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


def test_panel_shows_own_administradora_and_not_another(
    client, usuario_a, administradora_b
):
    client.force_login(usuario_a)

    contenido = client.get(reverse("panel_inicio")).content.decode()

    assert "Administradora Alfa" in contenido
    assert "Administradora Beta" not in contenido


def test_user_without_administradora_sees_a_notice(client):
    soporte = Usuario.objects.create_user(username="soporte", password=CLAVE)
    client.force_login(soporte)

    response = client.get(reverse("panel_inicio"))

    assert response.status_code == 200
    assert "no tiene administradora asignada" in response.content.decode()


def test_logged_in_user_visiting_login_goes_to_the_panel(client, usuario_a):
    client.force_login(usuario_a)

    response = client.get(reverse("login"))

    assert response.status_code == 302
    assert response.url == reverse("panel_inicio")


def test_logout_by_post_ends_the_session(client, usuario_a):
    client.force_login(usuario_a)

    response = client.post(reverse("logout"))

    assert response.url == reverse("login")
    assert client.get(reverse("panel_inicio")).status_code == 302


def test_logout_by_get_is_refused(client, usuario_a):
    # Logging out with a plain link could be triggered by another site.
    client.force_login(usuario_a)

    response = client.get(reverse("logout"))

    assert response.status_code == 405
    assert "_auth_user_id" in client.session


# --- No copies of panel pages in caches (review of phase 1B) -------------------


@pytest.mark.parametrize(
    "nombre",
    ["panel_inicio", "condominios:lista", "validacion:cola", "exportar_recibos"],
)
def test_panel_pages_are_never_stored_by_caches(client, usuario_a, nombre):
    client.force_login(usuario_a)

    response = client.get(reverse(nombre))

    assert response.status_code == 200
    assert "private" in response["Cache-Control"]
    assert "no-store" in response["Cache-Control"]


def test_panel_redirect_to_login_is_not_stored_either(client):
    response = client.get(reverse("panel_inicio"))

    assert "no-store" in response["Cache-Control"]


def test_public_pages_keep_their_own_cache_rules(client):
    response = client.get(reverse("inicio"))

    assert "no-store" not in response.get("Cache-Control", "")
