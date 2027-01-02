"""Shared pieces of the panel forms, and the form of a new staff user."""

from typing import ClassVar

from django.contrib.auth.forms import UserCreationForm

from .models import Usuario


class SinDosPuntos:
    """Labels without the ":" Django adds ("Nombre", not "Nombre:").

    The panel shows each label above its field, in bold: the colon only adds
    noise (round 2 of task 1B.2). Put it first in the bases of a form.
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)


class UsuarioNuevoForm(SinDosPuntos, UserCreationForm):
    """Access for an employee, with the initial password (H9).

    Django's form checks the password with AUTH_PASSWORD_VALIDATORS, stores
    only its hash and refuses a username that differs just in uppercase. The
    view sets the Administradora and the role on `form.instance`: they are
    not fields, so submitting them changes nothing.
    """

    class Meta:
        model = Usuario
        fields = ("first_name", "last_name", "username")
        labels: ClassVar = {
            "first_name": "Nombre",
            "last_name": "Apellidos",
            "username": "Usuario",
        }
        help_texts: ClassVar = {
            "username": "Con el que inicia sesión. Solo letras, números y @ . + - _",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The list must say who each account belongs to.
        self.fields["first_name"].required = True
        # Django puts the cursor on the username, here the third field.
        self.fields["username"].widget.attrs.pop("autofocus", None)
        self.fields["password1"].label = "Contraseña inicial"
        self.fields["password1"].help_text = (
            "Al menos 8 caracteres, no solo números, ni común ni parecida a su "
            "nombre. Pásasela al empleado: la aplicación no envía correos."
        )
        self.fields["password2"].label = "Repite la contraseña"
        self.fields["password2"].help_text = ""
