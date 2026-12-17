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
    path(
        "<int:condominio_pk>/unidades/nueva/",
        views.UnidadCrear.as_view(),
        name="unidad_crear",
    ),
    path("unidades/<int:pk>/", views.UnidadDetalle.as_view(), name="unidad_detalle"),
    path(
        "unidades/<int:pk>/editar/",
        views.UnidadEditar.as_view(),
        name="unidad_editar",
    ),
    path(
        "unidades/<int:pk>/regenerar-codigo/",
        views.UnidadRegenerarCodigo.as_view(),
        name="unidad_regenerar_codigo",
    ),
    path(
        "unidades/<int:unidad_pk>/condominos/nuevo/",
        views.CondominoCrear.as_view(),
        name="condomino_crear",
    ),
    path(
        "condominos/<int:pk>/editar/",
        views.CondominoEditar.as_view(),
        name="condomino_editar",
    ),
    path(
        "unidades/<int:unidad_pk>/cuotas/nueva/",
        views.CuotaCrear.as_view(),
        name="cuota_crear",
    ),
    path(
        "<int:condominio_pk>/cuotas/varias-unidades/",
        views.CuotaVariasUnidades.as_view(),
        name="cuota_varias_unidades",
    ),
    path(
        "<int:condominio_pk>/cuotas-extraordinarias/nueva/",
        views.CuotaExtraordinariaCrear.as_view(),
        name="extraordinaria_crear",
    ),
    path(
        "cuotas-extraordinarias/<int:pk>/desactivar/",
        views.CuotaExtraordinariaDesactivar.as_view(),
        name="extraordinaria_desactivar",
    ),
    path(
        "cuotas-extraordinarias/<int:pk>/reactivar/",
        views.CuotaExtraordinariaReactivar.as_view(),
        name="extraordinaria_reactivar",
    ),
]
