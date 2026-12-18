"""Tests for the payment history on the unit page (task 1B.11).

Criterion: the unit page shows which months are paid and with which
receipt, each receipt opens in one click; a unit without receipts says so;
only units of the user's own Administradora are shown (R21).
All names and files are invented test data; the "PDF" files are tiny fakes.
"""

import datetime
from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.cobranza.historial import COMPROBANTES_POR_PAGINA, RECIBOS_POR_PAGINA
from app.cobranza.models import Comprobante, Recibo
from app.condominios.models import Condominio, CuotaExtraordinaria, Unidad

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
def cliente(client, ana):
    client.force_login(ana)
    return client


@pytest.fixture
def condominio(alfa):
    return Condominio.objects.create(
        administradora=alfa, nombre="Torre Inventada", domicilio="Calle Falsa 1"
    )


@pytest.fixture
def unidad(condominio):
    return Unidad.objects.create(condominio=condominio, identificador="101")


@pytest.fixture
def cuota_separada(condominio):
    return CuotaExtraordinaria.objects.create(
        condominio=condominio,
        descripcion="Impermeabilización de prueba",
        monto_parcialidad=Decimal(500),
        num_parcialidades=5,
        modo=CuotaExtraordinaria.Modo.RECIBO_SEPARADO,
        primer_mes=datetime.date(2026, 10, 1),
    )


def crear_comprobante(unidad, numero, estado=Comprobante.Estado.VALIDADO, **extra):
    return Comprobante.objects.create(
        unidad=unidad,
        archivo=ContentFile(b"\xff\xd8\xff", name="c.jpg"),
        huella=f"{numero:064d}",
        estado=estado,
        **extra,
    )


def crear_recibo(unidad, usuario, folio, meses, comprobante=None, **extra):
    datos = {
        "tipo": Recibo.Tipo.MANTENIMIENTO,
        "mantenimiento": Decimal(1000) * len(meses),
        "extraordinaria": Decimal(0),
        "moratorio": Decimal(0),
    }
    datos.update(extra)
    datos["total"] = (
        datos["mantenimiento"] + datos["extraordinaria"] + datos["moratorio"]
    )
    return Recibo.objects.create(
        administradora=unidad.condominio.administradora,
        comprobante=comprobante or crear_comprobante(unidad, folio),
        unidad=unidad,
        folio=folio,
        emitido_por=usuario,
        nombre_condomino="Persona Inventada",
        nombre_condominio=unidad.condominio.nombre,
        domicilio="Calle Falsa 1",
        depto=unidad.identificador,
        total_en_letra="PESOS DE PRUEBA",
        meses=meses,
        pdf=ContentFile(b"%PDF-1.4 prueba", name="r.pdf"),
        **datos,
    )


def ver(cliente, unidad):
    return cliente.get(unidad.get_absolute_url())


def test_unidad_sin_recibos_lo_dice(cliente, unidad):
    respuesta = ver(cliente, unidad)

    assert respuesta.status_code == 200
    assert "Esta unidad todavía no tiene recibos emitidos." in respuesta.text
    assert "Comprobantes pendientes o rechazados" not in respuesta.text


def test_recibo_mensual_con_su_mes_folio_monto_y_pdf(cliente, unidad, ana):
    recibo = crear_recibo(unidad, ana, 14726, [datetime.date(2026, 12, 1)])

    respuesta = ver(cliente, unidad)

    texto = respuesta.text
    assert "Diciembre de 2026" in texto
    assert "14726" in texto
    assert "$1000.00" in texto
    assert "Mantenimiento" in texto
    assert timezone.localdate(recibo.fecha_emision).strftime("%d/%m/%Y") in texto
    assert reverse("validacion:recibo_pdf", args=[recibo.pk]) in texto
    assert reverse("validacion:detalle", args=[recibo.comprobante_id]) in texto
    assert "no tiene recibos" not in texto


def test_el_enlace_del_recibo_abre_su_pdf(cliente, unidad, ana):
    recibo = crear_recibo(unidad, ana, 7, [datetime.date(2026, 12, 1)])

    respuesta = cliente.get(reverse("validacion:recibo_pdf", args=[recibo.pk]))

    assert respuesta.status_code == 200
    assert respuesta["Content-Type"] == "application/pdf"


