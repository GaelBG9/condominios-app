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
from django.db.models import Prefetch
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)
from django.views.generic import ListView

from app.cobranza import cola, exportacion
from app.cobranza.correccion import (
    SinCambios,
    VersionDesactualizada,
    corregir_recibo,
)
from app.cobranza.emision import ComprobanteNoPendiente, emitir_recibos
from app.cobranza.forma_pago import forma_de_pago_anterior
from app.cobranza.forms_panel import (
    CorregirReciboForm,
    RechazarComprobanteForm,
    ValidarComprobanteForm,
)
from app.cobranza.letra import total_en_letra
from app.cobranza.models import Comprobante, Recibo, VersionRecibo
from app.cobranza.periodo import texto_a_mes
from app.comunicacion import whatsapp


def comprobantes_del_usuario(usuario):
    return Comprobante.objects.para_usuario(usuario).select_related(
        "unidad__condominio", "revisado_por"
    )


class ColaValidacion(ListView):
    """The proofs of active condominios, filtered and paginated (task 1B.4).

    By default, the pending ones, oldest first (CA5, CA26): what the staff
    has to do. Filters by condominio, state and month paid come as GET
    parameters (see `app/cobranza/cola.py`), so a filtered page can be
    bookmarked and works without JavaScript.
    """

    template_name = "cobranza/panel/cola.html"
    context_object_name = "comprobantes"
    paginate_by = cola.POR_PAGINA

    def get_queryset(self):
        self.filtros = cola.FiltrosCola(self.request.GET, usuario=self.request.user)
        comprobantes = cola.filtrar(
            Comprobante.objects.para_usuario(self.request.user), self.filtros
        )
        return cola.con_datos_de_fila(comprobantes)

    def paginate_queryset(self, queryset, page_size):
        # get_page() never fails: a page that is not a number shows the
        # first one, and a page past the end (for example after validating
        # the last proofs of the last page) shows the last one, instead of
        # the 404 of ListView.
        paginator = self.get_paginator(queryset, page_size)
        pagina = paginator.get_page(self.request.GET.get(self.page_kwarg))
        return paginator, pagina, pagina.object_list, pagina.has_other_pages()

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        colores = cola.colores_de_condominios(self.request.user)
        for comprobante in contexto["comprobantes"]:
            cola.preparar_fila(comprobante, colores)
        contexto["filtros"] = self.filtros
        contexto["ver_pendientes"] = (
            self.filtros.estado_elegido == Comprobante.Estado.PENDIENTE
        )
        return contexto


def form_validar_de(comprobante, data=None):
    """The validation form of a proof.

    The owner and the fee come from the upload date (decision of 1.7). The
    month starts at the one the owner declared (task 1B.1); proofs uploaded
    before that question use the upload month. The payment options start
    as in the last receipt of the unit (task 1B.8).

    The special fees offered are those with an installment in the month
    paid: once the staff corrects "Mes que paga" and presses a button, the
    month sent is the one that counts (review of phase 1B). A month that
    cannot be read leaves the declared one, and the form shows its error.
    """
    fecha = timezone.localdate(comprobante.fecha_subida)
    mes = comprobante.mes_declarado
    if data is not None:
        try:
            mes = texto_a_mes(data.get("mes", ""))
        except ValueError:
            pass
    return ValidarComprobanteForm(
        data,
        comprobante=comprobante,
        fecha=fecha,
        mes=mes,
        anterior=forma_de_pago_anterior(comprobante.unidad),
    )


def render_detalle(
    request, comprobante, form_validar=None, form_rechazo=None, status=200
):
    """The proof page: file, duplicates, validation form and rejection."""
    recibos = list(
        comprobante.recibos.select_related("unidad")
        .prefetch_related(
            Prefetch(
                "versiones",
                queryset=VersionRecibo.objects.select_related("corregido_por"),
            )
        )
        .order_by("folio")
    )
    for recibo in recibos:
        # Full private link for the owner (R20), to copy or send (1.13).
        recibo.enlace_publico = request.build_absolute_uri(recibo.ruta_descarga())
        # WhatsApp button (H4): the owner to send it to and the last send.
        recibo.condomino = whatsapp.condomino_del_recibo(recibo)
        recibo.ultimo_envio = recibo.envios.select_related("enviado_por").first()
    contexto = {
        "comprobante": comprobante,
        "nombre_condomino": cola.nombre_condomino_de(comprobante, recibos),
        "duplicados": comprobante.duplicados().order_by("-fecha_subida"),
        "recibos": recibos,
    }
    if comprobante.estado == Comprobante.Estado.PENDIENTE:
        form_validar = form_validar or form_validar_de(comprobante)
        contexto["form_validar"] = form_validar
        montos = form_validar.montos()
        contexto["montos"] = montos
        contexto["pks_separados"] = (
            {recibo.cuota.pk for recibo in montos.recibos_separados}
            if montos
            else set()
        )
        contexto["form_rechazo"] = form_rechazo or RechazarComprobanteForm()
    return render(request, "cobranza/panel/detalle.html", contexto, status=status)


