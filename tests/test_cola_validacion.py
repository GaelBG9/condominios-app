"""Tests for the validation queue (task 1.7, H2).

Criteria: CA5 (an uploaded proof is in the queue), CA6 and CA9 (the form only
shows the options active in the condominio), CA10 (a rejection keeps its
reason), CA26 (no proofs of deactivated condominios in the queue), plus the
protected file view and the duplicate notice (R22).
All names, amounts and files are invented test data.
"""

import datetime
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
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
OTRO_JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"1" * 100
PDF = b"%PDF-1.7\n" + b"0" * 100

HOY = timezone.localdate()
PRIMER_DIA_DEL_MES = HOY.replace(day=1)


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    # Uploaded files go to a temporary folder, never to the real media/.
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def alfa():
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def beta():
    return Administradora.objects.create(nombre="Administradora Beta")


@pytest.fixture
def ana(alfa):
    return Usuario.objects.create_user(username="ana", administradora=alfa)


@pytest.fixture
def bruno(beta):
    return Usuario.objects.create_user(username="bruno", administradora=beta)


def crear_condominio(administradora, nombre, **opciones):
    return Condominio.objects.create(
        administradora=administradora,
        nombre=nombre,
        domicilio="Calle Inventada 1",
        **opciones,
    )


def crear_unidad(condominio, identificador="404", cuota="1500.00", nombre=None):
    unidad = Unidad.objects.create(condominio=condominio, identificador=identificador)
    CuotaUnidad.objects.create(
        unidad=unidad, monto=Decimal(cuota), vigente_desde=datetime.date(2020, 1, 1)
    )
    if nombre:
        Condomino.objects.create(
            unidad=unidad, nombre=nombre, fecha_inicio=datetime.date(2020, 1, 1)
        )
    return unidad


def subir(client, unidad, contenido=JPG, nombre="comprobante.jpg", mes=HOY):
    """Upload through the public direct link, like an owner would (CA5)."""
    client.post(
        reverse("comprobantes:subir", args=[unidad.codigo_enlace]),
        {
            "archivo": SimpleUploadedFile(nombre, contenido),
            "mes_declarado": f"{mes:%Y-%m}",
        },
    )
    return Comprobante.objects.filter(unidad=unidad).latest("pk")


@pytest.fixture
def rosedal(alfa):
    """Monthly payments only, like Rosedal 7 in table 7.3."""
    return crear_condominio(alfa, "Rosedal Prueba")


@pytest.fixture
def unidad(rosedal):
    return crear_unidad(rosedal, "404", "1500.00", nombre="Persona Inventada")


@pytest.fixture
def ajena(beta):
    return crear_unidad(crear_condominio(beta, "Torre Ajena"), "101")


@pytest.fixture
def ana_conectada(client, ana):
    client.force_login(ana)
    return client


def contenido(response):
    return response.content.decode()


# --- Queue --------------------------------------------------------------------


def test_queue_requires_login(client):
    response = client.get(reverse("validacion:cola"))

    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))


def test_uploaded_proof_appears_as_pending_in_the_queue(client, ana, unidad):
    comprobante = subir(client, unidad)
    client.force_login(ana)

    response = client.get(reverse("validacion:cola"))

    assert list(response.context["comprobantes"]) == [comprobante]
    assert comprobante.estado == Comprobante.Estado.PENDIENTE
    assert "Rosedal Prueba</a></td>" in contenido(response)
    assert "<td>404</td>" in contenido(response)


def test_queue_is_oldest_first(client, ana, unidad):
    primero = subir(client, unidad, JPG)
    segundo = subir(client, unidad, OTRO_JPG)
    client.force_login(ana)

    response = client.get(reverse("validacion:cola"))

    assert list(response.context["comprobantes"]) == [primero, segundo]


def test_queue_does_not_show_reviewed_proofs(client, ana, unidad):
    comprobante = subir(client, unidad)
    comprobante.rechazar(ana, "Ilegible")
    client.force_login(ana)

    response = client.get(reverse("validacion:cola"))

    assert list(response.context["comprobantes"]) == []
    assert "No hay comprobantes pendientes" in contenido(response)


