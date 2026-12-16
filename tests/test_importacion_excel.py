"""Tests for the initial import from the current Excel (task 1.14, R2).

The Excel is built here with openpyxl, with invented names and amounts: the
client's real file never goes to the tests (CLAUDE.md). Its layout copies
the real one: a log of receipts with FECHA, Nº FOLIO, NOMBRE CONDOMINO,
DEPTO., DOMICILIO, MANTENIMIENTO, CUOTAS EXTRAORDINARIAS, ..., MES.
"""

import datetime
from decimal import Decimal
from io import StringIO

import pytest
from django.core.files.base import ContentFile
from django.core.management import CommandError, call_command
from django.db import transaction
from openpyxl import Workbook

from app.administradoras.models import Administradora, Usuario
from app.cobranza.folios import reservar_folio
from app.cobranza.models import Comprobante, ContadorFolios, Recibo
from app.condominios.importacion import leer_excel
from app.condominios.models import Condominio, Condomino, CuotaUnidad, Unidad

ENCABEZADOS = [
    None,
    "FECHA",
    "Nº FOLIO",
    "NOMBRE CONDOMINO",
    "DEPTO.",
    "DOMICILIO",
    "MANTENIMIENTO",
    "CUOTAS EXTRAORDINARIAS",
    "INTERESES MORATORIOS",
    "TOTAL",
    "MES",
    "TOTAL EN LETRA",
]


def fila(folio, nombre, depto, domicilio, mantenimiento, mes="Diciembre de 2026"):
    """One receipt row; only the columns the import reads matter."""
    return [
        None,
        "Diciembre de 2026",
        folio,
        nombre,
        depto,
        domicilio,
        mantenimiento,
        0,
        0,
        mantenimiento,
        mes,
        "",
    ]


FILAS = [
    fila(500, "Ana Inventada", 101, "Calle Falsa  12", 2000),
    fila(501, "Beto Ficticio", "001", "Calle Falsa 12", 1500),
    # A later receipt of the same unit: new owner name and a new fee.
    fila(510, "Carla Imaginaria", 101.0, " Calle Falsa 12 ", 2100),
    # Duplicated folio, as in the real Excel: it does not change the maximum.
    fila(510, "Dora Supuesta", "PH A", "Torre Ejemplo", 3000),
    # A separate special-fee receipt with the amount in MANTENIMIENTO: it
    # must not become the unit's fee, even if its folio is the highest.
    fila(
        520, "Dora Supuesta", "PH A", "Torre Ejemplo", 9999, "CUOTA EXTRAORDINARIA 2/5"
    ),
    # A unit that only has a special-fee receipt: no fee can be deduced.
    fila(515, "Eva Prueba", "2", "Torre Ejemplo", 0, "CUOTA EXTRAORDINARIA 1/3"),
    # Rows without a unit, without a folio, and an empty row.
    fila(None, "Fede Inventado", None, "Torre Ejemplo", 500),
    [None] * len(ENCABEZADOS),
]


def crear_excel(ruta, filas=FILAS, encabezados=ENCABEZADOS, oculta=None):
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Base de Datos"
    hoja.append(encabezados)
    for valores in filas:
        hoja.append(valores)
    if oculta is not None:
        hoja.row_dimensions[oculta].hidden = True
    libro.create_sheet("Tabla dinamica")
    libro.save(ruta)
    return ruta


@pytest.fixture
def excel(tmp_path):
    # Row 2 (the first receipt) hidden, like the earlier months in the
    # real Excel: it must be read anyway.
    return crear_excel(tmp_path / "recibos.xlsx", oculta=2)


@pytest.fixture
def alfa(db):
    return Administradora.objects.create(nombre="Administradora Alfa")


@pytest.fixture
def beta(db):
    return Administradora.objects.create(nombre="Administradora Beta")


def importar(ruta, *opciones, administradora="Administradora Alfa"):
    salida = StringIO()
    call_command(
        "importar_excel",
        str(ruta),
        "--administradora",
        administradora,
        *opciones,
        stdout=salida,
    )
    return salida.getvalue()


def unidad(condominio, identificador):
    return Unidad.objects.get(
        condominio__nombre=condominio, identificador=identificador
    )


# --- Reading the Excel ---------------------------------------------------


def test_reads_units_grouped_by_address_and_department(excel):
    datos = leer_excel(excel)

    assert [(u.condominio, u.identificador) for u in datos.unidades] == [
        ("Calle Falsa 12", "001"),
        ("Calle Falsa 12", "101"),
        ("Torre Ejemplo", "2"),
        ("Torre Ejemplo", "PH A"),
    ]
    assert datos.ultimo_folio == 520
    assert datos.filas_leidas == 7  # the empty row is not counted
    assert datos.filas_omitidas == [(8, "sin departamento")]


