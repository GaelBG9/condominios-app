"""Tests for the validation queue with filters and pages (task 1B.4).

Criteria: with 500 test proofs the queue loads fast (a fixed number of
queries) and the filters combine; the state is understood without seeing
colors (it is always written); the owner's name is in the queue and in the
list of units of a condominio (panel only, R18). Plus the isolation between
administradoras (R21) and deactivated condominios (CA26).
All names, amounts and files are invented test data.
"""

import datetime
import re
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora, Usuario
from app.cobranza.cola import NUM_COLORES, POR_PAGINA
from app.cobranza.models import Comprobante, Recibo
from app.condominios.models import Condominio, Condomino, Unidad

pytestmark = pytest.mark.django_db

HOY = timezone.localdate()
ESTE_MES = HOY.replace(day=1)
MES_PASADO = (ESTE_MES - datetime.timedelta(days=1)).replace(day=1)
COLA = reverse("validacion:cola")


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


def crear_condominio(administradora, nombre):
    return Condominio.objects.create(
        administradora=administradora, nombre=nombre, domicilio="Calle Inventada 1"
    )


def crear_unidad(condominio, identificador, nombre=None):
    unidad = Unidad.objects.create(condominio=condominio, identificador=identificador)
    if nombre:
        Condomino.objects.create(
            unidad=unidad, nombre=nombre, fecha_inicio=datetime.date(2020, 1, 1)
        )
    return unidad


_huellas = iter(range(1, 10**6))


def crear_comprobante(unidad, hace_dias=0, mes=ESTE_MES, estado="pendiente"):
    """A proof written directly in the database: faster than uploading it."""
    return Comprobante.objects.create(
        unidad=unidad,
        archivo="comprobantes/prueba.jpg",
        huella=f"{next(_huellas):064x}",
        mes_declarado=mes,
        entrada=Comprobante.Entrada.ENLACE_DIRECTO,
        fecha_subida=timezone.now() - datetime.timedelta(days=hace_dias),
        estado=estado,
        motivo_rechazo="Ilegible" if estado == "rechazado" else "",
    )


_folios = iter(range(1, 10**6))


def validar(comprobante, usuario, meses, nombre="Nombre En El Recibo"):
    """Mark a proof as validated with one receipt for `meses`."""
    comprobante.estado = Comprobante.Estado.VALIDADO
    comprobante.save()
    Recibo.objects.create(
        administradora=comprobante.unidad.condominio.administradora,
        comprobante=comprobante,
        unidad=comprobante.unidad,
        tipo=Recibo.Tipo.MANTENIMIENTO,
        folio=next(_folios),
        emitido_por=usuario,
        nombre_condomino=nombre,
        nombre_condominio=comprobante.unidad.condominio.nombre,
        domicilio="Calle Inventada 1",
        depto=comprobante.unidad.identificador,
        mantenimiento=Decimal("1500.00"),
        extraordinaria=Decimal(0),
        moratorio=Decimal(0),
        total=Decimal("1500.00"),
        total_en_letra="MIL QUINIENTOS PESOS 00/100 M.N.",
        meses=meses,
        pdf="recibos/prueba.pdf",
    )
    return comprobante


@pytest.fixture
def rosedal(alfa):
    return crear_condominio(alfa, "Rosedal Prueba")


@pytest.fixture
def torre(alfa):
    return crear_condominio(alfa, "Torre Prueba")


@pytest.fixture
def unidad(rosedal):
    return crear_unidad(rosedal, "404", "Persona Inventada")


def ver(client, **parametros):
    response = client.get(COLA, parametros)
    assert response.status_code == 200
    return response


def filas(response):
    return list(response.context["comprobantes"])


def html(response):
    return response.content.decode()


# --- Columns and default view ------------------------------------------------


def test_columns_are_in_the_order_of_the_task(ana_conectada, unidad):
    crear_comprobante(unidad)

    titulos = re.findall(r"<th>([^<]+)</th>", html(ver(ana_conectada)))

    assert titulos == [
        "Condominio",
        "Unidad",
        "Condómino",
        "Mes pagado",
        "Estado",
        "Recibido",
    ]


def test_default_view_is_pending_oldest_first(ana_conectada, ana, unidad):
    reciente = crear_comprobante(unidad, hace_dias=1)
    antiguo = crear_comprobante(unidad, hace_dias=5)
    crear_comprobante(unidad, estado="rechazado")
    validar(crear_comprobante(unidad), ana, [ESTE_MES])

    response = ver(ana_conectada)

    assert filas(response) == [antiguo, reciente]
    assert "Comprobantes pendientes" in html(response)
    assert "por revisar, el más antiguo primero" in html(response)


