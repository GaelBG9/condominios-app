"""Tests for the owner's private link to a receipt PDF (task 1.12, R20).

Criterion CA21: the link opens the right receipt, and changing one character
of the link gives access to no other receipt. All names and files are
invented test data; the "PDF" files are tiny fakes, the view only sends them.
"""

import datetime
from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse

from app.administradoras.models import Administradora, Usuario
from app.cobranza.models import Comprobante, Recibo
from app.condominios.models import Condominio, Unidad

pytestmark = pytest.mark.django_db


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
def unidad(alfa):
    condominio = Condominio.objects.create(
        administradora=alfa, nombre="Condominio Inventado", domicilio="Calle 1"
    )
    return Unidad.objects.create(condominio=condominio, identificador="404")


def crear_recibo(unidad, usuario, folio, contenido):
    comprobante = Comprobante.objects.create(
        unidad=unidad,
        archivo=ContentFile(b"\xff\xd8\xff", name="c.jpg"),
        huella=f"{folio:064d}",
    )
    return Recibo.objects.create(
        administradora=unidad.condominio.administradora,
        comprobante=comprobante,
        unidad=unidad,
        tipo=Recibo.Tipo.MANTENIMIENTO,
        folio=folio,
        emitido_por=usuario,
        nombre_condomino="Persona Inventada",
        nombre_condominio="Condominio Inventado",
        domicilio="Calle 1",
        depto="404",
        mantenimiento=Decimal(100),
        extraordinaria=Decimal(0),
        moratorio=Decimal(0),
        total=Decimal(100),
        total_en_letra="CIEN PESOS 00/100 M.N.",
        meses=[datetime.date(2026, 12, 1)],
        pdf=ContentFile(contenido, name="r.pdf"),
    )


@pytest.fixture
def recibo(unidad, ana):
    return crear_recibo(unidad, ana, 1, b"%PDF-1.4 recibo uno")


@pytest.fixture
def otro_recibo(unidad, ana):
    return crear_recibo(unidad, ana, 2, b"%PDF-1.4 recibo dos")


def contenido(respuesta):
    return b"".join(respuesta.streaming_content)


def cambiar_un_caracter(codigo, posicion):
    nuevo = "B" if codigo[posicion] == "A" else "A"
    return codigo[:posicion] + nuevo + codigo[posicion + 1 :]


# --- The code -----------------------------------------------------------


def test_each_receipt_gets_its_own_long_random_code(recibo, otro_recibo):
    assert len(recibo.codigo_descarga) == 43  # 32 random bytes
    assert recibo.codigo_descarga != otro_recibo.codigo_descarga


def test_the_link_uses_the_code_not_the_id_nor_the_file(recibo):
    ruta = recibo.ruta_descarga()

    assert ruta == f"/recibo/{recibo.codigo_descarga}/"
    assert str(recibo.pk) not in ruta.replace(recibo.codigo_descarga, "")
    assert recibo.pdf.name not in ruta


# --- CA21: the link opens the right receipt, without login ---------------


def test_the_link_opens_its_own_pdf_without_login(client, recibo, otro_recibo):
    respuesta = client.get(recibo.ruta_descarga())

    assert respuesta.status_code == 200
    assert respuesta["Content-Type"] == "application/pdf"
    assert contenido(respuesta) == b"%PDF-1.4 recibo uno"
    assert respuesta["Content-Disposition"].startswith("inline")
    assert 'filename="recibo-1.pdf"' in respuesta["Content-Disposition"]


def test_the_response_is_not_cached_indexed_nor_leaked(client, recibo):
    respuesta = client.get(recibo.ruta_descarga())

    assert "no-store" in respuesta["Cache-Control"]
    assert "private" in respuesta["Cache-Control"]
    assert "noindex" in respuesta["X-Robots-Tag"]
    assert respuesta["Referrer-Policy"] == "no-referrer"


# --- CA21: a changed link opens no receipt -------------------------------


@pytest.mark.parametrize("posicion", [0, 21, -1])
def test_changing_one_character_opens_no_receipt(client, recibo, otro_recibo, posicion):
    codigo = cambiar_un_caracter(recibo.codigo_descarga, posicion)
    respuesta = client.get(reverse("recibo_descarga", args=[codigo]))

    assert respuesta.status_code == 404
    assert respuesta["Content-Type"].startswith("text/html")
    assert "No encontramos este recibo" in respuesta.content.decode()