def test_queue_hides_proofs_of_a_deactivated_condominio(client, ana, unidad):
    subir(client, unidad)
    unidad.condominio.fecha_baja = HOY
    unidad.condominio.save()
    client.force_login(ana)

    response = client.get(reverse("validacion:cola"))

    assert list(response.context["comprobantes"]) == []


def test_queue_does_not_show_another_administradora(client, ana, unidad, ajena):
    subir(client, ajena)
    client.force_login(ana)

    response = client.get(reverse("validacion:cola"))

    assert list(response.context["comprobantes"]) == []
    assert "Torre Ajena" not in contenido(response)


def test_support_user_without_administradora_sees_an_empty_queue(client, unidad):
    subir(client, unidad)
    client.force_login(Usuario.objects.create_user(username="soporte"))

    response = client.get(reverse("validacion:cola"))

    assert list(response.context["comprobantes"]) == []


def test_queue_flags_duplicates(client, ana, unidad):
    subir(client, unidad)
    subir(client, unidad)
    unico = subir(client, crear_unidad(unidad.condominio, "101"), OTRO_JPG)
    client.force_login(ana)

    response = client.get(reverse("validacion:cola"))

    marcas = {c.pk: c.es_duplicado for c in response.context["comprobantes"]}
    assert list(marcas.values()).count(True) == 2
    assert marcas[unico.pk] is False


def test_panel_menu_links_to_the_queue(ana_conectada):
    response = ana_conectada.get(reverse("panel_inicio"))

    assert reverse("validacion:cola") in contenido(response)


# --- Protected file -------------------------------------------------------------


def test_file_is_served_to_its_administradora(client, ana, unidad):
    comprobante = subir(client, unidad)
    client.force_login(ana)

    response = client.get(reverse("validacion:archivo", args=[comprobante.pk]))

    assert response.status_code == 200
    assert b"".join(response.streaming_content) == JPG
    assert response["Content-Type"] == "image/jpeg"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert "no-store" in response["Cache-Control"]
    # The download name is neutral, never the original name.
    assert f"comprobante-{comprobante.pk}.jpg" in response["Content-Disposition"]


def test_pdf_file_is_served_as_pdf(client, ana, unidad):
    comprobante = subir(client, unidad, PDF, nombre="pago.pdf")
    client.force_login(ana)

    response = client.get(reverse("validacion:archivo", args=[comprobante.pk]))

    assert response["Content-Type"] == "application/pdf"


def test_file_without_session_redirects_to_login(client, unidad):
    comprobante = subir(client, unidad)

    response = client.get(reverse("validacion:archivo", args=[comprobante.pk]))

    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))


def test_file_of_another_administradora_is_not_found(client, bruno, unidad):
    comprobante = subir(client, unidad)
    client.force_login(bruno)

    response = client.get(reverse("validacion:archivo", args=[comprobante.pk]))

    assert response.status_code == 404


def test_missing_file_on_disk_is_not_found(client, ana, unidad):
    comprobante = subir(client, unidad)
    comprobante.archivo.delete(save=False)
    client.force_login(ana)

    response = client.get(reverse("validacion:archivo", args=[comprobante.pk]))

    assert response.status_code == 404


# --- Detail and pre-filled form -----------------------------------------------


def detalle(client, comprobante):
    return client.get(reverse("validacion:detalle", args=[comprobante.pk]))


def test_detail_of_another_administradora_is_not_found(client, bruno, unidad):
    comprobante = subir(client, unidad)
    client.force_login(bruno)

    assert detalle(client, comprobante).status_code == 404


def test_detail_shows_the_image_through_the_protected_view(client, ana, unidad):
    comprobante = subir(client, unidad)
    client.force_login(ana)

    html = contenido(detalle(client, comprobante))

    assert f'<img src="{reverse("validacion:archivo", args=[comprobante.pk])}"' in html


def test_detail_embeds_a_pdf_instead_of_an_image(client, ana, unidad):
    comprobante = subir(client, unidad, PDF, nombre="pago.pdf")
    client.force_login(ana)

    html = contenido(detalle(client, comprobante))

    assert "imagen-comprobante" not in html
    assert 'type="application/pdf"' in html


def test_form_is_prefilled_with_owner_fee_and_month(client, ana, unidad):
    comprobante = subir(client, unidad)
    client.force_login(ana)

    form = detalle(client, comprobante).context["form_validar"]

    assert form["condomino"].value() == "Persona Inventada"
    assert form["mantenimiento"].value() == Decimal("1500.00")
    assert form["mes"].value() == f"{HOY:%Y-%m}"


