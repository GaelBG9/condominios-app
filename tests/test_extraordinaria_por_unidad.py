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


# --- Creation form ----------------------------------------------------------


def _url(condominio):
    return reverse("condominios:extraordinaria_crear", args=[condominio.pk])


def _datos(unidades, aplica=("101", "102", "103"), **montos):
    """POST data: common fee data, the checked units and their amounts."""
    datos = {
        "descripcion": "Pintura de fachada",
        "monto_parcialidad": "2000.00",
        "num_parcialidades": "6",
        "modo": "recibo_separado",
        "primer_mes": f"{PRIMER_DIA_DEL_MES:%Y-%m}",
    }
    for identificador in aplica:
        datos[f"aplica_{unidades[identificador].pk}"] = "on"
    for clave, monto in montos.items():
        datos[f"monto_{unidades[clave.removeprefix('u')].pk}"] = monto
    return datos


def test_the_form_lists_the_active_units_all_checked(cliente, condominio, unidades):
    respuesta = cliente.get(_url(condominio))

    form = respuesta.context["form"]
    assert [u.identificador for u in form.unidades] == ["101", "102", "103"]
    for unidad in unidades.values():
        assert form[f"aplica_{unidad.pk}"].value() is True
        assert not form[f"monto_{unidad.pk}"].value()
    contenido = respuesta.content.decode()
    assert "900" not in contenido  # the inactive unit
    assert "data-monto-comun" in contenido
    assert contenido.count("data-monto-unidad") == 3


def test_every_unit_with_the_common_amount_stores_no_rows(
    cliente, condominio, unidades
):
    """Empty amounts are the common one: the fee applies to every unit."""
    respuesta = cliente.post(_url(condominio), _datos(unidades))

    assert respuesta.url == condominio.get_absolute_url()
    cuota = CuotaExtraordinaria.objects.get()
    assert not cuota.montos_por_unidad.exists()
    assert cuota.monto_para(unidades["103"]) == Decimal("2000.00")


def test_amounts_equal_to_the_common_one_store_no_rows(cliente, condominio, unidades):
    """What the page script sends: the common amount copied in every row."""
    cliente.post(
        _url(condominio),
        _datos(unidades, u101="2000.00", u102="2000", u103="2000.00"),
    )

    assert not CuotaExtraordinariaUnidad.objects.exists()


def test_a_unit_left_out_does_not_get_the_fee(cliente, condominio, unidades):
    cliente.post(_url(condominio), _datos(unidades, aplica=("101", "102")))

    cuota = CuotaExtraordinaria.objects.get()
    filas = {f.unidad.identificador: f.monto for f in cuota.montos_por_unidad.all()}
    # The empty amounts were filled with the common one.
    assert filas == {"101": Decimal("2000.00"), "102": Decimal("2000.00")}
    assert cuota.monto_para(unidades["103"]) is None


def test_a_unit_with_its_own_amount(cliente, condominio, unidades):
    cliente.post(_url(condominio), _datos(unidades, u102="3500.50"))

    cuota = CuotaExtraordinaria.objects.get()
    assert cuota.monto_para(unidades["101"]) == Decimal("2000.00")
    assert cuota.monto_para(unidades["102"]) == Decimal("3500.50")
    assert cuota.monto_para(unidades["103"]) == Decimal("2000.00")
    assert cuota.montos_por_unidad.count() == 3


@pytest.mark.parametrize("monto", ["0", "-5", "abc", "12.345"])
def test_an_invalid_amount_of_a_checked_unit_is_an_error(
    cliente, condominio, unidades, monto
):
    respuesta = cliente.post(_url(condominio), _datos(unidades, u102=monto))

    assert respuesta.status_code == 200
    form = respuesta.context["form"]
    assert f"monto_{unidades['102'].pk}" in form.errors
    assert not CuotaExtraordinaria.objects.exists()


def test_the_amount_of_a_unit_left_out_is_ignored(cliente, condominio, unidades):
    respuesta = cliente.post(
        _url(condominio), _datos(unidades, aplica=("101", "102"), u103="abc")
    )

    assert respuesta.status_code == 302
    cuota = CuotaExtraordinaria.objects.get()
    assert cuota.monto_para(unidades["103"]) is None


def test_no_unit_checked_is_an_error(cliente, condominio, unidades):
    respuesta = cliente.post(_url(condominio), _datos(unidades, aplica=()))

    assert respuesta.status_code == 200
    assert "Marca al menos una unidad." in respuesta.context["form"].non_field_errors()
    assert not CuotaExtraordinaria.objects.exists()


def test_after_an_error_empty_amounts_come_back_with_the_common_one(
    cliente, condominio, unidades
):
    """Pre-filled with the common amount; an amount typed by hand is kept."""
    datos = _datos(unidades, u102="3500")
    datos["descripcion"] = ""
    respuesta = cliente.post(_url(condominio), datos)

    form = respuesta.context["form"]
    assert "descripcion" in form.errors
    assert form[f"monto_{unidades['101'].pk}"].value() == "2000.00"
    assert form[f"monto_{unidades['102'].pk}"].value() == "3500"


def test_a_unit_of_another_condominio_sent_by_hand_is_ignored(
    cliente, alfa, condominio, unidades
):
    otro = Condominio.objects.create(
        administradora=alfa, nombre="Torre Vecina", domicilio="Calle Inventada 2"
    )
    ajena = Unidad.objects.create(condominio=otro, identificador="777")
    datos = _datos(unidades, aplica=("101",))
    datos[f"aplica_{ajena.pk}"] = "on"
    datos[f"monto_{ajena.pk}"] = "1"

    cliente.post(_url(condominio), datos)

    cuota = CuotaExtraordinaria.objects.get()
    assert [f.unidad for f in cuota.montos_por_unidad.all()] == [unidades["101"]]


def test_fee_and_units_are_saved_together_or_not_at_all(
    cliente, condominio, unidades, monkeypatch
):
    def fallar(*args, **kwargs):
        raise IntegrityError("fallo inventado")

    monkeypatch.setattr(CuotaExtraordinariaUnidad.objects, "bulk_create", fallar)

    with pytest.raises(IntegrityError):
        cliente.post(_url(condominio), _datos(unidades, aplica=("101",)))

    assert not CuotaExtraordinaria.objects.exists()


def test_a_condominio_without_active_units_creates_a_fee_for_every_unit(
    cliente, condominio
):
    respuesta = cliente.post(
        _url(condominio),
        {
            "descripcion": "Pintura de fachada",
            "monto_parcialidad": "2000.00",
            "num_parcialidades": "6",
            "modo": "recibo_separado",
            "primer_mes": "2026-09",
        },
    )

    assert respuesta.status_code == 302
    assert not CuotaExtraordinariaUnidad.objects.exists()


def test_the_condominio_page_shows_the_units_of_each_fee(cliente, condominio, unidades):
    para_todas = _cuota(condominio, descripcion="Cuota para todas")
    algunas = _cuota(condominio, descripcion="Cuota de algunas")
    _montos(algunas, u101="3100", u102="500")

    contenido = cliente.get(condominio.get_absolute_url()).content.decode()

    assert para_todas.descripcion in contenido
    assert "Todas las unidades." in contenido
    assert "Solo en 2 unidades:" in contenido
    assert "101 ($3100.00), 102 ($500.00)" in contenido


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
