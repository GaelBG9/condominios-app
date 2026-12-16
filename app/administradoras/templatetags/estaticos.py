"""Static file URLs that change when the file changes.

Browsers keep CSS and JS files in their cache. Without a version in the URL,
after an update the browser may keep showing the old styles (it happened in
task 1B.2). `{% static_v 'css/sitio.css' %}` adds `?v=<modification time>`,
so every change to the file gives a new URL and the browser downloads it.
"""

from pathlib import Path

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def static_v(ruta):
    url = static(ruta)
    archivo = finders.find(ruta)
    if not archivo:
        return url
    return f"{url}?v={int(Path(archivo).stat().st_mtime)}"
