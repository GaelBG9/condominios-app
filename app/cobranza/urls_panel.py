"""Staff URLs of the validation queue, under /panel/comprobantes/ (H2)."""

from django.urls import path

from app.cobranza import views_panel

app_name = "validacion"

urlpatterns = [
    path("", views_panel.ColaValidacion.as_view(), name="cola"),
    path("<int:pk>/", views_panel.detalle, name="detalle"),
    path("<int:pk>/archivo/", views_panel.archivo, name="archivo"),
    path("<int:pk>/calcular/", views_panel.calcular, name="calcular"),
    path("<int:pk>/rechazar/", views_panel.rechazar, name="rechazar"),
    path("<int:pk>/validar/", views_panel.validar, name="validar"),
    path("total-en-letra/", views_panel.total_en_letra_vista, name="total_en_letra"),
    path("recibos/<int:pk>/pdf/", views_panel.recibo_pdf, name="recibo_pdf"),
    path("recibos/<int:pk>/corregir/", views_panel.corregir, name="recibo_corregir"),
    path(
        "recibos/<int:pk>/versiones/<int:numero>/pdf/",
        views_panel.version_pdf,
        name="version_pdf",
    ),
    path(
        "recibos/<int:pk>/whatsapp/",
        views_panel.enviar_whatsapp,
        name="recibo_whatsapp",
    ),
]
