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
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q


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


def normalizar_dominio(dominio):
    """A host name as it is compared: lowercase, no spaces, no final dot."""
    return (dominio or "").strip().lower().rstrip(".")


# A host name such as "pagos.ejemplo.mx" or "dufore.localhost": letters,
# digits and hyphens separated by dots. No "https://", no port, no path.
validar_dominio = RegexValidator(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$",
    "Escribe solo el dominio, por ejemplo pagos.ejemplo.mx (sin https:// ni /).",
    code="dominio",
)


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
    # Task 1B.10: each administradora has its own address for the public
    # pages; the site's administradora is deduced from it (see sitio.py).
    # `db_default` too: the database itself fills in "" when a row is inserted
    # without this column (for example by code written before it existed).
    dominio = models.CharField(
        max_length=253,
        blank=True,
        default="",
        db_default="",
        validators=[validar_dominio],
        help_text="Dominio de sus páginas públicas, por ejemplo pagos.ejemplo.mx "
        "(sin https:// ni /). Vacío: solo funciona si es la única administradora.",
    )

    objects = AdministradoraQuerySet.as_manager()

    class Meta:
        ordering = ("nombre",)
        verbose_name = "administradora"
        verbose_name_plural = "administradoras"
        constraints = (
            # One domain shows one administradora: two with the same domain
            # would make the site's brand and condominios ambiguous. Several
            # may have no domain yet (empty), so empty values are left out.
            models.UniqueConstraint(
                fields=["dominio"],
                condition=~Q(dominio=""),
                name="dominio_unico_por_administradora",
                violation_error_message="Otra administradora ya usa este dominio.",
            ),
        )

    def __str__(self):
        return self.nombre

    def clean_fields(self, exclude=None):
        # Compare and validate the domain in its normal form ("Pagos.MX." ->
        # "pagos.mx"), so it matches what browsers send.
        self.dominio = normalizar_dominio(self.dominio)
        super().clean_fields(exclude=exclude)

    def save(self, *args, **kwargs):
        self.dominio = normalizar_dominio(self.dominio)
        super().save(*args, **kwargs)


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

    @property
    def puede_gestionar_usuarios(self):
        """Gives and removes staff access (H9): a directora with a company."""
        return self.rol == self.Rol.DIRECTORA and self.administradora_id is not None

    @property
    def es_cuenta_de_personal(self):
        """An account whose access the directora may change (H9).

        Not another directora, nor a technical support account (/admin/),
        even if support linked it to the Administradora.
        """
        return (
            self.rol == self.Rol.PERSONAL
            and not self.is_staff
            and not self.is_superuser
        )
