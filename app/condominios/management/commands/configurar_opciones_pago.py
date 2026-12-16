"""`python manage.py configurar_opciones_pago --administradora <nombre>`.

Applies the initial payment options and late-fee rules of section 7.3 of
the specification to the condominios that already exist (task 1.15).
Condominios are found by their name in the table, ignoring case: rename
them in the panel first if the import gave them another name.

Running it twice gives the same result. Use --simular to see the changes
without saving them.
"""

from dataclasses import dataclass
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from app.administradoras.models import Administradora
from app.condominios.models import Condominio

NINGUNO = Condominio.TipoMoratorio.NINGUNO
PORCENTAJE = Condominio.TipoMoratorio.PORCENTAJE


@dataclass(frozen=True)
class Opciones:
    """One row of table 7.3.

    The table has a single column "Varios meses / anual": it sets both
    `permite_varios_meses` and `permite_anual`. The monthly payment is
    always allowed, so it has no field. "Por definir" late fees are
    "ninguno" (decided on 2026-12-16): staff can still type the amount by
    hand when validating.
    """

    varios_meses_anual: bool = False
    parcial: bool = False
    complemento_atrasados: bool = False
    moratorio_tipo: str = NINGUNO
    moratorio_valor: Decimal = Decimal(0)

    def campos(self):
        return {
            "permite_varios_meses": self.varios_meses_anual,
            "permite_anual": self.varios_meses_anual,
            "permite_parcial": self.parcial,
            "permite_complemento_atrasados": self.complemento_atrasados,
            "moratorio_tipo": self.moratorio_tipo,
            "moratorio_valor": self.moratorio_valor,
        }


TABLA_7_3 = {
    "Amsterdam 316": Opciones(),
    "Francisco Covarrubias 100": Opciones(),
    "Rosedal 7": Opciones(),
    "Torreón 5": Opciones(),
    "Iztaccihuatl 12": Opciones(),
    "Gabriel Mancera 332": Opciones(),
    "Diagonal San Antonio 914": Opciones(
        varios_meses_anual=True, parcial=True, complemento_atrasados=True
    ),
    "Obrero Mundial 530": Opciones(varios_meses_anual=True),
    "Tecamachalco 109": Opciones(
        varios_meses_anual=True,
        complemento_atrasados=True,
        moratorio_tipo=PORCENTAJE,
        moratorio_valor=Decimal(10),
    ),
    "Montpellier J1": Opciones(
        complemento_atrasados=True,
        moratorio_tipo=PORCENTAJE,
        moratorio_valor=Decimal(20),
    ),
    "Montpellier J2": Opciones(
        complemento_atrasados=True,
        moratorio_tipo=PORCENTAJE,
        moratorio_valor=Decimal(20),
    ),
    "Chartres K1": Opciones(),
    "Chartres K2": Opciones(),
}


class Command(BaseCommand):
    help = (
        "Aplica las opciones de pago y el moratorio de la tabla 7.3 del "
        "cahier a los condominios existentes, buscándolos por nombre."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--administradora",
            required=True,
            help="Nombre exacto de la administradora de los condominios.",
        )
        parser.add_argument(
            "--simular",
            action="store_true",
            help="Muestra lo que se cambiaría, sin guardar nada.",
        )

    def handle(self, *args, **opciones):
        try:
            administradora = Administradora.objects.get(
                nombre=opciones["administradora"]
            )
        except Administradora.DoesNotExist:
            existentes = ", ".join(
                Administradora.objects.values_list("nombre", flat=True)
            )
            raise CommandError(
                f"No existe la administradora {opciones['administradora']!r}. "
                f"Existentes: {existentes or 'ninguna'}."
            )

        condominios = Condominio.objects.filter(administradora=administradora)
        # Names are compared ignoring case ("GABRIEL MANCERA 332").
        por_nombre = {c.nombre.casefold(): c for c in condominios}

        escribir = self.stdout.write
        if opciones["simular"]:
            escribir(self.style.WARNING("SIMULACIÓN: no se guardó nada."))

        # With --simular the transaction is rolled back at the end on purpose.
        with transaction.atomic():
            cambiados = sin_cambios = 0
            faltantes = []
            for nombre, fila in TABLA_7_3.items():
                condominio = por_nombre.pop(nombre.casefold(), None)
                if condominio is None:
                    faltantes.append(nombre)
                    continue
                diferencias = self._aplicar(condominio, fila)
                if diferencias:
                    cambiados += 1
                    escribir(f"{condominio.nombre}: {'; '.join(diferencias)}")
                else:
                    sin_cambios += 1
            if opciones["simular"]:
                transaction.set_rollback(True)

        escribir(f"Condominios actualizados: {cambiados}")
        escribir(f"Ya estaban bien: {sin_cambios}")
        for nombre in faltantes:
            escribir(
                self.style.WARNING(
                    f"No encontrado: {nombre!r}. Renómbralo en el panel y "
                    "vuelve a lanzar el comando."
                )
            )
        for condominio in sorted(por_nombre.values(), key=lambda c: c.nombre):
            escribir(
                self.style.WARNING(
                    f"Fuera de la tabla 7.3, sin cambios: {condominio.nombre!r}."
                )
            )

    @staticmethod
    def _aplicar(condominio, fila):
        """Set the row's values; return a description of each change."""
        diferencias = []
        for campo, nuevo in fila.campos().items():
            anterior = getattr(condominio, campo)
            if anterior != nuevo:
                diferencias.append(f"{campo} {anterior} -> {nuevo}")
                setattr(condominio, campo, nuevo)
        if diferencias:
            condominio.save()
        return diferencias
