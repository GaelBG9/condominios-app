"""Forms of the staff screens for condominios (H5).

The database already rejects invalid data (constraints from task 1.1). These
forms repeat those rules so the user sees a clear message next to the field
instead of an error page. Django does not check by itself the uniqueness
rules that involve a field missing from the form (such as `administradora`
or `condominio`), so those checks are written here by hand.

The parent object (the Administradora of a condominio, the condominio of a
unit...) is never taken from the submitted data: the view sets it on
`form.instance` before the form is validated.
"""

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import ClassVar

from django import forms
from django.utils import timezone

from app.administradoras.formularios import SinDosPuntos
from app.condominios.models import (
    Condominio,
    Condomino,
    CuotaExtraordinaria,
    CuotaExtraordinariaUnidad,
    CuotaUnidad,
    Unidad,
    cuotas_vigentes,
    validar_telefono_whatsapp,
)


class CondominioForm(SinDosPuntos, forms.ModelForm):
    class Meta:
        model = Condominio
        fields = (
            "nombre",
            "domicilio",
            "permite_varios_meses",
            "permite_anual",
            "permite_parcial",
            "permite_complemento_atrasados",
            "recargo_mes",
            "recargo_mes_tipo",
            "recargo_mes_siguiente",
            "recargo_mes_siguiente_tipo",
        )
        labels: ClassVar = {
            "nombre": "Nombre",
            "domicilio": "Domicilio",
            "permite_varios_meses": "Permite pagar varios meses",
            "permite_anual": "Permite pago anual",
            "permite_parcial": "Permite pago parcial",
            "permite_complemento_atrasados": "Permite complemento o cuotas atrasadas",
            "recargo_mes": "Recargo por pagar tarde en el mes",
            "recargo_mes_tipo": "Tipo de recargo (tarde en el mes)",
            "recargo_mes_siguiente": "Recargo por pagar a partir del mes siguiente",
            "recargo_mes_siguiente_tipo": "Tipo de recargo (mes siguiente)",
        }
        help_texts: ClassVar = {
            "recargo_mes": "Vacío: no se cobra.",
            "recargo_mes_siguiente": (
                "Vacío: no se cobra. Reemplaza al recargo anterior, no se suman."
            ),
        }

    def clean_nombre(self):
        nombre = self.cleaned_data["nombre"]
        repetidos = Condominio.objects.filter(
            administradora_id=self.instance.administradora_id, nombre__iexact=nombre
        ).exclude(pk=self.instance.pk)
        if repetidos.exists():
            raise forms.ValidationError("Ya existe un condominio con ese nombre.")
        return nombre

    def clean(self):
        datos = super().clean()
        for campo in ("recargo_mes", "recargo_mes_siguiente"):
            valor = datos.get(campo)
            if valor is None:
                continue
            if valor <= 0:
                self.add_error(
                    campo,
                    "Escribe un valor mayor que cero, o déjalo vacío para no cobrarlo.",
                )
            elif (
                datos.get(f"{campo}_tipo") == Condominio.TipoRecargo.PORCENTAJE
                and valor > 100
            ):
                self.add_error(campo, "Un porcentaje no puede pasar de 100.")
        return datos


class UnidadForm(SinDosPuntos, forms.ModelForm):
    class Meta:
        model = Unidad
        fields = ("identificador", "activa")
        labels: ClassVar = {"identificador": "Identificador", "activa": "Activa"}
        help_texts: ClassVar = {
            "activa": "Desmárcala para dar de baja la unidad sin perder sus datos."
        }

    def clean_identificador(self):
        identificador = self.cleaned_data["identificador"]
        repetidas = Unidad.objects.filter(
            condominio_id=self.instance.condominio_id,
            identificador__iexact=identificador,
        ).exclude(pk=self.instance.pk)
        if repetidas.exists():
            raise forms.ValidationError(
                "Ya existe una unidad con ese identificador en este condominio."
            )
        return identificador


def limpiar_telefono(telefono):
    """Drop spaces, dashes, dots, parentheses and a leading "+"."""
    return re.sub(r"[\s\-.()]", "", telefono).removeprefix("+")