def test_pending_row_shows_owner_and_declared_month(ana_conectada, unidad):
    crear_comprobante(unidad, mes=datetime.date(2026, 11, 1))

    contenido = html(ver(ana_conectada))

    assert '<td class="celda-condomino">Persona Inventada</td>' in contenido
    assert "<td>Noviembre de 2026</td>" in contenido


def test_old_proof_without_declared_month_says_not_indicated(ana_conectada, unidad):
    crear_comprobante(unidad, mes=None)

    assert "<td>No indicado</td>" in html(ver(ana_conectada))


def test_unit_without_owner_shows_a_dash(ana_conectada, rosedal):
    crear_comprobante(crear_unidad(rosedal, "101"))

    assert '<td class="celda-condomino">—</td>' in html(ver(ana_conectada))


def test_owner_is_the_one_on_the_upload_date(ana_conectada, unidad):
    crear_comprobante(unidad, hace_dias=10)
    # The unit was sold after the upload.
    Condomino.objects.filter(unidad=unidad).update(
        fecha_fin=HOY - datetime.timedelta(5)
    )
    Condomino.objects.create(
        unidad=unidad, nombre="Dueño Nuevo", fecha_inicio=HOY - datetime.timedelta(4)
    )

    contenido = html(ver(ana_conectada))

    assert "Persona Inventada" in contenido
    assert "Dueño Nuevo" not in contenido


def test_validated_row_shows_the_receipt_month_and_name(ana_conectada, ana, unidad):
    # The owner declared one month; the staff issued the receipt for two.
    comprobante = crear_comprobante(unidad, mes=datetime.date(2026, 10, 1))
    validar(
        comprobante,
        ana,
        [datetime.date(2026, 11, 1), datetime.date(2026, 12, 1)],
        nombre="Nombre Corregido",
    )

    contenido = html(ver(ana_conectada, estado="validado"))

    assert "Nombre Corregido" in contenido
    assert "<td>Noviembre a Diciembre de 2026</td>" in contenido
    assert "<td>Octubre de 2026</td>" not in contenido


# --- States: color and text ---------------------------------------------------


def test_each_state_is_written_with_its_color_class(ana_conectada, ana, unidad):
    crear_comprobante(unidad, hace_dias=3)
    crear_comprobante(unidad, hace_dias=2, estado="rechazado")
    validar(crear_comprobante(unidad, hace_dias=1), ana, [ESTE_MES])

    contenido = html(ver(ana_conectada, estado="todos"))

    assert '<span class="etiqueta estado-pendiente">Pendiente</span>' in contenido
    assert '<span class="etiqueta estado-validado">Validado</span>' in contenido
    assert '<span class="etiqueta estado-rechazado">Rechazado</span>' in contenido


def test_state_colors_exist_in_the_style_sheet():
    from django.contrib.staticfiles import finders

    with open(finders.find("css/sitio.css"), encoding="utf-8") as hoja:
        css = hoja.read()

    assert ".panel .estado-pendiente" in css
    assert "var(--fondo-aviso)" in css
    for numero in range(NUM_COLORES):
        assert f".panel .color-condominio-{numero} " in css


def test_each_condominio_gets_its_own_color(ana_conectada, rosedal, torre):
    crear_comprobante(crear_unidad(rosedal, "1"))
    crear_comprobante(crear_unidad(torre, "2"))

    colores = {
        c.unidad.condominio.nombre: c.color_condominio
        for c in filas(ver(ana_conectada))
    }

    # Creation order: Rosedal first, Torre second. The name stays written.
    assert colores == {"Rosedal Prueba": 0, "Torre Prueba": 1}
    contenido = html(ver(ana_conectada))
    assert 'class="color-condominio color-condominio-1" aria-hidden="true"' in contenido
    assert ">Torre Prueba</a>" in contenido


def test_the_color_does_not_change_when_a_condominio_is_deactivated(
    ana_conectada, alfa, rosedal, torre
):
    crear_comprobante(crear_unidad(torre, "2"))
    rosedal.fecha_baja = HOY
    rosedal.save()

    (fila,) = filas(ver(ana_conectada))

    assert fila.color_condominio == 1


# --- Filters ----------------------------------------------------------------------


