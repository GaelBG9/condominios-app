"""Tests for correcting a receipt while keeping its folio (task 2.8, H7, R4).

Criteria (CA29): the corrected receipt keeps its folio, issue date and
private link, the counter does not move, and the previous version stays as it
was, with its PDF and the reason. All names and amounts are invented.
"""

import datetime
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest
from django.core.files.base import ContentFile
from django.db import connection
from django.db.models import ProtectedError
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from app.administradoras.models import Administradora, Usuario
from app.cobranza import correccion
from app.cobranza.correccion import (
    SinCambios,
    VersionDesactualizada,
    corregir_recibo,
)
from app.cobranza.models import Comprobante, ContadorFolios, Recibo, VersionRecibo
from app.comunicacion import whatsapp
from app.condominios.models import (
    Condominio,
    Condomino,
    CuotaExtraordinaria,
    Unidad,
)

pytestmark = pytest.mark.django_db

PDF_ORIGINAL = b"%PDF-1.4 original"
EMISION = datetime.datetime(2026, 12, 5, 18, 0, tzinfo=datetime.UTC)


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def alfa():
    administradora = Administradora.objects.create(nombre="Administradora Alfa")
    ContadorFolios.objects.create(administradora=administradora, ultimo_folio=7)
    return administradora


@pytest.fixture
def ana(alfa):
    return Usuario.objects.create_user(
        username="ana", first_name="Ana", last_name="Prueba", administradora=alfa
    )


@pytest.fixture
def ajena():
    beta = Administradora.objects.create(nombre="Administradora Beta")
    return Usuario.objects.create_user(username="berta", administradora=beta)


@pytest.fixture
def unidad(alfa):
    condominio = Condominio.objects.create(
        administradora=alfa, nombre="Condominio Inventado", domicilio="Calle 1"
    )
    unidad = Unidad.objects.create(condominio=condominio, identificador="404")
    Condomino.objects.create(
        unidad=unidad,
        nombre="Persona Inventada",
        telefono_whatsapp="5215512345678",
        fecha_inicio=datetime.date(2020, 1, 1),
    )
    return unidad


def crear_recibo(unidad, usuario, folio=7, **cambios):
    datos = {
        "tipo": Recibo.Tipo.MANTENIMIENTO,
        "mantenimiento": Decimal("2200.00"),
        "extraordinaria": Decimal("300.00"),
        "moratorio": Decimal("0.00"),
        "total": Decimal("2500.00"),
        "total_en_letra": "DOS MIL QUINIENTOS PESOS 00/100 M.N.",
        "meses": [datetime.date(2026, 12, 1)],
        **cambios,
    }
    comprobante = Comprobante.objects.create(
        unidad=unidad,
        archivo=ContentFile(b"\xff\xd8\xff", name="c.jpg"),
        huella=f"{folio:064d}",
        estado=Comprobante.Estado.VALIDADO,
    )
    return Recibo.objects.create(
        administradora=unidad.condominio.administradora,
        comprobante=comprobante,
        unidad=unidad,
        folio=folio,
        fecha_emision=EMISION,
        emitido_por=usuario,
        nombre_condomino="Persona Inventada",
        nombre_condominio="Condominio Inventado",
        domicilio="Calle 1",
        depto="404",
        pdf=ContentFile(PDF_ORIGINAL, name="r.pdf"),
        **datos,
    )


@pytest.fixture
def recibo(unidad, ana):
    return crear_recibo(unidad, ana)


@pytest.fixture
def separado(unidad, ana):
    cuota = CuotaExtraordinaria.objects.create(
        condominio=unidad.condominio,
        descripcion="Obra inventada",
        monto_parcialidad=Decimal(3100),
        num_parcialidades=5,
        modo=CuotaExtraordinaria.Modo.RECIBO_SEPARADO,
        primer_mes=datetime.date(2026, 11, 1),
    )
    return crear_recibo(
        unidad,
        ana,
        tipo=Recibo.Tipo.EXTRAORDINARIA,
        cuota_extraordinaria=cuota,
        mantenimiento=Decimal(0),
        extraordinaria=Decimal(3100),
        total=Decimal(3100),
        parcialidad="2/5",
    )


def url(recibo):
    return reverse("validacion:recibo_corregir", args=[recibo.pk])


def url_version(recibo, numero):
    return reverse("validacion:version_pdf", args=[recibo.pk, numero])


