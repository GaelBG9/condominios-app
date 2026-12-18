"""Views of the staff panel, plus the public logo of each Administradora.

No login check in the panel views: LoginRequiredMiddleware already requires a
session for every view that is not marked with login_not_required.
"""

from pathlib import PurePath

from django.contrib.auth.decorators import login_not_required
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .models import Administradora

TIPOS_DE_IMAGEN = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


PENDIENTES_EN_INICIO = 8


def panel_inicio(request):
    """Panel home (task 1B.3): what needs attention today, at a glance.

    Shows the counters (pending proofs, receipts issued this month, receipts
    not sent yet, active condominios), the oldest pending proofs and the list
    of active condominios with their pending proofs. Everything goes through
    `para_usuario`, so a user only sees its own Administradora.

    A user without Administradora (technical support) sees a notice instead
    of business data, following the fail-closed rule of task 0.3.
    """
    administradora = request.user.administradora
    if administradora is None:
        return render(request, "panel/inicio.html", {"administradora": None})

    # Imported here: the cobranza and condominios apps already depend on this
    # one, and a module-level import would make the dependency circular.
    from app.cobranza import cola
    from app.cobranza.models import Comprobante, Recibo
    from app.condominios.models import Condominio

    hoy = timezone.localdate()
    en_cola = Comprobante.objects.para_usuario(request.user).en_cola()
    recibos = Recibo.objects.para_usuario(request.user)

    # The same rows as the queue: the owner on the upload date (the one the
    # validation form proposes), read in the same query.
    pendientes = list(
        cola.con_datos_de_fila(en_cola).order_by("fecha_subida", "pk")[
            :PENDIENTES_EN_INICIO
        ]
    )
    for comprobante in pendientes:
        cola.preparar_fila(comprobante)

    condominios = (
        Condominio.objects.para_usuario(request.user)
        .activos()
        .annotate(
            num_unidades=Count(
                "unidades", filter=Q(unidades__activa=True), distinct=True
            ),
            num_pendientes=Count(
                "unidades__comprobantes",
                filter=Q(unidades__comprobantes__estado=Comprobante.Estado.PENDIENTE),
                distinct=True,
            ),
        )
        .order_by("nombre")
    )

    contexto = {
        "administradora": administradora,
        "total_pendientes": en_cola.count(),
        "recibos_del_mes": recibos.filter(
            fecha_emision__year=hoy.year, fecha_emision__month=hoy.month
        ).count(),
        "recibos_sin_enviar": recibos.filter(
            estado_envio=Recibo.EstadoEnvio.PENDIENTE
        ).count(),
        "pendientes": pendientes,
        "condominios": condominios,
        "mes_actual": hoy,
    }
    return render(request, "panel/inicio.html", contexto)


@login_not_required
def logo(request, pk):
    """The logo of an Administradora, shown in the page headers.

    Public on purpose: it is printed on every receipt, and the public pages
    of a condominio show it too. Each client uploads its own logo (white
    label), so no logo is ever part of the code. Only the logo is served:
    the signature stays private.

    Any pk is served, whatever the domain of the site (R23): the direct
    upload link of a unit shows the logo of its own administradora on any
    domain (CA27), and so does the panel header. Limiting it to the site's
    administradora would break both.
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
    # Only the browser ("private"), never a shared cache (review of 1B).
    respuesta["Cache-Control"] = "private, max-age=3600"
    return respuesta
