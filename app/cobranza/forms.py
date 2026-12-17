"""Public form to upload a payment proof (H1)."""

import datetime

from django import forms
from django.utils import timezone

from app.cobranza.archivos import validar_archivo_comprobante
from app.cobranza.models import Comprobante
from app.cobranza.periodo import mes_texto, meses_alrededor
from app.condominios.models import Unidad

# Months offered in "¿Qué mes estás pagando?" around the current one: late
# payments are more common than payments in advance. The staff can correct
# the month when validating, so this list only has to cover usual cases.
MESES_ANTES = 6
MESES_DESPUES = 2


class SubirComprobanteForm(forms.ModelForm):
    """The file and the month being paid: the unit comes from the link.

    No phone is asked: the receipt goes to the phone the administración
    registered for the owner (R17, task 1B.1).
    """

    archivo = forms.FileField(
        label="Foto o PDF del comprobante",
        help_text="JPG, PNG, HEIC o PDF, hasta 10 MB.",
        widget=forms.ClearableFileInput(
            attrs={"accept": "image/jpeg,image/png,image/heic,.heic,application/pdf"}
        ),
    )
    mes_declarado = forms.TypedChoiceField(
        label="¿Qué mes estás pagando?",
        coerce=lambda valor: datetime.datetime.strptime(valor, "%Y-%m").date(),
        error_messages={
            "required": "Elige el mes que estás pagando.",
            "invalid_choice": "Elige un mes de la lista.",
        },
    )

    class Meta:
        model = Comprobante
        fields = ("archivo", "mes_declarado")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Computed on each request, so the list moves with the calendar.
        hoy = timezone.localdate()
        self.fields["mes_declarado"].choices = [
            (f"{mes:%Y-%m}", mes_texto(mes))
            for mes in meses_alrededor(hoy, MESES_ANTES, MESES_DESPUES)
        ]
        self.fields["mes_declarado"].initial = f"{hoy:%Y-%m}"

    def clean_archivo(self):
        archivo = self.cleaned_data["archivo"]
        validar_archivo_comprobante(archivo)
        return archivo


class CampoUnidad(forms.ModelChoiceField):
    """A drop-down of units that shows only "404", never names (R18)."""

    def label_from_instance(self, unidad):
        return unidad.identificador


class SubirComprobanteEligiendoUnidadForm(SubirComprobanteForm):
    """Entry B: the owner also chooses the unit of the chosen condominio.

    The list only offers the active units of that condominio. A tampered
    request with any other unit is refused by the form itself, because the
    value is not among the allowed choices.
    """

    unidad = CampoUnidad(
        label="Tu departamento",
        queryset=Unidad.objects.none(),
        empty_label="Elige tu departamento",
        error_messages={
            "required": "Elige tu departamento.",
            "invalid_choice": "Elige un departamento de la lista.",
        },
    )

    class Meta(SubirComprobanteForm.Meta):
        fields = ("unidad", "archivo", "mes_declarado")

    def __init__(self, *args, condominio, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unidad"].queryset = condominio.unidades.filter(
            activa=True
        ).order_by("identificador")
