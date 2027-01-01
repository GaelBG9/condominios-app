"""`python manage.py configurar_opciones_pago --administradora <nombre>`.

Applies the initial payment options and late-fee rules of section 7.3 of
the specification to the condominios that already exist (task 1.15).
Condominios are found by their name in the table, ignoring case: rename
them in the panel first if the import gave them another name.

Surcharges (R25) are only filled in where a condominio has none: amounts
typed in the panel are never overwritten.

Running it twice gives the same result. Use --simular to see the changes
without saving them.
"""

from dataclasses import dataclass
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from app.administradoras.models import Administradora
from app.condominios.models import Condominio

PORCENTAJE = Condominio.TipoRecargo.PORCENTAJE


@dataclass(frozen=True)
class Opciones:
    """One row of table 7.3.

    Every condominio only takes monthly payments (R24), so "varios meses"
    and "anual" have no field: they are always turned off. `porcentaje`
    is the late fee seen in the Excel: it fills both surcharges until the
    client sends the amounts in pesos. Unknown ones stay turned off.
    """

    parcial: bool = False
    complemento_atrasados: bool = False
    porcentaje: Decimal | None = None

    def campos(self):
        return {
            "permite_varios_meses": False,
            "permite_anual": False,
            "permite_parcial": self.parcial,
            "permite_complemento_atrasados": self.complemento_atrasados,
        }

    def recargos(self):
        if self.porcentaje is None:
            return {}
        return {
            "recargo_mes_tipo": PORCENTAJE,
            "recargo_mes": self.porcentaje,
            "recargo_mes_siguiente_tipo": PORCENTAJE,
            "recargo_mes_siguiente": self.porcentaje,
        }


TABLA_7_3 = {
    "Amsterdam 316": Opciones(),
    "Francisco Covarrubias 100": Opciones(),
    "Rosedal 7": Opciones(),
    "Torreón 5": Opciones(),
    "Iztaccihuatl 12": Opciones(),
    "Gabriel Mancera 332": Opciones(),
    "Diagonal San Antonio 914": Opciones(parcial=True, complemento_atrasados=True),
    "Obrero Mundial 530": Opciones(),
    "Tecamachalco 109": Opciones(
        complemento_atrasados=True,
        porcentaje=Decimal(10),
    ),
    "Montpellier J1": Opciones(
        complemento_atrasados=True,
        porcentaje=Decimal(20),
    ),
    "Montpellier J2": Opciones(
        complemento_atrasados=True,
        porcentaje=Decimal(20),
    ),
    "Chartres K1": Opciones(),
    "Chartres K2": Opciones(),
}


class Command(BaseCommand):
    help = (
        "Aplica las opciones de pago y los recargos de la tabla 7.3 del "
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
        campos = fila.campos()
        if not condominio.recargos:
            campos |= fila.recargos()
        for campo, nuevo in campos.items():
            anterior = getattr(condominio, campo)
            if anterior != nuevo:
                diferencias.append(f"{campo} {anterior} -> {nuevo}")
                setattr(condominio, campo, nuevo)
        if diferencias:
            condominio.save()
        return diferencias
