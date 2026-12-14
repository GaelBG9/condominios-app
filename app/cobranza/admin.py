"""Django admin for technical support only; staff will use /panel/ (1.7)."""

from django.contrib import admin

from .models import Comprobante


@admin.register(Comprobante)
class ComprobanteAdmin(admin.ModelAdmin):
    list_display = ("pk", "unidad", "estado", "entrada", "fecha_subida")
    list_filter = ("unidad__condominio__administradora", "estado", "entrada")
    readonly_fields = ("huella", "fecha_subida")
