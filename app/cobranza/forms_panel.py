"""Staff forms of the validation queue (H2).

The validation form is shown pre-filled so the staff checks a proof in a few
seconds. It only has the options that are active in the condominio (R10,
CA6, CA9). It computes the late fee and the totals (CA7, CA8, task 1.8), and
since task 1.11 its "Validar" button issues the receipts with
`datos_validacion()`.
"""

from typing import ClassVar

from django import forms

from app.administradoras.formularios import SinDosPuntos
from app.cobranza.emision import DatosValidacion
from app.cobranza.montos import calcular_montos
from app.cobranza.periodo import texto_a_mes
from app.condominios.models import CuotaExtraordinaria

PREFIJO_EXTRAORDINARIA = "extraordinaria_"
A_TIEMPO = "a_tiempo"
# The surcharges of a condominio (R25) as the staff chooses them.
ETIQUETAS_RECARGO = {
    "recargo_mes": "Tarde en el mes",
    "recargo_mes_siguiente": "A partir del mes siguiente",
}


class PuntualidadSelect(forms.RadioSelect):
    """Radio buttons that carry each surcharge for the preview script."""

    recargos: ClassVar = {}

    def create_option(self, name, value, *args, **kwargs):
        opcion = super().create_option(name, value, *args, **kwargs)
        recargo = self.recargos.get(value)
        if recargo:
            opcion["attrs"]["data-recargo-tipo"] = recargo.tipo
            opcion["attrs"]["data-recargo-valor"] = str(recargo.valor)
        return opcion


def num_meses_de(datos):
    """The months a validation covers: "anual" is twelve (task 1.11)."""
    return 12 if datos.get("anual") else datos.get("num_meses") or 1


