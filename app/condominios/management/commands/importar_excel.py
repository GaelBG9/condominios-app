"""`python manage.py importar_excel <archivo> --administradora <nombre>`.

Loads condominios, units, condominos and fees from the client's current
Excel and sets the initial folio (task 1.14, R2). See
`app.condominios.importacion` for what is deduced from each column.
"""

import argparse
import datetime

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from app.administradoras.models import Administradora
from app.condominios.importacion import (
    ExcelInvalido,
    FolioNoModificable,
    importar,
    leer_excel,
)

# Month of the Excel being imported: the imported fees and condominos apply
# from that date on, so to every receipt the system will issue.
VIGENTE_DESDE_POR_DEFECTO = datetime.date(2026, 12, 1)


def _fecha(texto):
    try:
        return datetime.date.fromisoformat(texto)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"Fecha inválida: {texto!r}. Usa el formato AAAA-MM-DD."
        )


class Command(BaseCommand):
    help = (
        "Importa condominios, unidades, condóminos y cuotas desde el Excel de "
        "recibos actual y fija el último folio usado."
    )

    def add_arguments(self, parser):
        parser.add_argument("archivo", help="Ruta del Excel (.xlsx o .xlsm).")
        parser.add_argument(
            "--administradora",
            required=True,
            help="Nombre exacto de la administradora que recibe los datos.",
        )
        parser.add_argument(
            "--vigente-desde",
            type=_fecha,
            default=VIGENTE_DESDE_POR_DEFECTO,
            help="Fecha de inicio de las cuotas y condóminos (AAAA-MM-DD). "
            f"Por defecto {VIGENTE_DESDE_POR_DEFECTO.isoformat()}.",
        )
        folio = parser.add_mutually_exclusive_group()
        folio.add_argument(
            "--ultimo-folio",
            type=int,
            help="Último folio usado. Por defecto, el más alto del Excel: el "
            "primer recibo del sistema llevará este número + 1.",
        )
        folio.add_argument(
            "--sin-folio",
            action="store_true",
            help="No tocar el contador de folios.",
        )
        parser.add_argument(
            "--simular",
            action="store_true",
            help="Muestra lo que se haría, sin guardar nada.",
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

        try:
            datos = leer_excel(opciones["archivo"])
        except (ExcelInvalido, FileNotFoundError) as error:
            raise CommandError(str(error))

        if opciones["sin_folio"]:
            ultimo_folio = None
        elif opciones["ultimo_folio"] is not None:
            ultimo_folio = opciones["ultimo_folio"]
            if ultimo_folio < 0:
                raise CommandError("El último folio no puede ser negativo.")
        else:
            ultimo_folio = datos.ultimo_folio
            if ultimo_folio is None:
                raise CommandError(
                    "El Excel no tiene folios: indica --ultimo-folio o --sin-folio."
                )

        # One transaction: if anything fails, nothing is saved. With
        # --simular the transaction is rolled back at the end on purpose.
        try:
            with transaction.atomic():
                resultado = importar(
                    datos, administradora, opciones["vigente_desde"], ultimo_folio
                )
                if opciones["simular"]:
                    transaction.set_rollback(True)
        except FolioNoModificable as error:
            raise CommandError(str(error))

        self._informe(datos, resultado, opciones["simular"])

    def _informe(self, datos, resultado, simular):
        escribir = self.stdout.write
        if simular:
            escribir(self.style.WARNING("SIMULACIÓN: no se guardó nada."))
        escribir(f"Filas leídas: {datos.filas_leidas}")
        escribir(f"Unidades encontradas: {len(datos.unidades)}")
        escribir(f"Condominios creados: {resultado.condominios_creados}")
        escribir(f"Unidades creadas: {resultado.unidades_creadas}")
        escribir(f"Cuotas creadas: {resultado.cuotas_creadas}")
        escribir(f"Condóminos creados: {resultado.condominos_creados}")
        escribir(f"Ya existían (sin cambios): {resultado.ya_existian}")
        if resultado.folio_nuevo is None:
            escribir("Contador de folios: sin cambios.")
        else:
            escribir(
                f"Contador de folios: último {resultado.folio_anterior} -> "
                f"{resultado.folio_nuevo}; el siguiente recibo será el "
                f"{resultado.folio_nuevo + 1}."
            )
        for numero, motivo in datos.filas_omitidas:
            escribir(self.style.WARNING(f"Fila {numero} omitida: {motivo}."))
        for aviso in resultado.avisos:
            escribir(self.style.WARNING(aviso))
