"""Which administradora a public page belongs to, from its address (task 1B.10).

Each administradora has its own domain (for example pagos.ejemplo.mx). The
public pages that are not tied to a unit (the home, the list of condominios)
show the logo and the condominios of the administradora of that domain only.

If no domain matches but there is exactly one administradora, that one is
used even without a domain: this is the case of the pilot and of local
development. With several administradoras and no match, there is no site
administradora (None): the pages show no brand and no condominios, so the
condominios of one client never appear on the domain of another.
"""

from django.http.request import split_domain_port

from .models import Administradora, normalizar_dominio

# The result is kept on the request: several templates may ask for it.
_ATRIBUTO = "_administradora_del_sitio"


def dominio_de(request):
    """The host of the request, without port, lowercase ("Pagos.MX:8000" -> "pagos.mx").

    `get_host()` also checks the host against ALLOWED_HOSTS: an unknown host
    never gets this far (Django answers 400).
    """
    dominio, _puerto = split_domain_port(request.get_host())
    return normalizar_dominio(dominio)


def buscar_administradora_del_sitio(request):
    dominio = dominio_de(request)
    if dominio:
        administradora = Administradora.objects.filter(dominio=dominio).first()
        if administradora is not None:
            return administradora
    # No domain match: only a lone administradora is a safe guess.
    primeras = list(Administradora.objects.all()[:2])
    return primeras[0] if len(primeras) == 1 else None


def administradora_del_sitio(request):
    """The administradora of the request's domain, or None (see the module)."""
    if not hasattr(request, _ATRIBUTO):
        setattr(request, _ATRIBUTO, buscar_administradora_del_sitio(request))
    return getattr(request, _ATRIBUTO)


def marca_del_sitio(request):
    """Context processor: `administradora_del_sitio` for every template.

    It is a function, so the query only runs when a template uses it (the
    public header); panel pages do not pay for it.
    """
    return {"administradora_del_sitio": lambda: administradora_del_sitio(request)}
