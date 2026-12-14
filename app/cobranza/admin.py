"""Django admin for technical support only; staff use /panel/comprobantes/."""

from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html_join
from django.utils.safestring import mark_safe

from .models import Comprobante


@admin.register(Comprobante)
class ComprobanteAdmin(admin.ModelAdmin):
    list_display = (
        "pk",
        "unidad",
        "estado",
        "entrada",
        "fecha_subida",
        "es_duplicado",
    )
    list_filter = ("unidad__condominio__administradora", "estado", "entrada")
    readonly_fields = ("huella", "fecha_subida", "lista_duplicados")

    @admin.display(boolean=True, description="Duplicado")
    def es_duplicado(self, comprobante):
        return comprobante.duplicados().exists()

    @admin.display(description="Mismo archivo en")
    def lista_duplicados(self, comprobante):
        """Links to the other proofs with the same file (CA11)."""
        if comprobante.pk is None:
            return "-"
        duplicados = comprobante.duplicados()
        if not duplicados:
            return "Ninguno"
        return format_html_join(
            mark_safe("<br>"),
            '<a href="{}">{}</a>',
            (
                (reverse("admin:cobranza_comprobante_change", args=[d.pk]), str(d))
                for d in duplicados
            ),
        )
