"""Views of the staff panel.

No login check here: LoginRequiredMiddleware already requires a session for
every view that is not marked with login_not_required.
"""

from django.shortcuts import render


def panel_inicio(request):
    """Panel home: shows the Administradora of the logged-in user.

    A user without Administradora (technical support) sees a notice instead
    of business data, following the fail-closed rule of task 0.3.
    """
    return render(
        request,
        "panel/inicio.html",
        {"administradora": request.user.administradora},
    )
