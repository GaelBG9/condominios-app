"""Tests for the command that applies table 7.3 (task 1.15).

The condominios are created here with invented addresses: only their names
come from table 7.3, which is part of the public specification.
"""

from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from app.administradoras.models import Administradora
from app.condominios.management.commands.configurar_opciones_pago import TABLA_7_3
from app.condominios.models import Condominio


@pytest.fixture
def alfa(db):
    return Administradora.objects.create(nombre="Administradora Alfa")


def crear(administradora, nombre, **campos):
    return Condominio.objects.create(
        administradora=administradora,
        nombre=nombre,
        domicilio="Calle Inventada 1",
        **campos,
    )


def configurar(*opciones, administradora="Administradora Alfa"):
    salida = StringIO()
    call_command(
        "configurar_opciones_pago",
        "--administradora",
        administradora,
        *opciones,
        stdout=salida,
    )
    return salida.getvalue()


def opciones(nombre):
    c = Condominio.objects.get(nombre=nombre)
    return (
        c.permite_varios_meses,
        c.permite_anual,
        c.permite_parcial,
        c.permite_complemento_atrasados,
        {campo: str(recargo) for campo, recargo in c.recargos.items()},
    )


def ambos(recargo):
    return {"recargo_mes": recargo, "recargo_mes_siguiente": recargo}


def test_la_tabla_tiene_los_13_condominios():
    assert len(TABLA_7_3) == 13


def test_aplica_cada_fila_de_la_tabla_7_3(alfa):
    for nombre in TABLA_7_3:
        crear(alfa, nombre)

    salida = configurar()

    assert "Condominios actualizados: 4" in salida  # the other 9 keep defaults
    assert "Ya estaban bien: 9" in salida
    assert "No encontrado" not in salida
    assert opciones("Diagonal San Antonio 914") == (
        False,
        False,
        True,
        True,
        {},
    )
    assert opciones("Obrero Mundial 530") == (
        False,
        False,
        False,
        False,
        {},
    )
    assert opciones("Tecamachalco 109") == (
        False,
        False,
        False,
        True,
        ambos("10 % del mantenimiento"),
    )
    for montpellier in ("Montpellier J1", "Montpellier J2"):
        assert opciones(montpellier) == (
            False,
            False,
            False,
            True,
            ambos("20 % del mantenimiento"),
        )
    for nombre in ("Amsterdam 316", "Torreón 5", "Chartres K1", "Chartres K2"):
        assert opciones(nombre) == (
            False,
            False,
            False,
            False,
            {},
        )


@pytest.mark.parametrize("nombre", TABLA_7_3)
def test_todos_los_condominios_son_solo_mensuales(alfa, nombre):
    """R24: the options are turned off even where they were on before."""
    crear(alfa, nombre, permite_varios_meses=True, permite_anual=True)

    configurar()

    assert opciones(nombre)[:2] == (False, False)


def test_corrige_valores_que_no_coinciden_con_la_tabla(alfa):
    crear(
        alfa,
        "Amsterdam 316",
        permite_anual=True,
    )

    salida = configurar()

    assert "Amsterdam 316: permite_anual True -> False" in salida
    assert opciones("Amsterdam 316") == (
        False,
        False,
        False,
        False,
        {},
    )


def test_no_pisa_los_recargos_capturados_en_el_panel(alfa):
    """R25: the amounts the client sends are typed in the panel."""
    crear(alfa, "Montpellier J1", recargo_mes=Decimal(440))
    crear(alfa, "Amsterdam 316", recargo_mes_siguiente=Decimal(300))

    configurar()

    assert opciones("Montpellier J1")[3:] == (True, {"recargo_mes": "$440.00"})
    assert opciones("Amsterdam 316")[4] == {"recargo_mes_siguiente": "$300.00"}


def test_busca_el_nombre_sin_importar_mayusculas(alfa):
    crear(alfa, "GABRIEL MANCERA 332", permite_parcial=True)

    salida = configurar()

    assert "No encontrado: 'Gabriel Mancera 332'" not in salida
    assert opciones("GABRIEL MANCERA 332")[2] is False


def test_lanzarlo_dos_veces_no_cambia_nada(alfa):
    crear(alfa, "Montpellier J1")
    configurar()

    salida = configurar()

    assert "Condominios actualizados: 0" in salida
    assert "Ya estaban bien: 1" in salida


def test_simular_no_guarda_nada(alfa):
    crear(alfa, "Montpellier J1")

    salida = configurar("--simular")

    assert "SIMULACIÓN" in salida
    assert "Montpellier J1: " in salida  # the change is shown...
    assert opciones("Montpellier J1")[4] == {}  # ...but not saved


def test_avisa_de_los_condominios_no_encontrados_y_de_los_que_sobran(alfa):
    crear(alfa, "Chartres, Edificio K1")  # name given by the import

    salida = configurar()

    assert "No encontrado: 'Chartres K1'" in salida
    assert "Fuera de la tabla 7.3, sin cambios: 'Chartres, Edificio K1'" in salida


def test_no_toca_los_condominios_de_otra_administradora(alfa):
    beta = Administradora.objects.create(nombre="Administradora Beta")
    crear(beta, "Montpellier J1")

    configurar()

    assert opciones("Montpellier J1")[4] == {}


def test_administradora_inexistente(alfa):
    with pytest.raises(CommandError, match="No existe la administradora 'Gamma'"):
        configurar(administradora="Gamma")