class UnidadNuevaForm(UnidadForm):
    """A new unit and, in the same step, its current owner (round 2 of 1B.2).

    The staff fills the owner's name and WhatsApp while creating the unit,
    instead of opening the unit afterwards to add a Condomino. Both fields
    are optional: a unit can exist before its owner is known.
    """

    condomino_nombre = forms.CharField(
        label="Nombre del condómino",
        max_length=200,
        required=False,
        help_text="Como aparece en el recibo. Puede quedar vacío y llenarse después.",
    )
    condomino_telefono = forms.CharField(
        label="Teléfono WhatsApp del condómino",
        max_length=30,
        required=False,
        help_text="Con lada del país, por ejemplo 52 y los 10 dígitos.",
    )

    class Meta(UnidadForm.Meta):
        fields = ("identificador",)

    def clean_condomino_telefono(self):
        telefono = limpiar_telefono(self.cleaned_data["condomino_telefono"])
        if telefono:
            validar_telefono_whatsapp(telefono)
        return telefono

    def clean(self):
        datos = super().clean()
        if datos.get("condomino_telefono") and not datos.get("condomino_nombre"):
            self.add_error(
                "condomino_nombre", "Escribe el nombre de la persona de ese teléfono."
            )
        return datos


def _campo_fecha():
    # type="date" shows the browser's date picker, which sends YYYY-MM-DD.
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class CondominoForm(SinDosPuntos, forms.ModelForm):
    # Wider than the 15 digits stored, so "+52 55 1234-5678" can be typed and
    # cleaned below; the model then checks that only 10 to 15 digits remain.
    telefono_whatsapp = forms.CharField(
        label="Teléfono WhatsApp",
        max_length=30,
        required=False,
        help_text="Con lada del país, por ejemplo 52 y los 10 dígitos. "
        "Puede quedar vacío.",
    )

    class Meta:
        model = Condomino
        fields = ("nombre", "telefono_whatsapp", "fecha_inicio", "fecha_fin")
        labels: ClassVar = {
            "nombre": "Nombre",
            "fecha_inicio": "Desde",
            "fecha_fin": "Hasta",
        }
        help_texts: ClassVar = {
            "fecha_fin": "Déjala vacía mientras sea el condómino actual. "
            "Ponla para darlo de baja.",
        }
        widgets: ClassVar = {
            "fecha_inicio": _campo_fecha(),
            "fecha_fin": _campo_fecha(),
        }

    def clean_telefono_whatsapp(self):
        return limpiar_telefono(self.cleaned_data["telefono_whatsapp"])

    def clean(self):
        datos = super().clean()
        inicio = datos.get("fecha_inicio")
        fin = datos.get("fecha_fin")
        if inicio and fin and fin < inicio:
            self.add_error("fecha_fin", "No puede ser anterior a la fecha de inicio.")
        return datos


def _campo_monto_cuota():
    # Shared by the one-unit and the several-units fee forms, so both accept
    # exactly the same amounts (more than zero, two decimals).
    return forms.DecimalField(
        label="Monto mensual de mantenimiento",
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )


def unidades_con_cuota_ese_dia(unidades, fecha):
    """Units of `unidades` that already have a fee starting on `fecha`.

    Two fees of one unit cannot start the same day (database constraint):
    both fee forms use this check to explain it next to the field.
    """
    return [
        cuota.unidad
        for cuota in CuotaUnidad.objects.filter(
            unidad__in=unidades, vigente_desde=fecha
        ).select_related("unidad")
    ]


class CuotaUnidadForm(SinDosPuntos, forms.ModelForm):
    monto = _campo_monto_cuota()

    class Meta:
        model = CuotaUnidad
        fields = ("monto", "vigente_desde")
        labels: ClassVar = {"vigente_desde": "Vigente desde"}
        widgets: ClassVar = {"vigente_desde": _campo_fecha()}

    def clean_vigente_desde(self):
        fecha = self.cleaned_data["vigente_desde"]
        if unidades_con_cuota_ese_dia([self.instance.unidad_id], fecha):
            raise forms.ValidationError(
                "Esta unidad ya tiene una cuota que empieza ese día."
            )
        return fecha


@dataclass(frozen=True)
class FilaUnidad:
    """One row of the units table of a new fee (template cuota_unidades_form).

    `casilla` is the rendered checkbox and `id_casilla` its id, for the
    label. The second cell shows `monto` (the unit's own amount field of a
    special fee) or else `actual` (its fee in force, "Sin cuota" if None).
    """

    unidad: Unidad
    casilla: str
    id_casilla: str
    monto: forms.BoundField | None = None
    actual: CuotaUnidad | None = None


