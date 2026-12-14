"""Public form to upload a payment proof (H1)."""

import re

from django import forms

from app.cobranza.archivos import validar_archivo_comprobante
from app.cobranza.models import Comprobante
from app.condominios.models import Unidad


class SubirComprobanteForm(forms.ModelForm):
    """Only the file and an optional phone: the unit comes from the link."""

    archivo = forms.FileField(
        label="Foto o PDF del comprobante",
        help_text="JPG, PNG, HEIC o PDF, hasta 10 MB.",
        widget=forms.ClearableFileInput(
            attrs={"accept": "image/jpeg,image/png,image/heic,.heic,application/pdf"}
        ),
    )
    telefono = forms.CharField(
        label="Tu teléfono de WhatsApp (opcional)",
        required=False,
        max_length=25,
        help_text="Solo si quieres que la administración te contacte.",
        widget=forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel"}),
    )

    class Meta:
        model = Comprobante
        fields = ("archivo", "telefono")

    def clean_archivo(self):
        archivo = self.cleaned_data["archivo"]
        validar_archivo_comprobante(archivo)
        return archivo

    def clean_telefono(self):
        # People write phones with spaces, dashes or a leading "+".
        telefono = re.sub(r"[\s\-.()]", "", self.cleaned_data["telefono"])
        telefono = telefono.removeprefix("+")
        if telefono and not re.fullmatch(r"[0-9]{10,15}", telefono):
            raise forms.ValidationError(
                "Escribe tu teléfono con 10 dígitos, por ejemplo 55 1234 5678."
            )
        return telefono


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
        fields = ("unidad", "archivo", "telefono")

    def __init__(self, *args, condominio, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unidad"].queryset = condominio.unidades.filter(
            activa=True
        ).order_by("identificador")