def test_the_most_recent_receipt_gives_the_name_and_the_fee(excel):
    datos = {u.identificador: u for u in leer_excel(excel).unidades}

    assert datos["101"].nombre == "Carla Imaginaria"
    assert datos["101"].cuota == Decimal(2100)
    assert datos["101"].nombres == {"Ana Inventada", "Carla Imaginaria"}


def test_a_special_fee_receipt_never_gives_the_maintenance_fee(excel):
    datos = {u.identificador: u for u in leer_excel(excel).unidades}

    assert datos["PH A"].cuota == Decimal(3000)
    assert datos["2"].cuota is None
    assert datos["2"].nombre == "Eva Prueba"


def test_columns_are_found_by_header_not_by_position(tmp_path):
    orden = [2, 3, 4, 5, 6, 10]  # FOLIO, NOMBRE, DEPTO, DOMICILIO, MANT., MES
    encabezados = [ENCABEZADOS[i] for i in reversed(orden)]
    filas = [[f[i] for i in reversed(orden)] for f in FILAS[:3]]
    ruta = crear_excel(tmp_path / "otro_orden.xlsx", filas, encabezados)

    datos = leer_excel(ruta)

    assert [(u.identificador, u.cuota) for u in datos.unidades] == [
        ("001", Decimal(1500)),
        ("101", Decimal(2100)),
    ]


def test_amounts_written_as_text_are_understood(tmp_path):
    filas = [fila(1, "Ana Inventada", "1", "Calle Falsa 12", "$2,350.50")]
    ruta = crear_excel(tmp_path / "texto.xlsx", filas)

    assert leer_excel(ruta).unidades[0].cuota == Decimal("2350.50")


# --- Saving --------------------------------------------------------------


def test_creates_condominios_units_fees_and_condominos(excel, alfa):
    salida = importar(excel)

    condominios = Condominio.objects.filter(administradora=alfa)
    assert sorted(c.nombre for c in condominios) == ["Calle Falsa 12", "Torre Ejemplo"]
    assert all(c.domicilio == c.nombre for c in condominios)
    assert Unidad.objects.count() == 4

    depto = unidad("Calle Falsa 12", "101")
    cuota = depto.cuotas.get()
    assert cuota.monto == Decimal(2100)
    assert cuota.vigente_desde == datetime.date(2026, 12, 1)
    condomino = depto.condominos.get()
    assert condomino.nombre == "Carla Imaginaria"
    assert condomino.telefono_whatsapp == ""
    assert condomino.fecha_inicio == datetime.date(2026, 12, 1)

    # The unit with only a special-fee receipt has a condomino but no fee.
    sin_cuota = unidad("Torre Ejemplo", "2")
    assert not sin_cuota.cuotas.exists()
    assert sin_cuota.condominos.count() == 1

    assert "Fila 8 omitida: sin departamento." in salida
    assert "Torre Ejemplo – 2: sin mantenimiento" in salida
    assert "Calle Falsa 12 – 101: 2 nombres distintos" in salida
    assert "mantenimientos distintos en el Excel (2000, 2100)" in salida


def test_sets_the_folio_so_the_next_receipt_follows_the_excel(excel, alfa):
    # R2 / CA12: the highest folio of the Excel is the last one used.
    salida = importar(excel)

    assert ContadorFolios.objects.get(administradora=alfa).ultimo_folio == 520
    assert "el siguiente recibo será el 521" in salida
    with transaction.atomic():
        assert reservar_folio(alfa) == 521


def test_the_last_folio_can_be_given_by_hand(excel, alfa):
    # Open question 9: the client may confirm another initial folio.
    importar(excel, "--ultimo-folio", "14725")

    with transaction.atomic():
        assert reservar_folio(alfa) == 14726


def test_sin_folio_leaves_the_counter_alone(excel, alfa):
    ContadorFolios.objects.create(administradora=alfa, ultimo_folio=7)

    salida = importar(excel, "--sin-folio")

    assert ContadorFolios.objects.get(administradora=alfa).ultimo_folio == 7
    assert "Contador de folios: sin cambios." in salida


def test_vigente_desde_can_be_changed(excel, alfa):
    importar(excel, "--vigente-desde", "2026-01-01")

    assert set(CuotaUnidad.objects.values_list("vigente_desde", flat=True)) == {
        datetime.date(2026, 1, 1)
    }
    assert set(Condomino.objects.values_list("fecha_inicio", flat=True)) == {
        datetime.date(2026, 1, 1)
    }


def test_simular_saves_nothing(excel, alfa):
    salida = importar(excel, "--simular")

    assert "SIMULACIÓN: no se guardó nada." in salida
    assert "Unidades creadas: 4" in salida
    assert not Condominio.objects.exists()
    assert not Unidad.objects.exists()
    assert not ContadorFolios.objects.filter(administradora=alfa).exists()


