"""Tests for the export of receipts to Excel (task 1B.12, H8).

Criteria: the file opens with the same columns as the client's Excel and one
row per receipt; the amounts are numbers (not text) and the folios are the
ones of the PDFs; only the user's own Administradora is exported; a month
without receipts gives a file with the headers and no rows.
All names and amounts are invented test data.
"""

import datetime
from decimal import Decimal
from io import BytesIO
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from openpyxl import load_workbook

from app.administradoras.models import Administradora, Usuario
from app.cobranza.exportacion import ENCABEZADOS, FORMATO_MONEDA
from app.cobranza.models import Comprobante, Recibo
from app.condominios.models import Condominio, Unidad

pytestmark = pytest.mark.django_db

URL = reverse("exportar_recibos")
MEXICO = ZoneInfo("America/Mexico_City")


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
def ana_conectada(client, ana):
    client.force_login(ana)
    return client


def crear_unidad(administradora, nombre_condominio, identificador="101"):
    condominio, _ = Condominio.objects.get_or_create(
        administradora=administradora,
        nombre=nombre_condominio,
        defaults={"domicilio": f"{nombre_condominio}, Calle Inventada 1"},
    )
    return Unidad.objects.create(condominio=condominio, identificador=identificador)


_huellas = iter(range(1, 10**6))


def crear_recibo(unidad, folio, fecha, usuario=None, **extra):
    """A receipt issued at noon (Mexico City) of `fecha`, with invented data."""
    administradora = unidad.condominio.administradora
    if usuario is None:
        usuario, _ = Usuario.objects.get_or_create(
            username=f"emisor-{administradora.pk}",
            defaults={"administradora": administradora},
        )
    comprobante = Comprobante.objects.create(
        unidad=unidad,
        archivo="comprobantes/prueba.jpg",
        huella=f"{next(_huellas):064x}",
        entrada=Comprobante.Entrada.ENLACE_DIRECTO,
        estado=Comprobante.Estado.VALIDADO,
    )
    datos = {
        "tipo": Recibo.Tipo.MANTENIMIENTO,
        "nombre_condomino": "Persona Inventada",
        "nombre_condominio": unidad.condominio.nombre,
        "domicilio": unidad.condominio.domicilio,
        "depto": unidad.identificador,
        "mantenimiento": Decimal("1500.00"),
        "extraordinaria": Decimal(0),
        "moratorio": Decimal(0),
        "total": Decimal("1500.00"),
        "total_en_letra": "MIL QUINIENTOS PESOS 00/100 M.N.",
        "meses": [fecha.replace(day=1)],
    }
    datos.update(extra)
    return Recibo.objects.create(
        administradora=administradora,
        comprobante=comprobante,
        unidad=unidad,
        folio=folio,
        fecha_emision=datetime.datetime.combine(
            fecha, datetime.time(12, 0), tzinfo=MEXICO
        ),
        emitido_por=usuario,
        pdf="recibos/prueba.pdf",
        **datos,
    )


def hoja_de(respuesta):
    assert respuesta.status_code == 200
    libro = load_workbook(BytesIO(respuesta.content))
    return libro.active


def filas_de(respuesta):
    return list(hoja_de(respuesta).iter_rows(min_row=2, values_only=True))


def folios_de(respuesta):
    return [fila[1] for fila in filas_de(respuesta)]


def pedir_mes(cliente, mes, **extra):
    return cliente.get(URL, {"periodo": "mes", "mes": mes, **extra})


def pedir_rango(cliente, desde, hasta, **extra):
    return cliente.get(
        URL, {"periodo": "rango", "desde": desde, "hasta": hasta, **extra}
    )


@pytest.fixture
def rosedal(alfa):
    return crear_unidad(alfa, "Rosedal Prueba", "101")


@pytest.fixture
def torre(alfa):
    return crear_unidad(alfa, "Torre Prueba", "A1")


# --- Format of the file -------------------------------------------------------


