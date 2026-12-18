"""Tests for special fees with their own amount per unit (task 1B.7, R11).

Criteria: when a special fee is created, the staff chooses the units it
applies to and the amount of each one (pre-filled with the common amount);
the validation proposes the amount of the proof's unit; a unit without the
fee does not see that option; installments and modes (added to the monthly
fee or on a separate receipt) keep working as in 1.3. A fee without rows
(every fee created before 1B.7) applies to every unit with the common
amount. All names, amounts and files are invented test data.
"""

import datetime
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.cobranza.models import Comprobante, Recibo
from app.cobranza.montos import calcular_montos
from app.condominios.models import (
    Condominio,
    Condomino,
    CuotaExtraordinaria,
    CuotaExtraordinariaUnidad,
    CuotaUnidad,
    Unidad,
)

pytestmark = pytest.mark.django_db

JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"0" * 100
PRIMER_DIA_DEL_MES = timezone.localdate().replace(day=1)
SEPARADO = CuotaExtraordinaria.Modo.RECIBO_SEPARADO
SUMADA = CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def alfa():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def ana(alfa):
    return Usuario.objects.create_user(username="ana", administradora=alfa)


@pytest.fixture
def cliente(client, ana):
    client.force_login(ana)
    return client


@pytest.fixture
def condominio(alfa):
    return Condominio.objects.create(
        administradora=alfa, nombre="Torre Prueba", domicilio="Calle Inventada 1"
    )


@pytest.fixture
def unidades(condominio):
    """Three active units and an inactive one, which is never offered."""
    creadas = {
        identificador: Unidad.objects.create(
            condominio=condominio, identificador=identificador
        )
        for identificador in ("101", "102", "103")
    }
    Unidad.objects.create(condominio=condominio, identificador="900", activa=False)
    for unidad in creadas.values():
        CuotaUnidad.objects.create(
            unidad=unidad, monto=Decimal(2000), vigente_desde=datetime.date(2020, 1, 1)
        )
        Condomino.objects.create(
            unidad=unidad,
            nombre=f"Persona Inventada {unidad.identificador}",
            fecha_inicio=datetime.date(2020, 1, 1),
        )
    return creadas


def _cuota(condominio, monto="3100", modo=SEPARADO, **cambios):
    datos = {
        "condominio": condominio,
        "descripcion": "Impermeabilización inventada",
        "monto_parcialidad": Decimal(monto),
        "num_parcialidades": 5,
        "modo": modo,
        "primer_mes": PRIMER_DIA_DEL_MES,
    }
    datos.update(cambios)
    return CuotaExtraordinaria.objects.create(**datos)


def _montos(cuota, **por_unidad):
    """Rows of `cuota`: _montos(cuota, u101="500") for unit "101"."""
    for clave, monto in por_unidad.items():
        unidad = Unidad.objects.get(
            condominio=cuota.condominio, identificador=clave.removeprefix("u")
        )
        CuotaExtraordinariaUnidad.objects.create(
            cuota=cuota, unidad=unidad, monto=Decimal(monto)
        )


# --- Model --------------------------------------------------------------------


def test_a_fee_without_rows_applies_to_every_unit_with_the_common_amount(
    condominio, unidades
):
    """The fees created before 1B.7 keep working: no rows = every unit."""
    cuota = _cuota(condominio)

    for unidad in unidades.values():
        assert cuota.monto_para(unidad) == Decimal("3100.00")


def test_a_fee_with_rows_applies_only_to_its_units_with_their_amount(
    condominio, unidades
):
    cuota = _cuota(condominio)
    _montos(cuota, u101="3100", u102="500")

    assert cuota.monto_para(unidades["101"]) == Decimal("3100.00")
    assert cuota.monto_para(unidades["102"]) == Decimal("500.00")
    assert cuota.monto_para(unidades["103"]) is None


def test_the_database_refuses_a_unit_twice_in_the_same_fee(condominio, unidades):
    cuota = _cuota(condominio)
    _montos(cuota, u101="500")

    with pytest.raises(IntegrityError), transaction.atomic():
        _montos(cuota, u101="600")


@pytest.mark.parametrize("monto", ["0", "-10"])
def test_the_database_refuses_an_amount_that_is_not_positive(
    condominio, unidades, monto
):
    cuota = _cuota(condominio)

    with pytest.raises(IntegrityError), transaction.atomic():
        _montos(cuota, u101=monto)


def test_a_unit_of_another_condominio_is_refused_by_clean(alfa, condominio, unidades):
    otro = Condominio.objects.create(
        administradora=alfa, nombre="Torre Vecina", domicilio="Calle Inventada 2"
    )
    ajena = Unidad.objects.create(condominio=otro, identificador="101")
    fila = CuotaExtraordinariaUnidad(
        cuota=_cuota(condominio), unidad=ajena, monto=Decimal(100)
    )

    with pytest.raises(ValidationError):
        fila.full_clean()


