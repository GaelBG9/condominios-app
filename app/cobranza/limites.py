"""Limits on the public upload pages, against abuse (R26, task 2.7).

Two limits over the last hour, shared by entries A and B:

- by IP: every upload attempt (POST), even a refused file or a wrong link;
- by unit: the proofs really saved (`Comprobante` rows).

Both counters live in PostgreSQL, so every server process sees the same
numbers, and both are checked under a lock: two simultaneous requests cannot
take the same last place.
"""

import hashlib
import ipaddress
import logging
import math
from datetime import timedelta

from django.conf import settings
from django.core.cache import caches
from django.db import DatabaseError, connection, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from app.condominios.models import Unidad

logger = logging.getLogger(__name__)

VENTANA = timedelta(hours=1)

# Name of the cache (see CACHES in settings) that holds the attempts by IP.
CACHE_INTENTOS = "limites_subida"


class LimiteSuperado(Exception):
    """Too many uploads; `espera` is how many seconds to wait."""

    def __init__(self, espera):
        super().__init__(f"Límite de subidas superado, esperar {espera} s")
        self.espera = espera


def _comprobar(momentos, limite, ahora):
    """Raise LimiteSuperado if `limite` of `momentos` are in the last hour.

    `momentos` are datetimes, newest first. A place becomes free when the
    `limite`-th newest one leaves the window.
    """
    if len(momentos) >= limite:
        libre = momentos[limite - 1] + VENTANA
        segundos = math.ceil((libre - ahora).total_seconds())
        raise LimiteSuperado(min(max(segundos, 1), int(VENTANA.total_seconds())))


# --- By IP --------------------------------------------------------------------


def _leer_ip(texto):
    """The IP address written in `texto`, or None if it is not one."""
    try:
        ip = ipaddress.ip_address(texto.strip())
    except ValueError:
        return None
    # "::ffff:203.0.113.5" is the IPv4 address 203.0.113.5.
    return getattr(ip, "ipv4_mapped", None) or ip


def ip_del_visitante(request):
    """The visitor's IP address, or None if it cannot be known.

    Each proxy adds *at the right* of X-Forwarded-For the address that
    connected to it; whatever the visitor wrote stays at the left. With N
    trusted proxies, only the last N values can be believed, and the
    visitor is the first of those. Without declared proxies the header is
    ignored. If the header is missing or wrong, REMOTE_ADDR is used: behind
    a proxy those requests share one counter, which is stricter, not looser.
    """
    proxies = settings.PROXIES_DE_CONFIANZA
    if proxies > 0:
        valores = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")
        if len(valores) >= proxies:
            ip = _leer_ip(valores[-proxies])
            if ip is not None:
                return ip
    return _leer_ip(request.META.get("REMOTE_ADDR", ""))


def _clave_de(ip):
    """Cache key of an address: a keyed hash, so the IP is not stored as is.

    IPv6 addresses are grouped by /64, the block a home connection usually
    gets: otherwise one visitor could use a new address for each attempt.
    """
    if ip is None:
        origen = "desconocida"
    elif ip.version == 6:
        origen = str(ipaddress.ip_network((int(ip), 64), strict=False))
    else:
        origen = str(ip)
    return salted_hmac(__name__, origen, algorithm="sha256").hexdigest()


def _bloquear_clave(clave):
    """Make other requests with the same key wait until the transaction ends.

    A PostgreSQL "advisory lock": it locks a number, not a row, so it works
    even for the first attempt of an address, when there is no row yet.
    """
    numero = int.from_bytes(
        hashlib.sha256(clave.encode()).digest()[:8], "big", signed=True
    )
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [numero])


def registrar_intento(request):
    """Count an upload attempt of the visitor's IP, or raise LimiteSuperado.

    A refused attempt is not counted again: whoever insists while blocked
    does not extend the wait.

    If the cache table is missing (`createcachetable` was not run), the
    upload goes on without the IP limit and the error is logged: losing the
    payment proofs of everybody would be worse. The unit limit still works.
    """
    limite = settings.LIMITE_SUBIDAS_POR_IP
    if limite <= 0:
        return
    clave = _clave_de(ip_del_visitante(request))
    cache = caches[CACHE_INTENTOS]
    try:
        with transaction.atomic():
            _bloquear_clave(clave)
            ahora = timezone.now()
            recientes = [m for m in cache.get(clave, []) if m > ahora - VENTANA]
            _comprobar(recientes, limite, ahora)
            cache.set(clave, [ahora, *recientes], timeout=int(VENTANA.total_seconds()))
    except DatabaseError:
        logger.exception(
            "No se pudo aplicar el límite de subidas por IP. "
            "¿Falta ejecutar `python manage.py createcachetable`?"
        )


# --- By unit ------------------------------------------------------------------


def comprobar_unidad(unidad):
    """Raise LimiteSuperado if `unidad` already has its uploads of the hour.

    Call it inside `transaction.atomic()` and save the proof in that same
    block: the row of the unit stays locked until then, so simultaneous
    uploads for the same unit are counted one after the other.
    """
    limite = settings.LIMITE_SUBIDAS_POR_UNIDAD
    if limite <= 0:
        return
    # no_key: enough to make uploads wait for each other, without stopping
    # other rows that only point to this unit.
    Unidad.objects.select_for_update(no_key=True).get(pk=unidad.pk)
    ahora = timezone.now()
    recientes = (
        unidad.comprobantes.filter(fecha_subida__gt=ahora - VENTANA)
        .order_by("-fecha_subida")
        .values_list("fecha_subida", flat=True)[:limite]
    )
    _comprobar(list(recientes), limite, ahora)