def test_columnas_en_el_orden_del_excel_del_cliente(ana_conectada, rosedal):
    crear_recibo(rosedal, 14726, datetime.date(2026, 12, 3))
    hoja = hoja_de(pedir_mes(ana_conectada, "2026-12"))
    encabezados = [celda.value for celda in hoja[1]]
    assert encabezados == [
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
    assert tuple(encabezados) == ENCABEZADOS
    assert hoja.title == "Base de Datos"


def test_una_fila_por_recibo_con_lo_que_dice_el_pdf(ana_conectada, rosedal):
    recibo = crear_recibo(
        rosedal,
        14726,
        datetime.date(2026, 12, 3),
        nombre_condomino="Laura Ficticia",
        mantenimiento=Decimal("2200.00"),
        extraordinaria=Decimal("300.00"),
        moratorio=Decimal("440.00"),
        total=Decimal("2940.00"),
        total_en_letra="DOS MIL NOVECIENTOS CUARENTA PESOS 00/100 M.N.",
        meses=[datetime.date(2026, 11, 1), datetime.date(2026, 12, 1)],
        nota="COMPLEMENTO",
    )
    (fila,) = filas_de(pedir_mes(ana_conectada, "2026-12"))
    assert fila == (
        datetime.datetime(2026, 12, 3, 0, 0),
        14726,
        "Laura Ficticia",
        "101",
        "Rosedal Prueba, Calle Inventada 1",
        2200,
        300,
        440,
        2940,
        recibo.mes_texto,
        "DOS MIL NOVECIENTOS CUARENTA PESOS 00/100 M.N.",
    )
    assert recibo.mes_texto == "Noviembre a Diciembre de 2026 – COMPLEMENTO"


def test_recibo_separado_de_extraordinaria_lleva_su_parcialidad(
    ana_conectada, alfa, rosedal
):
    from app.condominios.models import CuotaExtraordinaria

    cuota = CuotaExtraordinaria.objects.create(
        condominio=rosedal.condominio,
        descripcion="Impermeabilización inventada",
        monto_parcialidad=Decimal("2000.00"),
        num_parcialidades=5,
        primer_mes=datetime.date(2026, 11, 1),
        modo=CuotaExtraordinaria.Modo.RECIBO_SEPARADO,
    )
    crear_recibo(
        rosedal,
        14727,
        datetime.date(2026, 12, 3),
        tipo=Recibo.Tipo.EXTRAORDINARIA,
        cuota_extraordinaria=cuota,
        mantenimiento=Decimal(0),
        extraordinaria=Decimal("2000.00"),
        total=Decimal("2000.00"),
        parcialidad="2/5",
    )
    (fila,) = filas_de(pedir_mes(ana_conectada, "2026-12"))
    assert fila[5] == 0
    assert fila[6] == 2000
    assert fila[9] == "CUOTA EXTRAORDINARIA 2/5"


def test_montos_son_numeros_con_formato_de_moneda_y_fecha_es_fecha(
    ana_conectada, rosedal
):
    crear_recibo(rosedal, 14726, datetime.date(2026, 12, 3))
    hoja = hoja_de(pedir_mes(ana_conectada, "2026-12"))
    fecha, folio = hoja["A2"], hoja["B2"]
    assert fecha.is_date
    assert isinstance(fecha.value, datetime.datetime)
    assert folio.data_type == "n"
    for columna in "FGHI":
        celda = hoja[f"{columna}2"]
        assert celda.data_type == "n", columna
        assert isinstance(celda.value, int | float), columna
        assert celda.number_format == FORMATO_MONEDA
    assert hoja["J2"].data_type == "s"


def test_centavos_se_conservan(ana_conectada, rosedal):
    crear_recibo(
        rosedal,
        14726,
        datetime.date(2026, 12, 3),
        mantenimiento=Decimal("4754.00"),
        moratorio=Decimal("475.40"),
        total=Decimal("5229.40"),
    )
    (fila,) = filas_de(pedir_mes(ana_conectada, "2026-12"))
    assert fila[7] == pytest.approx(475.40)
    assert fila[8] == pytest.approx(5229.40)


def test_filas_ordenadas_por_folio(ana_conectada, rosedal, torre):
    crear_recibo(torre, 14730, datetime.date(2026, 12, 1))
    crear_recibo(rosedal, 14728, datetime.date(2026, 12, 9))
    crear_recibo(rosedal, 14729, datetime.date(2026, 12, 2))
    assert folios_de(pedir_mes(ana_conectada, "2026-12")) == [14728, 14729, 14730]


# --- Download -----------------------------------------------------------------


def test_se_descarga_como_adjunto_con_nombre_claro(ana_conectada, rosedal):
    respuesta = pedir_mes(ana_conectada, "2026-12")
    assert respuesta["Content-Type"] == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert respuesta["Content-Disposition"] == (
        'attachment; filename="recibos-2026-12.xlsx"'
    )
    assert "no-store" in respuesta["Cache-Control"]


def test_nombre_de_archivo_de_rango_y_condominio(ana_conectada, rosedal):
    respuesta = pedir_rango(
        ana_conectada,
        "2026-12-01",
        "2026-12-15",
        condominio=rosedal.condominio.pk,
    )
    assert respuesta["Content-Disposition"] == (
        'attachment; filename="recibos-2026-12-01-a-2026-12-15-rosedal-prueba.xlsx"'
    )


# --- Filters ------------------------------------------------------------------


def test_filtro_por_mes(ana_conectada, rosedal):
    crear_recibo(rosedal, 1, datetime.date(2026, 11, 30))
    crear_recibo(rosedal, 2, datetime.date(2026, 12, 1))
    crear_recibo(rosedal, 3, datetime.date(2026, 12, 31))
    crear_recibo(rosedal, 4, datetime.date(2027, 1, 1))
    assert folios_de(pedir_mes(ana_conectada, "2026-12")) == [2, 3]


def test_el_mes_es_el_de_la_hora_de_mexico(ana_conectada, ana, rosedal):
    """A receipt issued on Dec 31 at 23:30 in Mexico is already January 1 in
    UTC: it still belongs to December."""
    recibo = crear_recibo(rosedal, 7, datetime.date(2026, 12, 31))
    recibo.fecha_emision = datetime.datetime(2026, 12, 31, 23, 30, tzinfo=MEXICO)
    recibo.save()
    assert folios_de(pedir_mes(ana_conectada, "2026-12")) == [7]


def test_filtro_por_rango_incluye_los_dos_extremos(ana_conectada, rosedal):
    crear_recibo(rosedal, 1, datetime.date(2026, 12, 4))
    crear_recibo(rosedal, 2, datetime.date(2026, 12, 5))
    crear_recibo(rosedal, 3, datetime.date(2026, 12, 10))
    crear_recibo(rosedal, 4, datetime.date(2026, 12, 11))
    respuesta = pedir_rango(ana_conectada, "2026-12-05", "2026-12-10")
    assert folios_de(respuesta) == [2, 3]


def test_rango_de_un_solo_dia(ana_conectada, rosedal):
    crear_recibo(rosedal, 1, datetime.date(2026, 12, 5))
    crear_recibo(rosedal, 2, datetime.date(2026, 12, 6))
    assert folios_de(pedir_rango(ana_conectada, "2026-12-05", "2026-12-05")) == [1]


def test_rango_que_cruza_el_anio(ana_conectada, rosedal):
    crear_recibo(rosedal, 1, datetime.date(2026, 12, 20))
    crear_recibo(rosedal, 2, datetime.date(2027, 1, 10))
    assert folios_de(pedir_rango(ana_conectada, "2026-12-01", "2027-01-31")) == [1, 2]


def test_filtro_por_condominio(ana_conectada, rosedal, torre):
    crear_recibo(rosedal, 1, datetime.date(2026, 12, 3))
    crear_recibo(torre, 2, datetime.date(2026, 12, 3))
    respuesta = pedir_mes(ana_conectada, "2026-12", condominio=torre.condominio.pk)
    assert folios_de(respuesta) == [2]


def test_sin_condominio_exporta_todos(ana_conectada, rosedal, torre):
    crear_recibo(rosedal, 1, datetime.date(2026, 12, 3))
    crear_recibo(torre, 2, datetime.date(2026, 12, 3))
    respuesta = pedir_mes(ana_conectada, "2026-12", condominio="")
    assert folios_de(respuesta) == [1, 2]


def test_condominio_dado_de_baja_se_puede_exportar(ana_conectada, rosedal):
    crear_recibo(rosedal, 1, datetime.date(2026, 12, 3))
    rosedal.condominio.fecha_baja = datetime.date(2026, 12, 10)
    rosedal.condominio.save()
    respuesta = pedir_mes(ana_conectada, "2026-12", condominio=rosedal.condominio.pk)
    assert folios_de(respuesta) == [1]
    formulario = ana_conectada.get(URL).content.decode()
    assert "Rosedal Prueba (dado de baja)" in formulario


# --- Empty month ----------------------------------------------------------------


def test_mes_sin_recibos_da_solo_los_encabezados(ana_conectada, rosedal):
    crear_recibo(rosedal, 1, datetime.date(2026, 11, 3))
    hoja = hoja_de(pedir_mes(ana_conectada, "2026-12"))
    assert hoja.max_row == 1
    assert [celda.value for celda in hoja[1]] == list(ENCABEZADOS)


def test_usuario_sin_administradora_recibe_un_archivo_vacio(client):
    soporte = Usuario.objects.create_user(username="soporte")
    client.force_login(soporte)
    hoja = hoja_de(pedir_mes(client, "2026-12"))
    assert hoja.max_row == 1


# --- Isolation between administradoras (R21) -----------------------------------


def test_no_exporta_recibos_de_otra_administradora(ana_conectada, rosedal, beta):
    ajena = crear_unidad(beta, "Condominio Ajeno", "1")
    crear_recibo(rosedal, 14726, datetime.date(2026, 12, 3))
    # Same folio in another company: folios are per Administradora (R1).
    crear_recibo(ajena, 14726, datetime.date(2026, 12, 3), nombre_condomino="Ajeno")
    crear_recibo(ajena, 99, datetime.date(2026, 12, 4), nombre_condomino="Ajeno")
    filas = filas_de(pedir_mes(ana_conectada, "2026-12"))
    assert [fila[1] for fila in filas] == [14726]
    assert all(fila[2] != "Ajeno" for fila in filas)


def test_condominio_de_otra_administradora_es_rechazado(ana_conectada, beta):
    ajena = crear_unidad(beta, "Condominio Ajeno", "1")
    crear_recibo(ajena, 99, datetime.date(2026, 12, 4))
    respuesta = pedir_mes(ana_conectada, "2026-12", condominio=ajena.condominio.pk)
    assert respuesta.status_code == 400
    assert respuesta["Content-Type"].startswith("text/html")
    assert "Condominio Ajeno" not in respuesta.content.decode()


def test_la_lista_de_condominios_solo_tiene_los_propios(ana_conectada, rosedal, beta):
    crear_unidad(beta, "Condominio Ajeno", "1")
    contenido = ana_conectada.get(URL).content.decode()
    assert "Rosedal Prueba" in contenido
    assert "Condominio Ajeno" not in contenido


# --- Invalid requests -------------------------------------------------------------


def test_rango_invertido_muestra_error(ana_conectada, rosedal):
    respuesta = pedir_rango(ana_conectada, "2026-12-10", "2026-12-01")
    assert respuesta.status_code == 400
    assert "no puede ser anterior" in respuesta.content.decode()


@pytest.mark.parametrize(
    "parametros",
    [
        {"periodo": "rango", "desde": "2026-12-01"},
        {"periodo": "rango", "hasta": "2026-12-01"},
        {"periodo": "rango", "desde": "2026-13-45", "hasta": "2026-12-01"},
        {"periodo": "rango", "desde": "ayer", "hasta": "hoy"},
        {"periodo": "mes"},
        {"periodo": "mes", "mes": "2026-13"},
        {"periodo": "mes", "mes": "1990-01"},
        {"periodo": "semana"},
        {"periodo": "mes", "mes": "2026-12", "condominio": "abc"},
    ],
)
def test_parametros_invalidos_muestran_el_formulario_con_error(
    ana_conectada, rosedal, parametros
):
    respuesta = ana_conectada.get(URL, parametros)
    assert respuesta.status_code == 400
    assert respuesta["Content-Type"].startswith("text/html")
    assert "errorlist" in respuesta.content.decode()


def test_rango_ignora_el_mes(ana_conectada, rosedal):
    crear_recibo(rosedal, 1, datetime.date(2026, 11, 5))
    crear_recibo(rosedal, 2, datetime.date(2026, 12, 5))
    respuesta = ana_conectada.get(
        URL,
        {
            "periodo": "rango",
            "mes": "2026-12",
            "desde": "2026-11-01",
            "hasta": "2026-11-30",
        },
    )
    assert folios_de(respuesta) == [1]


def test_un_texto_que_parece_formula_se_guarda_como_texto(ana_conectada, rosedal):
    # Revisión de la fase 1B: un nombre escrito como fórmula no se ejecuta
    # al abrir el archivo en Excel (inyección de fórmulas).
    crear_recibo(
        rosedal,
        1,
        datetime.date(2026, 12, 5),
        nombre_condomino="=1+1",
        domicilio="@SUMA(A1)",
        nota="-2+3",
    )
    hoja = hoja_de(pedir_mes(ana_conectada, "2026-12"))
    nombre = hoja.cell(row=2, column=3)
    assert nombre.value == "=1+1"
    assert nombre.data_type == "s"
    assert hoja.cell(row=2, column=5).value == "@SUMA(A1)"
    assert hoja.cell(row=2, column=5).data_type == "s"
    mes = hoja.cell(row=2, column=10)
    assert mes.data_type == "s"
    # Los montos siguen siendo números.
    assert hoja.cell(row=2, column=9).data_type == "n"


@pytest.mark.parametrize(
    ("desde", "hasta", "valido"),
    [
        ("2026-01-01", "2027-01-01", True),  # 366 días contando los dos extremos
        ("2026-01-01", "2027-01-02", False),
        ("2024-01-01", "2026-12-31", False),
    ],
)
def test_el_rango_no_pasa_de_366_dias(ana_conectada, rosedal, desde, hasta, valido):
    respuesta = pedir_rango(ana_conectada, desde, hasta)
    if valido:
        assert respuesta.status_code == 200
    else:
        assert respuesta.status_code == 400
        assert "366 días" in respuesta.content.decode()


# --- Page and access ----------------------------------------------------------------


def test_sin_sesion_redirige_al_login(client):
    respuesta = client.get(URL, {"periodo": "mes", "mes": "2026-12"})
    assert respuesta.status_code == 302
    assert respuesta.url.startswith(reverse("login"))


def test_sin_parametros_muestra_el_formulario(ana_conectada, rosedal):
    respuesta = ana_conectada.get(URL)
    assert respuesta.status_code == 200
    contenido = respuesta.content.decode()
    assert 'method="get"' in contenido
    assert "Descargar Excel" in contenido
    assert 'type="date"' in contenido
    assert 'type="radio"' in contenido


def test_el_inicio_del_panel_enlaza_la_exportacion(ana_conectada):
    contenido = ana_conectada.get(reverse("panel_inicio")).content.decode()
    assert f'href="{URL}"' in contenido


# --- Performance ----------------------------------------------------------------------


def test_numero_de_consultas_fijo_con_muchos_recibos(
    ana_conectada, alfa, ana, django_assert_max_num_queries
):
    for numero in range(1, 151):
        unidad = crear_unidad(alfa, f"Condominio {numero % 5}", f"U{numero}")
        crear_recibo(unidad, numero, datetime.date(2026, 12, 1 + numero % 28), ana)
    # Session and user, the receipts: never one query per receipt.
    with django_assert_max_num_queries(4):
        respuesta = pedir_mes(ana_conectada, "2026-12")
    assert len(filas_de(respuesta)) == 150