def mes_anterior(mes):
    return (mes - datetime.timedelta(days=1)).replace(day=1)


def test_form_starts_at_the_month_the_owner_declared(client, ana, unidad):
    # Task 1B.1: the owner said they pay last month, not this one.
    pasado = mes_anterior(PRIMER_DIA_DEL_MES)
    comprobante = subir(client, unidad, mes=pasado)
    client.force_login(ana)

    response = detalle(client, comprobante)

    assert response.context["form_validar"]["mes"].value() == f"{pasado:%Y-%m}"
    assert f"Mes que dice pagar</dt>\n    <dd>{comprobante.mes_declarado_texto}" in (
        contenido(response)
    )


def test_old_proof_without_declared_month_uses_the_upload_month(client, ana, unidad):
    # Proofs uploaded before task 1B.1 have no declared month.
    comprobante = subir(client, unidad)
    Comprobante.objects.filter(pk=comprobante.pk).update(mes_declarado=None)
    client.force_login(ana)

    response = detalle(client, comprobante)

    assert response.context["form_validar"]["mes"].value() == f"{HOY:%Y-%m}"
    assert "No lo indicó" in contenido(response)


def test_declared_month_must_be_a_first_day(unidad):
    with pytest.raises(IntegrityError):
        Comprobante.objects.create(
            unidad=unidad,
            archivo="comprobantes/x.jpg",
            huella="0" * 64,
            entrada=Comprobante.Entrada.ENLACE_DIRECTO,
            mes_declarado=HOY.replace(day=15),
        )


def test_special_fees_follow_the_declared_month(client, ana, alfa):
    # A fee whose first installment is this month: a proof for last month
    # must not offer it, so the staff is not asked to untick it.
    amsterdam = crear_condominio(alfa, "Amsterdam Prueba")
    unidad = crear_unidad(amsterdam)
    cuota = CuotaExtraordinaria.objects.create(
        condominio=amsterdam,
        descripcion="Impermeabilización inventada",
        monto_parcialidad=Decimal(500),
        num_parcialidades=3,
        modo=CuotaExtraordinaria.Modo.RECIBO_SEPARADO,
        primer_mes=PRIMER_DIA_DEL_MES,
    )
    de_este_mes = subir(client, unidad, contenido=JPG)
    del_mes_pasado = subir(
        client, unidad, contenido=OTRO_JPG, mes=mes_anterior(PRIMER_DIA_DEL_MES)
    )
    client.force_login(ana)

    campo = f"extraordinaria_{cuota.pk}"
    assert campo in detalle(client, de_este_mes).context["form_validar"].fields
    assert campo not in detalle(client, del_mes_pasado).context["form_validar"].fields


def test_form_uses_the_fee_and_owner_in_force_on_the_upload_date(client, ana, unidad):
    # A newer fee and a new owner, both starting after the upload.
    comprobante = subir(client, unidad)
    manana = HOY + datetime.timedelta(days=1)
    CuotaUnidad.objects.create(unidad=unidad, monto=Decimal(9999), vigente_desde=manana)
    unidad.condominos.update(fecha_fin=HOY)
    Condomino.objects.create(unidad=unidad, nombre="Otra Persona", fecha_inicio=manana)
    client.force_login(ana)

    form = detalle(client, comprobante).context["form_validar"]

    assert form["mantenimiento"].value() == Decimal("1500.00")
    assert form["condomino"].value() == "Persona Inventada"


def test_form_warns_when_the_unit_has_no_owner_or_fee(client, ana, rosedal):
    vacia = Unidad.objects.create(condominio=rosedal, identificador="000")
    comprobante = subir(client, vacia)
    client.force_login(ana)

    html = contenido(detalle(client, comprobante))

    assert "no tiene condómino registrado" in html
    assert "no tiene cuota de mantenimiento" in html


