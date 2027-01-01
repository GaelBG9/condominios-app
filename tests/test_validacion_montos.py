"""Tests for the amounts on the validation page (task 1.8, H2).

Criteria: CA7 and CA8 seen from the page, the surcharges offered only
where the condominio has them turned on (CA28), the editable late fee, and the
"Calcular" button, which saves nothing. All names, amounts and files are
invented test data, except the amounts of CA7 and CA8.
"""

import datetime
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.cobranza.models import Comprobante
from app.condominios.models import (
    Condominio,
    Condomino,
    CuotaExtraordinaria,
    CuotaUnidad,
    Unidad,
)

pytestmark = pytest.mark.django_db

JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"0" * 100
PRIMER_DIA_DEL_MES = timezone.localdate().replace(day=1)


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def alfa():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def ana(alfa):
    return Usuario.objects.create_user(username="ana", administradora=alfa)


def crear_comprobante(client, administradora, nombre, cuota, **opciones):
    condominio = Condominio.objects.create(
        administradora=administradora,
        nombre=nombre,
        domicilio="Calle Inventada 1",
        **opciones,
    )
    unidad = Unidad.objects.create(condominio=condominio, identificador="404")
    CuotaUnidad.objects.create(
        unidad=unidad, monto=Decimal(cuota), vigente_desde=datetime.date(2020, 1, 1)
    )
    Condomino.objects.create(
        unidad=unidad,
        nombre="Persona Inventada",
        fecha_inicio=datetime.date(2020, 1, 1),
    )
    client.post(
        reverse("comprobantes:subir", args=[unidad.codigo_enlace]),
        {
            "archivo": SimpleUploadedFile("comprobante.jpg", JPG),
            "mes_declarado": f"{timezone.localdate():%Y-%m}",
        },
    )
    return Comprobante.objects.get(unidad=unidad)


def extraordinaria(comprobante, monto, modo, descripcion):
    return CuotaExtraordinaria.objects.create(
        condominio=comprobante.unidad.condominio,
        descripcion=descripcion,
        monto_parcialidad=Decimal(monto),
        num_parcialidades=5,
        modo=modo,
        primer_mes=PRIMER_DIA_DEL_MES,
    )


@pytest.fixture
def tecamachalco(client, alfa):
    """CA7: 10 % of late fee on the maintenance fee."""
    return crear_comprobante(
        client,
        alfa,
        "Tecamachalco Prueba",
        "4754",
        recargo_mes=Decimal(10),
        recargo_mes_tipo="porcentaje",
    )


@pytest.fixture
def montpellier(client, alfa):
    """CA8: 20 % of late fee, 300 added to the fee, 3,100 on its own receipt."""
    comprobante = crear_comprobante(
        client,
        alfa,
        "Montpellier Prueba",
        "2200",
        recargo_mes=Decimal(20),
        recargo_mes_tipo="porcentaje",
    )
    extraordinaria(
        comprobante, "300", CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL, "Sumada inv."
    )
    extraordinaria(
        comprobante, "3100", CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Separada inv."
    )
    return comprobante


def detalle(client, comprobante):
    return client.get(reverse("validacion:detalle", args=[comprobante.pk]))


def calcular(client, comprobante, **cambios):
    """Posts the pre-filled form, with some fields changed, to "Calcular"."""
    form = detalle(client, comprobante).context["form_validar"]
    datos = {}
    for campo in form:
        valor = campo.value()
        if isinstance(valor, bool):
            if valor:
                datos[campo.name] = "on"
        elif valor is not None:
            datos[campo.name] = str(valor)
    for nombre, valor in cambios.items():
        if valor is None:
            datos.pop(nombre, None)
        else:
            datos[nombre] = valor
    return client.post(reverse("validacion:calcular", args=[comprobante.pk]), datos)


def test_page_shows_the_prefilled_amounts(client, ana, tecamachalco):
    client.force_login(ana)

    response = detalle(client, tecamachalco)

    montos = response.context["montos"]
    assert montos.total == Decimal("4754.00")
    assert montos.moratorio == Decimal("0.00")
    assert montos.moratorio_propuesto == Decimal("0.00")
    html = response.content.decode()
    assert 'data-desglose="total">4754.00<' in html
    assert "Tarde (recargo: 10 % del mantenimiento)" in html


def test_ca7_late_payment_in_tecamachalco(client, ana, tecamachalco):
    client.force_login(ana)

    response = calcular(client, tecamachalco, puntualidad="recargo_mes")

    assert response.status_code == 200
    montos = response.context["montos"]
    assert montos.moratorio == Decimal("475.40")
    assert montos.total == Decimal("5229.40")
    assert 'data-desglose="total">5229.40<' in response.content.decode()