def detalle(request, pk):
    """A proof in any state: the duplicate links also lead to old ones."""
    comprobante = get_object_or_404(comprobantes_del_usuario(request.user), pk=pk)
    return render_detalle(request, comprobante)


# The detail page shows the file inside an <object> (PDF). Django answers
# "X-Frame-Options: DENY" by default, which forbids that even on the same
# site. SAMEORIGIN allows only pages of this same site to embed it: another
# site still cannot frame it (clickjacking stays blocked).
@xframe_options_sameorigin
def archivo(request, pk):
    """The proof file itself, only for the staff of its Administradora.

    Sent "inline" so the browser shows it instead of downloading it; the
    detail page embeds it (task 1B.5).
    """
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
    # Uploaded by anyone with a link: if a file hid a script, the browser
    # runs it in a sandbox (no scripts, no access to this site), never as a
    # page of the panel. The <object> of the detail page still shows the
    # PDF, and images are not affected.
    respuesta["Content-Security-Policy"] = "sandbox"
    return respuesta


@require_POST
def calcular(request, pk):
    """Recomputes the amounts of the validation form (task 1.8).

    It saves nothing: it shows the same page with the late fee and the
    totals of what the staff typed. The page script gives the same preview
    while typing; this button works even without JavaScript, and its result
    is the one that counts.
    """
    comprobante = get_object_or_404(comprobantes_del_usuario(request.user), pk=pk)
    if comprobante.estado != Comprobante.Estado.PENDIENTE:
        messages.warning(request, "Este comprobante ya no está pendiente.")
        return redirect("validacion:detalle", pk=comprobante.pk)
    form = form_validar_de(comprobante, request.POST)
    status = 200 if form.is_valid() else 400
    return render_detalle(request, comprobante, form_validar=form, status=status)


@require_GET
def total_en_letra_vista(request):
    """The total in words of `?total=`, for the preview while typing.

    The words of the receipt (R7) are written only by app/cobranza/letra.py:
    the page script asks here instead of repeating that code. It reads and
    saves nothing, so it needs no proof; the session check still applies.
    """
    try:
        letra = total_en_letra(request.GET.get("total", ""))
    except (ArithmeticError, ValueError):
        return JsonResponse({"error": "Total no válido."}, status=400)
    return JsonResponse({"letra": letra})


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


@require_POST
def validar(request, pk):
    """Validates a pending proof and issues its receipts (H3, CA16).

    Folios, receipts, PDFs and the new state of the proof are saved in one
    transaction (`emitir_recibos`): all of them or none.
    """
    comprobante = get_object_or_404(comprobantes_del_usuario(request.user), pk=pk)
    if comprobante.estado != Comprobante.Estado.PENDIENTE:
        messages.warning(request, "Este comprobante ya no está pendiente.")
        return redirect("validacion:detalle", pk=comprobante.pk)
    form = form_validar_de(comprobante, request.POST)
    if form.is_valid():
        montos = form.montos()
        if montos.total <= 0 and not montos.recibos_separados:
            form.add_error(
                None, "Todos los montos están en cero: no hay ningún recibo que emitir."
            )
    if not form.is_valid():
        return render_detalle(request, comprobante, form_validar=form, status=400)

    try:
        recibos = emitir_recibos(comprobante, request.user, form.datos_validacion())
    except ComprobanteNoPendiente:
        messages.warning(request, "Otra persona ya revisó este comprobante.")
        return redirect("validacion:detalle", pk=comprobante.pk)

    folios = ", ".join(str(recibo.folio) for recibo in recibos)
    texto = "Recibo emitido" if len(recibos) == 1 else "Recibos emitidos"
    messages.success(request, f"{texto} para {comprobante.unidad}: folio {folios}.")
    return redirect("validacion:detalle", pk=comprobante.pk)


def recibo_pdf(request, pk):
    """The PDF of a receipt, only for the staff of its Administradora.

    The owner opens it by its private link instead (`views.descargar_recibo`).
    """
    recibo = get_object_or_404(Recibo.objects.para_usuario(request.user), pk=pk)
    return respuesta_pdf(recibo.pdf, f"recibo-{recibo.folio}.pdf")


