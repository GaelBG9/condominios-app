from django.contrib import admin

from .models import Envio


@admin.register(Envio)
class EnvioAdmin(admin.ModelAdmin):
    """Read-only history of the sends, for support (CA22)."""

    list_display = ("recibo", "telefono", "enviado_por", "fecha")
    list_select_related = ("recibo", "enviado_por")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
