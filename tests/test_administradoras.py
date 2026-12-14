"""Tests for Administradora, Usuario and the per-Administradora filter (task 0.3).

Base of CA23 and R21: a user of Administradora A never gets data of B.
All names are invented test data.
"""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db.models import ProtectedError

from app.administradoras.models import Administradora, Usuario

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
def usuario_b(administradora_b):
    return Usuario.objects.create_user(
        username="bruno",
        password="clave-de-prueba-123",
        administradora=administradora_b,
    )


@pytest.fixture
def usuario_sin_administradora():
    return Usuario.objects.create_user(
        username="soporte", password="clave-de-prueba-123"
    )


def test_django_uses_the_project_user_model():
    assert get_user_model() is Usuario


def test_user_of_a_only_sees_administradora_a(
    usuario_a, administradora_a, administradora_b
):
    visibles = Administradora.objects.para_usuario(usuario_a)

    assert list(visibles) == [administradora_a]


def test_user_of_a_only_sees_users_of_a(usuario_a, usuario_b):
    otro_de_a = Usuario.objects.create_user(
        username="alma",
        password="clave-de-prueba-123",
        administradora=usuario_a.administradora,
    )

    visibles = Usuario.objects.para_usuario(usuario_a)

    assert set(visibles) == {usuario_a, otro_de_a}
    assert usuario_b not in visibles


def test_filter_can_be_combined_with_other_filters(usuario_a, usuario_b):
    # Looking up a user of B by name from A's view must find nothing.
    assert not Usuario.objects.para_usuario(usuario_a).filter(username="bruno").exists()


def test_user_without_administradora_sees_nothing(
    usuario_sin_administradora, usuario_a, administradora_a
):
    assert not Administradora.objects.para_usuario(usuario_sin_administradora).exists()
    assert not Usuario.objects.para_usuario(usuario_sin_administradora).exists()


def test_anonymous_visitor_sees_nothing(usuario_a, administradora_a):
    assert not Administradora.objects.para_usuario(AnonymousUser()).exists()
    assert not Usuario.objects.para_usuario(AnonymousUser()).exists()
    assert not Administradora.objects.para_usuario(None).exists()


def test_new_user_role_defaults_to_personal(usuario_a):
    assert usuario_a.rol == Usuario.Rol.PERSONAL


def test_a_directora_can_be_created(administradora_a):
    directora = Usuario.objects.create_user(
        username="diana",
        password="clave-de-prueba-123",
        administradora=administradora_a,
        rol=Usuario.Rol.DIRECTORA,
    )

    directora.refresh_from_db()
    assert directora.rol == Usuario.Rol.DIRECTORA


def test_superuser_can_be_created_without_administradora():
    soporte = Usuario.objects.create_superuser(
        username="admin-pruebas", password="clave-de-prueba-123"
    )

    assert soporte.is_superuser
    assert soporte.administradora is None


def test_administradora_with_users_cannot_be_deleted(usuario_a, administradora_a):
    with pytest.raises(ProtectedError):
        administradora_a.delete()
