"""Administradoras (tenant companies) and their staff users.

Every piece of business data belongs to one Administradora, and a user only
sees the data of their own Administradora (R21). The `para_usuario` query
methods below implement that rule; they fail closed: a user without an
Administradora, or an anonymous visitor, sees nothing.
"""

import uuid
from pathlib import PurePath

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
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


TAMANO_MAXIMO_IMAGEN = 2 * 1024 * 1024  # 2 MB: a logo or a signature is small


def ruta_imagen_recibo(instancia, nombre_original):
    """Logo and signature files: a random name under MEDIA_ROOT.

    They are the client's images (and a real person's signature): they never
    go in the repository, only in MEDIA_ROOT, which is not published.
    """
    extension = PurePath(nombre_original).suffix.lower()
    return f"administradoras/{uuid.uuid4().hex}{extension}"


def validar_imagen_recibo(archivo):
    """Only PNG or JPG, checked by extension and by the first bytes."""
    if archivo.size > TAMANO_MAXIMO_IMAGEN:
        raise ValidationError("La imagen pesa más de 2 MB.", code="demasiado_grande")
    extension = PurePath(archivo.name).suffix.lower()
    archivo.seek(0)
    cabecera = archivo.read(8)
    archivo.seek(0)
    es_png = extension == ".png" and cabecera.startswith(b"\x89PNG\r\n\x1a\n")
    es_jpg = extension in {".jpg", ".jpeg"} and cabecera.startswith(b"\xff\xd8\xff")
    if not (es_png or es_jpg):
        raise ValidationError("Solo se aceptan imágenes PNG o JPG.", code="tipo")


class Administradora(models.Model):
    """A condominium management company (tenant). At first, only one.

    It also holds what its receipts print besides the payment data (R8):
    logo, signature and the signer's name. Empty ones are simply left out of
    the PDF.
    """

    nombre = models.CharField(max_length=200, unique=True)
    logo = models.FileField(
        upload_to=ruta_imagen_recibo,
        blank=True,
        validators=[validar_imagen_recibo],
        help_text="Logo del recibo (PNG o JPG, hasta 2 MB).",
    )
    firma = models.FileField(
        upload_to=ruta_imagen_recibo,
        blank=True,
        validators=[validar_imagen_recibo],
        help_text="Firma del recibo (PNG o JPG, de preferencia con fondo "
        "transparente).",
    )
    firmante = models.CharField(
        max_length=200, blank=True, help_text="Nombre que aparece bajo la firma."
    )
    puesto_firmante = models.CharField(
        max_length=100,
        blank=True,
        default="Administración",
        help_text="Puesto que aparece bajo el nombre.",
    )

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