def test_recibo_de_varios_meses_dice_el_periodo_y_cuantos(cliente, unidad, ana):
    meses = [datetime.date(2026, m, 1) for m in (10, 11, 12)]
    crear_recibo(unidad, ana, 20, meses, nota="ADELANTADO")

    texto = ver(cliente, unidad).text

    assert "Octubre a Diciembre de 2026" in texto
    assert "3 meses" in texto
    assert "$3000.00" in texto
    assert "ADELANTADO" in texto


def test_recibo_separado_de_extraordinaria_se_distingue(
    cliente, unidad, ana, cuota_separada
):
    comprobante = crear_comprobante(unidad, 1)
    mes = [datetime.date(2026, 11, 1)]
    crear_recibo(unidad, ana, 30, mes, comprobante=comprobante)
    crear_recibo(
        unidad,
        ana,
        31,
        mes,
        comprobante=comprobante,
        tipo=Recibo.Tipo.EXTRAORDINARIA,
        cuota_extraordinaria=cuota_separada,
        parcialidad="2/5",
        mantenimiento=Decimal(0),
        extraordinaria=Decimal(500),
    )

    texto = ver(cliente, unidad).text

    assert "Cuota extraordinaria 2/5" in texto
    assert "Recibo separado" in texto
    assert "Impermeabilización de prueba" in texto
    assert "$500.00" in texto
    assert "2 recibos" in texto


def test_cuota_sumada_al_mensual_se_ve_en_el_concepto(cliente, unidad, ana):
    crear_recibo(
        unidad, ana, 40, [datetime.date(2026, 12, 1)], extraordinaria=Decimal(250)
    )

    texto = ver(cliente, unidad).text

    assert "Mantenimiento + cuota extraordinaria $250.00" in texto
    assert "$1250.00" in texto


def test_recibos_del_mas_reciente_al_mas_antiguo(cliente, unidad, ana):
    antiguo = crear_recibo(unidad, ana, 50, [datetime.date(2026, 1, 1)])
    antiguo.fecha_emision = timezone.now() - datetime.timedelta(days=300)
    antiguo.save()
    crear_recibo(unidad, ana, 51, [datetime.date(2026, 11, 1)])

    texto = ver(cliente, unidad).text

    assert texto.index("Noviembre de 2026") < texto.index("Enero de 2026")


def test_solo_los_recibos_de_esta_unidad(cliente, unidad, condominio, ana):
    otra = Unidad.objects.create(condominio=condominio, identificador="202")
    crear_recibo(otra, ana, 60, [datetime.date(2026, 12, 1)])

    texto = ver(cliente, unidad).text

    assert "Esta unidad todavía no tiene recibos emitidos." in texto


def test_comprobantes_pendientes_y_rechazados(cliente, unidad, ana):
    pendiente = crear_comprobante(
        unidad,
        1,
        estado=Comprobante.Estado.PENDIENTE,
        mes_declarado=datetime.date(2026, 12, 1),
    )
    rechazado = crear_comprobante(
        unidad,
        2,
        estado=Comprobante.Estado.RECHAZADO,
        motivo_rechazo="Foto ilegible de prueba",
    )
    validado = crear_comprobante(unidad, 3)

    texto = ver(cliente, unidad).text

    assert "Comprobantes pendientes o rechazados" in texto
    assert reverse("validacion:detalle", args=[pendiente.pk]) in texto
    assert reverse("validacion:detalle", args=[rechazado.pk]) in texto
    assert reverse("validacion:detalle", args=[validado.pk]) not in texto
    assert "Pendiente" in texto
    assert "Rechazado" in texto
    assert "Foto ilegible de prueba" in texto
    assert "Diciembre de 2026" in texto
    assert "No indicado" in texto


def test_unidad_de_otra_administradora_da_404(cliente, ana):
    beta = Administradora.objects.create(nombre="Administradora Beta")
    ajeno = Condominio.objects.create(
        administradora=beta, nombre="Torre Ajena", domicilio="Calle Falsa 2"
    )
    unidad_ajena = Unidad.objects.create(condominio=ajeno, identificador="909")
    beto = Usuario.objects.create_user(username="beto", administradora=beta)
    crear_recibo(unidad_ajena, beto, 1, [datetime.date(2026, 12, 1)])

    assert ver(cliente, unidad_ajena).status_code == 404