def test_filter_by_state(ana_conectada, ana, unidad):
    pendiente = crear_comprobante(unidad, hace_dias=3)
    rechazado = crear_comprobante(unidad, hace_dias=2, estado="rechazado")
    validado = validar(crear_comprobante(unidad, hace_dias=1), ana, [ESTE_MES])

    assert filas(ver(ana_conectada, estado="validado")) == [validado]
    assert filas(ver(ana_conectada, estado="rechazado")) == [rechazado]
    # History: most recent first.
    assert filas(ver(ana_conectada, estado="todos")) == [
        validado,
        rechazado,
        pendiente,
    ]


def test_filter_by_condominio(ana_conectada, rosedal, torre):
    del_rosedal = crear_comprobante(crear_unidad(rosedal, "1"))
    crear_comprobante(crear_unidad(torre, "2"))

    assert filas(ver(ana_conectada, condominio=rosedal.pk)) == [del_rosedal]


def test_filter_by_month_uses_declared_month_when_not_validated(ana_conectada, unidad):
    de_este_mes = crear_comprobante(unidad, mes=ESTE_MES)
    crear_comprobante(unidad, mes=MES_PASADO)
    crear_comprobante(unidad, mes=None)

    response = ver(ana_conectada, mes=f"{ESTE_MES:%Y-%m}")

    assert filas(response) == [de_este_mes]


def test_filter_by_month_uses_the_receipt_months_when_validated(
    ana_conectada, ana, unidad
):
    # Declared last month, but the receipt covers last month and this one.
    varios = validar(
        crear_comprobante(unidad, mes=MES_PASADO), ana, [MES_PASADO, ESTE_MES]
    )
    # Declared this month, but the staff issued it for last month.
    corregido = validar(crear_comprobante(unidad, mes=ESTE_MES), ana, [MES_PASADO])

    este_mes = filas(ver(ana_conectada, estado="validado", mes=f"{ESTE_MES:%Y-%m}"))
    mes_pasado = filas(ver(ana_conectada, estado="validado", mes=f"{MES_PASADO:%Y-%m}"))

    assert este_mes == [varios]
    assert set(mes_pasado) == {varios, corregido}


def test_filters_combine(ana_conectada, ana, rosedal, torre):
    unidad_rosedal = crear_unidad(rosedal, "1")
    unidad_torre = crear_unidad(torre, "2")
    buscado = crear_comprobante(unidad_rosedal, estado="rechazado", mes=ESTE_MES)
    crear_comprobante(unidad_rosedal, estado="rechazado", mes=MES_PASADO)
    crear_comprobante(unidad_rosedal, mes=ESTE_MES)
    crear_comprobante(unidad_torre, estado="rechazado", mes=ESTE_MES)

    response = ver(
        ana_conectada,
        condominio=rosedal.pk,
        estado="rechazado",
        mes=f"{ESTE_MES:%Y-%m}",
    )

    assert filas(response) == [buscado]
    assert "Quitar filtros" in html(response)


def test_filter_form_keeps_the_chosen_values(ana_conectada, rosedal):
    contenido = html(
        ver(ana_conectada, condominio=rosedal.pk, estado="validado", mes="2026-11")
    )

    assert f'<option value="{rosedal.pk}" selected>Rosedal Prueba</option>' in contenido
    assert '<option value="validado" selected>Validados</option>' in contenido
    assert '<option value="2026-11" selected>Noviembre de 2026</option>' in (contenido)


def test_empty_result_with_filters_says_so(ana_conectada, unidad):
    crear_comprobante(unidad)

    contenido = html(ver(ana_conectada, estado="rechazado"))

    assert "No hay comprobantes con estos filtros." in contenido
    assert "<table" not in contenido


def test_wrong_filter_values_are_ignored(ana_conectada, unidad):
    comprobante = crear_comprobante(unidad)

    response = ver(ana_conectada, estado="inventado", mes="2026-13", condominio="x")

    assert filas(response) == [comprobante]


def test_deactivated_condominio_is_not_in_any_view(ana_conectada, ana, unidad):
    validar(crear_comprobante(unidad), ana, [ESTE_MES])
    unidad.condominio.fecha_baja = HOY
    unidad.condominio.save()

    response = ver(ana_conectada, estado="todos")

    assert filas(response) == []
    assert "Rosedal Prueba" not in html(response)


# --- Pages ------------------------------------------------------------------------


def test_queue_is_split_in_pages(ana_conectada, unidad):
    for dias in range(POR_PAGINA + 5):
        crear_comprobante(unidad, hace_dias=dias)

    primera = ver(ana_conectada)
    segunda = ver(ana_conectada, page=2)

    assert len(filas(primera)) == POR_PAGINA
    assert len(filas(segunda)) == 5
    assert "Página 1 de 2" in html(primera)


