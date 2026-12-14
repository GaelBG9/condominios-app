"""Public URLs to upload a payment proof, under /subir/ (H1).

The routes of entry B come first: Django tries the routes in order, and
"<str:codigo>/" would also match "condominio/...". A real link code has 22
random characters, so it can never be "condominio".
"""

from django.urls import path

from app.cobranza import views

app_name = "comprobantes"

urlpatterns = [
    # Entry B: general page, choose condominio, then unit.
    path("", views.elegir_condominio, name="elegir_condominio"),
    path(
        "condominio/<int:pk>/",
        views.SubirEligiendoUnidad.as_view(),
        name="subir_eligiendo",
    ),
    path(
        "condominio/<int:pk>/recibido/",
        views.recibido_eligiendo,
        name="recibido_eligiendo",
    ),
    # Entry A: direct link of a unit.
    path("<str:codigo>/", views.SubirPorEnlace.as_view(), name="subir"),
    path("<str:codigo>/recibido/", views.recibido, name="recibido"),
]
