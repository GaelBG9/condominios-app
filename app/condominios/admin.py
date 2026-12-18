"""Django admin for technical support only; staff use the /panel/ screens."""

from django.contrib import admin

from .models import (
    Condominio,
    Condomino,
    CuotaExtraordinaria,
    CuotaExtraordinariaUnidad,
    CuotaUnidad,
    Unidad,
)


@admin.register(Condominio)
class CondominioAdmin(admin.ModelAdmin):
    list_display = ("nombre", "administradora", "fecha_baja", "moratorio_tipo")
    list_filter = ("administradora",)
    search_fields = ("nombre",)


@admin.register(Unidad)
class UnidadAdmin(admin.ModelAdmin):
    list_display = ("identificador", "condominio", "activa")
    list_filter = ("condominio__administradora", "condominio", "activa")
    search_fields = ("identificador", "condominio__nombre")
    readonly_fields = ("codigo_enlace",)


@admin.register(CuotaUnidad)
class CuotaUnidadAdmin(admin.ModelAdmin):
    list_display = ("unidad", "monto", "vigente_desde")
    list_filter = ("unidad__condominio",)


@admin.register(Condomino)
class CondominoAdmin(admin.ModelAdmin):
    list_display = (
        "nombre",
        "unidad",
        "telefono_whatsapp",
        "fecha_inicio",
        "fecha_fin",
    )
    list_filter = ("unidad__condominio",)
    search_fields = ("nombre",)


class CuotaExtraordinariaUnidadInline(admin.TabularInline):
    """Units of a special fee with their own amount (task 1B.7).

    No rows: the fee applies to every unit with the common amount.
    """

    model = CuotaExtraordinariaUnidad
    extra = 0
    autocomplete_fields = ("unidad",)


@admin.register(CuotaExtraordinaria)
class CuotaExtraordinariaAdmin(admin.ModelAdmin):
    inlines = (CuotaExtraordinariaUnidadInline,)
    list_display = (
        "descripcion",
        "condominio",
        "monto_parcialidad",
        "num_parcialidades",
        "modo",
        "primer_mes",
        "activa",
    )
    list_filter = ("condominio__administradora", "condominio", "activa", "modo")
    search_fields = ("descripcion", "condominio__nombre")
