"""URLs of the condominio screens, under /panel/condominios/ (H5)."""

from django.urls import path

from app.condominios import views

app_name = "condominios"

urlpatterns = [
    path("", views.CondominioLista.as_view(), name="lista"),
    path("nuevo/", views.CondominioCrear.as_view(), name="crear"),
    path("<int:pk>/", views.CondominioDetalle.as_view(), name="detalle"),
    path("<int:pk>/editar/", views.CondominioEditar.as_view(), name="editar"),
    path("<int:pk>/baja/", views.CondominioBaja.as_view(), name="baja"),
    path("<int:pk>/reactivar/", views.CondominioReactivar.as_view(), name="reactivar"),
]
