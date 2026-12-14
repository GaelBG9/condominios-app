"""Staff screens of the validation queue (H2), under /panel/comprobantes/.

Every view reads the proofs through `para_usuario`: a proof of another
Administradora is not found (404), so nobody can tell it exists (R21, CA23).

The proof files are never published by URL (decision of task 1.4): they are
served only by `archivo`, which checks the user like any other panel view.

No login check here: LoginRequiredMiddleware already requires a session.
"""

import mimetypes
from pathlib import PurePath

from django.contrib import messages
from django.db.models import Exists, OuterRef
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import ListView

from app.cobranza.forms_panel import RechazarComprobanteForm, ValidarComprobanteForm
from app.cobranza.models import Comprobante


def comprobantes_del_usuario(usuario):
    return Comprobante.objects.para_usuario(usuario).select_related(
        "unidad__condominio", "revisado_por"
    )


class ColaValidacion(ListView):
    """Pending proofs of active condominios, oldest first (CA5, CA26)."""

    template_name = "cobranza/panel/cola.html"
    context_object_name = "comprobantes"

    def get_queryset(self):
        # A proof is a duplicate if another one of the same Administradora
        # has the same fingerprint (R22). Exists() asks it in the same query.
        mismo_archivo = Comprobante.objects.filter(
            huella=OuterRef("huella"),
            unidad__condominio__administradora_id=OuterRef(
                "unidad__condominio__administradora_id"
            ),
        ).exclude(pk=OuterRef("pk"))
        return (
            comprobantes_del_usuario(self.request.user)
            .en_cola()
            .annotate(es_duplicado=Exists(mismo_archivo))
            .order_by("fecha_subida")
        )


def render_detalle(request, comprobante, form_rechazo=None, status=200):
    """The proof page: file, duplicates, validation form and rejection."""
    contexto = {
        "comprobante": comprobante,
        "duplicados": comprobante.duplicados().order_by("-fecha_subida"),
    }
    if comprobante.estado == Comprobante.Estado.PENDIENTE:
        fecha = timezone.localdate(comprobante.fecha_subida)
        contexto["form_validar"] = ValidarComprobanteForm(
            comprobante=comprobante, fecha=fecha
        )
        contexto["form_rechazo"] = form_rechazo or RechazarComprobanteForm()
    return render(request, "cobranza/panel/detalle.html", contexto, status=status)


def detalle(request, pk):
    """A proof in any state: the duplicate links also lead to old ones."""
    comprobante = get_object_or_404(comprobantes_del_usuario(request.user), pk=pk)
    return render_detalle(request, comprobante)


def archivo(request, pk):
    """The proof file itself, only for the staff of its Administradora."""
    comprobante = get_object_or_404(comprobantes_del_usuario(request.user), pk=pk)
    extension = PurePath(comprobante.archivo.name).suffix.lower()
    try:
        abierto = comprobante.archivo.open("rb")
    except FileNotFoundError as error:
        raise Http404("El archivo del comprobante no se encuentra.") from error

    tipo, _ = mimetypes.guess_type(f"x{extension}")
    respuesta = FileResponse(
        abierto,
        content_type=tipo or "application/octet-stream",
        filename=f"comprobante-{comprobante.pk}{extension}",
    )
    # Bank data: no shared cache (a proxy) may keep a copy.
    respuesta["Cache-Control"] = "private, no-store"
    return respuesta


@require_POST
def rechazar(request, pk):
    """Rejects a pending proof with its reason (CA10). Only by POST."""
    comprobante = get_object_or_404(comprobantes_del_usuario(request.user), pk=pk)
    form = RechazarComprobanteForm(request.POST)
    if comprobante.estado != Comprobante.Estado.PENDIENTE:
        messages.warning(request, "Este comprobante ya no está pendiente.")
        return redirect("validacion:detalle", pk=comprobante.pk)
    if not form.is_valid():
        return render_detalle(request, comprobante, form_rechazo=form, status=400)

    if comprobante.rechazar(request.user, form.cleaned_data["motivo"]):
        messages.success(request, f"Comprobante de {comprobante.unidad} rechazado.")
        return redirect("validacion:cola")
    # Someone else validated or rejected it a moment ago.
    messages.warning(request, "Otra persona ya revisó este comprobante.")
    return redirect("validacion:detalle", pk=comprobante.pk)