def corregir(client, recibo, **cambios):
    """Posts the form as it opens, with some fields changed."""
    form = client.get(url(recibo)).context["form"]
    datos = {c.name: "" if c.value() is None else str(c.value()) for c in form}
    datos["motivo"] = "Monto mal capturado"
    datos.update(cambios)
    return client.post(url(recibo), datos)


def leer(archivo):
    with archivo.open("rb") as abierto:
        return abierto.read()


def pdfs(settings):
    return [p for p in (settings.MEDIA_ROOT / "recibos").rglob("*") if p.is_file()]


# --- The correction ---------------------------------------------------------


def test_the_form_opens_with_what_the_receipt_says(client, ana, recibo):
    client.force_login(ana)
    form = client.get(url(recibo)).context["form"]

    assert {c.name: c.value() for c in form} == {
        "nombre_condomino": "Persona Inventada",
        "mantenimiento": Decimal("2200.00"),
        "extraordinaria": Decimal("300.00"),
        "moratorio": Decimal("0.00"),
        "mes": "2026-12",
        "nota": "",
        "motivo": None,
        "version": 1,
    }


def test_correcting_keeps_folio_date_and_link(client, ana, alfa, recibo):
    client.force_login(ana)
    respuesta = corregir(
        client,
        recibo,
        nombre_condomino="Otra Persona",
        mantenimiento="2100.50",
        moratorio="440",
        mes="2026-11",
        nota="COMPLEMENTO",
    )

    assert respuesta.status_code == 302
    nuevo = Recibo.objects.get()
    assert (nuevo.pk, nuevo.folio, nuevo.fecha_emision) == (recibo.pk, 7, EMISION)
    assert nuevo.codigo_descarga == recibo.codigo_descarga
    assert nuevo.emitido_por == ana
    assert nuevo.version == 2
    assert nuevo.nombre_condomino == "Otra Persona"
    assert nuevo.total == Decimal("2840.50")
    assert nuevo.total_en_letra == ("DOS MIL OCHOCIENTOS CUARENTA PESOS 50/100 M.N.")
    assert nuevo.mes_texto == "Noviembre de 2026 – COMPLEMENTO"
    assert leer(nuevo.pdf).startswith(b"%PDF-")
    assert leer(nuevo.pdf) != PDF_ORIGINAL
    # No folio is consumed (R3, R4).
    assert ContadorFolios.objects.get(administradora=alfa).ultimo_folio == 7


def test_the_previous_version_is_archived_as_it_was(client, ana, recibo):
    client.force_login(ana)
    corregir(client, recibo, mantenimiento="2000", nombre_condomino="Otra Persona")

    version = VersionRecibo.objects.get()
    assert (version.recibo_id, version.numero) == (recibo.pk, 1)
    for campo in VersionRecibo.CAMPOS_COPIADOS:
        assert getattr(version, campo) == getattr(recibo, campo), campo
    assert leer(version.pdf) == PDF_ORIGINAL
    assert version.motivo == "Monto mal capturado"
    assert version.corregido_por == ana


def test_several_corrections_keep_every_version(client, ana, recibo, settings):
    client.force_login(ana)
    corregir(client, recibo, mantenimiento="2000", motivo="Primer motivo")
    corregir(client, recibo, mantenimiento="1900", motivo="Segundo motivo")

    recibo.refresh_from_db()
    assert recibo.version == 3
    assert recibo.total == Decimal(2200)
    versiones = VersionRecibo.objects.order_by("numero")
    assert [(v.numero, v.total) for v in versiones] == [(1, 2500), (2, 2300)]
    assert len(pdfs(settings)) == 3


def test_a_separate_special_fee_receipt(client, ana, separado):
    client.force_login(ana)
    campos = client.get(url(separado)).context["form"].fields
    assert "mantenimiento" not in campos
    assert "moratorio" not in campos

    corregir(client, separado, extraordinaria="3000", parcialidad="3 / 5")

    separado.refresh_from_db()
    assert separado.total == Decimal(3000)
    assert separado.mes_texto == "CUOTA EXTRAORDINARIA 3/5"


def test_an_old_receipt_of_several_months_keeps_them(client, ana, unidad):
    meses = [datetime.date(2026, 10, 1), datetime.date(2026, 11, 1)]
    viejo = crear_recibo(unidad, ana, meses=meses)
    client.force_login(ana)
    assert "mes" not in client.get(url(viejo)).context["form"].fields

    assert corregir(client, viejo, mantenimiento="2000").status_code == 302

    viejo.refresh_from_db()
    assert viejo.meses == meses


# --- What is refused --------------------------------------------------------


