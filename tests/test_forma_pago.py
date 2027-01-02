"""Tests for remembering each unit's way of paying (task 1B.8).

Every payment covers one month (R24), so what is remembered are the special
fees included or left out; only fees still active are proposed (R10). The
receipts are issued through the real "Validar" button. All names, amounts and files are invented test
data.
"""

import datetime
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.cobranza.forma_pago import forma_de_pago_anterior
from app.cobranza.models import Comprobante, Recibo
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
def ana(client, alfa):
    usuario = Usuario.objects.create_user(username="ana", administradora=alfa)
    client.force_login(usuario)
    return usuario


def crear_unidad(administradora, identificador="101", **opciones):
    condominio = Condominio.objects.create(
        administradora=administradora,
        nombre=f"Condominio Prueba {identificador}",
        domicilio="Calle Inventada 1",
        **opciones,
    )
    unidad = Unidad.objects.create(condominio=condominio, identificador=identificador)
    CuotaUnidad.objects.create(
        unidad=unidad, monto=Decimal(1000), vigente_desde=datetime.date(2020, 1, 1)
    )
    Condomino.objects.create(
        unidad=unidad,
        nombre="Persona Inventada",
        fecha_inicio=datetime.date(2020, 1, 1),
    )
    return unidad


def otra_unidad(unidad, identificador):
    """A second unit in the same condominio."""
    nueva = Unidad.objects.create(
        condominio=unidad.condominio, identificador=identificador
    )
    CuotaUnidad.objects.create(
        unidad=nueva, monto=Decimal(1000), vigente_desde=datetime.date(2020, 1, 1)
    )
    Condomino.objects.create(
        unidad=nueva, nombre="Otra Persona", fecha_inicio=datetime.date(2020, 1, 1)
    )
    return nueva


def subir(unidad, mes=PRIMER_DIA_DEL_MES):
    numero = Comprobante.objects.count() + 1
    return Comprobante.objects.create(
        unidad=unidad,
        archivo=SimpleUploadedFile("comprobante.jpg", JPG),
        huella=f"{numero:064x}",
        mes_declarado=mes,
        entrada=Comprobante.Entrada.ENLACE_DIRECTO,
    )


def extraordinaria(unidad, modo, descripcion, primer_mes=PRIMER_DIA_DEL_MES):
    return CuotaExtraordinaria.objects.create(
        condominio=unidad.condominio,
        descripcion=descripcion,
        monto_parcialidad=Decimal(300),
        num_parcialidades=5,
        modo=modo,
        primer_mes=primer_mes,
    )


def detalle(client, comprobante):
    return client.get(reverse("validacion:detalle", args=[comprobante.pk]))


def formulario(client, comprobante):
    return detalle(client, comprobante).context["form_validar"]


def valores(form):
    """What the browser would send for the pre-filled form."""
    datos = {}
    for campo in form:
        valor = campo.value()
        if isinstance(valor, bool):
            if valor:
                datos[campo.name] = "on"
        elif valor is not None:
            datos[campo.name] = str(valor)
    return datos


def validar(client, comprobante, **cambios):
    datos = valores(formulario(client, comprobante))
    for nombre, valor in cambios.items():
        if valor is None:
            datos.pop(nombre, None)
        else:
            datos[nombre] = valor
    respuesta = client.post(reverse("validacion:validar", args=[comprobante.pk]), datos)
    assert respuesta.status_code == 302
    return respuesta


def campo_extra(cuota):
    return f"extraordinaria_{cuota.pk}"


def calcular(client, comprobante, datos):
    return client.post(reverse("validacion:calcular", args=[comprobante.pk]), datos)


# --- The amount and the month -------------------------------------------------


def test_the_amount_of_the_last_payment_is_not_remembered(client, ana, alfa):
    # Three overdue months paid together (R24): the next proof proposes one
    # fee and the month the owner declared.
    unidad = crear_unidad(alfa)
    validar(client, subir(unidad), mantenimiento="3000", nota="CUOTAS ATRASADAS")

    form = formulario(client, subir(unidad, mes=datetime.date(2026, 3, 1)))
    assert form["mantenimiento"].value() == Decimal(1000)
    assert form["mes"].value() == "2026-03"
    assert not form["nota"].value()


def test_an_old_receipt_of_several_months_proposes_one_fee(client, ana, alfa):
    # Receipts issued before task 2.16 may cover several months.
    unidad = crear_unidad(alfa)
    validar(client, subir(unidad))
    Recibo.objects.update(
        meses=[datetime.date(2026, m, 1) for m in (10, 11, 12)],
    )

    nuevo = subir(unidad)
    assert formulario(client, nuevo)["mantenimiento"].value() == Decimal(1000)
    validar(client, nuevo)
    assert Recibo.objects.order_by("-folio").first().meses == [PRIMER_DIA_DEL_MES]


# --- Special fees -------------------------------------------------------------


