"""Public pages where owners upload their payment proof (H1).

These pages need no login (`login_not_required`). They show at most
"Condominio – Depto" and never names, amounts or debts (R18).

Entry A: the direct link of a unit (/subir/<codigo>/).
Entry B: the general page, where the owner chooses the condominio and then
the unit (/subir/, then /subir/condominio/<id>/). It only offers the
condominios of the administradora of the site's domain (task 1B.10).

The owner's private link to a receipt PDF (/recibo/<codigo>/, R20) is
public too: the secret code in the URL is the only key.
"""

import math

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.http import FileResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.decorators import method_decorator
from django.views import View

from app.administradoras.sitio import administradora_del_sitio
from app.cobranza import limites
from app.cobranza.archivos import huella_de
from app.cobranza.forms import SubirComprobanteEligiendoUnidadForm, SubirComprobanteForm
from app.cobranza.models import Comprobante, Recibo
from app.condominios.models import Condominio, Unidad

# Session key that remembers the unit of the last upload by entry B, so the
# confirmation page can show "Condominio – Depto" without putting the unit
# (or its direct-link code) in the URL.
SESION_ULTIMA_UNIDAD = "comprobantes_ultima_unidad"


def unidad_por_codigo(codigo):
    """The unit of a direct link, or None if the link must not work.

    A link stops working when its code was regenerated (CA2), when the unit
    is inactive, or when its condominio was deactivated (CA26).
    """
    return (
        Unidad.objects.select_related("condominio")
        .filter(
            codigo_enlace=codigo,
            activa=True,
            condominio__fecha_baja__isnull=True,
        )
        .first()
    )


def condominios_para_elegir(administradora):
    """Condominios offered on the general page (CA3, CA26).

    Only the active condominios of `administradora` (the one of the site,
    task 1B.10) with at least one active unit: choosing one without units
    would lead to an empty list. Without administradora, none: the
    condominios of one client never show on another client's domain.
    """
    if administradora is None:
        return Condominio.objects.none()
    unidades_activas = Unidad.objects.filter(condominio=OuterRef("pk"), activa=True)
    return (
        Condominio.objects.activos()
        .filter(administradora=administradora)
        .filter(Exists(unidades_activas))
        .order_by("nombre")
    )


def enlace_invalido(request):
    return render(request, "cobranza/enlace_invalido.html", status=404)


def demasiadas_subidas(request, espera):
    """The 429 page: too many uploads, try again in `espera` seconds (R26)."""
    respuesta = render(
        request,
        "cobranza/demasiadas_subidas.html",
        {"minutos": math.ceil(espera / 60)},
        status=429,
    )
    respuesta["Retry-After"] = str(espera)
    add_never_cache_headers(respuesta)
    return respuesta


class ConLimiteDeSubidas:
    """Applies the upload limits to a view (R26). Only POST counts.

    The IP is checked before the view looks at the form or the file. The
    limit by unit is checked when saving, in `guardar_comprobante`.
    """

    def dispatch(self, request, *args, **kwargs):
        try:
            if request.method == "POST":
                limites.registrar_intento(request)
            return super().dispatch(request, *args, **kwargs)
        except limites.LimiteSuperado as limite:
            return demasiadas_subidas(request, limite.espera)


MENSAJE_DUPLICADO = (
    "Ya habíamos recibido este mismo archivo para tu departamento. "
    "No hace falta enviarlo otra vez."
)


def guardar_comprobante(request, form, unidad, entrada):
    """Save a valid upload form as a pending proof of `unidad`.

    Shared by entries A and B, so both behave the same way. A duplicate is
    saved too, as pending: the staff decides what to do with it (R22). If
    the same unit already sent this file, the next page tells the owner.

    Raises LimiteSuperado, without saving anything, if the unit already has
    its maximum of uploads in the last hour (R26).
    """
    comprobante = form.save(commit=False)
    comprobante.unidad = unidad
    comprobante.entrada = entrada
    comprobante.huella = huella_de(form.cleaned_data["archivo"])
    # One transaction: the unit stays locked from the count to the save.
    with transaction.atomic():
        limites.comprobar_unidad(unidad)
        comprobante.save()
    if comprobante.repite_uno_de_su_unidad():
        # A one-time message: shown on the confirmation page, then forgotten.
        messages.info(request, MENSAJE_DUPLICADO)
    return comprobante


@method_decorator(login_not_required, name="dispatch")
class SubirPorEnlace(ConLimiteDeSubidas, View):
    """Entry A: the unit is already known from the code in the link (CA1)."""

    plantilla = "cobranza/subir.html"

    def get(self, request, codigo):
        unidad = unidad_por_codigo(codigo)
        if unidad is None:
            return enlace_invalido(request)
        return render(
            request, self.plantilla, {"unidad": unidad, "form": SubirComprobanteForm()}
        )

    def post(self, request, codigo):
        unidad = unidad_por_codigo(codigo)
        if unidad is None:
            return enlace_invalido(request)

        form = SubirComprobanteForm(request.POST, request.FILES)
        if not form.is_valid():
            return render(request, self.plantilla, {"unidad": unidad, "form": form})

        guardar_comprobante(request, form, unidad, Comprobante.Entrada.ENLACE_DIRECTO)
        # Redirect after a successful POST: reloading the next page does not
        # upload the file a second time.
        return redirect("comprobantes:recibido", codigo=codigo)


