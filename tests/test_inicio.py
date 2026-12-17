"""Tests for the project base (roadmap task 0.1)."""

import pytest
from django.apps import apps
from django.urls import reverse

# The public header looks up the administradora of the site (task 1B.10).
pytestmark = pytest.mark.django_db


def test_home_page_responds_200(client):
    response = client.get(reverse("inicio"))

    assert response.status_code == 200
    assert "Sube tu comprobante de pago" in response.content.decode()


def test_home_page_links_to_the_general_upload_page(client):
    contenido = client.get(reverse("inicio")).content.decode()

    assert reverse("comprobantes:elegir_condominio") in contenido


def test_unknown_page_responds_404(client):
    response = client.get("/esta-pagina-no-existe/")

    assert response.status_code == 404


def test_the_four_project_apps_are_installed():
    for label in ("administradoras", "condominios", "cobranza", "comunicacion"):
        assert apps.is_installed(f"app.{label}")


def test_home_page_explains_the_three_steps_and_privacy(client):
    # Round 2 of 1B.2: the home must not look empty or untrustworthy.
    contenido = client.get(reverse("inicio")).content.decode()

    assert "Cómo funciona" in contenido
    assert contenido.count('class="paso-numero"') == 3
    assert "solo lo ve la administración" in contenido