def test_a_special_fee_left_out_last_time_is_proposed_unchecked(client, ana, alfa):
    unidad = crear_unidad(alfa)
    separada = extraordinaria(
        unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Separada inv."
    )
    sumada = extraordinaria(
        unidad, CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL, "Sumada inv."
    )
    validar(client, subir(unidad), **{campo_extra(separada): None})

    form = formulario(client, subir(unidad))
    assert form[campo_extra(separada)].value() is not True
    assert form[campo_extra(sumada)].value() is True


def test_a_special_fee_included_last_time_is_proposed_checked(client, ana, alfa):
    unidad = crear_unidad(alfa)
    separada = extraordinaria(
        unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Separada inv."
    )
    sumada = extraordinaria(
        unidad, CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL, "Sumada inv."
    )
    validar(client, subir(unidad), **{campo_extra(sumada): None})

    form = formulario(client, subir(unidad))
    assert form[campo_extra(separada)].value() is True
    assert form[campo_extra(sumada)].value() is not True


def test_a_special_fee_no_longer_active_or_without_installment_is_not_proposed(
    client, ana, alfa
):
    unidad = crear_unidad(alfa)
    desactivada = extraordinaria(
        unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Desactivada inv."
    )
    terminada = extraordinaria(
        unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Terminada inv."
    )
    validar(client, subir(unidad))
    desactivada.activa = False
    desactivada.save()

    # Six months later the 5 installments of "terminada" are over.
    despues = PRIMER_DIA_DEL_MES + datetime.timedelta(days=31 * 6)
    form = formulario(client, subir(unidad, mes=despues.replace(day=1)))
    assert campo_extra(desactivada) not in form.fields
    assert campo_extra(terminada) not in form.fields


def test_a_special_fee_that_had_not_started_last_time_is_proposed(client, ana, alfa):
    unidad = crear_unidad(alfa)
    siguiente = (PRIMER_DIA_DEL_MES + datetime.timedelta(days=32)).replace(day=1)
    nueva = extraordinaria(
        unidad,
        CuotaExtraordinaria.Modo.RECIBO_SEPARADO,
        "Nueva inv.",
        primer_mes=siguiente,
    )
    # This month it has no installment yet: it is not offered.
    validar(client, subir(unidad))

    form = formulario(client, subir(unidad, mes=siguiente))
    assert form[campo_extra(nueva)].value() is True


def test_a_special_fee_created_after_the_last_receipt_is_proposed_checked(
    client, ana, alfa
):
    # Review of phase 1B: a fee created after the last receipt, with an
    # installment in the month of that receipt, was not left out by the
    # staff: it did not exist yet.
    unidad = crear_unidad(alfa)
    validar(client, subir(unidad))
    separada = extraordinaria(
        unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Separada nueva inv."
    )
    sumada = extraordinaria(
        unidad, CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL, "Sumada nueva inv."
    )

    form = formulario(client, subir(unidad))
    assert form[campo_extra(separada)].value() is True
    assert form[campo_extra(sumada)].value() is True


def test_a_fee_left_out_stays_unchecked_even_if_created_just_before(client, ana, alfa):
    unidad = crear_unidad(alfa)
    separada = extraordinaria(
        unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Separada inv."
    )
    validar(client, subir(unidad), **{campo_extra(separada): None})
    assert separada.creada <= Recibo.objects.get().fecha_emision

    form = formulario(client, subir(unidad))
    assert form[campo_extra(separada)].value() is not True


# --- The hint ------------------------------------------------------------------


def test_without_special_fees_there_is_no_hint(client, ana, alfa):
    unidad = crear_unidad(alfa)
    validar(client, subir(unidad))

    respuesta = detalle(client, subir(unidad))
    assert respuesta.context["form_validar"].aviso_prellenado == ""
    assert "Prellenado" not in respuesta.content.decode()


# --- Which receipt is "the last one" ------------------------------------------


