"""Public pages where owners upload their payment proof (H1).

These pages need no login (`login_not_required`). They show at most
"Condominio – Depto" and never names, amounts or debts (R18).
"""

from django.contrib.auth.decorators import login_not_required
from django.shortcuts import redirect, render
from django.utils.decorators import method_decorator
from django.views import View

from app.cobranza.archivos import huella_de
from app.cobranza.forms import SubirComprobanteForm
from app.cobranza.models import Comprobante
from app.condominios.models import Unidad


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


def enlace_invalido(request):
    return render(request, "cobranza/enlace_invalido.html", status=404)


@method_decorator(login_not_required, name="dispatch")
class SubirPorEnlace(View):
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

        comprobante = form.save(commit=False)
        comprobante.unidad = unidad
        comprobante.entrada = Comprobante.Entrada.ENLACE_DIRECTO
        comprobante.huella = huella_de(form.cleaned_data["archivo"])
        comprobante.save()
        # Redirect after a successful POST: reloading the next page does not
        # upload the file a second time.
        return redirect("comprobantes:recibido", codigo=codigo)


@login_not_required
def recibido(request, codigo):
    """Confirmation after uploading, with a link to upload another proof."""
    unidad = unidad_por_codigo(codigo)
    if unidad is None:
        return enlace_invalido(request)
    return render(request, "cobranza/recibido.html", {"unidad": unidad})