@pytest.mark.parametrize(
    "cambios",
    [
        {},
        {"mantenimiento": "2000", "motivo": "   "},
        {"mantenimiento": "0", "extraordinaria": "0"},
        {"mantenimiento": "-1"},
        {"mantenimiento": ""},
        {"mes": "diciembre"},
        {"nombre_condomino": " "},
        {"mantenimiento": "2000", "version": ""},
    ],
)
def test_invalid_corrections_change_nothing(client, ana, recibo, settings, cambios):
    client.force_login(ana)
    respuesta = corregir(client, recibo, **cambios)

    assert respuesta.status_code == 400
    assert respuesta.context["form"].errors
    recibo.refresh_from_db()
    assert recibo.version == 1
    assert not VersionRecibo.objects.exists()
    assert len(pdfs(settings)) == 1


@pytest.mark.parametrize("parcialidad", ["", "0/5", "6/5", "2", "2/5/6", "dos/5"])
def test_a_wrong_installment_is_an_error(client, ana, separado, parcialidad):
    client.force_login(ana)
    respuesta = corregir(client, separado, parcialidad=parcialidad)
    assert "parcialidad" in respuesta.context["form"].errors


def test_folio_unit_and_address_sent_by_hand_are_ignored(client, ana, recibo):
    client.force_login(ana)
    corregir(client, recibo, mantenimiento="2000", folio="99", depto="1", domicilio="X")

    recibo.refresh_from_db()
    assert (recibo.folio, recibo.depto, recibo.domicilio) == (7, "404", "Calle 1")
    with pytest.raises(ValueError, match="folio"):
        corregir_recibo(recibo, ana, {"folio": 99}, "motivo", recibo.version)


def test_an_outdated_form_does_not_overwrite(client, ana, recibo):
    client.force_login(ana)
    corregir(client, recibo, mantenimiento="2000")

    respuesta = corregir(client, recibo, mantenimiento="1000", version="1")

    assert respuesta.status_code == 302
    contenido = client.get(respuesta.url).content.decode()
    assert "Otra persona corrigió el recibo 7" in contenido
    recibo.refresh_from_db()
    assert recibo.version == 2
    assert recibo.mantenimiento == Decimal(2000)


@pytest.mark.parametrize("falla", ["generar_pdf", "guardar"])
def test_a_failure_leaves_everything_as_it_was(
    ana, recibo, settings, monkeypatch, falla
):
    def romper(*args, **kwargs):
        raise RuntimeError("fallo inventado")

    if falla == "generar_pdf":
        monkeypatch.setattr(correccion, "generar_pdf", romper)
    else:
        # After the new PDF was written: its file must go away too.
        monkeypatch.setattr(Recibo, "save", romper)

    with pytest.raises(RuntimeError):
        corregir_recibo(recibo, ana, {"mantenimiento": Decimal(1)}, "motivo", 1)

    recibo.refresh_from_db()
    assert (recibo.version, recibo.total) == (1, Decimal(2500))
    assert not VersionRecibo.objects.exists()
    assert leer(recibo.pdf) == PDF_ORIGINAL
    assert len(pdfs(settings)) == 1


@pytest.mark.django_db(transaction=True)
def test_two_corrections_at_the_same_time_only_one_wins(ana, recibo, settings):
    def intentar(monto):
        try:
            corregir_recibo(recibo, ana, {"mantenimiento": Decimal(monto)}, "m", 1)
            return "ok"
        except VersionDesactualizada:
            return "tarde"
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=4) as grupo:
        resultados = list(grupo.map(intentar, (1000, 1100, 1200, 1300)))

    assert sorted(resultados) == ["ok", "tarde", "tarde", "tarde"]
    recibo.refresh_from_db()
    assert recibo.version == 2
    assert VersionRecibo.objects.count() == 1
    assert len(pdfs(settings)) == 2


def test_same_values_are_not_a_correction(ana, recibo):
    with pytest.raises(SinCambios):
        corregir_recibo(recibo, ana, {"mantenimiento": Decimal(2200)}, "motivo", 1)


def test_a_receipt_with_versions_cannot_be_deleted(client, ana, recibo):
    client.force_login(ana)
    corregir(client, recibo, mantenimiento="2000")
    with pytest.raises(ProtectedError):
        recibo.delete()


# --- Who gets in ------------------------------------------------------------


def test_another_administradora_finds_nothing(client, ana, ajena, recibo):
    client.force_login(ana)
    corregir(client, recibo, mantenimiento="2000")
    client.force_login(ajena)

    assert client.get(url(recibo)).status_code == 404
    assert client.post(url(recibo), {"mantenimiento": "1"}).status_code == 404
    assert client.get(url_version(recibo, 1)).status_code == 404


