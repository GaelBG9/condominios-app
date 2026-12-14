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

from decimal import Decimal
from typing import ClassVar

from django import forms

from app.condominios.models import Condominio, Unidad


class CondominioForm(forms.ModelForm):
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


class UnidadForm(forms.ModelForm):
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