def version_pdf(request, pk, numero):
    """The PDF of a version replaced by a correction (R4). Staff only.

    No private link leads here: the owner only gets the version in force.
    """
    version = get_object_or_404(
        VersionRecibo.objects.para_usuario(request.user).select_related("recibo"),
        recibo_id=pk,
        numero=numero,
    )
    return respuesta_pdf(
        version.pdf, f"recibo-{version.recibo.folio}-version-{numero}.pdf"
    )


def respuesta_pdf(archivo_pdf, nombre):
    try:
        abierto = archivo_pdf.open("rb")
    except FileNotFoundError as error:
        raise Http404("El PDF del recibo no se encuentra.") from error
    respuesta = FileResponse(abierto, content_type="application/pdf", filename=nombre)
    respuesta["Cache-Control"] = "private, no-store"
    return respuesta


@require_http_methods(["GET", "POST"])
def corregir(request, pk):
    """Correct an issued receipt, keeping its folio (H7, R4).

    GET shows the form with what the receipt says; POST issues the new
    version and archives the previous one (`corregir_recibo`).
    """
    recibo = get_object_or_404(
        Recibo.objects.para_usuario(request.user).select_related("unidad"), pk=pk
    )
    form = CorregirReciboForm(request.POST or None, recibo=recibo)
    if form.is_valid():
        try:
            corregido = corregir_recibo(
                recibo,
                request.user,
                form.cambios(),
                motivo=form.cleaned_data["motivo"],
                version=form.cleaned_data["version"],
            )
        except VersionDesactualizada:
            messages.warning(
                request,
                f"Otra persona corrigió el recibo {recibo.folio} mientras tanto. "
                "No se guardó tu corrección: revisa cómo quedó.",
            )
            return redirect("validacion:detalle", pk=recibo.comprobante_id)
        except SinCambios:
            form.add_error(None, "No cambiaste ningún dato del recibo.")
        else:
            messages.success(
                request,
                f"Recibo {corregido.folio} corregido (versión {corregido.version}). "
                "Falta enviarlo al condómino.",
            )
            return redirect("validacion:detalle", pk=recibo.comprobante_id)
    return render(
        request,
        "cobranza/panel/corregir.html",
        {"form": form, "recibo": recibo},
        status=400 if form.is_bound else 200,
    )


@require_POST
def enviar_whatsapp(request, pk):
    """Record the send and open WhatsApp with the message written (H4).

    A POST form, not a plain link, because it saves data: a browser preview
    or a prefetch must never mark a receipt as sent. The form opens in a new
    tab, so the panel stays open. Pressing it again resends (CA22).
    """
    recibo = get_object_or_404(
        Recibo.objects.para_usuario(request.user).select_related(
            "unidad__condominio", "administradora"
        ),
        pk=pk,
    )
    telefono = whatsapp.telefono_del_recibo(recibo)
    if not telefono:
        messages.error(
            request,
            f"El recibo {recibo.folio} no se envió: el condómino no tiene "
            "teléfono de WhatsApp registrado.",
        )
        return redirect("validacion:detalle", recibo.comprobante_id)

    enlace_subida = (
        request.build_absolute_uri(whatsapp.ruta_subida(recibo.unidad))
        if whatsapp.puede_subir(recibo.unidad)
        else ""
    )
    texto = whatsapp.mensaje(
        recibo,
        enlace_pdf=request.build_absolute_uri(recibo.ruta_descarga()),
        enlace_subida=enlace_subida,
        firma=recibo.administradora.nombre,
    )
    whatsapp.registrar_envio(recibo, request.user, telefono)
    return redirect(whatsapp.enlace_wa_me(telefono, texto))


def exportar_recibos(request):
    """Download the receipts of a month or a date range as .xlsx (task 1B.12).

    A GET form: with no parameters it shows the form; with them, it returns
    the file, or the form with its errors (status 400). Only the user's own
    receipts: a condominio of another Administradora is not a valid choice.
    """
    if "periodo" not in request.GET:
        form = exportacion.ExportarRecibosForm(usuario=request.user)
        return render(request, "cobranza/panel/exportar.html", {"form": form})

    form = exportacion.ExportarRecibosForm(request.GET, usuario=request.user)
    if not form.is_valid():
        return render(
            request, "cobranza/panel/exportar.html", {"form": form}, status=400
        )

    desde, hasta = form.fechas
    recibos = exportacion.recibos_a_exportar(
        request.user, desde, hasta, form.cleaned_data.get("condominio")
    )
    respuesta = HttpResponse(
        exportacion.libro_de_recibos(recibos), content_type=exportacion.TIPO_XLSX
    )
    respuesta["Content-Disposition"] = f'attachment; filename="{form.nombre_archivo()}"'
    # Names and amounts of people: never kept by a shared cache.
    respuesta["Cache-Control"] = "private, no-store"
    return respuesta
