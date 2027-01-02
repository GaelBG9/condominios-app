"""Project URLs: maps each address to the view that answers it.

LoginRequiredMiddleware protects every page by default; public pages are
wrapped in login_not_required.
"""

from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required
from django.urls import include, path
from django.views.generic import TemplateView

from app.administradoras import views as administradoras_views
from app.cobranza import views as cobranza_views
from app.cobranza import views_panel as cobranza_views_panel

urlpatterns = [
    # Public pages.
    path(
        "",
        login_not_required(TemplateView.as_view(template_name="inicio.html")),
        name="inicio",
    ),
    # Owners upload their payment proof: general page or direct link.
    path("subir/", include("app.cobranza.urls")),
    # Owners open their receipt PDF by its private link (R20).
    path(
        "recibo/<str:codigo>/",
        cobranza_views.descargar_recibo,
        name="recibo_descarga",
    ),
    # Logo of each Administradora, for the page headers (white label).
    path(
        "logo/<int:pk>/",
        administradoras_views.logo,
        name="logo_administradora",
    ),
    # Staff login and logout (Django's built-in views, already public).
    path(
        "login/",
        auth_views.LoginView.as_view(redirect_authenticated_user=True),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # Staff panel: requires login.
    path("panel/", administradoras_views.panel_inicio, name="panel_inicio"),
    path("panel/condominios/", include("app.condominios.urls")),
    path("panel/comprobantes/", include("app.cobranza.urls_panel")),
    path("panel/usuarios/", include("app.administradoras.urls_usuarios")),
    path(
        "panel/exportar/",
        cobranza_views_panel.exportar_recibos,
        name="exportar_recibos",
    ),
    # Technical support only.
    path("admin/", admin.site.urls),
]
