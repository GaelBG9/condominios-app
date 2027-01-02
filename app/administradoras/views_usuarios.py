"""Screens where the directora gives and removes staff access (H9, task 2.3).

Only a directora with an Administradora gets in: anybody else gets a 403. She
only reaches the users of her own Administradora: any other id is a 404 (R21).

Removing access deactivates the account, never deletes it: the receipts keep
who issued them. Django rereads the user on every request and ignores an
inactive one, so an open session stops working at once.
"""

from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.debug import sensitive_post_parameters
from django.views.generic import CreateView, ListView

from .formularios import UsuarioNuevoForm
from .models import Usuario


class SoloDirectoraMixin:
    """403 for anybody but a directora; data limited to her Administradora."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.puede_gestionar_usuarios:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def usuarios(self):
        return Usuario.objects.para_usuario(self.request.user)


class UsuarioLista(SoloDirectoraMixin, ListView):
    """Every account of the Administradora, the active ones first."""

    template_name = "panel/usuarios.html"
    context_object_name = "usuarios"

    def get_queryset(self):
        return self.usuarios().order_by(
            "-is_active", "first_name", "last_name", "username"
        )


# The initial password must not appear in an error report.
@method_decorator(sensitive_post_parameters("password1", "password2"), name="dispatch")
class UsuarioCrear(SoloDirectoraMixin, SuccessMessageMixin, CreateView):
    form_class = UsuarioNuevoForm
    template_name = "condominios/formulario.html"
    success_url = reverse_lazy("usuarios:lista")
    success_message = (
        "Acceso creado para «%(username)s». Pásale su usuario y su contraseña: "
        "la aplicación no envía correos."
    )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        # Both come from here, never from the submitted data.
        kwargs["instance"] = Usuario(
            administradora=self.request.user.administradora,
            rol=Usuario.Rol.PERSONAL,
        )
        return kwargs

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["titulo"] = "Dar acceso a un empleado"
        contexto["url_cancelar"] = self.success_url
        return contexto


class CambiarAccesoView(SoloDirectoraMixin, View):
    """Base of the two actions. POST only: a link cannot trigger them."""

    http_method_names = ("post", "options")
    activar: bool
    mensaje: str

    def post(self, request, pk):
        usuario = get_object_or_404(self.usuarios(), pk=pk)
        # Her own account, another directora or a support account.
        if not usuario.es_cuenta_de_personal:
            raise PermissionDenied
        if usuario.is_active != self.activar:
            usuario.is_active = self.activar
            usuario.save(update_fields=["is_active"])
            messages.success(request, self.mensaje.format(usuario=usuario))
        return redirect("usuarios:lista")


class UsuarioDesactivar(CambiarAccesoView):
    activar = False
    mensaje = "«{usuario}» ya no tiene acceso."


class UsuarioReactivar(CambiarAccesoView):
    activar = True
    mensaje = "«{usuario}» vuelve a tener acceso, con su misma contraseña."
