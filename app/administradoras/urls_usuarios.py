"""URLs of the staff access screens, under /panel/usuarios/ (H9)."""

from django.urls import path

from app.administradoras import views_usuarios as views

app_name = "usuarios"

urlpatterns = [
    path("", views.UsuarioLista.as_view(), name="lista"),
    path("nuevo/", views.UsuarioCrear.as_view(), name="crear"),
    path("<int:pk>/desactivar/", views.UsuarioDesactivar.as_view(), name="desactivar"),
    path("<int:pk>/reactivar/", views.UsuarioReactivar.as_view(), name="reactivar"),
]