def test_page_links_keep_the_filters(ana_conectada, rosedal):
    unidad = crear_unidad(rosedal, "1")
    for dias in range(POR_PAGINA + 1):
        crear_comprobante(unidad, hace_dias=dias, estado="rechazado")

    contenido = html(ver(ana_conectada, condominio=rosedal.pk, estado="rechazado"))

    assert (
        f'href="?condominio={rosedal.pk}&amp;estado=rechazado&amp;page=2"' in contenido
    )


def test_page_past_the_end_shows_the_last_page(ana_conectada, unidad):
    for dias in range(POR_PAGINA + 1):
        crear_comprobante(unidad, hace_dias=dias)

    response = ver(ana_conectada, page=99)

    assert response.context["page_obj"].number == 2
    assert len(filas(response)) == 1


def test_page_that_is_not_a_number_shows_the_first(ana_conectada, unidad):
    crear_comprobante(unidad)

    response = ver(ana_conectada, page="abc")

    assert response.context["page_obj"].number == 1


def test_a_single_page_shows_no_page_links(ana_conectada, unidad):
    crear_comprobante(unidad)

    assert "paginacion" not in html(ver(ana_conectada))


def test_500_proofs_load_with_a_fixed_number_of_queries(
    ana_conectada, ana, alfa, django_assert_max_num_queries
):
    condominios = [crear_condominio(alfa, f"Condominio {n}") for n in range(5)]
    unidades = [
        crear_unidad(condominio, str(n), f"Persona {n}")
        for condominio in condominios
        for n in range(10)
    ]
    Comprobante.objects.bulk_create(
        Comprobante(
            unidad=unidades[i % len(unidades)],
            archivo="comprobantes/prueba.jpg",
            huella=f"{10**6 + i:064x}",
            mes_declarado=ESTE_MES,
            entrada=Comprobante.Entrada.ENLACE_DIRECTO,
            fecha_subida=timezone.now() - datetime.timedelta(minutes=i),
            estado="pendiente",
        )
        for i in range(500)
    )
    for comprobante in Comprobante.objects.all()[:20]:
        validar(comprobante, ana, [ESTE_MES])

    # Session, user, filter choices, colors, count, page and its receipts.
    with django_assert_max_num_queries(10):
        response = ver(ana_conectada, estado="todos")

    assert len(filas(response)) == POR_PAGINA
    assert response.context["paginator"].count == 500


# --- Isolation between administradoras (R21) -----------------------------------------


def test_other_administradora_sees_nothing_even_with_a_filter(client, beta, rosedal):
    crear_comprobante(crear_unidad(rosedal, "1"))
    client.force_login(
        Usuario.objects.create_user(username="bruno", administradora=beta)
    )

    response = ver(client, condominio=rosedal.pk, estado="todos")

    assert filas(response) == []
    assert "Rosedal Prueba" not in html(response)


def test_filter_only_offers_own_active_condominios(ana_conectada, beta, rosedal, torre):
    crear_condominio(beta, "Torre Ajena")
    torre.fecha_baja = HOY
    torre.save()

    contenido = html(ver(ana_conectada))

    assert "Rosedal Prueba" in contenido
    assert "Torre Ajena" not in contenido
    assert "Torre Prueba" not in contenido


# --- Owner in the list of units (panel only, R18) -------------------------------------


def test_condominio_page_lists_each_unit_with_its_owner(ana_conectada, rosedal):
    crear_unidad(rosedal, "101", "Persona Uno")
    crear_unidad(rosedal, "102")

    response = ana_conectada.get(rosedal.get_absolute_url())

    contenido = html(response)
    assert "<td>Persona Uno</td>" in contenido
    assert "<td>—</td>" in contenido


def test_public_upload_page_still_shows_no_owner_name(client, unidad):
    response = client.get(reverse("comprobantes:subir", args=[unidad.codigo_enlace]))

    assert "Persona Inventada" not in html(response)


def test_panel_home_link_to_the_whole_queue_still_works(ana_conectada, unidad):
    for dias in range(12):
        crear_comprobante(unidad, hace_dias=dias)

    contenido = html(ana_conectada.get(reverse("panel_inicio")))

    assert f'href="{COLA}">Ver los 12</a>' in contenido
    assert len(filas(ver(ana_conectada))) == 12
