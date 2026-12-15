"""Staff forms of the validation queue (H2).

The validation form is shown pre-filled so the staff checks a proof in a few
seconds. It only has the options that are active in the condominio (R10,
CA6, CA9). Since task 1.8 it computes the late fee and the totals (CA7,
CA8), but it does not validate anything yet: folios (1.9) and the receipt
(1.11) come next, and then the "Validar" button.
"""

from django import forms

from app.cobranza.montos import calcular_montos
from app.condominios.models import Condominio, CuotaExtraordinaria

PREFIJO_EXTRAORDINARIA = "extraordinaria_"


class ValidarComprobanteForm(forms.Form):
    """Pre-filled validation form of one proof.

    `fecha` is the date the proof was uploaded: it gives the month being
    paid, the fee in force and the owner of that moment.
    """

    condomino = forms.CharField(label="Condómino", max_length=200)
    mantenimiento = forms.DecimalField(
        label="Mantenimiento",
        max_digits=10,
        decimal_places=2,
        min_value=0,
        widget=forms.NumberInput(attrs={"step": "0.01", "data-monto": "mantenimiento"}),
    )
    mes = forms.CharField(
        label="Mes que paga", widget=forms.TextInput(attrs={"type": "month"})
    )

    def __init__(self, *args, comprobante, fecha, **kwargs):
        super().__init__(*args, **kwargs)
        unidad = comprobante.unidad
        condominio = unidad.condominio
        self.condominio = condominio

        condomino = unidad.condomino_vigente(fecha)
        cuota = unidad.cuota_vigente(fecha)
        self.fields["condomino"].initial = condomino.nombre if condomino else ""
        self.fields["mantenimiento"].initial = cuota.monto if cuota else None
        self.fields["mes"].initial = f"{fecha:%Y-%m}"
        self.sin_condomino = condomino is None
        self.sin_cuota = cuota is None

        # Payment options: only those the condominio allows (section 7.3).
        if condominio.permite_varios_meses:
            self.fields["num_meses"] = forms.IntegerField(
                label="Número de meses (varios meses)",
                min_value=1,
                max_value=12,
                initial=1,
            )
        if condominio.permite_anual:
            self.fields["anual"] = forms.BooleanField(
                label="Pago anual", required=False
            )
        if condominio.permite_parcial:
            self.fields["parcial"] = forms.BooleanField(
                label="Pago parcial", required=False
            )
        if condominio.permite_complemento_atrasados:
            self.fields["complemento_atrasados"] = forms.BooleanField(
                label="Complemento o cuotas atrasadas", required=False
            )

        # Special fees: active ones with an installment in the paid month
        # (R11). One that has not started or has finished is not offered.
        self.extraordinarias = []
        for cuota_extra in condominio.cuotas_extraordinarias.filter(activa=True):
            parcialidad = cuota_extra.parcialidad_texto(fecha)
            if not parcialidad:
                continue
            modo = (
                "sumada al mensual"
                if cuota_extra.modo == CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL
                else "recibo separado"
            )
            self.fields[f"{PREFIJO_EXTRAORDINARIA}{cuota_extra.pk}"] = (
                forms.BooleanField(
                    label=(
                        f"{cuota_extra.descripcion}: ${cuota_extra.monto_parcialidad}, "
                        f"parcialidad {parcialidad} ({modo})"
                    ),
                    required=False,
                    initial=True,
                    # Read by the preview script of the detail page.
                    widget=forms.CheckboxInput(
                        attrs={
                            "data-extraordinaria": cuota_extra.modo,
                            "data-monto-parcialidad": cuota_extra.monto_parcialidad,
                        }
                    ),
                )
            )
            self.extraordinarias.append(cuota_extra)

        # Late fee (H2): only where the condominio has a rule. Most of
        # table 7.3 still says "Por definir": they have no late fee for now.
        self.tiene_moratorio = (
            condominio.moratorio_tipo != Condominio.TipoMoratorio.NINGUNO
        )
        if self.tiene_moratorio:
            self.fields["pago_tardio"] = forms.BooleanField(
                label=f"Pago tardío (moratorio: {self.regla_moratorio()})",
                required=False,
                widget=forms.CheckboxInput(attrs={"data-monto": "pago_tardio"}),
            )
            self.fields["moratorio"] = forms.DecimalField(
                label="Moratorio",
                required=False,
                max_digits=10,
                decimal_places=2,
                min_value=0,
                help_text="Vacío: se usa el moratorio propuesto. Escribe 0 para no cobrarlo.",
                widget=forms.NumberInput(
                    attrs={"step": "0.01", "data-monto": "moratorio"}
                ),
            )

    def regla_moratorio(self):
        """The rule in words, e.g. "20 % del mantenimiento" or "$400.00"."""
        valor = self.condominio.moratorio_valor
        if self.condominio.moratorio_tipo == Condominio.TipoMoratorio.PORCENTAJE:
            return f"{valor.normalize():f} % del mantenimiento"
        return f"${valor} fijo"

    def clean(self):
        datos = super().clean()
        if datos.get("moratorio") is not None and not datos.get("pago_tardio"):
            self.add_error(
                "moratorio",
                "Marca «Pago tardío» para cobrar un moratorio, o deja el campo vacío.",
            )
        return datos

    def montos(self):
        """The amounts of this form, or None while they cannot be computed.

        Before submitting, they come from the pre-filled values. Once
        submitted, from the cleaned values, and only if the form is valid.
        """
        if self.is_bound:
            if not self.is_valid():
                return None
            datos = self.cleaned_data
        else:
            datos = {nombre: campo.initial for nombre, campo in self.fields.items()}

        if datos.get("mantenimiento") is None:
            return None
        marcadas = [
            cuota
            for cuota in self.extraordinarias
            if datos.get(f"{PREFIJO_EXTRAORDINARIA}{cuota.pk}")
        ]
        return calcular_montos(
            self.condominio,
            datos["mantenimiento"],
            marcadas,
            pago_tardio=bool(datos.get("pago_tardio")),
            moratorio=datos.get("moratorio"),
        )


class RechazarComprobanteForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo del rechazo",
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": "Escribe el motivo del rechazo."},
        help_text="Por ejemplo: la imagen no se lee, el monto no corresponde.",
    )
