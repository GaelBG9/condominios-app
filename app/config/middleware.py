"""Small middlewares of the project."""

from django.utils.cache import patch_cache_control

PREFIJO_PANEL = "/panel/"


def panel_sin_cache(get_response):
    """No cache may keep a copy of a panel page (review of phase 1B).

    The panel shows names, phones and amounts of people. "private" keeps
    shared caches (a proxy) out, and "no-store" also stops the browser from
    keeping the page on disk, for example on a shared computer after the
    session is closed. Public pages keep their own rules.
    """

    def middleware(request):
        respuesta = get_response(request)
        if request.path.startswith(PREFIJO_PANEL):
            patch_cache_control(respuesta, private=True, no_store=True)
        return respuesta

    return middleware