def test_ca8_late_payment_in_montpellier(client, ana, montpellier):
    client.force_login(ana)

    response = calcular(client, montpellier, puntualidad="recargo_mes")

    montos = response.context["montos"]
    assert montos.extraordinaria_sumada == Decimal("300.00")
    assert montos.moratorio == Decimal("440.00")
    assert montos.total == Decimal("2940.00")
    assert [r.monto for r in montos.recibos_separados] == [Decimal("3100.00")]
    assert "Recibo separado: Separada inv., $3100.00" in response.content.decode()


def test_unchecked_special_fees_are_left_out(client, ana, montpellier):
    client.force_login(ana)
    form = detalle(client, montpellier).context["form_validar"]
    campos = {
        cuota.modo: f"extraordinaria_{cuota.pk}" for cuota in form.extraordinarias
    }

    response = calcular(
        client,
        montpellier,
        **{campo: None for campo in campos.values()},
    )

    montos = response.context["montos"]
    assert montos.total == Decimal("2200.00")
    assert montos.recibos_separados == ()


def test_staff_can_edit_the_late_fee(client, ana, tecamachalco):
    client.force_login(ana)

    response = calcular(
        client, tecamachalco, puntualidad="recargo_mes", moratorio="100"
    )

    montos = response.context["montos"]
    assert montos.moratorio == Decimal("100.00")
    assert montos.total == Decimal("4854.00")


def test_staff_can_forgive_the_late_fee_with_zero(client, ana, tecamachalco):
    client.force_login(ana)

    response = calcular(client, tecamachalco, puntualidad="recargo_mes", moratorio="0")

    assert response.context["montos"].total == Decimal("4754.00")


def test_typed_late_fee_without_late_payment_is_an_error(client, ana, tecamachalco):
    # Typing a late fee and leaving «A tiempo» must not drop it silently.
    client.force_login(ana)

    response = calcular(client, tecamachalco, moratorio="100")

    assert response.status_code == 400
    assert response.context["montos"] is None
    assert "Elige cuándo pagó" in response.content.decode()


def test_staff_can_change_the_maintenance_fee(client, ana, tecamachalco):
    # The late fee follows the amount typed, not the stored fee.
    client.force_login(ana)

    response = calcular(
        client, tecamachalco, mantenimiento="9508.00", puntualidad="recargo_mes"
    )

    assert response.context["montos"].moratorio == Decimal("950.80")


def test_invalid_maintenance_fee_shows_no_amounts(client, ana, tecamachalco):
    client.force_login(ana)

    response = calcular(client, tecamachalco, mantenimiento="-5")

    assert response.status_code == 400
    assert response.context["montos"] is None


def test_condominio_without_late_fee_rule_offers_no_surcharge(client, ana, alfa):
    comprobante = crear_comprobante(client, alfa, "Rosedal Prueba", "1500")
    client.force_login(ana)

    response = detalle(client, comprobante)

    campos = set(response.context["form_validar"].fields)
    assert "puntualidad" not in campos
    assert "moratorio" not in campos
    assert response.context["montos"].total == Decimal("1500.00")


def test_fixed_late_fee_is_described_and_applied(client, ana, alfa):
    comprobante = crear_comprobante(
        client,
        alfa,
        "Diagonal Prueba",
        "1800",
        recargo_mes=Decimal(400),
        recargo_mes_tipo="monto_fijo",
    )
    client.force_login(ana)

    response = calcular(client, comprobante, puntualidad="recargo_mes")

    assert "Tarde (recargo: $400.00)" in response.content.decode()
    assert response.context["montos"].total == Decimal("2200.00")


@pytest.fixture
def con_dos_recargos(client, alfa):
    """CA28: 440 late in the month, 600 from the next month on."""
    return crear_comprobante(
        client,
        alfa,
        "Dos Recargos Prueba",
        "2200",
        recargo_mes=Decimal(440),
        recargo_mes_siguiente=Decimal(600),
    )


@pytest.mark.parametrize(
    ("puntualidad", "total"),
    [
        ("a_tiempo", "2200"),
        ("recargo_mes", "2640"),
        ("recargo_mes_siguiente", "2800"),
    ],
)
def test_ca28_only_the_chosen_surcharge_is_charged(
    client, ana, con_dos_recargos, puntualidad, total
):
    client.force_login(ana)

    response = calcular(client, con_dos_recargos, puntualidad=puntualidad)

    assert response.context["montos"].total == Decimal(total)


@pytest.mark.parametrize("activo", ["recargo_mes", "recargo_mes_siguiente"])
def test_only_the_surcharge_turned_on_is_offered(client, ana, alfa, activo):
    comprobante = crear_comprobante(
        client, alfa, "Un Recargo Prueba", "2200", **{activo: Decimal(440)}
    )
    client.force_login(ana)

    campo = detalle(client, comprobante).context["form_validar"].fields["puntualidad"]

    assert campo.choices == [
        ("a_tiempo", "A tiempo"),
        (activo, "Tarde (recargo: $440.00)"),
    ]


