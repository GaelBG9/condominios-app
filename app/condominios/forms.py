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
from decimal import Decimal
from typing import ClassVar

from django import forms

from app.administradoras.formularios import SinDosPuntos
from app.condominios.models import (
    Condominio,
    Condomino,
    CuotaExtraordinaria,
    CuotaUnidad,
    Unidad,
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
            "moratorio_tipo",
            "moratorio_valor",
        )
        labels: ClassVar = {
            "nombre": "Nombre",
            "domicilio": "Domicilio",
            "permite_varios_meses": "Permite pagar varios meses",
            "permite_anual": "Permite pago anual",
            "permite_parcial": "Permite pago parcial",
            "permite_complemento_atrasados": "Permite complemento o cuotas atrasadas",
            "moratorio_tipo": "Moratorio",
            "moratorio_valor": "Valor del moratorio",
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
        tipo = datos.get("moratorio_tipo")
        valor = datos.get("moratorio_valor")
        if tipo is None or valor is None:
            return datos
        if tipo == Condominio.TipoMoratorio.NINGUNO:
            # Without late fee the value means nothing: store 0, as the
            # database requires, whatever was typed.
            datos["moratorio_valor"] = Decimal(0)
        elif valor <= 0:
            self.add_error("moratorio_valor", "Escribe un valor mayor que cero.")
        elif tipo == Condominio.TipoMoratorio.PORCENTAJE and valor > 100:
            self.add_error("moratorio_valor", "Un porcentaje no puede pasar de 100.")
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


class CuotaUnidadForm(SinDosPuntos, forms.ModelForm):
    monto = forms.DecimalField(
        label="Monto mensual de mantenimiento",
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )

    class Meta:
        model = CuotaUnidad
        fields = ("monto", "vigente_desde")
        labels: ClassVar = {"vigente_desde": "Vigente desde"}
        widgets: ClassVar = {"vigente_desde": _campo_fecha()}

    def clean_vigente_desde(self):
        fecha = self.cleaned_data["vigente_desde"]
        if CuotaUnidad.objects.filter(
            unidad_id=self.instance.unidad_id, vigente_desde=fecha
        ).exists():
            raise forms.ValidationError(
                "Esta unidad ya tiene una cuota que empieza ese día."
            )
        return fecha


class CuotaExtraordinariaForm(SinDosPuntos, forms.ModelForm):
    monto_parcialidad = forms.DecimalField(
        label="Monto de cada parcialidad",
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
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
