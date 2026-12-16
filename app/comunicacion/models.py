"""Sending receipts to the owners (H4).

In the MVP a receipt is sent by a button that opens WhatsApp with the
message already written (a `wa.me` link). The app cannot know whether the
person then pressed "send" inside WhatsApp: an Envio records that the chat
was opened, by whom and when. Automatic sending through the WhatsApp API
(H10) will add the "delivered" and "failed" states.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone

from app.administradoras.models import PerteneceAAdministradoraQuerySet


class EnvioQuerySet(PerteneceAAdministradoraQuerySet):
    ruta_administradora = "recibo__administradora"


class Envio(models.Model):
    """One press of "Enviar por WhatsApp" for a receipt (CA22).

    Every press is kept, resends included, so the history shows who sent
    what and when. A row is never deleted: every relation is PROTECT.
    """

    recibo = models.ForeignKey(
        "cobranza.Recibo", on_delete=models.PROTECT, related_name="envios"
    )
    enviado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    fecha = models.DateTimeField(default=timezone.now)
    telefono = models.CharField(
        max_length=15, help_text="Teléfono al que se abrió el chat, solo dígitos."
    )

    objects = EnvioQuerySet.as_manager()

    class Meta:
        ordering = ("-fecha", "-pk")
        verbose_name = "envío"
        verbose_name_plural = "envíos"

    def __str__(self):
        return f"Envío del recibo {self.recibo.folio} a {self.telefono}"
