"""Staff screens to manage condominios, units, owners and fees (H5).

Every view reads its data through `para_usuario`, so an object of another
Administradora is simply not found: the user gets a 404 and cannot even tell
that it exists (R21). Actions that change data without a form (deactivate,
reactivate, regenerate a link code) only accept POST, so a link or a page preload cannot trigger them.

No login check here: LoginRequiredMiddleware already requires a session.
"""

from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, OuterRef, Prefetch, Subquery
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import (
    CreateView,
    DetailView,
    FormView,
    ListView,
    UpdateView,
)

from app.cobranza import historial
from app.condominios.forms import (
    CondominioForm,
    CondominoForm,
    CuotaExtraordinariaForm,
    CuotaUnidadForm,
    CuotaVariasUnidadesForm,
    UnidadForm,
    UnidadNuevaForm,
)
from app.condominios.models import (
    Condominio,
    Condomino,
    CuotaExtraordinaria,
    CuotaExtraordinariaUnidad,
    CuotaUnidad,
    Unidad,
)

PLANTILLA_FORMULARIO = "condominios/formulario.html"


class DatosDelUsuarioMixin:
    """Querysets limited to the Administradora of the logged-in user (R21)."""

    def condominios(self):
        return Condominio.objects.para_usuario(self.request.user)

    def unidades(self):
        return Unidad.objects.para_usuario(self.request.user).select_related(
            "condominio"
        )

    def condominos(self):
        return Condomino.objects.para_usuario(self.request.user).select_related(
            "unidad__condominio"
        )

    def cuotas_extraordinarias(self):
        return CuotaExtraordinaria.objects.para_usuario(
            self.request.user
        ).select_related("condominio")


class FormularioMixin(SuccessMessageMixin):
    """Fills the shared form template: page title and the "Cancel" link."""

    titulo = ""

    def get_url_cancelar(self):
        raise NotImplementedError

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["titulo"] = self.titulo
        contexto["url_cancelar"] = self.get_url_cancelar()
        return contexto


# --- Condominios ------------------------------------------------------------


class CondominioLista(DatosDelUsuarioMixin, ListView):
    """Active condominios; with ?bajas=1, the deactivated ones (CA26)."""

    template_name = "condominios/condominio_lista.html"
    context_object_name = "condominios"

    def get_queryset(self):
        self.ver_bajas = self.request.GET.get("bajas") == "1"
        condominios = self.condominios().annotate(num_unidades=Count("unidades"))
        if self.ver_bajas:
            return condominios.dados_de_baja()
        return condominios.activos()

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["ver_bajas"] = self.ver_bajas
        return contexto


class CondominioCrear(DatosDelUsuarioMixin, FormularioMixin, CreateView):
    form_class = CondominioForm
    template_name = PLANTILLA_FORMULARIO
    titulo = "Nuevo condominio"
    success_message = "Condominio «%(nombre)s» creado."

    def dispatch(self, request, *args, **kwargs):
        # Technical support accounts have no Administradora: the new
        # condominio would belong to nobody.
        if getattr(request.user, "administradora_id", None) is None:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = Condominio(administradora=self.request.user.administradora)
        return kwargs

    def get_url_cancelar(self):
        return reverse("condominios:lista")


class CondominioEditar(DatosDelUsuarioMixin, FormularioMixin, UpdateView):
    form_class = CondominioForm
    template_name = PLANTILLA_FORMULARIO
    success_message = "Cambios guardados."

    def get_queryset(self):
        return self.condominios()

    @property
    def titulo(self):
        return f"Editar {self.object}"

    def get_url_cancelar(self):
        return self.object.get_absolute_url()


def resumen_de_cuotas(unidades, fecha):
    """The maintenance fees in force on `fecha`, grouped by amount.

    The fee is per unit (R14), but most condominios charge the same to all
    of them: the condominio page shows "$1500.00 · 12 unidades" instead of
    one line per unit. Units without a fee come last (monto None). Units
    that were deactivated are left out.
    """
    grupos = {}
    for unidad in unidades:
        if not unidad.activa:
            continue
        cuota = unidad.cuota_vigente(fecha)
        monto = cuota.monto if cuota else None
        grupos.setdefault(monto, []).append(unidad.identificador)
    return [
        {"monto": monto, "unidades": grupos[monto]}
        for monto in sorted(grupos, key=lambda m: (m is None, m or 0))
    ]


