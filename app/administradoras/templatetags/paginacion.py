"""The page buttons of the panel lists: « Primera, ‹ Anterior, Siguiente ›, Última ».

Used by the validation queue (task 1B.4) and the two lists of the unit page
(task 1B.11). Each link keeps every other parameter of the address (the
filters, the page of another list) and only changes its own one, like
`{% querystring %}`; `ancla` adds "#..." so the browser comes back to the
list instead of the top of the page.

    {% load paginacion %}
    {% paginacion page_obj %}
    {% paginacion recibos parametro="pagina_recibos" ancla="pagos" etiqueta="Páginas de recibos" %}
"""

from django import template

register = template.Library()


@register.inclusion_tag("_paginacion.html", takes_context=True)
def paginacion(context, pagina, parametro="page", ancla="", etiqueta="Páginas"):
    """Nothing when everything fits on one page."""
    if not pagina.has_other_pages():
        return {"pagina": None}

    consulta = context["request"].GET
    sufijo = f"#{ancla}" if ancla else ""

    def enlace(numero):
        nueva = consulta.copy()
        nueva[parametro] = numero
        return f"?{nueva.urlencode()}{sufijo}"

    return {
        "pagina": pagina,
        "etiqueta": etiqueta,
        "primera": enlace(1),
        "anterior": enlace(pagina.previous_page_number())
        if pagina.has_previous()
        else "",
        "siguiente": enlace(pagina.next_page_number()) if pagina.has_next() else "",
        "ultima": enlace(pagina.paginator.num_pages),
    }
