"""Administradoras (tenant companies) and their staff users.

Every piece of business data belongs to one Administradora, and a user only
sees the data of their own Administradora (R21). The `para_usuario` query
methods below implement that rule; they fail closed: a user without an
Administradora, or an anonymous visitor, sees nothing.
"""

from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models


def _administradora_id_de(usuario):
    """Return the id of the user's Administradora, or None if they have none."""
    if usuario is None or not usuario.is_authenticated:
        return None
    return getattr(usuario, "administradora_id", None)


class AdministradoraQuerySet(models.QuerySet):
    def para_usuario(self, usuario):
        """Only the user's own Administradora."""
        administradora_id = _administradora_id_de(usuario)
        if administradora_id is None:
            return self.none()
        return self.filter(pk=administradora_id)


class Administradora(models.Model):
    """A condominium management company (tenant). At first, only one."""

    nombre = models.CharField(max_length=200, unique=True)

    objects = AdministradoraQuerySet.as_manager()

    class Meta:
        ordering = ("nombre",)
        verbose_name = "administradora"
        verbose_name_plural = "administradoras"

    def __str__(self):
        return self.nombre


class PerteneceAAdministradoraQuerySet(models.QuerySet):
    """Adds `para_usuario`: only the rows of the user's Administradora.

    `ruta_administradora` is the lookup path from the model to its
    Administradora. Models without their own `administradora` field reach it
    through a relation, e.g. "condominio__administradora" for Unidad; they
    subclass this queryset and override the path.
    """

    ruta_administradora = "administradora"

    def para_usuario(self, usuario):
        """Only the rows that belong to the user's Administradora."""
        administradora_id = _administradora_id_de(usuario)
        if administradora_id is None:
            return self.none()
        return self.filter(**{f"{self.ruta_administradora}_id": administradora_id})


class PerteneceAAdministradora(models.Model):
    """Base for every model that belongs to one Administradora.

    Abstract: it creates no table. Models such as Condominio inherit the
    `administradora` field and the `para_usuario` filter from it.
    """

    administradora = models.ForeignKey(Administradora, on_delete=models.PROTECT)

    objects = PerteneceAAdministradoraQuerySet.as_manager()

    class Meta:
        abstract = True


class UsuarioManager(UserManager.from_queryset(PerteneceAAdministradoraQuerySet)):
    """Django's user manager (create_user, create_superuser) plus para_usuario."""


class Usuario(AbstractUser):
    """A staff member of an Administradora.

    `administradora` is empty only for technical support accounts (such as
    the superuser), which therefore see no business data through
    `para_usuario`.
    """

    class Rol(models.TextChoices):
        DIRECTORA = "directora", "Directora"
        PERSONAL = "personal", "Personal"

    administradora = models.ForeignKey(
        Administradora,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="usuarios",
    )
    rol = models.CharField(max_length=20, choices=Rol.choices, default=Rol.PERSONAL)

    objects = UsuarioManager()

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
