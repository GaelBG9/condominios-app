"""Staff forms of the validation queue (H2).

The validation form is shown pre-filled so the staff checks a proof in a few
seconds. It only has the options that are active in the condominio (R10,
CA6, CA9). It computes the late fee and the totals (CA7, CA8, task 1.8), and
since task 1.11 its "Validar" button issues the receipts with
`datos_validacion()`.
"""

import re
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


class ValidarComprobanteForm(SinDosPuntos, forms.Form):
    """Pre-filled validation form of one proof.

    `fecha` is the date the proof was uploaded: it gives the fee in force
    and the owner of that moment. `mes` is the month the owner declared
    (task 1B.1): the "Mes que paga" field starts there, and the staff can
    change it. Without it (proofs uploaded before that question) the field
    starts at the month of `fecha`.

    `anterior` is the payment shape of the unit's last validation (task
    1B.8, `app.cobranza.forma_pago`): the special fees start as they were
    then.

    Every receipt covers one month (R24) and the maintenance proposed is
    the fee in force. The staff can change the amount, for example when an
    owner pays several overdue months together.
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
        mes = mes or fecha.replace(day=1)
        self.fields["mes"].initial = f"{mes:%Y-%m}"
        self.sin_condomino = condomino is None
        self.sin_cuota = cuota is None

        self.anterior = anterior
        if cuota:
            self.fields["mantenimiento"].initial = cuota.monto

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

    @property
    def aviso_prellenado(self):
        """The hint shown above the form, or "" when nothing was pre-filled."""
        if not self.anterior or not self.extraordinarias:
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


def _campo_monto(etiqueta):
    return forms.DecimalField(
        label=etiqueta,
        max_digits=10,
        decimal_places=2,
        min_value=0,
        # Added up by the preview script (corregir.js).
        widget=forms.NumberInput(attrs={"step": "0.01", "data-sumando": ""}),
    )


class CorregirReciboForm(SinDosPuntos, forms.Form):
    """Correct an issued receipt (H7, R4): starts with what it says today.

    The amounts are those printed, never computed again from the fees in
    force: a correction must not change what was right. A separate
    special-fee receipt (R12) only has the amount and installment of its fee.
    """

    nombre_condomino = forms.CharField(label="Condómino", max_length=200)
    mantenimiento = _campo_monto("Mantenimiento")
    extraordinaria = _campo_monto("Cuota extraordinaria")
    moratorio = _campo_monto("Recargo")
    parcialidad = forms.CharField(
        label="Parcialidad", max_length=20, help_text="Por ejemplo 2/5."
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
    motivo = forms.CharField(
        label="Motivo de la corrección",
        max_length=300,
        widget=forms.Textarea(attrs={"rows": 2}),
        error_messages={"required": "Escribe el motivo de la corrección."},
        help_text="Solo lo ve el personal: no se imprime en el recibo.",
    )
    # The version on screen, to notice a correction made meanwhile.
    version = forms.IntegerField(widget=forms.HiddenInput)

    def __init__(self, *args, recibo, **kwargs):
        super().__init__(*args, **kwargs)
        if recibo.tipo == recibo.Tipo.EXTRAORDINARIA:
            del self.fields["mantenimiento"], self.fields["moratorio"]
        else:
            del self.fields["parcialidad"]
        # Receipts of several months, issued before task 2.16, keep them.
        if len(recibo.meses) > 1:
            del self.fields["mes"]
        for nombre, campo in self.fields.items():
            if nombre == "mes":
                campo.initial = f"{recibo.meses[0]:%Y-%m}"
            elif nombre != "motivo":
                campo.initial = getattr(recibo, nombre)

    def clean_mes(self):
        try:
            return texto_a_mes(self.cleaned_data["mes"])
        except ValueError:
            raise forms.ValidationError(
                "Escribe el mes como AAAA-MM, por ejemplo 2026-12."
            ) from None

    def clean_parcialidad(self):
        """ "2/5": which installment, out of how many."""
        texto = self.cleaned_data["parcialidad"].replace(" ", "")
        partes = re.fullmatch(r"([0-9]{1,3})/([0-9]{1,3})", texto)
        if not partes or not 1 <= int(partes[1]) <= int(partes[2]):
            raise forms.ValidationError("Escribe la parcialidad como 2/5.")
        return texto

    def clean(self):
        datos = super().clean()
        montos = [
            datos.get(campo)
            for campo in ("mantenimiento", "extraordinaria", "moratorio")
            if campo in self.fields
        ]
        if None not in montos and sum(montos) <= 0:
            self.add_error(None, "El total del recibo debe ser mayor que cero.")
        return datos

    def cambios(self):
        """The values for `corregir_recibo`; only for a valid form."""
        datos = {
            nombre: valor
            for nombre, valor in self.cleaned_data.items()
            if nombre not in ("mes", "motivo", "version")
        }
        if "mes" in self.cleaned_data:
            datos["meses"] = [self.cleaned_data["mes"]]
        return datos
