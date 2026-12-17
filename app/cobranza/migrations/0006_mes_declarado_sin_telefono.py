"""The public upload asks the month being paid, not a phone (task 1B.1).

- `mes_declarado` is added empty (NULL) for the proofs already uploaded:
  nobody asked them the month, and inventing one (for example the upload
  month) would look like something the owner said. The validation form
  falls back to the upload month for them, as before.
- `telefono` is removed with its rule. The receipt is sent to the phone the
  administración registered for the owner (R17), never to this one, and the
  app was not in use yet (the pilot comes after phase 1B): keeping an unused
  copy of personal data has no purpose. See docs/decisiones.md.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("cobranza", "0005_recibo_codigo_descarga"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="comprobante",
            name="comprobante_telefono_solo_digitos",
        ),
        migrations.RemoveField(
            model_name="comprobante",
            name="telefono",
        ),
        migrations.AddField(
            model_name="comprobante",
            name="mes_declarado",
            field=models.DateField(
                blank=True,
                null=True,
                help_text="Mes que dice pagar quien subió el comprobante, como "
                "su día 1. Vacío en los comprobantes subidos antes de la tarea 1B.1.",
            ),
        ),
        migrations.AddConstraint(
            model_name="comprobante",
            constraint=models.CheckConstraint(
                condition=models.Q(mes_declarado__isnull=True)
                | models.Q(mes_declarado__day=1),
                name="comprobante_mes_declarado_dia_1",
            ),
        ),
    ]
