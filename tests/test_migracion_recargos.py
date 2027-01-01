"""The migration from one late-fee rule to two surcharges (task 2.15, R25)."""

from decimal import Decimal

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

ANTES = [("condominios", "0004_cuota_extraordinaria_creada")]
DESPUES = [("condominios", "0005_dos_recargos")]


def migrar(destino):
    executor = MigrationExecutor(connection)
    executor.migrate(destino)
    loader = MigrationExecutor(connection).loader
    # The other apps stay at their latest version in the database.
    resto = [nodo for nodo in loader.graph.leaf_nodes() if nodo[0] != "condominios"]
    return loader.project_state([*resto, *destino]).apps


@pytest.fixture
def al_final_la_ultima_version():
    yield
    migrar(MigrationExecutor(connection).loader.graph.leaf_nodes())


@pytest.mark.django_db(transaction=True)
def test_every_condominio_keeps_charging_the_same(al_final_la_ultima_version):
    apps = migrar(ANTES)
    administradora = apps.get_model("administradoras", "Administradora").objects.create(
        nombre="Administradora Vieja"
    )
    Viejo = apps.get_model("condominios", "Condominio")
    reglas = {
        "Sin regla": ("ninguno", Decimal(0)),
        "Fijo": ("monto_fijo", Decimal(220)),
        "Porcentaje": ("porcentaje", Decimal(10)),
    }
    for nombre, (tipo, valor) in reglas.items():
        Viejo.objects.create(
            administradora=administradora,
            nombre=nombre,
            domicilio="Calle 2",
            moratorio_tipo=tipo,
            moratorio_valor=valor,
        )

    Nuevo = migrar(DESPUES).get_model("condominios", "Condominio")

    filas = {
        c.nombre: (
            c.recargo_mes_tipo,
            c.recargo_mes,
            c.recargo_mes_siguiente_tipo,
            c.recargo_mes_siguiente,
        )
        for c in Nuevo.objects.all()
    }
    assert filas == {
        "Sin regla": ("monto_fijo", None, "monto_fijo", None),
        "Fijo": ("monto_fijo", Decimal(220)) * 2,
        "Porcentaje": ("porcentaje", Decimal(10)) * 2,
    }

    # And back: no rule is lost.
    Viejo = migrar(ANTES).get_model("condominios", "Condominio")
    assert {
        c.nombre: (c.moratorio_tipo, c.moratorio_valor) for c in Viejo.objects.all()
    } == reglas