def test_two_surcharges_say_when_each_one_applies(client, ana, con_dos_recargos):
    client.force_login(ana)

    form = detalle(client, con_dos_recargos).context["form_validar"]

    assert [texto for _, texto in form.fields["puntualidad"].choices] == [
        "A tiempo",
        "Tarde en el mes (recargo: $440.00)",
        "A partir del mes siguiente (recargo: $600.00)",
    ]


def test_a_surcharge_turned_off_meanwhile_is_refused(client, ana, con_dos_recargos):
    """The form was open while someone turned it off: it is not dropped."""
    client.force_login(ana)
    Condominio.objects.update(recargo_mes_siguiente=None)

    response = calcular(client, con_dos_recargos, puntualidad="recargo_mes_siguiente")

    assert response.status_code == 400
    assert response.context["montos"] is None


def test_unit_without_fee_shows_no_amounts(client, ana, alfa):
    comprobante = crear_comprobante(client, alfa, "Sin Cuota Prueba", "1000")
    CuotaUnidad.objects.filter(unidad=comprobante.unidad).delete()
    client.force_login(ana)

    response = detalle(client, comprobante)

    assert response.context["montos"] is None
    assert "Escribe un mantenimiento válido" in response.content.decode()


def test_calculating_saves_nothing(client, ana, tecamachalco):
    client.force_login(ana)

    calcular(client, tecamachalco, puntualidad="recargo_mes")

    tecamachalco.refresh_from_db()
    assert tecamachalco.estado == Comprobante.Estado.PENDIENTE
    assert tecamachalco.revisado_por is None


def test_calculating_by_get_is_refused(client, ana, tecamachalco):
    client.force_login(ana)

    response = client.get(reverse("validacion:calcular", args=[tecamachalco.pk]))

    assert response.status_code == 405


def test_calculating_a_reviewed_proof_redirects(client, ana, tecamachalco):
    tecamachalco.rechazar(ana, "Ilegible")
    client.force_login(ana)

    response = calcular_sin_formulario(client, tecamachalco)

    assert response.status_code == 302
    assert response.url == reverse("validacion:detalle", args=[tecamachalco.pk])


def test_calculating_for_another_administradora_is_not_found(client, tecamachalco):
    beta = Administradora.objects.create(nombre="Administradora Beta")
    client.force_login(
        Usuario.objects.create_user(username="bruno", administradora=beta)
    )

    response = calcular_sin_formulario(client, tecamachalco)

    assert response.status_code == 404


def calcular_sin_formulario(client, comprobante):
    return client.post(
        reverse("validacion:calcular", args=[comprobante.pk]),
        {"mantenimiento": "1000"},
    )


def test_page_loads_the_preview_script(client, ana, tecamachalco):
    client.force_login(ana)

    html = detalle(client, tecamachalco).content.decode()

    assert "cobranza/montos.js" in html
    assert 'data-recargo-tipo="porcentaje"' in html
    assert 'data-recargo-valor="10.00"' in html


def test_page_shows_the_total_in_words(client, ana, tecamachalco):
    """Task 1.10: CA14 seen from the validation page."""
    client.force_login(ana)

    response = detalle(client, tecamachalco)

    html = response.content.decode()
    assert 'data-total="4754.00"' in html
    assert "CUATRO MIL SETECIENTOS CINCUENTA Y CUATRO PESOS 00/100 M.N." in html


def test_calcular_updates_the_total_in_words(client, ana, tecamachalco):
    """Task 1.10: CA15 after "Calcular" with the late fee of CA7."""
    client.force_login(ana)

    response = calcular(client, tecamachalco, puntualidad="recargo_mes")

    assert response.context["montos"].total_en_letra == (
        "CINCO MIL DOSCIENTOS VEINTINUEVE PESOS 40/100 M.N."
    )
    assert (
        "CINCO MIL DOSCIENTOS VEINTINUEVE PESOS 40/100 M.N."
        in response.content.decode()
    )


def test_page_asks_the_total_in_words_while_typing(client, ana, tecamachalco):
    """The script updates the words without "Calcular" (review of phase 1B)."""
    client.force_login(ana)

    html = detalle(client, tecamachalco).content.decode()

    url = reverse("validacion:total_en_letra")
    assert f'data-url-letra="{url}"' in html
    assert "data-calcular" in html


def test_total_in_words_answers_for_any_total(client, ana):
    client.force_login(ana)

    response = client.get(reverse("validacion:total_en_letra"), {"total": "5229.40"})

    assert response.status_code == 200
    assert response.json() == {
        "letra": "CINCO MIL DOSCIENTOS VEINTINUEVE PESOS 40/100 M.N."
    }


@pytest.mark.parametrize("total", ["", "abc", "-1", "1000000000", "NaN"])
def test_total_in_words_refuses_an_invalid_total(client, ana, total):
    client.force_login(ana)

    response = client.get(reverse("validacion:total_en_letra"), {"total": total})

    assert response.status_code == 400


def test_total_in_words_needs_a_session(client):
    response = client.get(reverse("validacion:total_en_letra"), {"total": "10"})

    assert response.status_code == 302
