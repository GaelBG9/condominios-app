"""Tests for the limits of the public upload pages (R26, task 2.7).

All names and files are invented test data; the IP addresses belong to the
ranges reserved for documentation.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.core.cache import caches
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone

from app.administradoras.models import Administradora
from app.cobranza import limites
from app.cobranza.models import Comprobante
from app.condominios.models import Condominio, Unidad

JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"0" * 100


@pytest.fixture(autouse=True)
def ajustes(settings, tmp_path):
    # Small limits: fewer requests per test. Fixed here so that the .env of
    # the computer cannot change the result.
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.LIMITE_SUBIDAS_POR_UNIDAD = 2
    settings.LIMITE_SUBIDAS_POR_IP = 4
    settings.PROXIES_DE_CONFIANZA = 0


@pytest.fixture
def condominio(db):
    return Condominio.objects.create(
        administradora=Administradora.objects.create(nombre="Administradora Alfa"),
        nombre="Torre Prueba",
        domicilio="Calle Inventada 1",
    )


@pytest.fixture
def unidad(condominio):
    return Unidad.objects.create(condominio=condominio, identificador="404")


@pytest.fixture
def otra_unidad(condominio):
    return Unidad.objects.create(condominio=condominio, identificador="505")


def datos(contenido=JPG, **extra):
    return {
        "archivo": SimpleUploadedFile("comprobante.jpg", contenido),
        "mes_declarado": f"{timezone.localdate():%Y-%m}",
        **extra,
    }


def url_enlace(unidad):
    return reverse("comprobantes:subir", args=[unidad.codigo_enlace])


def url_eligiendo(unidad):
    return reverse("comprobantes:subir_eligiendo", args=[unidad.condominio_id])


def por_enlace(client, unidad, contenido=JPG, **cabeceras):
    return client.post(url_enlace(unidad), datos(contenido), **cabeceras)


def eligiendo(client, unidad, **cabeceras):
    return client.post(url_eligiendo(unidad), datos(unidad=unidad.pk), **cabeceras)


def archivos_guardados(settings):
    return [p for p in settings.MEDIA_ROOT.rglob("*") if p.is_file()]


# --- By unit ------------------------------------------------------------------


def test_unit_limit_is_shared_by_both_entries(client, unidad, otra_unidad, settings):
    assert por_enlace(client, unidad).status_code == 302
    assert eligiendo(client, unidad).status_code == 302

    # Another address does not help: the limit belongs to the unit.
    assert por_enlace(client, unidad, REMOTE_ADDR="192.0.2.9").status_code == 429
    assert eligiendo(client, unidad).status_code == 429
    assert Comprobante.objects.count() == 2
    assert len(archivos_guardados(settings)) == 2

    assert por_enlace(client, otra_unidad).status_code == 302


def test_refused_files_do_not_count_for_the_unit(client, unidad):
    for _ in range(2):
        assert (
            por_enlace(client, unidad, contenido=b"no es una foto").status_code == 200
        )

    assert por_enlace(client, unidad).status_code == 302
    assert por_enlace(client, unidad).status_code == 302


def test_unit_can_upload_again_when_an_upload_is_one_hour_old(client, unidad):
    por_enlace(client, unidad)
    por_enlace(client, unidad)
    primero = Comprobante.objects.order_by("pk").first()
    ahora = timezone.now()
    Comprobante.objects.filter(pk=primero.pk).update(
        fecha_subida=ahora - timedelta(minutes=50)
    )

    respuesta = por_enlace(client, unidad)
    assert respuesta.status_code == 429
    assert 590 <= int(respuesta["Retry-After"]) <= 600
    assert "en 10 minutos" in respuesta.content.decode()

    Comprobante.objects.filter(pk=primero.pk).update(
        fecha_subida=ahora - timedelta(minutes=60)
    )
    assert por_enlace(client, unidad).status_code == 302


# --- By IP --------------------------------------------------------------------


def test_ip_limit_counts_every_attempt_of_both_entries(client, unidad, otra_unidad):
    url_falsa = reverse("comprobantes:subir", args=["codigo-inventado"])
    assert client.post(url_falsa, datos()).status_code == 404
    assert por_enlace(client, unidad, contenido=b"no es una foto").status_code == 200
    assert client.post(url_eligiendo(unidad), {}).status_code == 200
    assert eligiendo(client, unidad).status_code == 302

    assert por_enlace(client, otra_unidad).status_code == 429
    assert eligiendo(client, otra_unidad).status_code == 429
    assert client.post(url_falsa, datos()).status_code == 429
    assert Comprobante.objects.count() == 1

    # Somebody else, from another address, is not affected.
    respuesta = por_enlace(client, otra_unidad, REMOTE_ADDR="192.0.2.9")
    assert respuesta.status_code == 302


def test_ip_is_refused_before_the_view_touches_the_form(client, unidad, monkeypatch):
    for _ in range(4):
        client.post(url_enlace(unidad), {})

    def no_llamar(*args, **kwargs):
        raise AssertionError("the form must not be built")

    monkeypatch.setattr("app.cobranza.views.SubirComprobanteForm", no_llamar)
    assert por_enlace(client, unidad).status_code == 429


def test_ip_window_slides_and_insisting_does_not_extend_it(client, unidad, monkeypatch):
    inicio = timezone.now()
    reloj = {"ahora": inicio}
    monkeypatch.setattr("app.cobranza.limites.timezone.now", lambda: reloj["ahora"])
    for minuto in (0, 10, 10, 10):
        reloj["ahora"] = inicio + timedelta(minutes=minuto)
        assert client.post(url_enlace(unidad), {}).status_code == 200

    reloj["ahora"] = inicio + timedelta(minutes=59)
    for _ in range(3):
        respuesta = client.post(url_enlace(unidad), {})
        assert respuesta.status_code == 429
        assert respuesta["Retry-After"] == "60"
        assert "en 1 minuto." in respuesta.content.decode()

    # Only the first attempt has expired: one place, not four.
    reloj["ahora"] = inicio + timedelta(minutes=60)
    assert client.post(url_enlace(unidad), {}).status_code == 200
    assert client.post(url_enlace(unidad), {}).status_code == 429


def test_zero_means_no_limit(client, unidad, settings):
    settings.LIMITE_SUBIDAS_POR_UNIDAD = 0
    settings.LIMITE_SUBIDAS_POR_IP = 0

    for _ in range(6):
        assert por_enlace(client, unidad).status_code == 302


# --- The pages ----------------------------------------------------------------


def test_viewing_pages_is_never_blocked_nor_counted(client, unidad):
    paginas = [
        url_enlace(unidad),
        url_eligiendo(unidad),
        reverse("comprobantes:elegir_condominio"),
        reverse("comprobantes:recibido", args=[unidad.codigo_enlace]),
    ]
    for _ in range(3):
        for url in paginas:
            assert client.get(url).status_code == 200

    for _ in range(4):
        assert client.post(url_enlace(unidad), {}).status_code == 200
    assert client.post(url_enlace(unidad), {}).status_code == 429
    for url in paginas:
        assert client.get(url).status_code == 200


def test_429_page_is_neutral_and_not_cached(client, unidad):
    for _ in range(2):
        por_enlace(client, unidad)

    respuesta = por_enlace(client, unidad)

    contenido = respuesta.content.decode()
    assert respuesta.status_code == 429
    assert 1 <= int(respuesta["Retry-After"]) <= 3600
    assert "no-store" in respuesta["Cache-Control"]
    assert "Inténtalo más tarde" in contenido
    assert "este archivo no se guardó" in contenido
    assert f'href="{url_enlace(unidad)}"' in contenido
    # R18, and nothing that tells which limit was reached. The link is left
    # out: its random code could contain "404" by chance.
    contenido = contenido.replace(url_enlace(unidad), "")
    for texto in ("Administradora Alfa", "Torre Prueba", "404", "127.0.0.1", "$"):
        assert texto not in contenido


# --- The cache table ----------------------------------------------------------


def test_without_the_cache_table_uploads_work_and_the_error_is_logged(
    client, unidad, settings, caplog
):
    settings.LIMITE_SUBIDAS_POR_IP = 1
    settings.CACHES = {
        **settings.CACHES,
        "limites_subida": {
            "BACKEND": "django.core.cache.backends.db.DatabaseCache",
            "LOCATION": "tabla_que_no_existe",
        },
    }

    assert por_enlace(client, unidad).status_code == 302
    assert por_enlace(client, unidad).status_code == 302
    assert "createcachetable" in caplog.text
    # The limit by unit does not need that table.
    assert por_enlace(client, unidad).status_code == 429


def test_the_address_is_not_stored_as_is(client, unidad):
    client.post(url_enlace(unidad), {}, REMOTE_ADDR="192.0.2.77")

    with connection.cursor() as cursor:
        cursor.execute("SELECT cache_key, value FROM cache_limites_subida")
        filas = cursor.fetchall()
    assert len(filas) == 1
    assert "192.0.2.77" not in str(filas)


# --- The visitor's address ----------------------------------------------------


@pytest.mark.parametrize(
    ("proxies", "remoto", "reenviada", "esperada"),
    [
        # Without declared proxies the header is ignored.
        (0, "192.0.2.1", "203.0.113.5", "192.0.2.1"),
        (1, "10.0.0.2", "203.0.113.5", "203.0.113.5"),
        # What the visitor wrote stays at the left and is not believed.
        (1, "10.0.0.2", "198.51.100.1, 203.0.113.5", "203.0.113.5"),
        (2, "10.0.0.2", "198.51.100.1, 203.0.113.5, 10.0.0.9", "203.0.113.5"),
        # Missing, short or invalid: the address of the connection.
        (1, "10.0.0.2", None, "10.0.0.2"),
        (1, "10.0.0.2", "", "10.0.0.2"),
        (2, "10.0.0.2", "203.0.113.5", "10.0.0.2"),
        (1, "10.0.0.2", "203.0.113.5, unknown", "10.0.0.2"),
        (1, "10.0.0.2", "203.0.113.5,", "10.0.0.2"),
        # IPv6, and IPv4 written as IPv6.
        (1, "10.0.0.2", "2001:db8::1", "2001:db8::1"),
        (0, "::ffff:192.0.2.1", None, "192.0.2.1"),
        # A server behind a Unix socket has no address.
        (0, "", None, "None"),
    ],
)
def test_visitor_address(settings, proxies, remoto, reenviada, esperada):
    settings.PROXIES_DE_CONFIANZA = proxies
    extra = {} if reenviada is None else {"HTTP_X_FORWARDED_FOR": reenviada}
    request = RequestFactory().post("/subir/", REMOTE_ADDR=remoto, **extra)

    assert str(limites.ip_del_visitante(request)) == esperada


def test_a_visitor_cannot_escape_by_writing_the_header(client, unidad, settings):
    settings.PROXIES_DE_CONFIANZA = 1

    estados = [
        client.post(
            url_enlace(unidad), {}, HTTP_X_FORWARDED_FOR=f"192.0.2.{n}, 203.0.113.5"
        ).status_code
        for n in range(5)
    ]

    assert estados == [200, 200, 200, 200, 429]


def test_ipv6_addresses_of_the_same_64_share_the_limit(client, unidad):
    for n in range(4):
        client.post(url_enlace(unidad), {}, REMOTE_ADDR=f"2001:db8:0:1::{n}")

    mismo = client.post(url_enlace(unidad), {}, REMOTE_ADDR="2001:db8:0:1:f::9")
    otro = client.post(url_enlace(unidad), {}, REMOTE_ADDR="2001:db8:0:2::1")
    assert mismo.status_code == 429
    assert otro.status_code == 200


# --- Simultaneous requests ----------------------------------------------------


@pytest.fixture
def cache_limpia(transactional_db):
    # Transactional tests really commit, and Django only empties the tables
    # of models afterwards: this table must be emptied by hand.
    yield
    caches[limites.CACHE_INTENTOS].clear()


def a_la_vez(funcion, veces=8):
    def tarea(_):
        try:
            return funcion()
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=veces) as grupo:
        return list(grupo.map(tarea, range(veces)))


def test_simultaneous_attempts_never_exceed_the_ip_limit(cache_limpia, unidad):
    url = url_enlace(unidad)

    estados = a_la_vez(lambda: Client().post(url, {}).status_code)

    assert sorted(estados) == [200] * 4 + [429] * 4


def test_simultaneous_uploads_never_exceed_the_unit_limit(
    cache_limpia, unidad, settings
):
    settings.LIMITE_SUBIDAS_POR_IP = 0

    estados = a_la_vez(lambda: por_enlace(Client(), unidad).status_code)

    assert sorted(estados) == [302] * 2 + [429] * 6
    assert Comprobante.objects.count() == 2
    assert len(archivos_guardados(settings)) == 2
