"""Views of the staff panel, plus the public logo of each Administradora.

No login check in the panel views: LoginRequiredMiddleware already requires a
session for every view that is not marked with login_not_required.
"""

from pathlib import PurePath

from django.contrib.auth.decorators import login_not_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render

from .models import Administradora

TIPOS_DE_IMAGEN = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


def panel_inicio(request):
    """Panel home: shows the Administradora of the logged-in user.

    A user without Administradora (technical support) sees a notice instead
    of business data, following the fail-closed rule of task 0.3.
    """
    return render(
        request,
        "panel/inicio.html",
        {"administradora": request.user.administradora},
    )


@login_not_required
def logo(request, pk):
    """The logo of an Administradora, shown in the page headers.

    Public on purpose: it is printed on every receipt, and the public pages
    of a condominio show it too. Each client uploads its own logo (white
    label), so no logo is ever part of the code. Only the logo is served:
    the signature stays private.
    """
    administradora = get_object_or_404(Administradora, pk=pk)
    if not administradora.logo:
        raise Http404("Sin logo")
    tipo = TIPOS_DE_IMAGEN.get(PurePath(administradora.logo.name).suffix.lower())
    if tipo is None:
        raise Http404("Tipo de imagen no permitido")
    try:
        abierto = administradora.logo.open("rb")
    except FileNotFoundError as error:
        raise Http404("Archivo no encontrado") from error

    respuesta = FileResponse(abierto, content_type=tipo)
    # Browsers may keep it for an hour: a new logo shows up within that time.
    respuesta["Cache-Control"] = "public, max-age=3600"
    return respuesta