class CondominioDetalle(DatosDelUsuarioMixin, DetailView):
    template_name = "condominios/condominio_detalle.html"
    context_object_name = "condominio"

    def get_queryset(self):
        return self.condominios()

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        hoy = timezone.localdate()
        # The current owner of each unit in the same query (task 1B.4): the
        # staff finds units by the people they know. Panel only (R18).
        condomino = Condomino.objects.filter(unidad=OuterRef("pk")).vigentes_en(hoy)
        unidades = list(
            self.object.unidades.annotate(
                nombre_condomino=Subquery(condomino.values("nombre")[:1])
            ).order_by("identificador")
        )
        contexto["unidades"] = unidades
        contexto["hoy"] = hoy
        contexto["cuotas_de_mantenimiento"] = resumen_de_cuotas(unidades, hoy)
        # Units of each special fee (task 1B.7): an empty list means "every
        # unit, common amount".
        contexto["cuotas_extraordinarias"] = [
            {
                "cuota": cuota,
                "parcialidad": cuota.parcialidad_texto(hoy),
                "terminada": cuota.ha_terminado(hoy),
                "unidades": list(cuota.montos_por_unidad.all()),
            }
            for cuota in self.object.cuotas_extraordinarias.order_by(
                "-activa", "primer_mes", "descripcion"
            ).prefetch_related(
                Prefetch(
                    "montos_por_unidad",
                    queryset=CuotaExtraordinariaUnidad.objects.select_related(
                        "unidad"
                    ).order_by("unidad__identificador"),
                )
            )
        ]
        return contexto


class CondominioBaja(DatosDelUsuarioMixin, View):
    """Deactivates a condominio (R16). Its data stays: nothing is deleted."""

    def post(self, request, pk):
        condominio = get_object_or_404(self.condominios(), pk=pk)
        if condominio.activo:
            condominio.fecha_baja = timezone.localdate()
            condominio.save(update_fields=["fecha_baja"])
            messages.success(request, f"Condominio «{condominio}» dado de baja.")
        return redirect(condominio)


class CondominioReactivar(DatosDelUsuarioMixin, View):
    """Undoes a deactivation, for example one done by mistake."""

    def post(self, request, pk):
        condominio = get_object_or_404(self.condominios(), pk=pk)
        if not condominio.activo:
            condominio.fecha_baja = None
            condominio.save(update_fields=["fecha_baja"])
            messages.success(request, f"Condominio «{condominio}» reactivado.")
        return redirect(condominio)


# --- Unidades ---------------------------------------------------------------


class UnidadCrear(DatosDelUsuarioMixin, FormularioMixin, CreateView):
    """Adds a unit to an active condominio (a deactivated one gets 404).

    The same form takes the current owner (name and WhatsApp): the unit and
    its Condomino are saved together, from today on, or not at all.
    """

    form_class = UnidadNuevaForm

    def form_valid(self, form):
        with transaction.atomic():
            respuesta = super().form_valid(form)
            nombre = form.cleaned_data["condomino_nombre"].strip()
            if nombre:
                Condomino.objects.create(
                    unidad=self.object,
                    nombre=nombre,
                    telefono_whatsapp=form.cleaned_data["condomino_telefono"],
                    fecha_inicio=timezone.localdate(),
                )
        return respuesta

    template_name = PLANTILLA_FORMULARIO
    success_message = "Unidad «%(identificador)s» creada."

    def dispatch(self, request, *args, **kwargs):
        self.condominio = get_object_or_404(
            self.condominios().activos(), pk=kwargs["condominio_pk"]
        )
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = Unidad(condominio=self.condominio)
        return kwargs

    @property
    def titulo(self):
        return f"Nueva unidad en {self.condominio}"

    def get_url_cancelar(self):
        return self.condominio.get_absolute_url()


