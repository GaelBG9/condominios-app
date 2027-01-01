"""Tests for issuing the receipt when a proof is validated (task 1.11, H3).

Criteria: CA16 (a special fee on its own receipt gets its own folio), CA17
(the fields of the PDF are where the current receipt has them), CA18 (later
changes never modify an issued receipt), plus the transaction of the note of
1.11: if anything fails, no folio is lost and no receipt is left without
its proof validated. All names, addresses and files are invented test data.
"""

import datetime
import io
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from app.administradoras.models import Administradora, Usuario
from app.cobranza import emision
from app.cobranza.models import Comprobante, ContadorFolios, Recibo
from app.cobranza.periodo import meses_alrededor, meses_seguidos, periodo_texto
from app.cobranza.recibo_pdf import disposicion, generar_pdf
from app.condominios.models import (
    Condominio,
    Condomino,
    CuotaExtraordinaria,
    CuotaUnidad,
    Unidad,
)

pytestmark = pytest.mark.django_db

JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"0" * 100
HOY = timezone.localdate()
PRIMER_DIA_DEL_MES = HOY.replace(day=1)


@pytest.fixture(autouse=True)
def media_temporal(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def alfa():
    return Administradora.objects.create(
        nombre="Administradora Alfa", firmante="Persona Firmante Inventada"
    )


@pytest.fixture
def ana(alfa):
    return Usuario.objects.create_user(username="ana", administradora=alfa)


def crear_comprobante(client, administradora, nombre, cuota, **opciones):
    condominio = Condominio.objects.create(
        administradora=administradora,
        nombre=nombre,
        domicilio=f"Calle Inventada {len(nombre)}",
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
def sencillo(client, alfa):
    """Only maintenance, 10 % of late fee if paid late."""
    return crear_comprobante(
        client,
        alfa,
        "Condominio Sencillo",
        "4150",
        recargo_mes=Decimal(10),
        recargo_mes_tipo="porcentaje",
        permite_varios_meses=True,
        permite_anual=True,
    )


@pytest.fixture
def con_separada(client, alfa):
    """300 added to the fee and 3,100 on a separate receipt (like CA8)."""
    comprobante = crear_comprobante(client, alfa, "Condominio Separada", "2200")
    extraordinaria(
        comprobante, "300", CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL, "Sumada inv."
    )
    extraordinaria(
        comprobante, "3100", CuotaExtraordinaria.Modo.RECIBO_SEPARADO, "Separada inv."
    )
    return comprobante


def detalle(client, comprobante):
    return client.get(reverse("validacion:detalle", args=[comprobante.pk]))


def validar(client, comprobante, **cambios):
    """Posts the pre-filled form, with some fields changed, to "Validar"."""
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
    return client.post(reverse("validacion:validar", args=[comprobante.pk]), datos)


def ultimo_folio(administradora):
    contador = ContadorFolios.objects.filter(administradora=administradora).first()
    return contador.ultimo_folio if contador else 0


# --- Months as the receipt writes them -------------------------------------


def test_one_month_is_written_with_its_year():
    assert periodo_texto([datetime.date(2026, 12, 1)]) == "Diciembre de 2026"


def test_several_months_of_one_year():
    meses = meses_seguidos(datetime.date(2026, 10, 1), 3)
    assert periodo_texto(meses) == "Octubre a Diciembre de 2026"


def test_several_months_across_two_years():
    meses = meses_seguidos(datetime.date(2026, 11, 1), 3)
    assert meses[-1] == datetime.date(2027, 1, 1)
    assert periodo_texto(meses) == "Noviembre de 2026 a Enero de 2027"


@pytest.mark.parametrize(
    ("fecha", "esperados"),
    [
        (datetime.date(2027, 1, 31), ["2026-12", "2027-01", "2027-02"]),
        (datetime.date(2026, 12, 1), ["2026-11", "2026-12", "2027-01"]),
        (datetime.date(2026, 6, 15), ["2026-05", "2026-06", "2026-07"]),
    ],
)
def test_months_around_a_date_cross_years(fecha, esperados):
    # Used by the month list of the public upload page (task 1B.1).
    meses = meses_alrededor(fecha, 1, 1)
    assert [f"{mes:%Y-%m}" for mes in meses] == esperados


# --- Validating issues the receipt -----------------------------------------


def test_validating_issues_one_receipt_and_validates_the_proof(
    client, ana, alfa, sencillo
):
    client.force_login(ana)
    respuesta = validar(client, sencillo)

    assert respuesta.status_code == 302
    sencillo.refresh_from_db()
    assert sencillo.estado == Comprobante.Estado.VALIDADO
    assert sencillo.revisado_por == ana
    recibo = Recibo.objects.get()
    assert recibo.folio == 1
    assert recibo.administradora == alfa
    assert recibo.tipo == Recibo.Tipo.MANTENIMIENTO
    assert recibo.emitido_por == ana
    assert recibo.nombre_condomino == "Persona Inventada"
    assert recibo.domicilio == sencillo.unidad.condominio.domicilio
    assert recibo.depto == "404"
    assert recibo.total == Decimal("4150.00")
    assert recibo.total_en_letra == "CUATRO MIL CIENTO CINCUENTA PESOS 00/100 M.N."
    assert recibo.meses == [PRIMER_DIA_DEL_MES]
    assert recibo.estado_envio == Recibo.EstadoEnvio.PENDIENTE
    with recibo.pdf.open("rb") as pdf:
        assert pdf.read(5) == b"%PDF-"


def test_the_next_receipt_follows_the_last_folio(client, ana, alfa, sencillo):
    """CA12: after 14725 comes 14726."""
    ContadorFolios.objects.create(administradora=alfa, ultimo_folio=14725)
    client.force_login(ana)
    validar(client, sencillo)
    assert Recibo.objects.get().folio == 14726


def test_a_special_fee_on_its_own_receipt_gets_its_own_folio(client, ana, con_separada):
    """CA16: maintenance + separate special fee = two receipts, two folios."""
    client.force_login(ana)
    respuesta = validar(client, con_separada)

    assert respuesta.status_code == 302
    mantenimiento, separado = Recibo.objects.order_by("folio")
    assert (mantenimiento.folio, separado.folio) == (1, 2)
    assert mantenimiento.tipo == Recibo.Tipo.MANTENIMIENTO
    assert mantenimiento.mantenimiento == Decimal("2200.00")
    assert mantenimiento.extraordinaria == Decimal("300.00")
    assert mantenimiento.total == Decimal("2500.00")
    assert separado.tipo == Recibo.Tipo.EXTRAORDINARIA
    assert separado.cuota_extraordinaria.descripcion == "Separada inv."
    assert separado.mantenimiento == 0
    assert separado.extraordinaria == Decimal("3100.00")
    assert separado.total == Decimal("3100.00")
    assert separado.total_en_letra == "TRES MIL CIEN PESOS 00/100 M.N."
    assert separado.mes_texto == "CUOTA EXTRAORDINARIA 1/5"
    assert separado.pdf.name != mantenimiento.pdf.name


def test_only_the_separate_special_fee_issues_only_its_receipt(
    client, ana, alfa, con_separada
):
    """Maintenance 0 and the separate fee only: one receipt, no $0 receipt."""
    client.force_login(ana)
    pk_sumada = con_separada.unidad.condominio.cuotas_extraordinarias.get(
        descripcion="Sumada inv."
    ).pk
    validar(
        client, con_separada, mantenimiento="0", **{f"extraordinaria_{pk_sumada}": None}
    )

    recibo = Recibo.objects.get()
    assert recibo.tipo == Recibo.Tipo.EXTRAORDINARIA
    assert recibo.folio == 1
    assert ultimo_folio(alfa) == 1


def test_all_amounts_at_zero_issue_nothing(client, ana, alfa, sencillo):
    client.force_login(ana)
    respuesta = validar(client, sencillo, mantenimiento="0")

    assert respuesta.status_code == 400
    assert "no hay ningún recibo que emitir" in respuesta.content.decode()
    assert not Recibo.objects.exists()
    assert ultimo_folio(alfa) == 0
    sencillo.refresh_from_db()
    assert sencillo.estado == Comprobante.Estado.PENDIENTE


def test_late_fee_and_note_go_on_the_receipt(client, ana, sencillo):
    client.force_login(ana)
    validar(client, sencillo, puntualidad="recargo_mes", nota="COMPLEMENTO")

    recibo = Recibo.objects.get()
    assert recibo.moratorio == Decimal("415.00")
    assert recibo.total == Decimal("4565.00")
    assert recibo.mes_texto.endswith("– COMPLEMENTO")


def test_staff_can_correct_the_declared_month(client, ana, sencillo):
    # Task 1B.1: the form starts at the declared month, but what the staff
    # leaves in the field is what goes on the receipt.
    client.force_login(ana)
    assert sencillo.mes_declarado == PRIMER_DIA_DEL_MES

    validar(client, sencillo, mes="2026-09")

    recibo = Recibo.objects.get()
    assert recibo.meses == [datetime.date(2026, 9, 1)]
    sencillo.refresh_from_db()
    # The owner's answer is kept as it was.
    assert sencillo.mes_declarado == PRIMER_DIA_DEL_MES


def test_several_months_are_stored_as_a_list(client, ana, sencillo):
    client.force_login(ana)
    validar(client, sencillo, mes="2026-10", num_meses="3", mantenimiento="12450")

    recibo = Recibo.objects.get()
    assert recibo.meses == meses_seguidos(datetime.date(2026, 10, 1), 3)
    assert recibo.mes_texto == "Octubre a Diciembre de 2026"


def test_annual_covers_twelve_months(client, ana, sencillo):
    client.force_login(ana)
    validar(client, sencillo, mes="2027-01", anual="on", mantenimiento="49800")
    assert Recibo.objects.get().mes_texto == "Enero a Diciembre de 2027"


def test_a_special_fee_without_installment_in_that_month_is_an_error(
    client, ana, con_separada
):
    client.force_login(ana)
    antes = PRIMER_DIA_DEL_MES - datetime.timedelta(days=1)
    respuesta = validar(client, con_separada, mes=f"{antes:%Y-%m}")

    assert respuesta.status_code == 400
    assert "no tiene parcialidad" in respuesta.content.decode()
    assert not Recibo.objects.exists()


def test_a_wrong_month_is_an_error(client, ana, sencillo):
    client.force_login(ana)
    respuesta = validar(client, sencillo, mes="diciembre")
    assert respuesta.status_code == 400
    assert not Recibo.objects.exists()


# --- Once, and only by its own administradora ------------------------------


def test_validating_twice_issues_the_receipts_only_once(client, ana, alfa, sencillo):
    client.force_login(ana)
    form = detalle(client, sencillo).context["form_validar"]
    datos = {c.name: str(c.value()) for c in form if c.value() not in (None, False)}
    url = reverse("validacion:validar", args=[sencillo.pk])

    client.post(url, datos)
    respuesta = client.post(url, datos, follow=True)

    assert Recibo.objects.count() == 1
    assert ultimo_folio(alfa) == 1
    assert "ya no está pendiente" in respuesta.content.decode()


def test_a_rejected_proof_cannot_be_validated(client, ana, sencillo):
    client.force_login(ana)
    form_datos = {
        c.name: str(c.value())
        for c in detalle(client, sencillo).context["form_validar"]
        if c.value() not in (None, False)
    }
    sencillo.rechazar(ana, "No se lee")
    client.post(reverse("validacion:validar", args=[sencillo.pk]), form_datos)
    assert not Recibo.objects.exists()


def test_another_administradora_cannot_validate_nor_see_the_pdf(client, ana, sencillo):
    beta = Administradora.objects.create(nombre="Administradora Beta")
    beto = Usuario.objects.create_user(username="beto", administradora=beta)
    client.force_login(ana)
    validar(client, sencillo)
    recibo = Recibo.objects.get()

    client.force_login(beto)
    assert (
        client.post(reverse("validacion:validar", args=[sencillo.pk])).status_code
        == 404
    )
    assert (
        client.get(reverse("validacion:recibo_pdf", args=[recibo.pk])).status_code
        == 404
    )


def test_staff_can_open_the_pdf_from_the_proof_page(client, ana, sencillo):
    client.force_login(ana)
    respuesta = validar(client, sencillo, follow=None)
    pagina = client.get(respuesta.url).content.decode()
    recibo = Recibo.objects.get()
    url_pdf = reverse("validacion:recibo_pdf", args=[recibo.pk])

    assert url_pdf in pagina
    assert "Folio 1" in pagina
    pdf = client.get(url_pdf)
    assert pdf.status_code == 200
    assert pdf["Content-Type"] == "application/pdf"
    assert "no-store" in pdf["Cache-Control"]
    assert b"".join(pdf.streaming_content).startswith(b"%PDF-")


# --- All or nothing (note of 1.11) -----------------------------------------


def test_a_failure_loses_no_folio_and_leaves_no_file(
    client, ana, alfa, con_separada, monkeypatch, settings
):
    """The second PDF fails: nothing is saved and the folios go back."""
    llamadas = []
    original = emision.generar_pdf

    def falla_la_segunda(recibo):
        llamadas.append(recibo)
        if len(llamadas) == 2:
            raise RuntimeError("fallo de prueba")
        return original(recibo)

    monkeypatch.setattr(emision, "generar_pdf", falla_la_segunda)
    client.force_login(ana)
    client.raise_request_exception = True
    with pytest.raises(RuntimeError):
        validar(client, con_separada)

    assert not Recibo.objects.exists()
    assert ultimo_folio(alfa) == 0
    con_separada.refresh_from_db()
    assert con_separada.estado == Comprobante.Estado.PENDIENTE
    carpeta = settings.MEDIA_ROOT / "recibos"
    assert not carpeta.exists() or not any(carpeta.rglob("*.pdf"))


# --- CA18: an issued receipt never changes ----------------------------------


def test_changing_the_fee_or_the_owner_does_not_change_an_issued_receipt(
    client, ana, sencillo
):
    client.force_login(ana)
    validar(client, sencillo)
    recibo = Recibo.objects.get()
    with recibo.pdf.open("rb") as archivo:
        pdf_antes = archivo.read()

    unidad = sencillo.unidad
    CuotaUnidad.objects.create(unidad=unidad, monto=Decimal(9999), vigente_desde=HOY)
    unidad.condominos.update(fecha_fin=HOY - datetime.timedelta(days=1))
    Condomino.objects.create(unidad=unidad, nombre="Otra Persona", fecha_inicio=HOY)
    condominio = unidad.condominio
    condominio.domicilio = "Otra Calle 2"
    condominio.save()

    recibo.refresh_from_db()
    assert recibo.mantenimiento == Decimal("4150.00")
    assert recibo.nombre_condomino == "Persona Inventada"
    assert recibo.domicilio != "Otra Calle 2"
    with recibo.pdf.open("rb") as archivo:
        assert archivo.read() == pdf_antes


# --- CA17: the PDF has the fields of the current receipt, in place ----------


def recibo_de_prueba(administradora, **cambios):
    datos = {
        "administradora": administradora,
        "tipo": Recibo.Tipo.MANTENIMIENTO,
        "folio": 14726,
        "fecha_emision": timezone.make_aware(datetime.datetime(2026, 12, 10, 12)),
        "nombre_condomino": "NOMBRE INVENTADO",
        "nombre_condominio": "Condominio Inventado",
        "domicilio": "CALLE INVENTADA 123",
        "depto": "PHC",
        "mantenimiento": Decimal(4150),
        "extraordinaria": Decimal(0),
        "moratorio": Decimal(0),
        "total": Decimal(4150),
        "total_en_letra": "CUATRO MIL CIENTO CINCUENTA PESOS 00/100 M.N.",
        "meses": [datetime.date(2026, 12, 1)],
    }
    datos.update(cambios)
    return Recibo(**datos)


def test_every_field_of_the_current_receipt_is_on_the_pdf(alfa):
    capas = disposicion(recibo_de_prueba(alfa))
    textos = {t.nombre: t.texto for t in capas.textos}

    assert textos["fecha"] == "Diciembre de 2026"
    assert textos["folio"] == "14726"
    assert textos["importe"] == "$4,150.00"
    assert textos["condomino"] == "NOMBRE INVENTADO"
    assert textos["condominio"] == "CALLE INVENTADA 123"
    assert textos["depto"] == "PHC"
    assert textos["mantenimiento"] == "$4,150.00"
    assert textos["mes"] == "Diciembre de 2026"
    assert textos["extraordinaria"] == "$ -"
    assert textos["moratorio"] == "$ -"
    assert textos["total_en_letra"] == "CUATRO MIL CIENTO CINCUENTA PESOS 00/100 M.N."
    assert textos["firmante"] == "Persona Firmante Inventada"
    assert textos["puesto_firmante"] == "Administración"
    assert "no exime de obligaciones" in textos["leyenda"]


def test_the_fields_keep_the_positions_of_the_current_receipt(alfa):
    """Measured on the Word template, in mm from the top left corner.

    If one of these changes, compare the new PDF with the current receipt
    before updating the test.
    """
    capas = disposicion(recibo_de_prueba(alfa))
    posiciones = {
        "folio": (156, 30.7),
        "importe": (156, 37.5),
        "condomino": (63.8, 48.5),
        "condominio": (63.8, 55.1),
        "depto": (168.5, 55.1),
        "mantenimiento": (67.5, 70.8),
        "mes": (146, 70.8),
        "extraordinaria": (67.5, 80.3),
        "moratorio": (67.5, 90.0),
        "total_en_letra": (67.5, 99.7),
    }
    for nombre, (x, y) in posiciones.items():
        texto = capas.texto(nombre)
        assert (texto.x, texto.y) == (x, y), nombre
    assert capas.texto("folio").negrita


def test_the_separate_receipt_shows_its_installment(alfa):
    recibo = recibo_de_prueba(
        alfa,
        tipo=Recibo.Tipo.EXTRAORDINARIA,
        mantenimiento=Decimal(0),
        extraordinaria=Decimal(3100),
        total=Decimal(3100),
        parcialidad="2/5",
    )
    textos = {t.nombre: t.texto for t in disposicion(recibo).textos}
    assert textos["mes"] == "CUOTA EXTRAORDINARIA 2/5"
    assert textos["mantenimiento"] == "$ -"
    assert textos["extraordinaria"] == "$3,100.00"


def test_without_signer_nor_images_they_are_left_out():
    sin_datos = Administradora(nombre="Sin datos", puesto_firmante="")
    capas = disposicion(recibo_de_prueba(sin_datos))
    nombres = {t.nombre for t in capas.textos}
    assert "firmante" not in nombres
    assert "puesto_firmante" not in nombres
    assert capas.imagenes == ()


def png_de_prueba(color=(200, 30, 30)):
    salida = io.BytesIO()
    Image.new("RGB", (40, 10), color).save(salida, format="PNG")
    return SimpleUploadedFile("imagen.png", salida.getvalue())


def test_the_pdf_includes_logo_and_signature(alfa):
    alfa.logo = png_de_prueba()
    # A different image: fpdf2 stores two identical images only once.
    alfa.firma = png_de_prueba(color=(30, 30, 200))
    alfa.full_clean()
    alfa.save()

    capas = disposicion(recibo_de_prueba(alfa))
    assert {i.nombre for i in capas.imagenes} == {"logo", "firma"}
    pdf = generar_pdf(recibo_de_prueba(alfa))
    assert pdf.startswith(b"%PDF-")
    assert pdf.count(b"/Subtype /Image") == 2


def test_a_very_long_name_still_produces_the_pdf(alfa):
    recibo = recibo_de_prueba(alfa, nombre_condomino="NOMBRE MUY LARGO " * 12)
    assert generar_pdf(recibo).startswith(b"%PDF-")


def test_only_png_or_jpg_are_accepted_as_logo(alfa):
    from django.core.exceptions import ValidationError

    alfa.logo = SimpleUploadedFile("logo.png", b"no es una imagen")
    with pytest.raises(ValidationError):
        alfa.full_clean()
