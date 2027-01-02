# Units in natural order: 101, 102, 1001 (task 2.5).
#
# "kn" makes the ICU library, included in PostgreSQL, compare the numbers
# inside a text as numbers. Only the order changes: "101" and "0101" are
# still two different identifiers.

from django.contrib.postgres.operations import CreateCollation
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("condominios", "0006_quitar_opciones_pago")]

    operations = [
        CreateCollation("orden_natural", provider="icu", locale="es-u-kn"),
        migrations.AlterField(
            model_name="unidad",
            name="identificador",
            field=models.CharField(
                db_collation="orden_natural",
                help_text='Como aparece en el recibo: "101", "PHC", "Oficina C".',
                max_length=50,
            ),
        ),
    ]