def test_running_it_twice_creates_nothing_new(excel, alfa):
    importar(excel)
    # A fix made by hand after the first import is kept.
    Condomino.objects.filter(nombre="Carla Imaginaria").update(
        telefono_whatsapp="5215500000000"
    )

    salida = importar(excel)

    assert Condominio.objects.count() == 2
    assert Unidad.objects.count() == 4
    assert CuotaUnidad.objects.count() == 3
    assert Condomino.objects.count() == 4
    assert Condomino.objects.get(nombre="Carla Imaginaria").telefono_whatsapp == (
        "5215500000000"
    )
    assert "Unidades creadas: 0" in salida
    assert "Ya existían (sin cambios): 11" in salida  # 4 units, 3 fees, 4 people


def test_only_touches_the_chosen_administradora(excel, alfa, beta):
    Condominio.objects.create(
        administradora=beta, nombre="Calle Falsa 12", domicilio="Calle Falsa 12"
    )

    importar(excel)

    assert Condominio.objects.filter(administradora=alfa).count() == 2
    assert not Unidad.objects.filter(condominio__administradora=beta).exists()
    assert not ContadorFolios.objects.filter(administradora=beta).exists()


def crear_recibo(administradora, folio):
    condominio = Condominio.objects.create(
        administradora=administradora, nombre="Otro Inventado", domicilio="Calle 9"
    )
    depto = Unidad.objects.create(condominio=condominio, identificador="9")
    comprobante = Comprobante.objects.create(
        unidad=depto,
        archivo=ContentFile(b"\xff\xd8\xff", name="c.jpg"),
        huella="0" * 64,
    )
    return Recibo.objects.create(
        administradora=administradora,
        comprobante=comprobante,
        unidad=depto,
        tipo=Recibo.Tipo.MANTENIMIENTO,
        folio=folio,
        emitido_por=Usuario.objects.create_user(
            username="ana", administradora=administradora
        ),
        nombre_condomino="Persona Inventada",
        nombre_condominio="Otro Inventado",
        domicilio="Calle 9",
        depto="9",
        mantenimiento=Decimal(100),
        extraordinaria=Decimal(0),
        moratorio=Decimal(0),
        total=Decimal(100),
        total_en_letra="CIEN PESOS 00/100 M.N.",
        meses=[datetime.date(2026, 12, 1)],
        pdf=ContentFile(b"%PDF-1.4", name="r.pdf"),
    )


def test_never_moves_the_folio_once_receipts_were_issued(
    excel, alfa, settings, tmp_path
):
    settings.MEDIA_ROOT = tmp_path / "media"
    ContadorFolios.objects.create(administradora=alfa, ultimo_folio=600)
    crear_recibo(alfa, 600)

    with pytest.raises(CommandError, match="ya emitió recibos"):
        importar(excel)

    # Nothing of that run was saved: everything is in one transaction.
    assert ContadorFolios.objects.get(administradora=alfa).ultimo_folio == 600
    assert not Condominio.objects.filter(nombre="Torre Ejemplo").exists()
    # With --sin-folio the rest of the import can still be done.
    importar(excel, "--sin-folio")
    assert Condominio.objects.filter(nombre="Torre Ejemplo").exists()


# --- Errors --------------------------------------------------------------


def test_unknown_administradora(excel, alfa):
    with pytest.raises(CommandError, match="No existe la administradora 'Gamma'"):
        importar(excel, administradora="Gamma")


def test_missing_column(tmp_path, alfa):
    encabezados = [h for h in ENCABEZADOS if h != "DEPTO."]
    ruta = crear_excel(tmp_path / "incompleto.xlsx", [], encabezados)

    with pytest.raises(CommandError, match="Faltan columnas.*DEPTO"):
        importar(ruta)


def test_a_file_that_is_not_an_excel(tmp_path, alfa):
    ruta = tmp_path / "foto.xlsx"
    ruta.write_bytes(b"\xff\xd8\xff no es un Excel")

    with pytest.raises(CommandError, match="No se pudo abrir"):
        importar(ruta)


def test_a_missing_file(tmp_path, alfa):
    with pytest.raises(CommandError):
        importar(tmp_path / "no_existe.xlsx")


def test_an_excel_without_folios_needs_one_by_hand(tmp_path, alfa):
    filas = [fila(None, "Ana Inventada", "1", "Calle Falsa 12", 100)]
    ruta = crear_excel(tmp_path / "sin_folios.xlsx", filas)

    with pytest.raises(CommandError, match="--ultimo-folio o --sin-folio"):
        importar(ruta)


def test_a_bad_date(excel, alfa):
    with pytest.raises(CommandError):
        importar(excel, "--vigente-desde", "01/12/2026")
