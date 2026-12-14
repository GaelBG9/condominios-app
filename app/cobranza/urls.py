"""Public URLs to upload a payment proof, under /subir/ (H1)."""

from django.urls import path

from app.cobranza import views

app_name = "comprobantes"

urlpatterns = [
    path("<str:codigo>/", views.SubirPorEnlace.as_view(), name="subir"),
    path("<str:codigo>/recibido/", views.recibido, name="recibido"),
]