def test_without_session_everything_asks_for_login(client, recibo):
    for direccion in (url(recibo), url_version(recibo, 1)):
        respuesta = client.get(direccion)
        assert respuesta.status_code == 302
        assert respuesta.url.startswith(reverse("login"))


# --- What the rest of the app shows -----------------------------------------


def test_the_private_link_opens_the_corrected_pdf(client, ana, recibo):
    client.force_login(ana)
    corregir(client, recibo, mantenimiento="2000")
    client.logout()

    publico = b"".join(client.get(recibo.ruta_descarga()).streaming_content)

    recibo.refresh_from_db()
    assert publico == leer(recibo.pdf)
    assert publico != PDF_ORIGINAL


def test_the_staff_sees_the_history_and_opens_the_old_pdf(client, ana, recibo):
    client.force_login(ana)
    ficha = reverse("validacion:detalle", args=[recibo.comprobante_id])
    assert "Versiones anteriores" not in client.get(ficha).content.decode()

    corregir(client, recibo, mantenimiento="2000", motivo="Motivo <inventado>")

    contenido = client.get(ficha).content.decode()
    assert "Versiones anteriores" in contenido
    assert "corregida por Ana Prueba" in contenido
    assert "Motivo &lt;inventado&gt;" in contenido
    assert url_version(recibo, 1) in contenido
    respuesta = client.get(url_version(recibo, 1))
    assert b"".join(respuesta.streaming_content) == PDF_ORIGINAL
    assert "no-store" in respuesta["Cache-Control"]
    # The version in force is not in the archive.
    assert client.get(url_version(recibo, 2)).status_code == 404


def test_the_unit_page_marks_the_corrected_receipt(client, ana, unidad, recibo):
    client.force_login(ana)
    ficha = reverse("condominios:unidad_detalle", args=[unidad.pk])
    assert "Corregido" not in client.get(ficha).content.decode()
    corregir(client, recibo, mantenimiento="2000")
    assert "Corregido" in client.get(ficha).content.decode()


def test_the_excel_has_one_row_with_the_corrected_data(client, ana, recibo):
    client.force_login(ana)
    corregir(client, recibo, mantenimiento="2000")

    respuesta = client.get(
        reverse("exportar_recibos"),
        {"periodo": "rango", "desde": "2026-12-01", "hasta": "2026-12-31"},
    )

    filas = list(load_workbook(BytesIO(respuesta.content)).active.values)[1:]
    assert len(filas) == 1
    assert (filas[0][1], filas[0][8]) == (7, 2300)


def test_it_has_to_be_sent_again_and_the_message_says_so(client, ana, recibo):
    client.force_login(ana)
    enviar = reverse("validacion:recibo_whatsapp", args=[recibo.pk])
    ficha = reverse("validacion:detalle", args=[recibo.comprobante_id])
    primero = parse_qs(urlsplit(client.post(enviar).url).query)["text"][0]
    assert "corregido" not in primero

    corregir(client, recibo, mantenimiento="2000")

    recibo.refresh_from_db()
    assert recibo.estado_envio == Recibo.EstadoEnvio.PENDIENTE
    assert recibo.envios.count() == 1
    assert "pendiente desde la corrección" in client.get(ficha).content.decode()

    segundo = parse_qs(urlsplit(client.post(enviar).url).query)["text"][0]
    assert "Le enviamos corregido su recibo" in segundo
    assert "Sustituye al recibo anterior con el mismo folio." in segundo
    assert "$2,300.00" in segundo
    recibo.refresh_from_db()
    assert recibo.estado_envio == Recibo.EstadoEnvio.ENVIADO


def test_sending_the_old_version_does_not_mark_the_new_one(ana, recibo):
    # The receipt is corrected while somebody else is sending it.
    corregir_recibo(recibo, ana, {"mantenimiento": Decimal(2000)}, "motivo", 1)

    whatsapp.registrar_envio(recibo, ana, "5215512345678")

    recibo.refresh_from_db()
    assert recibo.estado_envio == Recibo.EstadoEnvio.PENDIENTE


def test_the_correction_date_is_today(ana, recibo):
    corregir_recibo(recibo, ana, {"nota": "X"}, "motivo", 1)
    version = VersionRecibo.objects.get()
    assert timezone.now() - version.fecha_correccion < datetime.timedelta(minutes=1)