@pytest.mark.parametrize(
    "codigo",
    [
        lambda r: r.codigo_descarga[:-1],  # one character missing
        lambda r: r.codigo_descarga + "x",  # one character more
        lambda r: r.codigo_descarga.upper(),  # other case
        lambda r: str(r.pk),  # the id
        lambda r: str(r.folio),  # the folio
    ],
)
def test_other_guesses_open_no_receipt(client, recibo, codigo):
    respuesta = client.get(reverse("recibo_descarga", args=[codigo(recibo)]))

    assert respuesta.status_code == 404


def test_the_not_found_page_shows_no_receipt_data(client, recibo):
    respuesta = client.get(reverse("recibo_descarga", args=["no-existe"]))
    pagina = respuesta.content.decode()

    assert respuesta.status_code == 404
    for dato in ("Persona Inventada", "Condominio Inventado", "CIEN PESOS", "recibo-1"):
        assert dato not in pagina


def test_a_missing_pdf_file_gives_the_same_not_found_page(client, recibo):
    recibo.pdf.delete(save=False)

    respuesta = client.get(recibo.ruta_descarga())

    assert respuesta.status_code == 404
    assert "No encontramos este recibo" in respuesta.content.decode()


# --- The link keeps working (decision of 1.12) ---------------------------


def test_the_link_still_works_after_the_condominio_is_deactivated(
    client, recibo, unidad
):
    unidad.condominio.fecha_baja = datetime.date(2026, 12, 1)
    unidad.condominio.save()
    unidad.activa = False
    unidad.save()

    assert client.get(recibo.ruta_descarga()).status_code == 200


# --- The staff sees the link to copy it -----------------------------------


def test_the_proof_page_shows_the_full_private_link(client, ana, recibo):
    client.force_login(ana)
    pagina = client.get(
        reverse("validacion:detalle", args=[recibo.comprobante.pk])
    ).content.decode()

    assert f"http://testserver/recibo/{recibo.codigo_descarga}/" in pagina


# --- Migration: receipts issued before 1.12 get distinct codes -----------


@pytest.mark.django_db(transaction=True)
def test_the_migration_gives_each_old_receipt_its_own_code():
    executor = MigrationExecutor(connection)
    antes = [
        ("cobranza", "0004_recibo"),
        ("condominios", "0004_cuota_extraordinaria_creada"),
    ]
    despues = [("cobranza", "0005_recibo_codigo_descarga")]
    executor.migrate(antes)
    apps = executor.loader.project_state(antes).apps

    administradora = apps.get_model("administradoras", "Administradora").objects.create(
        nombre="Administradora Vieja"
    )
    usuario = apps.get_model("administradoras", "Usuario").objects.create(
        username="vieja", administradora=administradora
    )
    condominio = apps.get_model("condominios", "Condominio").objects.create(
        administradora=administradora, nombre="Condominio Viejo", domicilio="Calle 2"
    )
    unidad_vieja = apps.get_model("condominios", "Unidad").objects.create(
        condominio=condominio, identificador="101", codigo_enlace="codigo-de-prueba"
    )
    comprobante = apps.get_model("cobranza", "Comprobante").objects.create(
        unidad=unidad_vieja, archivo="c.jpg", huella="0" * 64
    )
    ReciboViejo = apps.get_model("cobranza", "Recibo")
    for folio in (1, 2, 3):
        ReciboViejo.objects.create(
            administradora=administradora,
            comprobante=comprobante,
            unidad=unidad_vieja,
            tipo="mantenimiento",
            folio=folio,
            emitido_por=usuario,
            nombre_condomino="Persona Vieja",
            nombre_condominio="Condominio Viejo",
            domicilio="Calle 2",
            depto="101",
            mantenimiento=Decimal(1),
            extraordinaria=Decimal(0),
            moratorio=Decimal(0),
            total=Decimal(1),
            total_en_letra="UN PESO 00/100 M.N.",
            meses=[datetime.date(2026, 1, 1)],
            pdf="r.pdf",
        )

    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(despues)
    # Back to the latest state for the next tests.
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())

    codigos = list(Recibo.objects.values_list("codigo_descarga", flat=True))
    assert len(codigos) == 3
    assert len(set(codigos)) == 3
    assert all(len(codigo) == 43 for codigo in codigos)