def test_amounts_use_the_amount_of_the_unit(condominio):
    """Pure function: the amount of the unit wins over the common one."""
    sumada = _cuota(condominio, "300", SUMADA)
    separada = _cuota(condominio, "3100", SEPARADO)

    montos = calcular_montos(
        condominio,
        Decimal(2000),
        [sumada, separada],
        montos_unidad={sumada.pk: Decimal(150), separada.pk: Decimal(500)},
    )

    assert montos.extraordinaria_sumada == Decimal("150.00")
    assert montos.total == Decimal("2150.00")
    assert [s.monto for s in montos.recibos_separados] == [Decimal("500.00")]


def test_amounts_without_unit_amounts_use_the_common_one(condominio):
    sumada = _cuota(condominio, "300", SUMADA)

    montos = calcular_montos(condominio, Decimal(2000), [sumada])

    assert montos.extraordinaria_sumada == Decimal("300.00")


# --- Validation and receipt ------------------------------------------------


def subir(client, unidad):
    client.post(
        reverse("comprobantes:subir", args=[unidad.codigo_enlace]),
        {
            "archivo": SimpleUploadedFile("comprobante.jpg", JPG),
            "mes_declarado": f"{PRIMER_DIA_DEL_MES:%Y-%m}",
        },
    )
    return Comprobante.objects.get(unidad=unidad)


def detalle(client, comprobante):
    return client.get(reverse("validacion:detalle", args=[comprobante.pk]))


def validar(client, comprobante):
    """Posts the pre-filled form to "Validar", as the staff would."""
    form = detalle(client, comprobante).context["form_validar"]
    datos = {}
    for campo in form:
        valor = campo.value()
        if isinstance(valor, bool):
            if valor:
                datos[campo.name] = "on"
        elif valor is not None:
            datos[campo.name] = str(valor)
    return client.post(reverse("validacion:validar", args=[comprobante.pk]), datos)


def test_validation_proposes_the_amount_of_the_unit(
    client, cliente, condominio, unidades
):
    cuota = _cuota(condominio, "3100")
    _montos(cuota, u101="3100", u102="500")
    comprobante = subir(client, unidades["102"])

    respuesta = detalle(cliente, comprobante)

    form = respuesta.context["form_validar"]
    campo = form.fields[f"extraordinaria_{cuota.pk}"]
    assert "$500.00" in campo.label
    assert "parcialidad 1/5" in campo.label
    assert campo.widget.attrs["data-monto-parcialidad"] == Decimal("500.00")
    assert [s.monto for s in respuesta.context["montos"].recibos_separados] == [
        Decimal("500.00")
    ]
    assert "Recibo separado: Impermeabilización inventada, $500.00" in (
        respuesta.content.decode()
    )


def test_a_unit_without_the_fee_does_not_see_it(client, cliente, condominio, unidades):
    cuota = _cuota(condominio)
    _montos(cuota, u101="3100")
    comprobante = subir(client, unidades["103"])

    form = detalle(cliente, comprobante).context["form_validar"]

    assert f"extraordinaria_{cuota.pk}" not in form.fields
    assert form.extraordinarias == []


def test_a_fee_without_rows_is_still_offered_with_the_common_amount(
    client, cliente, condominio, unidades
):
    cuota = _cuota(condominio, "3100")
    comprobante = subir(client, unidades["103"])

    form = detalle(cliente, comprobante).context["form_validar"]

    assert "$3100.00" in form.fields[f"extraordinaria_{cuota.pk}"].label


def test_the_separate_receipt_uses_the_amount_of_the_unit(
    client, cliente, condominio, unidades
):
    cuota = _cuota(condominio, "3100", SEPARADO)
    _montos(cuota, u101="3100", u102="500")
    comprobante = subir(client, unidades["102"])

    respuesta = validar(cliente, comprobante)

    assert respuesta.status_code == 302
    mantenimiento, separado = Recibo.objects.order_by("folio")
    assert mantenimiento.total == Decimal("2000.00")
    assert separado.cuota_extraordinaria == cuota
    assert separado.extraordinaria == Decimal("500.00")
    assert separado.total == Decimal("500.00")
    assert separado.total_en_letra == "QUINIENTOS PESOS 00/100 M.N."
    assert separado.mes_texto == "CUOTA EXTRAORDINARIA 1/5"


def test_an_added_fee_uses_the_amount_of_the_unit(
    client, cliente, condominio, unidades
):
    cuota = _cuota(condominio, "300", SUMADA)
    _montos(cuota, u101="300", u102="150")
    comprobante = subir(client, unidades["102"])

    validar(cliente, comprobante)

    recibo = Recibo.objects.get()
    assert recibo.mantenimiento == Decimal("2000.00")
    assert recibo.extraordinaria == Decimal("150.00")
    assert recibo.total == Decimal("2150.00")
    assert recibo.total_en_letra == "DOS MIL CIENTO CINCUENTA PESOS 00/100 M.N."


def test_a_unit_without_the_fee_gets_only_its_maintenance_receipt(
    client, cliente, condominio, unidades
):
    cuota = _cuota(condominio, "3100", SEPARADO)
    _montos(cuota, u101="3100")
    comprobante = subir(client, unidades["103"])

    validar(cliente, comprobante)

    recibo = Recibo.objects.get()
    assert recibo.tipo == Recibo.Tipo.MANTENIMIENTO
    assert recibo.extraordinaria == 0
    assert recibo.total == Decimal("2000.00")