class ValidarComprobanteForm(SinDosPuntos, forms.Form):
    """Pre-filled validation form of one proof.

    `fecha` is the date the proof was uploaded: it gives the fee in force
    and the owner of that moment. `mes` is the month the owner declared
    (task 1B.1): the "Mes que paga" field starts there, and the staff can
    change it. Without it (proofs uploaded before that question) the field
    starts at the month of `fecha`.

    `anterior` is the payment shape of the unit's last validation (task
    1B.8, `app.cobranza.forma_pago`): the payment options start as they
    were then, but only those the condominio still allows (R10). Without
    it, the form starts as a plain monthly payment.

    The maintenance proposed is the fee in force times the number of
    months (R24): 3 months of a $1,000 fee propose $3,000. The staff can
    change it. The proposal also travels in the hidden field
    `mantenimiento_propuesto`: if the months change and the amount is
    still the old proposal, `clean()` updates it and says so, so an
    amount for one month is never issued for several by mistake. An
    amount typed by hand is never changed.
    """

    condomino = forms.CharField(label="Condómino", max_length=200)
    mantenimiento = forms.DecimalField(
        label="Mantenimiento",
        max_digits=10,
        decimal_places=2,
        min_value=0,
        widget=forms.NumberInput(attrs={"step": "0.01", "data-monto": "mantenimiento"}),
    )
    mantenimiento_propuesto = forms.DecimalField(
        required=False,
        max_digits=12,
        decimal_places=2,
        widget=forms.HiddenInput(attrs={"data-monto": "mantenimiento_propuesto"}),
    )
    mes = forms.CharField(
        label="Mes que paga", widget=forms.TextInput(attrs={"type": "month"})
    )
    nota = forms.CharField(
        label="Nota en el recibo (opcional)",
        max_length=100,
        required=False,
        help_text="Se imprime después del mes, por ejemplo «COMPLEMENTO».",
    )

    def __init__(self, *args, comprobante, fecha, mes=None, anterior=None, **kwargs):
        super().__init__(*args, **kwargs)
        unidad = comprobante.unidad
        condominio = unidad.condominio
        self.condominio = condominio

        condomino = unidad.condomino_vigente(fecha)
        cuota = unidad.cuota_vigente(fecha)
        self.fields["condomino"].initial = condomino.nombre if condomino else ""
        self.cuota = cuota
        mes = mes or fecha.replace(day=1)
        self.fields["mes"].initial = f"{mes:%Y-%m}"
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
        self.anterior = anterior
        if anterior:
            self.prellenar_opciones(anterior)
        self.proponer_mantenimiento()

        # Special fees: active ones with an installment in the month paid
        # (R11), the one the field starts at. One that has not started or
        # has finished is not offered, nor one that does not apply to this
        # unit (task 1B.7). Each one carries the amount of this unit in
        # `monto_unidad`: its own, or the common one.
        self.extraordinarias = []
        # Fees of the unit without an installment in that month: not
        # offered, but `clean()` refuses one sent checked (see there).
        self.sin_parcialidad = []
        activas = condominio.cuotas_extraordinarias.filter(
            activa=True
        ).prefetch_related("montos_por_unidad")
        for cuota_extra in activas:
            monto = cuota_extra.monto_para(unidad)
            if monto is None:
                continue
            if cuota_extra.parcialidad_texto(mes):
                cuota_extra.monto_unidad = monto
                self.extraordinarias.append(cuota_extra)
            else:
                self.sin_parcialidad.append(cuota_extra)
        # A receipt only keeps the sum of the fees added to the monthly fee:
        # with more than one, the last receipt cannot tell which ones were
        # paid. They start checked, as without a last receipt, and the hint
        # asks to check them (review of phase 1B).
        sumadas = [
            c
            for c in self.extraordinarias
            if c.modo == CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL
        ]
        self.sumadas_sin_prellenar = bool(anterior) and len(sumadas) > 1
        for cuota_extra in self.extraordinarias:
            parcialidad = cuota_extra.parcialidad_texto(mes)
            monto = cuota_extra.monto_unidad
            if not anterior or (self.sumadas_sin_prellenar and cuota_extra in sumadas):
                marcada = True
            else:
                # Left out only if it was left out last time (1B.8).
                marcada = anterior.incluyo(cuota_extra)
            modo = (
                "sumada al mensual"
                if cuota_extra.modo == CuotaExtraordinaria.Modo.SUMADA_AL_MENSUAL
                else "recibo separado"
            )
            self.fields[f"{PREFIJO_EXTRAORDINARIA}{cuota_extra.pk}"] = (
                forms.BooleanField(
                    label=(
                        f"{cuota_extra.descripcion}: ${monto}, "
                        f"parcialidad {parcialidad} ({modo})"
                    ),
                    required=False,
                    initial=marcada,
                    # Read by the preview script of the detail page.
                    widget=forms.CheckboxInput(
                        attrs={
                            "data-extraordinaria": cuota_extra.modo,
                            "data-monto-parcialidad": monto,
                        }
                    ),
                )
            )

        # Surcharges (R25): only those turned on in the condominio; without
        # any, nothing is asked. The staff chooses: the day from which a
        # payment is late is not known yet (open question 3).
        recargos = condominio.recargos
        self.tiene_moratorio = bool(recargos)
        if self.tiene_moratorio:
            # With a single surcharge there is nothing to tell apart.
            etiquetas = (
                ETIQUETAS_RECARGO
                if len(recargos) > 1
                else dict.fromkeys(recargos, "Tarde")
            )
            self.fields["puntualidad"] = forms.ChoiceField(
                label="¿Cuándo pagó?",
                choices=[
                    (A_TIEMPO, "A tiempo"),
                    *(
                        (campo, f"{etiquetas[campo]} (recargo: {recargo})")
                        for campo, recargo in recargos.items()
                    ),
                ],
                initial=A_TIEMPO,
                widget=PuntualidadSelect,
            )
            # After the field exists: Django copies the widget.
            self.fields["puntualidad"].widget.recargos = recargos
            self.fields["moratorio"] = forms.DecimalField(
                label="Recargo",
                required=False,
                max_digits=10,
                decimal_places=2,
                min_value=0,
                help_text="Vacío: se usa el recargo propuesto. Escribe 0 para no cobrarlo.",
                widget=forms.NumberInput(
                    attrs={"step": "0.01", "data-monto": "moratorio"}
                ),
            )

    def prellenar_opciones(self, anterior):
        """Start the payment options as in the last validation (task 1B.8).

        Only fields that exist are touched: an option the condominio no
        longer allows is not in the form, so it is never proposed (R10).
        Twelve months are "anual" where allowed, else twelve months.
        """
        if anterior.anual and "anual" in self.fields:
            self.fields["anual"].initial = True
        elif "num_meses" in self.fields:
            self.fields["num_meses"].initial = min(anterior.num_meses, 12)
        if "parcial" in self.fields:
            self.fields["parcial"].initial = anterior.parcial
        if "complemento_atrasados" in self.fields:
            self.fields["complemento_atrasados"].initial = anterior.complemento

    def proponer_mantenimiento(self):
        """The fee in force times the months the form starts with (R24)."""
        if self.cuota is None:
            return
        iniciales = {nombre: campo.initial for nombre, campo in self.fields.items()}
        propuesto = self.cuota.monto * num_meses_de(iniciales)
        self.fields["mantenimiento"].initial = propuesto
        self.fields["mantenimiento_propuesto"].initial = propuesto
        # Read by the preview script, which keeps the proposal in step with
        # the months while the staff types.
        self.fields["mantenimiento"].widget.attrs["data-cuota"] = self.cuota.monto
        if "num_meses" in self.fields or "anual" in self.fields:
            self.fields["mantenimiento"].help_text = (
                f"Propuesto: cuota de ${self.cuota.monto} × número de meses. "
                "Puedes cambiarlo."
            )

    def revisar_mantenimiento_propuesto(self, datos):
        """Update a stale proposal after the months changed (R24).

        Without JavaScript nothing follows the months while typing. If the
        amount sent is still the proposal shown and the months changed, the
        form comes back with the new proposal and a notice, instead of
        issuing one month's amount for several months.
        """
        enviado = datos.get("mantenimiento_propuesto")
        if (
            self.cuota is None
            or enviado is None
            or datos.get("mantenimiento") != enviado
            or "num_meses" in self.errors
        ):
            return
        meses = num_meses_de(datos)
        nuevo = self.cuota.monto * meses
        if nuevo == enviado:
            return
        self.data = self.data.copy()
        self.data[self.add_prefix("mantenimiento")] = str(nuevo)
        self.data[self.add_prefix("mantenimiento_propuesto")] = str(nuevo)
        self.add_error(
            "mantenimiento",
            f"Cambiaste el número de meses: el mantenimiento propuesto pasó de "
            f"${enviado} a ${nuevo} (cuota de ${self.cuota.monto} × {meses}). "
            "Revísalo y vuelve a pulsar el botón.",
        )

    @property
    def aviso_prellenado(self):
        """The hint shown above the form, or "" when nothing was pre-filled."""
        opciones = ("num_meses", "anual", "parcial", "complemento_atrasados")
        tiene_opciones = self.extraordinarias or any(o in self.fields for o in opciones)
        if not self.anterior or not tiene_opciones:
            return ""
        aviso = (
            "Prellenado con la forma de pago del último recibo de la unidad "
            f"(folio {self.anterior.folio}, {self.anterior.periodo})."
        )
        if self.sumadas_sin_prellenar:
            aviso += (
                " Hay varias cuotas extraordinarias sumadas al mensual y el "
                "recibo no dice cuáles se pagaron: vienen todas marcadas, "
                "revísalas."
            )
        return aviso

    @staticmethod
    def recargo_elegido(datos):
        """The surcharge chosen, or None for a payment on time."""
        puntualidad = datos.get("puntualidad") or A_TIEMPO
        return None if puntualidad == A_TIEMPO else puntualidad

    def clean_mes(self):
        """Reads "2026-12" (the browser month field) as date(2026, 12, 1)."""
        try:
            return texto_a_mes(self.cleaned_data["mes"])
        except ValueError:
            raise forms.ValidationError(
                "Escribe el mes como AAAA-MM, por ejemplo 2026-12."
            ) from None

    def clean(self):
        datos = super().clean()
        self.revisar_mantenimiento_propuesto(datos)
        if (
            datos.get("moratorio") is not None
            and "puntualidad" not in self.errors
            and self.recargo_elegido(datos) is None
        ):
            self.add_error(
                "moratorio",
                "Elige cuándo pagó para cobrar un recargo, o deja el campo vacío.",
            )
        # The staff changed the month of a form where a fee was checked, and
        # that fee has no installment in the new month: it is no longer
        # offered, so it would be left out in silence. Say it instead.
        casilla = forms.CheckboxInput()
        for cuota in self.sin_parcialidad:
            nombre = self.add_prefix(f"{PREFIJO_EXTRAORDINARIA}{cuota.pk}")
            if casilla.value_from_datadict(self.data, self.files, nombre):
                self.add_error(
                    None,
                    f"La cuota «{cuota.descripcion}» no tiene parcialidad en "
                    "el mes que paga, así que ya no se ofrece: revisa el "
                    "formulario y vuelve a pulsar el botón.",
                )
        # The installment printed is the one of the month paid (decision of
        # 1.3): a checked special fee must have one in that month.
        mes = datos.get("mes")
        if mes:
            for cuota in self.extraordinarias_marcadas(datos):
                if not cuota.parcialidad_texto(mes):
                    self.add_error(
                        None,
                        f"La cuota «{cuota.descripcion}» no tiene parcialidad en "
                        "el mes que paga: desmárcala o corrige el mes.",
                    )
        return datos

    def extraordinarias_marcadas(self, datos):
        return [
            cuota
            for cuota in self.extraordinarias
            if datos.get(f"{PREFIJO_EXTRAORDINARIA}{cuota.pk}")
        ]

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
        return calcular_montos(
            self.condominio,
            datos["mantenimiento"],
            self.extraordinarias_marcadas(datos),
            recargo=self.recargo_elegido(datos),
            moratorio=datos.get("moratorio"),
            montos_unidad={c.pk: c.monto_unidad for c in self.extraordinarias},
        )

    def datos_validacion(self):
        """What the receipts are issued from; only for a valid form."""
        datos = self.cleaned_data
        mes = datos["mes"]
        return DatosValidacion(
            condomino=datos["condomino"].strip(),
            mes=mes,
            montos=self.montos(),
            num_meses=num_meses_de(datos),
            nota=datos.get("nota", "").strip(),
            parcialidades={
                cuota.pk: cuota.parcialidad_texto(mes)
                for cuota in self.extraordinarias_marcadas(datos)
            },
        )


class RechazarComprobanteForm(SinDosPuntos, forms.Form):
    motivo = forms.CharField(
        label="Motivo del rechazo",
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": "Escribe el motivo del rechazo."},
        help_text="Por ejemplo: la imagen no se lee, el monto no corresponde.",
    )