def test_monthly_only_condominio_hides_every_other_option(client, ana, unidad):
    # CA6: Rosedal 7 does not show "varios meses", "anual", "parcial" nor a
    # special fee while it has no active one.
    comprobante = subir(client, unidad)
    client.force_login(ana)

    response = detalle(client, comprobante)

    campos = set(response.context["form_validar"].fields)
    # "nota" is free text for the receipt (1.11), not a payment option, and
    # "mantenimiento_propuesto" is the hidden proposal of R24.
    assert campos == {
        "condomino",
        "mantenimiento",
        "mantenimiento_propuesto",
        "mes",
        "nota",
    }
    html = contenido(response)
    for texto in ("varios meses", "Pago anual", "Pago parcial", "parcialidad"):
        assert texto not in html


def test_condominio_with_every_option_shows_them_all(client, ana, alfa):
    diagonal = crear_condominio(
        alfa,
        "Diagonal Prueba",
        permite_varios_meses=True,
        permite_anual=True,
        permite_parcial=True,
        permite_complemento_atrasados=True,
    )
    comprobante = subir(client, crear_unidad(diagonal))
    client.force_login(ana)

    campos = set(detalle(client, comprobante).context["form_validar"].fields)

    assert {"num_meses", "anual", "parcial", "complemento_atrasados"} <= campos


def test_active_special_fee_appears_in_the_next_validation(client, ana, alfa):
    # CA9: a special fee activated in Amsterdam 316 shows up at validation.
    amsterdam = crear_condominio(alfa, "Amsterdam Prueba")
    comprobante = subir(client, crear_unidad(amsterdam))
    client.force_login(ana)
    assert "parcialidad" not in contenido(detalle(client, comprobante))

    cuota = CuotaExtraordinaria.objects.create(
        condominio=amsterdam,
        descripcion="Impermeabilización inventada",
        monto_parcialidad=Decimal(500),
        num_parcialidades=3,
        modo=CuotaExtraordinaria.Modo.RECIBO_SEPARADO,
        primer_mes=PRIMER_DIA_DEL_MES,
    )

    response = detalle(client, comprobante)
    assert f"extraordinaria_{cuota.pk}" in response.context["form_validar"].fields
    html = contenido(response)
    assert "Impermeabilización inventada" in html
    assert "parcialidad 1/3" in html


def test_inactive_finished_or_future_special_fees_are_not_offered(client, ana, alfa):
    condominio = crear_condominio(alfa, "Chartres Prueba")
    comunes = {
        "condominio": condominio,
        "monto_parcialidad": Decimal(100),
        "num_parcialidades": 2,
        "modo": CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL,
    }
    hace_un_ano = PRIMER_DIA_DEL_MES.replace(year=PRIMER_DIA_DEL_MES.year - 1)
    en_un_ano = PRIMER_DIA_DEL_MES.replace(year=PRIMER_DIA_DEL_MES.year + 1)
    CuotaExtraordinaria.objects.create(
        descripcion="Inactiva", primer_mes=PRIMER_DIA_DEL_MES, activa=False, **comunes
    )
    CuotaExtraordinaria.objects.create(
        descripcion="Terminada", primer_mes=hace_un_ano, **comunes
    )
    CuotaExtraordinaria.objects.create(
        descripcion="Futura", primer_mes=en_un_ano, **comunes
    )
    comprobante = subir(client, crear_unidad(condominio))
    client.force_login(ana)

    form = detalle(client, comprobante).context["form_validar"]

    assert form.extraordinarias == []


def test_special_fee_of_another_condominio_is_not_offered(client, ana, unidad, alfa):
    otro = crear_condominio(alfa, "Otro Prueba")
    CuotaExtraordinaria.objects.create(
        condominio=otro,
        descripcion="Del otro",
        monto_parcialidad=Decimal(100),
        num_parcialidades=2,
        modo=CuotaExtraordinaria.Modo.RECIBO_SEPARADO,
        primer_mes=PRIMER_DIA_DEL_MES,
    )
    comprobante = subir(client, unidad)
    client.force_login(ana)

    assert "Del otro" not in contenido(detalle(client, comprobante))


def test_validate_button_sends_the_form_to_validar(client, ana, unidad):
    # Since 1.11 the button is active: it issues the receipts
    # (tests/test_recibos.py).
    comprobante = subir(client, unidad)
    client.force_login(ana)

    html = contenido(detalle(client, comprobante))

    url = reverse("validacion:validar", args=[comprobante.pk])
    assert f'formaction="{url}"' in html
    assert "disabled>Validar" not in html


