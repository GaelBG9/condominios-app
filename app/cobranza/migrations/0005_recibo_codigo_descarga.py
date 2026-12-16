"""Private download code of each receipt (task 1.12, R20).

Three steps, because a default is computed only once when a column is
added: every receipt already issued would get the same code, and the unique
rule would fail. So: add the column empty, give each receipt its own code,
then make it required and unique.
"""

import secrets

from django.db import migrations, models

import app.cobranza.models


def dar_codigo_a_cada_recibo(apps, schema_editor):
    Recibo = apps.get_model("cobranza", "Recibo")
    for recibo in Recibo.objects.filter(codigo_descarga__isnull=True).only("pk"):
        recibo.codigo_descarga = secrets.token_urlsafe(32)
        recibo.save(update_fields=["codigo_descarga"])


class Migration(migrations.Migration):

    dependencies = [
        ("cobranza", "0004_recibo"),
    ]

    operations = [
        migrations.AddField(
            model_name="recibo",
            name="codigo_descarga",
            field=models.CharField(max_length=64, null=True, editable=False),
        ),
        migrations.RunPython(dar_codigo_a_cada_recibo, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="recibo",
            name="codigo_descarga",
            field=models.CharField(
                default=app.cobranza.models.generar_codigo_descarga,
                editable=False,
                help_text="Secreto del enlace privado del PDF para el condómino (R20).",
                max_length=64,
                unique=True,
            ),
        ),
    ]
