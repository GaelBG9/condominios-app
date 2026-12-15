"""Tests for the folio counter (task 1.9, R1-R3).

Criteria: CA12 (14725 -> 14726), CA13 (two simultaneous validations get
different, consecutive folios), CA24 (a new administradora does not use the
folios of another one). All names are invented test data.
"""

import threading

import pytest
from django.db import IntegrityError, connection, transaction

from app.administradoras.models import Administradora
from app.cobranza.folios import FueraDeTransaccion, reservar_folio
from app.cobranza.models import ContadorFolios


@pytest.fixture
def alfa(db):
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def beta(db):
    return Administradora.objects.create(nombre="Administradora Beta")


def reservar(administradora):
    with transaction.atomic():
        return reservar_folio(administradora)


def test_despues_de_14725_sigue_14726(alfa):
    # CA12
    ContadorFolios.objects.create(administradora=alfa, ultimo_folio=14725)

    assert reservar(alfa) == 14726
    assert ContadorFolios.objects.get(administradora=alfa).ultimo_folio == 14726


def test_folios_seguidos_y_el_contador_no_se_reinicia(alfa):
    ContadorFolios.objects.create(administradora=alfa, ultimo_folio=14725)

    assert [reservar(alfa) for _ in range(3)] == [14726, 14727, 14728]


def test_una_administradora_nueva_empieza_en_1(alfa):
    assert reservar(alfa) == 1
    assert reservar(alfa) == 2


def test_cada_administradora_tiene_su_contador(alfa, beta):
    # CA24
    ContadorFolios.objects.create(administradora=alfa, ultimo_folio=14725)

    assert reservar(beta) == 1
    assert reservar(alfa) == 14726
    assert reservar(beta) == 2
    assert ContadorFolios.objects.get(administradora=alfa).ultimo_folio == 14726


def test_si_la_transaccion_falla_el_folio_no_se_consume(alfa):
    ContadorFolios.objects.create(administradora=alfa, ultimo_folio=14725)

    with pytest.raises(RuntimeError, match="falló el recibo"), transaction.atomic():
        assert reservar_folio(alfa) == 14726
        raise RuntimeError("falló el recibo")

    assert reservar(alfa) == 14726


@pytest.mark.django_db(transaction=True)
def test_fuera_de_una_transaccion_da_error():
    # transaction=True: no test transaction wraps this test, so it really
    # runs outside transaction.atomic() and the guard is checked for real.
    alfa = Administradora.objects.create(nombre="Administradora Alfa")

    with pytest.raises(FueraDeTransaccion):
        reservar_folio(alfa)
    assert not ContadorFolios.objects.exists()


def test_un_solo_contador_por_administradora(alfa):
    ContadorFolios.objects.create(administradora=alfa)

    with pytest.raises(IntegrityError):
        ContadorFolios.objects.create(administradora=alfa)


def test_el_contador_no_puede_ser_negativo(alfa):
    with pytest.raises(IntegrityError):
        ContadorFolios.objects.create(administradora=alfa, ultimo_folio=-1)


@pytest.mark.django_db(transaction=True)
def test_dos_validaciones_simultaneas_reciben_folios_distintos():
    """CA13, with two real database connections (one per thread).

    Session A takes a folio and keeps its transaction open. Session B asks
    for one at the same time: it must wait for A's lock instead of reading
    the same value. When A commits, B gets the next folio.
    """
    alfa = Administradora.objects.create(nombre="Administradora Alfa")
    ContadorFolios.objects.create(administradora=alfa, ultimo_folio=14725)

    a_tiene_folio = threading.Event()
    a_puede_terminar = threading.Event()
    b_empieza = threading.Event()
    folios = {}
    errores = []

    def sesion_a():
        try:
            with transaction.atomic():
                folios["a"] = reservar_folio(alfa)
                a_tiene_folio.set()
                # Keep the lock until the main thread has seen B waiting.
                a_puede_terminar.wait(timeout=10)
        except Exception as error:  # noqa: BLE001 - reported by the test
            errores.append(error)
        finally:
            a_tiene_folio.set()
            connection.close()

    def sesion_b():
        try:
            b_empieza.set()
            with transaction.atomic():
                folios["b"] = reservar_folio(alfa)
        except Exception as error:  # noqa: BLE001 - reported by the test
            errores.append(error)
        finally:
            connection.close()

    hilo_a = threading.Thread(target=sesion_a)
    hilo_b = threading.Thread(target=sesion_b)
    hilo_a.start()
    assert a_tiene_folio.wait(timeout=10)
    hilo_b.start()
    assert b_empieza.wait(timeout=10)

    # While A holds the lock, B must still be waiting.
    hilo_b.join(timeout=1)
    b_espero = hilo_b.is_alive()

    a_puede_terminar.set()
    hilo_a.join(timeout=10)
    hilo_b.join(timeout=10)

    assert not errores
    assert b_espero, "la sesión B no esperó el bloqueo de la sesión A"
    assert folios == {"a": 14726, "b": 14727}
    assert ContadorFolios.objects.get(administradora=alfa).ultimo_folio == 14727


@pytest.mark.django_db(transaction=True)
def test_muchas_validaciones_simultaneas_sin_repetir_ni_saltar():
    """CA13 under load: N threads, N different and consecutive folios."""
    alfa = Administradora.objects.create(nombre="Administradora Alfa")
    ContadorFolios.objects.create(administradora=alfa, ultimo_folio=14725)
    cuantos = 8
    salida = threading.Barrier(cuantos)
    folios = []
    errores = []

    def sesion():
        try:
            salida.wait(timeout=10)  # all start at the same moment
            with transaction.atomic():
                folios.append(reservar_folio(alfa))
        except Exception as error:  # noqa: BLE001 - reported by the test
            errores.append(error)
        finally:
            connection.close()

    hilos = [threading.Thread(target=sesion) for _ in range(cuantos)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join(timeout=20)

    assert not errores
    assert sorted(folios) == list(range(14726, 14726 + cuantos))


@pytest.mark.django_db(transaction=True)
def test_primer_folio_simultaneo_de_una_administradora_nueva():
    """Two sessions create the counter at the same time: only one counter."""
    alfa = Administradora.objects.create(nombre="Administradora Alfa")
    salida = threading.Barrier(2)
    folios = []
    errores = []

    def sesion():
        try:
            salida.wait(timeout=10)
            with transaction.atomic():
                folios.append(reservar_folio(alfa))
        except Exception as error:  # noqa: BLE001 - reported by the test
            errores.append(error)
        finally:
            connection.close()

    hilos = [threading.Thread(target=sesion) for _ in range(2)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join(timeout=20)

    assert not errores
    assert sorted(folios) == [1, 2]
    assert ContadorFolios.objects.filter(administradora=alfa).count() == 1
