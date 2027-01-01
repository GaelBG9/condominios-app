"""Tests for Condominio, Unidad, CuotaUnidad and Condomino (task 1.1).

Covers the base of CA18 (fee history), the regenerable link code, the
per-Administradora filter (R21) and the database constraints.
All names, addresses and phone numbers are invented test data.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from app.administradoras.models import Administradora, Usuario
from app.condominios.models import Condominio, Condomino, CuotaUnidad, Unidad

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


def _crear_condomino(unidad, nombre="Persona De Prueba", **extra):
    return Condomino.objects.create(
        unidad=unidad, nombre=nombre, fecha_inicio=date(2026, 1, 1), **extra
    )


# --- Condominio -------------------------------------------------------------


def test_new_condominio_is_active_with_no_options_and_no_late_fee(condominio_a):
    assert condominio_a.activo
    assert not condominio_a.permite_varios_meses
    assert not condominio_a.permite_anual
    assert not condominio_a.permite_parcial
    assert not condominio_a.permite_complemento_atrasados
    assert condominio_a.recargos == {}
    # Pesos unless the staff chooses a percentage (R25).
    assert condominio_a.recargo_mes_tipo == Condominio.TipoRecargo.MONTO_FIJO
    assert condominio_a.recargo_mes_siguiente_tipo == Condominio.TipoRecargo.MONTO_FIJO


def test_condominio_with_fecha_baja_is_not_listed_as_active(
    condominio_a, administradora_a
):
    dado_de_baja = Condominio.objects.create(
        administradora=administradora_a,
        nombre="Torre Cerrada",
        domicilio="Calle Inventada 3",
        fecha_baja=date(2026, 11, 30),
    )

    assert not dado_de_baja.activo
    assert list(Condominio.objects.activos()) == [condominio_a]


def test_each_surcharge_is_saved_with_its_own_type(administradora_a):
    condominio = Condominio.objects.create(
        administradora=administradora_a,
        nombre="Torre Recargos",
        domicilio="Calle 4",
        recargo_mes=Decimal(400),
        recargo_mes_siguiente=Decimal(20),
        recargo_mes_siguiente_tipo=Condominio.TipoRecargo.PORCENTAJE,
    )

    condominio.refresh_from_db()
    assert {campo: str(r) for campo, r in condominio.recargos.items()} == {
        "recargo_mes": "$400.00",
        "recargo_mes_siguiente": "20 % del mantenimiento",
    }


@pytest.mark.parametrize("campo", ["recargo_mes", "recargo_mes_siguiente"])
@pytest.mark.parametrize(
    ("tipo", "valor"),
    [
        ("porcentaje", Decimal(0)),
        ("porcentaje", Decimal("100.01")),
        ("monto_fijo", Decimal(0)),
        ("monto_fijo", Decimal(-5)),
        ("inventado", Decimal(5)),
    ],
)
def test_invalid_surcharge_is_rejected(administradora_a, campo, tipo, valor):
    with pytest.raises(IntegrityError):
        Condominio.objects.create(
            administradora=administradora_a,
            nombre="Torre Mala",
            domicilio="Calle 6",
            **{campo: valor, f"{campo}_tipo": tipo},
        )


def test_condominio_name_is_unique_within_an_administradora(condominio_a):
    with pytest.raises(IntegrityError):
        Condominio.objects.create(
            administradora=condominio_a.administradora,
            nombre=condominio_a.nombre,
            domicilio="Otra calle",
        )


def test_two_administradoras_can_have_a_condominio_with_the_same_name(
    condominio_a, administradora_b
):
    Condominio.objects.create(
        administradora=administradora_b, nombre=condominio_a.nombre, domicilio="X"
    )

    assert Condominio.objects.filter(nombre=condominio_a.nombre).count() == 2


def test_condominio_with_units_cannot_be_deleted(condominio_a, unidad_a):
    with pytest.raises(ProtectedError):
        condominio_a.delete()


# --- Unidad and link code ---------------------------------------------------


def test_unit_identifier_is_free_text(condominio_a):
    for identificador in ["001", "PHC", "Oficina C"]:
        Unidad.objects.create(condominio=condominio_a, identificador=identificador)

    assert condominio_a.unidades.count() == 3


def test_unit_identifier_is_unique_within_a_condominio(unidad_a):
    with pytest.raises(IntegrityError):
        Unidad.objects.create(condominio=unidad_a.condominio, identificador="101")


def test_each_unit_gets_its_own_random_link_code(condominio_a):
    unidades = [
        Unidad.objects.create(condominio=condominio_a, identificador=str(n))
        for n in range(20)
    ]
    codigos = {u.codigo_enlace for u in unidades}

    assert len(codigos) == 20
    assert all(len(codigo) >= 20 for codigo in codigos)


def test_regenerating_the_link_code_invalidates_the_old_one(unidad_a):
    codigo_viejo = unidad_a.codigo_enlace

    unidad_a.regenerar_codigo_enlace()

    assert unidad_a.codigo_enlace != codigo_viejo
    assert not Unidad.objects.filter(codigo_enlace=codigo_viejo).exists()
    assert Unidad.objects.get(codigo_enlace=unidad_a.codigo_enlace) == unidad_a


def test_two_units_cannot_share_a_link_code(unidad_a, condominio_a):
    with pytest.raises(IntegrityError):
        Unidad.objects.create(
            condominio=condominio_a,
            identificador="102",
            codigo_enlace=unidad_a.codigo_enlace,
        )


# --- CuotaUnidad history (base of CA18) -------------------------------------


def test_new_fee_does_not_change_the_fee_for_earlier_dates(unidad_a):
    CuotaUnidad.objects.create(
        unidad=unidad_a, monto=Decimal("2200.00"), vigente_desde=date(2026, 1, 1)
    )
    CuotaUnidad.objects.create(
        unidad=unidad_a, monto=Decimal("2500.00"), vigente_desde=date(2027, 1, 1)
    )

    assert unidad_a.cuota_vigente(date(2026, 12, 31)).monto == Decimal("2200.00")
    assert unidad_a.cuota_vigente(date(2027, 1, 1)).monto == Decimal("2500.00")
    assert unidad_a.cuota_vigente(date(2027, 6, 15)).monto == Decimal("2500.00")


def test_no_fee_before_the_first_one(unidad_a):
    CuotaUnidad.objects.create(
        unidad=unidad_a, monto=Decimal("2200.00"), vigente_desde=date(2026, 1, 1)
    )

    assert unidad_a.cuota_vigente(date(2025, 12, 31)) is None


def test_fee_of_another_unit_is_not_used(unidad_a, condominio_a):
    otra = Unidad.objects.create(condominio=condominio_a, identificador="102")
    CuotaUnidad.objects.create(
        unidad=otra, monto=Decimal("9999.00"), vigente_desde=date(2026, 1, 1)
    )

    assert unidad_a.cuota_vigente(date(2026, 6, 1)) is None


def test_only_one_fee_per_unit_and_start_date(unidad_a):
    CuotaUnidad.objects.create(
        unidad=unidad_a, monto=Decimal("2200.00"), vigente_desde=date(2026, 1, 1)
    )
    with pytest.raises(IntegrityError):
        CuotaUnidad.objects.create(
            unidad=unidad_a, monto=Decimal("2300.00"), vigente_desde=date(2026, 1, 1)
        )


@pytest.mark.parametrize("monto", [Decimal(0), Decimal(-100)])
def test_fee_must_be_positive(unidad_a, monto):
    with pytest.raises(IntegrityError):
        CuotaUnidad.objects.create(
            unidad=unidad_a, monto=monto, vigente_desde=date(2026, 1, 1)
        )


# --- Condomino --------------------------------------------------------------


def test_condomino_can_be_created_with_or_without_phone(unidad_a):
    con_telefono = _crear_condomino(unidad_a, telefono_whatsapp="525500000000")
    sin_telefono = _crear_condomino(unidad_a, nombre="Otra Persona De Prueba")

    assert con_telefono.telefono_whatsapp == "525500000000"
    assert sin_telefono.telefono_whatsapp == ""


@pytest.mark.parametrize("telefono", ["+52 5500000000", "55-0000-0000", "12345"])
def test_phone_with_non_digits_or_too_short_is_rejected(unidad_a, telefono):
    condomino = Condomino(
        unidad=unidad_a,
        nombre="Persona De Prueba",
        fecha_inicio=date(2026, 1, 1),
        telefono_whatsapp=telefono,
    )
    with pytest.raises(ValidationError):
        condomino.full_clean()
    with pytest.raises(IntegrityError), transaction.atomic():
        condomino.save()


def test_end_date_cannot_be_before_start_date(unidad_a):
    with pytest.raises(IntegrityError):
        _crear_condomino(unidad_a, fecha_fin=date(2025, 12, 31))


# --- Separation between administradoras (R21, base of CA23) -----------------


def test_user_of_a_sees_only_data_of_a(usuario_a, unidad_a, unidad_b):
    for unidad in (unidad_a, unidad_b):
        CuotaUnidad.objects.create(
            unidad=unidad, monto=Decimal("1000.00"), vigente_desde=date(2026, 1, 1)
        )
        _crear_condomino(unidad)

    assert list(Condominio.objects.para_usuario(usuario_a)) == [unidad_a.condominio]
    assert list(Unidad.objects.para_usuario(usuario_a)) == [unidad_a]
    assert [c.unidad for c in CuotaUnidad.objects.para_usuario(usuario_a)] == [unidad_a]
    assert [c.unidad for c in Condomino.objects.para_usuario(usuario_a)] == [unidad_a]


def test_user_without_administradora_sees_no_condominios(unidad_a):
    soporte = Usuario.objects.create_user(
        username="soporte", password="clave-de-prueba-123"
    )

    assert not Condominio.objects.para_usuario(soporte).exists()
    assert not Unidad.objects.para_usuario(soporte).exists()