def test_detail_shows_previous_copies_with_state_and_reason(client, ana, unidad):
    # R22: the staff sees the earlier proofs of the same file.
    vecina = crear_unidad(unidad.condominio, "101")
    anterior = subir(client, vecina)
    anterior.rechazar(ana, "Monto equivocado")
    comprobante = subir(client, unidad)
    client.force_login(ana)

    response = detalle(client, comprobante)

    assert list(response.context["duplicados"]) == [anterior]
    html = contenido(response)
    assert "Este mismo archivo ya se había recibido" in html
    assert reverse("validacion:detalle", args=[anterior.pk]) in html
    assert "rechazado (Monto equivocado)" in html


def test_detail_without_duplicates_shows_no_notice(client, ana, unidad):
    comprobante = subir(client, unidad)
    client.force_login(ana)

    assert "ya se había recibido" not in contenido(detalle(client, comprobante))


def test_reviewed_proof_shows_no_forms(client, ana, unidad):
    comprobante = subir(client, unidad)
    comprobante.rechazar(ana, "Ilegible")
    client.force_login(ana)

    response = detalle(client, comprobante)

    assert "form_validar" not in response.context
    assert "Ilegible" in contenido(response)


# --- Rejection ------------------------------------------------------------------


def rechazar(client, comprobante, motivo):
    return client.post(
        reverse("validacion:rechazar", args=[comprobante.pk]), {"motivo": motivo}
    )


def test_rejection_keeps_reason_user_and_date(client, ana, unidad):
    # CA10 (the folio part arrives with the counter, task 1.9).
    comprobante = subir(client, unidad)
    client.force_login(ana)

    response = rechazar(client, comprobante, "  La imagen no se lee  ")

    assert response.status_code == 302
    assert response.url == reverse("validacion:cola")
    comprobante.refresh_from_db()
    assert comprobante.estado == Comprobante.Estado.RECHAZADO
    assert comprobante.motivo_rechazo == "La imagen no se lee"
    assert comprobante.revisado_por == ana
    assert comprobante.fecha_revision is not None


def test_rejection_needs_a_reason(client, ana, unidad):
    comprobante = subir(client, unidad)
    client.force_login(ana)

    response = rechazar(client, comprobante, "   ")

    assert response.status_code == 400
    assert "Escribe el motivo del rechazo" in contenido(response)
    comprobante.refresh_from_db()
    assert comprobante.estado == Comprobante.Estado.PENDIENTE


def test_rejecting_twice_keeps_the_first_reason(client, ana, unidad):
    comprobante = subir(client, unidad)
    client.force_login(ana)
    rechazar(client, comprobante, "Primero")

    response = rechazar(client, comprobante, "Segundo")

    assert response.url == reverse("validacion:detalle", args=[comprobante.pk])
    comprobante.refresh_from_db()
    assert comprobante.motivo_rechazo == "Primero"


def test_stale_copy_cannot_reject_an_already_reviewed_proof(client, ana, unidad):
    # Two people open the same proof; the second one acts on an old copy.
    comprobante = subir(client, unidad)
    copia_vieja = Comprobante.objects.get(pk=comprobante.pk)
    comprobante.rechazar(ana, "Primero")

    assert copia_vieja.rechazar(ana, "Segundo") is False
    comprobante.refresh_from_db()
    assert comprobante.motivo_rechazo == "Primero"


def test_rejection_by_get_is_refused(client, ana, unidad):
    comprobante = subir(client, unidad)
    client.force_login(ana)

    response = client.get(reverse("validacion:rechazar", args=[comprobante.pk]))

    assert response.status_code == 405


def test_rejection_of_another_administradora_is_not_found(client, bruno, unidad):
    comprobante = subir(client, unidad)
    client.force_login(bruno)

    response = rechazar(client, comprobante, "Intento")

    assert response.status_code == 404
    comprobante.refresh_from_db()
    assert comprobante.estado == Comprobante.Estado.PENDIENTE


def test_database_refuses_a_rejection_without_reason(client, unidad):
    comprobante = subir(client, unidad)

    with pytest.raises(IntegrityError):
        Comprobante.objects.filter(pk=comprobante.pk).update(
            estado=Comprobante.Estado.RECHAZADO, motivo_rechazo=""
        )
