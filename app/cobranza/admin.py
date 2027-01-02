"""Django admin for technical support only; staff use /panel/comprobantes/."""

from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html_join
from django.utils.safestring import mark_safe

from .models import Comprobante, ContadorFolios, Recibo, VersionRecibo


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


@admin.register(ContadorFolios)
class ContadorFoliosAdmin(admin.ModelAdmin):
    """Lets support set the starting folio (R2) until the import (1.14).

    Editing it while receipts are being validated could repeat or skip
    numbers: only do it before the first receipt, or with the staff warned.
    """

    list_display = ("administradora", "ultimo_folio")


@admin.register(Recibo)
class ReciboAdmin(admin.ModelAdmin):
    """Read only: a receipt is never edited nor deleted here (R4, R5)."""

    list_display = ("folio", "administradora", "nombre_condominio", "depto", "tipo")
    list_filter = ("administradora", "tipo", "estado_envio")
    search_fields = ("=folio", "nombre_condominio", "depto")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(VersionRecibo)
class VersionReciboAdmin(admin.ModelAdmin):
    """Read only: the versions replaced by a correction (R4)."""

    list_display = ("recibo", "numero", "corregido_por", "fecha_correccion", "motivo")
    list_select_related = ("recibo", "corregido_por")
    search_fields = ("=recibo__folio",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