class UnidadEditar(DatosDelUsuarioMixin, FormularioMixin, UpdateView):
    form_class = UnidadForm
    template_name = PLANTILLA_FORMULARIO
    success_message = "Cambios guardados."

    def get_queryset(self):
        return self.unidades()

    @property
    def titulo(self):
        return f"Editar unidad {self.object}"

    def get_url_cancelar(self):
        return self.object.get_absolute_url()


class UnidadDetalle(DatosDelUsuarioMixin, DetailView):
    template_name = "condominios/unidad_detalle.html"
    context_object_name = "unidad"

    def get_queryset(self):
        return self.unidades()

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        hoy = timezone.localdate()
        actual = self.object.condomino_vigente(hoy)
        contexto["condomino_actual"] = actual
        # The owner is edited from the unit; the earlier ones stay as history.
        # One registered from a later date (a sale already signed) is not an
        # earlier one: it has its own list, so it can still be edited.
        otros = self.object.condominos.exclude(pk=getattr(actual, "pk", None))
        contexto["condominos_proximos"] = otros.filter(fecha_inicio__gt=hoy).order_by(
            "fecha_inicio"
        )
        contexto["condominos_anteriores"] = otros.filter(fecha_inicio__lte=hoy)
        contexto["listas_de_condominos"] = (
            ("Próximos condóminos", contexto["condominos_proximos"]),
            ("Condóminos anteriores", contexto["condominos_anteriores"]),
        )
        contexto["cuotas"] = self.object.cuotas.all()
        contexto["cuota_vigente"] = self.object.cuota_vigente(hoy)
        # Payment history (task 1B.11): receipts issued and open proofs.
        # Each list has its own page parameter (see historial.PARAMETRO_*).
        contexto["recibos"] = historial.recibos_de_unidad(
            self.object, self.request.GET.get(historial.PARAMETRO_RECIBOS)
        )
        contexto["comprobantes_abiertos"] = historial.comprobantes_abiertos(
            self.object, self.request.GET.get(historial.PARAMETRO_COMPROBANTES)
        )
        return contexto


class UnidadRegenerarCodigo(DatosDelUsuarioMixin, View):
    """Gives the unit a new link code: the old upload link stops working."""

    def post(self, request, pk):
        unidad = get_object_or_404(self.unidades(), pk=pk)
        unidad.regenerar_codigo_enlace()
        messages.success(
            request, "Código de enlace regenerado. El enlace anterior ya no sirve."
        )
        return redirect(unidad)


# --- Condóminos and fees (both hang from a unit) ------------------------------


