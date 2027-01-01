# Two late-payment surcharges instead of one late-fee rule (R25, task 2.15).

from django.db import migrations, models


def copiar_moratorio(apps, schema_editor):
    """The old rule was charged however late the payment was: it fills both
    surcharges, so every condominio keeps charging the same."""
    Condominio = apps.get_model('condominios', 'Condominio')
    con_regla = Condominio.objects.using(schema_editor.connection.alias).exclude(
        moratorio_tipo='ninguno'
    )
    con_regla.update(
        recargo_mes=models.F('moratorio_valor'),
        recargo_mes_tipo=models.F('moratorio_tipo'),
        recargo_mes_siguiente=models.F('moratorio_valor'),
        recargo_mes_siguiente_tipo=models.F('moratorio_tipo'),
    )


def volver_a_moratorio(apps, schema_editor):
    """One rule cannot hold two surcharges: it keeps the first one on.

    Each row is updated once: PostgreSQL refuses to alter the table after
    updating the same row twice in one transaction.
    """
    Condominio = apps.get_model('condominios', 'Condominio')
    todos = Condominio.objects.using(schema_editor.connection.alias)
    grupos = {
        'recargo_mes': todos.filter(recargo_mes__isnull=False),
        'recargo_mes_siguiente': todos.filter(
            recargo_mes__isnull=True, recargo_mes_siguiente__isnull=False
        ),
    }
    for campo, condominios in grupos.items():
        condominios.update(
            moratorio_valor=models.F(campo),
            moratorio_tipo=models.F(f'{campo}_tipo'),
        )


class Migration(migrations.Migration):

    dependencies = [
        ('condominios', '0004_cuota_extraordinaria_creada'),
    ]

    operations = [
        migrations.AddField(
            model_name='condominio',
            name='recargo_mes',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True),
        ),
        migrations.AddField(
            model_name='condominio',
            name='recargo_mes_tipo',
            field=models.CharField(choices=[('monto_fijo', 'Pesos ($)'), ('porcentaje', 'Porcentaje del mantenimiento (%)')], default='monto_fijo', max_length=20),
        ),
        migrations.AddField(
            model_name='condominio',
            name='recargo_mes_siguiente',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True),
        ),
        migrations.AddField(
            model_name='condominio',
            name='recargo_mes_siguiente_tipo',
            field=models.CharField(choices=[('monto_fijo', 'Pesos ($)'), ('porcentaje', 'Porcentaje del mantenimiento (%)')], default='monto_fijo', max_length=20),
        ),
        migrations.RunPython(copiar_moratorio, volver_a_moratorio),
        migrations.RemoveConstraint(
            model_name='condominio',
            name='condominio_moratorio_valido',
        ),
        migrations.RemoveField(
            model_name='condominio',
            name='moratorio_tipo',
        ),
        migrations.RemoveField(
            model_name='condominio',
            name='moratorio_valor',
        ),
        migrations.AddConstraint(
            model_name='condominio',
            constraint=models.CheckConstraint(condition=models.Q(('recargo_mes__isnull', True), models.Q(('recargo_mes__gt', 0), ('recargo_mes_tipo', 'monto_fijo')), models.Q(('recargo_mes__gt', 0), ('recargo_mes__lte', 100), ('recargo_mes_tipo', 'porcentaje')), _connector='OR'), name='condominio_recargo_mes_valido'),
        ),
        migrations.AddConstraint(
            model_name='condominio',
            constraint=models.CheckConstraint(condition=models.Q(('recargo_mes_siguiente__isnull', True), models.Q(('recargo_mes_siguiente__gt', 0), ('recargo_mes_siguiente_tipo', 'monto_fijo')), models.Q(('recargo_mes_siguiente__gt', 0), ('recargo_mes_siguiente__lte', 100), ('recargo_mes_siguiente_tipo', 'porcentaje')), _connector='OR'), name='condominio_recargo_mes_siguiente_valido'),
        ),
    ]
