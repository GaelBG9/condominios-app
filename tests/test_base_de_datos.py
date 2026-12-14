"""Tests for the database setup (roadmap task 0.2)."""

import pytest
from django.contrib.auth.models import Group
from django.db import connection


@pytest.mark.django_db
def test_database_is_postgresql():
    # Folio numbering (R3) relies on PostgreSQL row locking: never fall back
    # to SQLite without noticing.
    assert connection.vendor == "postgresql"


@pytest.mark.django_db
def test_migrations_create_working_tables():
    Group.objects.create(name="Grupo de prueba")

    assert Group.objects.filter(name="Grupo de prueba").exists()