class UnidadesCheckbox(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return obj.identificador


class CuotaVariasUnidadesForm(SinDosPuntos, forms.Form):
    """The same fee for several units of a condominio at once (task 1B.6).

    R14 does not change: this only saves one CuotaUnidad per checked unit.
    The list offers the active units of the condominio given by the view,
    all checked at first; a unit of another condominio sent by hand is not a
    valid choice and is refused.
    """

    # What the shared template shows around the units table.
    encabezados_unidades = ("Cambia de cuota", "Cuota actual")
    requiere_unidades = True  # without units there is nothing to save
    sin_unidades = "Este condominio no tiene unidades activas."

    monto = _campo_monto_cuota()
    vigente_desde = forms.DateField(label="Vigente desde", widget=_campo_fecha())
    unidades = UnidadesCheckbox(
        label="Unidades",
        queryset=Unidad.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        help_text="Desmarca las unidades que no cambian de cuota.",
        error_messages={
            "required": "Marca al menos una unidad.",
            "invalid_choice": "Una de las unidades no es de este condominio.",
        },
    )

    def __init__(self, *args, condominio, **kwargs):
        super().__init__(*args, **kwargs)
        activas = condominio.unidades.activas()
        self.fields["unidades"].queryset = activas
        if not self.is_bound:
            self.initial.setdefault("unidades", list(activas))

    def campos_de_la_cuota(self):
        """The fields above the units, in order, for the template."""
        return [self["monto"], self["vigente_desde"]]

    @property
    def ayuda_unidades(self):
        return self.fields["unidades"].help_text

    @property
    def errores_unidades(self):
        return self["unidades"].errors

    def filas_unidades(self):
        """One FilaUnidad per active unit: checkbox and fee in force today.

        The fees in force are read in one query, not one per unit.
        """
        casillas = {str(c.data["value"]): c for c in self["unidades"]}
        unidades = list(self.fields["unidades"].queryset)
        actuales = cuotas_vigentes(unidades, timezone.localdate())
        filas = []
        for unidad in unidades:
            casilla = casillas[str(unidad.pk)]
            filas.append(
                FilaUnidad(
                    unidad=unidad,
                    casilla=casilla.tag(),
                    id_casilla=casilla.id_for_label,
                    actual=actuales.get(unidad.pk),
                )
            )
        return filas

    def clean(self):
        datos = super().clean()
        fecha = datos.get("vigente_desde")
        unidades = datos.get("unidades")
        if not fecha or not unidades:
            return datos
        repetidas = unidades_con_cuota_ese_dia(unidades, fecha)
        if repetidas:
            nombres = ", ".join(sorted(u.identificador for u in repetidas))
            self.add_error(
                "unidades",
                f"Ya tienen una cuota que empieza ese día: {nombres}. "
                "Se desmarcaron y no se tocan; vuelve a guardar para las demás.",
            )
            # Show the form again with those units unchecked: the person only
            # has to check the list and save again.
            self.data = self.data.copy()
            nombre = self.add_prefix("unidades")
            self.data.setlist(
                nombre,
                [str(u.pk) for u in unidades if u not in repetidas],
            )
        return datos


class CuotaExtraordinariaForm(SinDosPuntos, forms.ModelForm):
    """A new special fee, with the units it applies to (R11, task 1B.7).

    Below the fee, one row per active unit of the condominio: "Se aplica"
    (checked at first) and the unit's own amount. An empty amount means the
    common amount (`monto_parcialidad`); the page script copies the common
    amount into the rows as it is typed.

    Saved as the model expects: if every active unit is checked with the
    common amount, no row is stored and the fee applies to every unit, as
    before 1B.7. Otherwise one CuotaExtraordinariaUnidad per checked unit.
    """

    # What the shared template shows around the units table.
    encabezados_unidades = ("Se aplica a", "Monto de cada parcialidad")
    ayuda_unidades = (
        "Desmarca las unidades que no pagan esta cuota. "
        "Un monto vacío es el monto común."
    )
    errores_unidades = ""  # a missing unit is a form error, shown above
    requiere_unidades = False  # without units it applies to all (R11)
    sin_unidades = (
        "Este condominio no tiene unidades activas: la cuota se aplicará a "
        "todas las unidades con el monto común."
    )

    monto_parcialidad = forms.DecimalField(
        label="Monto común de cada parcialidad",
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        help_text="Se propone a cada unidad; abajo puedes cambiarlo por unidad.",
        widget=forms.NumberInput(attrs={"step": "0.01", "data-monto-comun": ""}),
    )
    num_parcialidades = forms.IntegerField(
        label="Número de parcialidades", min_value=1, max_value=120
    )
    # type="month" shows the browser's month picker, which sends YYYY-MM.
    # Parsing "%Y-%m" gives the first day of that month, as the model requires.
    primer_mes = forms.DateField(
        label="Mes de la primera parcialidad",
        input_formats=["%Y-%m"],
        widget=forms.DateInput(attrs={"type": "month"}, format="%Y-%m"),
        help_text="Cada mes siguiente corresponde a la parcialidad siguiente. "
        "Formato AAAA-MM si el navegador no muestra un calendario.",
        error_messages={"invalid": "Escribe el mes como AAAA-MM, ej. 2026-11."},
    )

    class Meta:
        model = CuotaExtraordinaria
        fields = (
            "descripcion",
            "monto_parcialidad",
            "num_parcialidades",
            "modo",
            "primer_mes",
        )
        labels: ClassVar = {"descripcion": "Descripción", "modo": "Cómo se cobra"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only units of the fee's condominio: a unit of another one sent by
        # hand has no field here, so it is ignored.
        self.unidades = list(self.instance.condominio.unidades.activas())
        for unidad in self.unidades:
            self.fields[f"aplica_{unidad.pk}"] = forms.BooleanField(
                label=unidad.identificador, required=False, initial=True
            )
            self.fields[f"monto_{unidad.pk}"] = forms.DecimalField(
                label=f"Monto de {unidad.identificador}",
                required=False,
                max_digits=10,
                decimal_places=2,
                min_value=Decimal("0.01"),
                error_messages={"min_value": "Escribe un monto mayor que cero."},
                widget=forms.NumberInput(
                    attrs={
                        "step": "0.01",
                        "data-monto-unidad": "",
                        # The column header is not a <label>: name it here.
                        "aria-label": f"Monto de {unidad.identificador}",
                    }
                ),
            )

    def campos_de_la_cuota(self):
        """The fields of the fee itself, in order, for the template."""
        return [self[nombre] for nombre in self._meta.fields]

    def filas_unidades(self):
        """One FilaUnidad per active unit: "Se aplica" and its own amount."""
        filas = []
        for unidad in self.unidades:
            aplica = self[f"aplica_{unidad.pk}"]
            filas.append(
                FilaUnidad(
                    unidad=unidad,
                    casilla=aplica.as_widget(),
                    id_casilla=aplica.id_for_label,
                    monto=self[f"monto_{unidad.pk}"],
                )
            )
        return filas

    def clean(self):
        datos = super().clean()
        if not self.unidades:
            return datos
        marcadas = [u for u in self.unidades if datos.get(f"aplica_{u.pk}")]
        for unidad in self.unidades:
            if unidad not in marcadas:
                # The amount of a unit left out is never used.
                self._errors.pop(f"monto_{unidad.pk}", None)
                datos[f"monto_{unidad.pk}"] = None
        if not marcadas:
            self.add_error(None, "Marca al menos una unidad.")
        comun = datos.get("monto_parcialidad")
        if comun is None:
            return datos
        # An empty amount is the common one; show it filled if the form
        # comes back with an error.
        vacias = [
            u
            for u in marcadas
            if datos.get(f"monto_{u.pk}") is None
            and f"monto_{u.pk}" not in self._errors
        ]
        if vacias:
            self.data = self.data.copy()
            for unidad in vacias:
                datos[f"monto_{unidad.pk}"] = comun
                self.data[self.add_prefix(f"monto_{unidad.pk}")] = str(comun)
        return datos

    def montos_por_unidad(self):
        """{unit: amount} of the checked units, or {} for "every unit".

        Empty when every active unit is checked with the common amount:
        then no row is stored and the fee applies to every unit.
        """
        datos = self.cleaned_data
        comun = datos["monto_parcialidad"]
        montos = {
            unidad: datos[f"monto_{unidad.pk}"]
            for unidad in self.unidades
            if datos.get(f"aplica_{unidad.pk}")
        }
        if len(montos) == len(self.unidades) and all(
            monto == comun for monto in montos.values()
        ):
            return {}
        return montos

    def save(self, commit=True):
        cuota = super().save(commit=commit)
        if commit:
            CuotaExtraordinariaUnidad.objects.bulk_create(
                CuotaExtraordinariaUnidad(cuota=cuota, unidad=unidad, monto=monto)
                for unidad, monto in self.montos_por_unidad().items()
            )
        return cuota
