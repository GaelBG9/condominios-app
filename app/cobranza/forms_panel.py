"""Staff forms of the validation queue (H2).

The validation form is shown pre-filled so the staff checks a proof in a few
seconds. It only has the options that are active in the condominio (R10,
CA6, CA9). In task 1.7 it is not submitted yet: amounts (1.8), folios (1.9)
and the receipt (1.11) come next, and then the "Validar" button.
"""

from django import forms

from app.condominios.models import CuotaExtraordinaria

PREFIJO_EXTRAORDINARIA = "extraordinaria_"


class ValidarComprobanteForm(forms.Form):
    """Pre-filled validation form of one proof.

    `fecha` is the date the proof was uploaded: it gives the month being
    paid, the fee in force and the owner of that moment.
    """

    condomino = forms.CharField(label="Condómino", max_length=200)
    mantenimiento = forms.DecimalField(
        label="Mantenimiento", max_digits=10, decimal_places=2, min_value=0
    )
    mes = forms.CharField(
        label="Mes que paga", widget=forms.TextInput(attrs={"type": "month"})
    )

    def __init__(self, *args, comprobante, fecha, **kwargs):
        super().__init__(*args, **kwargs)
        unidad = comprobante.unidad
        condominio = unidad.condominio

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
                )
            )
            self.extraordinarias.append(cuota_extra)


class RechazarComprobanteForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo del rechazo",
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": "Escribe el motivo del rechazo."},
        help_text="Por ejemplo: la imagen no se lee, el monto no corresponde.",
    )