class DeUnaUnidadMixin(DatosDelUsuarioMixin, FormularioMixin):
    """Create view of an object that belongs to the unit given in the URL."""

    template_name = PLANTILLA_FORMULARIO

    def dispatch(self, request, *args, **kwargs):
        self.unidad = get_object_or_404(self.unidades(), pk=kwargs["unidad_pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.form_class._meta.model(unidad=self.unidad)
        return kwargs

    def get_success_url(self):
        return self.unidad.get_absolute_url()

    def get_url_cancelar(self):
        return self.unidad.get_absolute_url()


class CondominoCrear(DeUnaUnidadMixin, CreateView):
    form_class = CondominoForm
    success_message = "Condómino «%(nombre)s» agregado."

    @property
    def titulo(self):
        return f"Nuevo condómino de {self.unidad}"


class CondominoEditar(DatosDelUsuarioMixin, FormularioMixin, UpdateView):
    form_class = CondominoForm
    template_name = PLANTILLA_FORMULARIO
    success_message = "Cambios guardados."

    def get_queryset(self):
        return self.condominos()

    @property
    def titulo(self):
        return f"Editar condómino de {self.object.unidad}"

    def get_success_url(self):
        return self.object.unidad.get_absolute_url()

    def get_url_cancelar(self):
        return self.object.unidad.get_absolute_url()


class CuotaCrear(DeUnaUnidadMixin, CreateView):
    """Adds a fee from a date on. Fees are never edited (base of CA18)."""

    form_class = CuotaUnidadForm
    success_message = "Cuota de $%(monto)s registrada."

    @property
    def titulo(self):
        return f"Nueva cuota de {self.unidad}"


class CuotaVariasUnidades(DatosDelUsuarioMixin, FormularioMixin, FormView):
    """The same fee for several units of an active condominio (task 1B.6).

    Saves one CuotaUnidad per checked unit (R14 does not change), all in one
    transaction: either every fee is saved or none.
    """

    form_class = CuotaVariasUnidadesForm
    template_name = "condominios/cuota_varias_unidades.html"

    def dispatch(self, request, *args, **kwargs):
        self.condominio = get_object_or_404(
            self.condominios().activos(), pk=kwargs["condominio_pk"]
        )
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["condominio"] = self.condominio
        return kwargs

    @property
    def titulo(self):
        return f"Nueva cuota de mantenimiento de {self.condominio}"

    def form_valid(self, form):
        monto = form.cleaned_data["monto"]
        fecha = form.cleaned_data["vigente_desde"]
        unidades = form.cleaned_data["unidades"]
        with transaction.atomic():
            CuotaUnidad.objects.bulk_create(
                CuotaUnidad(unidad=unidad, monto=monto, vigente_desde=fecha)
                for unidad in unidades
            )
        cuantas = len(unidades)
        texto = "1 unidad" if cuantas == 1 else f"{cuantas} unidades"
        messages.success(
            self.request,
            f"Cuota de ${monto} desde el {fecha:%d/%m/%Y} registrada en {texto}.",
        )
        return redirect(self.condominio)

    def get_url_cancelar(self):
        return self.condominio.get_absolute_url()


# --- Cuotas extraordinarias (hang from a condominio) -------------------------


class CuotaExtraordinariaCrear(DatosDelUsuarioMixin, FormularioMixin, CreateView):
    """Adds a special fee to an active condominio (R11).

    The form also chooses the units it applies to and the amount of each
    one (task 1B.7).

    There is no edit screen, as with unit fees: a mistake is fixed by
    deactivating the fee and creating a new one (task 2.6).
    """

    form_class = CuotaExtraordinariaForm
    template_name = "condominios/cuota_extraordinaria_form.html"
    success_message = "Cuota extraordinaria «%(descripcion)s» creada."

    def form_valid(self, form):
        # The fee and the rows of its units are saved together, or not at all.
        with transaction.atomic():
            return super().form_valid(form)

    def dispatch(self, request, *args, **kwargs):
        self.condominio = get_object_or_404(
            self.condominios().activos(), pk=kwargs["condominio_pk"]
        )
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = CuotaExtraordinaria(condominio=self.condominio)
        return kwargs

    @property
    def titulo(self):
        return f"Nueva cuota extraordinaria en {self.condominio}"

    def get_success_url(self):
        return self.condominio.get_absolute_url()

    def get_url_cancelar(self):
        return self.condominio.get_absolute_url()


class CuotaExtraordinariaDesactivar(DatosDelUsuarioMixin, View):
    """Stops offering a special fee at validation. Nothing is deleted."""

    def post(self, request, pk):
        cuota = get_object_or_404(self.cuotas_extraordinarias(), pk=pk)
        if cuota.activa:
            cuota.activa = False
            cuota.save(update_fields=["activa"])
            messages.success(request, f"Cuota «{cuota.descripcion}» desactivada.")
        return redirect(cuota.condominio)


class CuotaExtraordinariaReactivar(DatosDelUsuarioMixin, View):
    """Undoes a deactivation. Only in an active condominio."""

    def post(self, request, pk):
        cuota = get_object_or_404(
            self.cuotas_extraordinarias().filter(condominio__fecha_baja__isnull=True),
            pk=pk,
        )
        if not cuota.activa:
            cuota.activa = True
            cuota.save(update_fields=["activa"])
            messages.success(request, f"Cuota «{cuota.descripcion}» reactivada.")
        return redirect(cuota.condominio)