@login_not_required
def recibido(request, codigo):
    """Confirmation after uploading, with a link to upload another proof."""
    unidad = unidad_por_codigo(codigo)
    if unidad is None:
        return enlace_invalido(request)
    return render(
        request,
        "cobranza/recibido.html",
        {"unidad": unidad, "url_otro": reverse("comprobantes:subir", args=[codigo])},
    )


# --- Entry B ------------------------------------------------------------------


@login_not_required
def elegir_condominio(request):
    """Entry B, step 1: the list of condominios of the site (CA3, 1B.10)."""
    return render(
        request,
        "cobranza/elegir_condominio.html",
        {"condominios": condominios_para_elegir(administradora_del_sitio(request))},
    )


def condominio_para_elegir(request, pk):
    """The condominio of an entry B page, or None if it must not be offered.

    A condominio of another administradora than the site's is refused like
    an unknown one: its address must not work on another client's domain.
    """
    administradora = administradora_del_sitio(request)
    return condominios_para_elegir(administradora).filter(pk=pk).first()


def pagina_no_disponible(request):
    return render(request, "cobranza/condominio_no_disponible.html", status=404)


@method_decorator(login_not_required, name="dispatch")
class SubirEligiendoUnidad(ConLimiteDeSubidas, View):
    """Entry B, step 2: choose the unit and upload, like entry A."""

    plantilla = "cobranza/subir_eligiendo_unidad.html"

    def get(self, request, pk):
        condominio = condominio_para_elegir(request, pk)
        if condominio is None:
            return pagina_no_disponible(request)
        form = SubirComprobanteEligiendoUnidadForm(condominio=condominio)
        return render(request, self.plantilla, {"condominio": condominio, "form": form})

    def post(self, request, pk):
        condominio = condominio_para_elegir(request, pk)
        if condominio is None:
            return pagina_no_disponible(request)

        form = SubirComprobanteEligiendoUnidadForm(
            request.POST, request.FILES, condominio=condominio
        )
        if not form.is_valid():
            return render(
                request, self.plantilla, {"condominio": condominio, "form": form}
            )

        unidad = form.cleaned_data["unidad"]
        guardar_comprobante(request, form, unidad, Comprobante.Entrada.SELECCION_MANUAL)
        request.session[SESION_ULTIMA_UNIDAD] = unidad.pk
        return redirect("comprobantes:recibido_eligiendo", pk=condominio.pk)


@login_not_required
def recibido_eligiendo(request, pk):
    """Confirmation of entry B.

    It never links to the unit's direct link: choosing a unit by hand must
    not reveal its code. The unit comes from the session; without it (for
    example, the page opened on another phone) only the condominio is shown.
    """
    condominio = condominio_para_elegir(request, pk)
    if condominio is None:
        return pagina_no_disponible(request)
    unidad = condominio.unidades.filter(
        pk=request.session.get(SESION_ULTIMA_UNIDAD), activa=True
    ).first()
    return render(
        request,
        "cobranza/recibido.html",
        {
            "condominio": condominio,
            "unidad": unidad,
            "url_otro": reverse("comprobantes:subir_eligiendo", args=[condominio.pk]),
        },
    )


def recibo_no_encontrado(request):
    return render(request, "cobranza/recibo_no_encontrado.html", status=404)


@login_not_required
def descargar_recibo(request, codigo):
    """The PDF of a receipt, for whoever has its private link (R20, CA21).

    The receipt is found only by its exact secret code: a code with one
    character changed matches no receipt and gets the same neutral 404 page
    as a missing file, so nothing tells whether a receipt exists. The link
    never expires and keeps working if the condominio is deactivated: the
    receipt is the owner's proof of payment (decision of task 1.12).
    """
    recibo = Recibo.objects.filter(codigo_descarga=codigo).only("pdf", "folio").first()
    if recibo is None:
        return recibo_no_encontrado(request)
    try:
        abierto = recibo.pdf.open("rb")
    except FileNotFoundError:
        return recibo_no_encontrado(request)

    respuesta = FileResponse(
        abierto, content_type="application/pdf", filename=f"recibo-{recibo.folio}.pdf"
    )
    # Open it in the browser instead of forcing a download (phones).
    respuesta["Content-Disposition"] = respuesta["Content-Disposition"].replace(
        "attachment", "inline"
    )
    # Personal data: no shared cache may keep a copy, search engines must
    # not list it, and the link must not leak to other sites as a referrer.
    respuesta["Cache-Control"] = "private, no-store"
    respuesta["X-Robots-Tag"] = "noindex, nofollow"
    respuesta["Referrer-Policy"] = "no-referrer"
    return respuesta