def test_a_unit_without_receipts_starts_with_every_fee_checked(client, ana, alfa):
    unidad = crear_unidad(alfa)
    cuota = extraordinaria(unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Inv.")

    respuesta = detalle(client, subir(unidad))
    assert respuesta.context["form_validar"][campo_extra(cuota)].value() is True
    assert "Prellenado" not in respuesta.content.decode()


def test_the_most_recent_receipt_wins(client, ana, alfa):
    unidad = crear_unidad(alfa)
    cuota = extraordinaria(unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Inv.")
    validar(client, subir(unidad), **{campo_extra(cuota): None})
    validar(client, subir(unidad), **{campo_extra(cuota): "on"})

    respuesta = detalle(client, subir(unidad))
    assert respuesta.context["form_validar"][campo_extra(cuota)].value() is True
    assert "Prellenado con la forma de pago del último recibo" in (
        respuesta.content.decode()
    )


def test_receipts_of_another_unit_are_ignored(client, ana, alfa):
    unidad = crear_unidad(alfa)
    cuota = extraordinaria(unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Inv.")
    vecina = otra_unidad(unidad, "102")
    validar(client, subir(vecina), **{campo_extra(cuota): None})

    assert formulario(client, subir(unidad))[campo_extra(cuota)].value() is True
    assert forma_de_pago_anterior(unidad) is None


def test_receipts_of_another_administradora_are_ignored(client, ana, alfa):
    unidad = crear_unidad(alfa)
    cuota = extraordinaria(unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Inv.")
    validar(client, subir(unidad), **{campo_extra(cuota): None})
    # A receipt that would wrongly point to this unit from another company
    # (impossible through the panel) is not read.
    beta = Administradora.objects.create(nombre="Administradora Beta")
    Recibo.objects.filter(unidad=unidad).update(administradora=beta)

    assert forma_de_pago_anterior(unidad) is None
    assert formulario(client, subir(unidad))[campo_extra(cuota)].value() is True


# --- The month corrected by the staff (review of phase 1B) --------------------


def test_the_special_fees_offered_follow_the_month_corrected_by_the_staff(
    client, ana, alfa
):
    unidad = crear_unidad(alfa)
    siguiente = (PRIMER_DIA_DEL_MES + datetime.timedelta(days=32)).replace(day=1)
    nueva = extraordinaria(
        unidad,
        CuotaExtraordinaria.Modo.RECIBO_SEPARADO,
        "Empieza el mes siguiente inv.",
        primer_mes=siguiente,
    )
    comprobante = subir(unidad)  # declared: this month, no installment yet
    datos = valores(formulario(client, comprobante))
    assert campo_extra(nueva) not in datos

    datos["mes"] = f"{siguiente:%Y-%m}"
    respuesta = calcular(client, comprobante, datos)
    assert respuesta.status_code == 200
    form = respuesta.context["form_validar"]
    # Offered from now on; a form already sent did not have it, so the
    # staff checks it.
    assert campo_extra(nueva) in form.fields

    datos[campo_extra(nueva)] = "on"
    client.post(reverse("validacion:validar", args=[comprobante.pk]), datos)
    separado = Recibo.objects.get(tipo=Recibo.Tipo.EXTRAORDINARIA)
    assert separado.parcialidad == "1/5"


def test_an_unreadable_month_keeps_the_declared_one_for_the_fees(client, ana, alfa):
    unidad = crear_unidad(alfa)
    cuota = extraordinaria(unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Inv.")
    comprobante = subir(unidad)
    datos = valores(formulario(client, comprobante))
    datos["mes"] = "diciembre"

    respuesta = calcular(client, comprobante, datos)
    assert respuesta.status_code == 400
    assert campo_extra(cuota) in respuesta.context["form_validar"].fields


# --- Several special fees added to the monthly fee (review of phase 1B) -------


def test_several_added_fees_are_not_prefilled_and_ask_for_a_check(client, ana, alfa):
    # The receipt only keeps the sum of the added fees: with two of them it
    # cannot tell which one was paid. Both start checked, with a notice.
    unidad = crear_unidad(alfa)
    una = extraordinaria(unidad, CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL, "Una")
    otra = extraordinaria(unidad, CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL, "Otra")
    validar(client, subir(unidad), **{campo_extra(una): None, campo_extra(otra): None})

    respuesta = detalle(client, subir(unidad))
    form = respuesta.context["form_validar"]
    assert form[campo_extra(una)].value() is True
    assert form[campo_extra(otra)].value() is True
    assert "revísalas" in form.aviso_prellenado
    assert "revísalas" in respuesta.content.decode()


def test_one_added_fee_is_still_prefilled_without_notice(client, ana, alfa):
    unidad = crear_unidad(alfa)
    una = extraordinaria(unidad, CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL, "Una")
    validar(client, subir(unidad), **{campo_extra(una): None})

    form = formulario(client, subir(unidad))
    assert form[campo_extra(una)].value() is not True
    assert "revísalas" not in form.aviso_prellenado


def test_a_checked_fee_without_installment_in_the_new_month_is_not_dropped(
    client, ana, alfa
):
    # The staff moves the month to one where a checked fee has no
    # installment: the form says so instead of leaving the fee out.
    unidad = crear_unidad(alfa)
    cuota = extraordinaria(unidad, CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Inv.")
    comprobante = subir(unidad)
    datos = valores(formulario(client, comprobante))
    assert datos[campo_extra(cuota)] == "on"
    antes = PRIMER_DIA_DEL_MES - datetime.timedelta(days=1)
    datos["mes"] = f"{antes:%Y-%m}"

    respuesta = client.post(reverse("validacion:validar", args=[comprobante.pk]), datos)
    assert respuesta.status_code == 400
    assert "ya no se ofrece" in respuesta.content.decode()
    assert not Recibo.objects.exists()
    # Sent again as shown (without that fee), it is issued.
    validar_de_nuevo = valores(respuesta.context["form_validar"])
    assert campo_extra(cuota) not in validar_de_nuevo
    client.post(reverse("validacion:validar", args=[comprobante.pk]), validar_de_nuevo)
    assert Recibo.objects.get().meses == [antes.replace(day=1)]