def test_recibos_por_paginas(cliente, unidad, ana):
    total = RECIBOS_POR_PAGINA + 4
    for folio in range(1, total + 1):
        crear_recibo(unidad, ana, folio, [datetime.date(2026, 12, 1)])

    primera = ver(cliente, unidad)

    pagina = primera.context["recibos"]
    assert len(pagina) == RECIBOS_POR_PAGINA
    assert pagina.paginator.count == total
    assert f"{total} recibos, el más reciente primero. Página 1 de 2." in primera.text
    assert "?pagina_recibos=2#pagos" in primera.text
    # The most recent (highest folio on the same instant) comes first.
    assert pagina[0].folio == total

    segunda = cliente.get(unidad.get_absolute_url(), {"pagina_recibos": 2})

    folios = [r.folio for r in segunda.context["recibos"]]
    assert folios == [4, 3, 2, 1]
    assert "Página 2 de 2" in segunda.text


@pytest.mark.parametrize(("pagina", "esperada"), [("99", 2), ("abc", 1), ("", 1)])
def test_pagina_de_recibos_invalida(cliente, unidad, ana, pagina, esperada):
    for folio in range(1, RECIBOS_POR_PAGINA + 2):
        crear_recibo(unidad, ana, folio, [datetime.date(2026, 12, 1)])

    respuesta = cliente.get(unidad.get_absolute_url(), {"pagina_recibos": pagina})

    assert respuesta.status_code == 200
    assert respuesta.context["recibos"].number == esperada


def test_cada_lista_conserva_la_pagina_de_la_otra(cliente, unidad, ana):
    for folio in range(1, RECIBOS_POR_PAGINA + 2):
        crear_recibo(unidad, ana, folio, [datetime.date(2026, 12, 1)])
    for numero in range(100, 100 + COMPROBANTES_POR_PAGINA + 1):
        crear_comprobante(unidad, numero, estado=Comprobante.Estado.PENDIENTE)

    respuesta = cliente.get(
        unidad.get_absolute_url(), {"pagina_recibos": 2, "pagina_comprobantes": 2}
    )

    assert respuesta.context["recibos"].number == 2
    assert respuesta.context["comprobantes_abiertos"].number == 2
    assert len(respuesta.context["comprobantes_abiertos"]) == 1
    # The buttons of one list keep the page of the other one.
    assert "?pagina_recibos=1&amp;pagina_comprobantes=2#pagos" in respuesta.text
    assert (
        "?pagina_recibos=2&amp;pagina_comprobantes=1#comprobantes-abiertos"
        in respuesta.text
    )


def test_sin_botones_de_pagina_con_pocos_recibos(cliente, unidad, ana):
    crear_recibo(unidad, ana, 1, [datetime.date(2026, 12, 1)])

    respuesta = ver(cliente, unidad)

    assert "1 recibo, el más reciente primero." in respuesta.text
    assert "paginacion" not in respuesta.text


def test_numero_de_consultas_no_crece_con_los_recibos(
    cliente, unidad, ana, cuota_separada, django_assert_max_num_queries
):
    # The page with one receipt and one pending proof: the reference.
    crear_recibo(unidad, ana, 1, [datetime.date(2026, 12, 1)])
    crear_comprobante(unidad, 1000, estado=Comprobante.Estado.PENDIENTE)
    with CaptureQueriesContext(connection) as referencia:
        ver(cliente, unidad)

    for folio in range(2, 81):
        extra = {}
        if folio % 3 == 0:
            extra = {
                "tipo": Recibo.Tipo.EXTRAORDINARIA,
                "cuota_extraordinaria": cuota_separada,
                "parcialidad": "1/5",
                "mantenimiento": Decimal(0),
                "extraordinaria": Decimal(500),
            }
        crear_recibo(unidad, ana, folio, [datetime.date(2026, 12, 1)], **extra)
    for numero in range(100, 130):
        crear_comprobante(unidad, numero, estado=Comprobante.Estado.PENDIENTE)

    # With 80 receipts and 31 proofs, only the two "how many in all" counts
    # of the paginated lists are added: never one query per row.
    with django_assert_max_num_queries(len(referencia) + 2):
        ver(cliente, unidad)
