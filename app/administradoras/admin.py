from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Administradora, Usuario


@admin.register(Administradora)
class AdministradoraAdmin(admin.ModelAdmin):
    """Support uploads the logo and signature of the receipts here (R8)."""

    list_display = ("nombre", "dominio")
    search_fields = ("nombre", "dominio")
    fields = ("nombre", "dominio", "logo", "firma", "firmante", "puesto_firmante")


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    list_display = ("username", "first_name", "last_name", "administradora", "rol")
    list_filter = ("administradora", "rol", "is_active")
    fieldsets = UserAdmin.fieldsets + (
        ("Administradora", {"fields": ["administradora", "rol"]}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Administradora", {"fields": ["administradora", "rol"]}),
    )
