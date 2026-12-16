"""Tests for the common style sheet (task 1.14b).

Criterion: every screen uses the common style sheet. Templates carry no
styles of their own, so the look is changed in one file only.
"""

import re
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.staticfiles import finders
from django.urls import reverse

from app.administradoras.models import Administradora, Usuario

CARPETA_APP = Path(settings.BASE_DIR) / "app"
PLANTILLAS = sorted(CARPETA_APP.rglob("templates/**/*.html"))
BASES = {"base_publico.html", "base_panel.html"}


def nombre(plantilla):
    return str(plantilla.relative_to(CARPETA_APP))


def test_the_templates_are_found():
    assert len(PLANTILLAS) >= 20


@pytest.mark.parametrize("plantilla", PLANTILLAS, ids=nombre)
def test_no_template_has_its_own_styles(plantilla):
    contenido = plantilla.read_text(encoding="utf-8")

    assert "<style" not in contenido
    assert not re.search(r"\sstyle\s*=", contenido)


@pytest.mark.parametrize(
    "plantilla",
    [p for p in PLANTILLAS if p.name not in BASES and not p.name.startswith("_")],
    ids=nombre,
)
def test_every_page_extends_one_of_the_two_bases(plantilla):
    # The bases load the common style sheet, so every page gets it.
    contenido = plantilla.read_text(encoding="utf-8")

    assert re.match(r'\{% extends "base_(publico|panel)\.html" %\}', contenido)


@pytest.mark.parametrize("base", sorted(BASES))
def test_both_bases_load_the_common_style_sheet(base):
    contenido = (CARPETA_APP / "templates" / base).read_text(encoding="utf-8")

    assert "{% static_v 'css/sitio.css' %}" in contenido
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in (
        contenido
    )


def test_the_style_sheet_and_the_font_are_published():
    assert finders.find("css/sitio.css")
    assert finders.find("fuentes/InterVariable.woff2")
    assert finders.find("fuentes/Inter-LICENSE.txt")


def test_the_style_sheet_points_to_the_published_font():
    hoja = Path(finders.find("css/sitio.css")).read_text(encoding="utf-8")

    assert 'url("../fuentes/InterVariable.woff2")' in hoja


def test_the_style_sheet_never_shows_hidden_parts():
    # The validation form hides parts with the "hidden" attribute.
    hoja = Path(finders.find("css/sitio.css")).read_text(encoding="utf-8")

    assert re.search(r"\[hidden\]\s*\{\s*display:\s*none !important;", hoja)


@pytest.mark.django_db
def test_a_public_page_links_the_style_sheet(client):
    contenido = client.get(reverse("inicio")).content.decode()

    assert 'href="/static/css/sitio.css?v=' in contenido
    assert '<body class="publico">' in contenido


@pytest.mark.django_db
def test_a_panel_page_links_the_style_sheet_and_marks_the_section(client):
    administradora = Administradora.objects.create(nombre="Administradora Alfa")
    Usuario.objects.create_user(
        username="ana", password="clave-de-prueba-123", administradora=administradora
    )
    client.login(username="ana", password="clave-de-prueba-123")

    contenido = client.get(reverse("validacion:cola")).content.decode()

    assert "css/sitio.css" in contenido
    assert '<body class="panel">' in contenido
    assert (
        f'<a href="{reverse("validacion:cola")}" aria-current="page">Comprobantes</a>'
        in contenido
    )
    assert 'aria-current="page">Condominios' not in contenido
