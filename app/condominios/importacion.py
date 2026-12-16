"""Initial import from the client's current Excel (task 1.14, R2).

The Excel is a log of receipts, not a list of condominios: one row per
receipt issued, with FOLIO, NOMBRE CONDOMINO, DEPTO., DOMICILIO and
MANTENIMIENTO among other columns. The import deduces from it:

- one Condominio per DOMICILIO (the Excel has no other address, so the name
  and the address on the receipt are both that text);
- one Unidad per DOMICILIO + DEPTO.;
- for each unit, the Condomino name and the CuotaUnidad amount of its most
  recent receipt (highest folio) that has a maintenance amount and is not a
  special-fee receipt (MES "CUOTA EXTRAORDINARIA ...");
- the last folio used, so that the first receipt of the system is that
  number + 1 (R2).

Reading (`leer_excel`) and saving (`importar`) are separate, so the saving
part can be tested without an Excel file, and the reading part without a
database. The real Excel never goes to the tests (CLAUDE.md): the tests build
an Excel with invented data.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from app.cobranza.models import ContadorFolios, Recibo

from .models import Condominio, Condomino, CuotaUnidad, Unidad

# Column -> words its (normalized) header must contain. The columns are
# found by their header, not by their letter, in case one is added or moved.
COLUMNAS = {
    "folio": "FOLIO",
    "nombre": "NOMBRE",
    "depto": "DEPTO",
    "domicilio": "DOMICILIO",
    "mantenimiento": "MANTENIMIENTO",
    "mes": "MES",
}
# Headers compared whole, because their word is part of other headers.
COLUMNAS_EXACTAS = {"mes"}

# A receipt whose MES says this is a separate special-fee receipt: some of
# them carry the amount in the MANTENIMIENTO column, so they never give the
# unit's maintenance fee.
MES_CUOTA_EXTRAORDINARIA = "CUOTA EXTRAORDINARIA"

LARGO_NOMBRE_CONDOMINIO = Condominio._meta.get_field("nombre").max_length
LARGO_IDENTIFICADOR = Unidad._meta.get_field("identificador").max_length
LARGO_NOMBRE_CONDOMINO = Condomino._meta.get_field("nombre").max_length


class ExcelInvalido(Exception):
    """The file cannot be imported as a whole (missing columns, not Excel)."""


class FolioNoModificable(Exception):
    """The administradora already issued receipts: its counter is in use."""


@dataclass
class UnidadLeida:
    condominio: str
    identificador: str
    nombre: str = ""
    cuota: Decimal | None = None
    # Every different name and amount seen, to warn about inconsistencies.
    nombres: set = field(default_factory=set)
    cuotas: set = field(default_factory=set)
    # (folio, row) of the row the name and fee were taken from.
    _orden: tuple = (-1, -1)


@dataclass
class ExcelLeido:
    unidades: list
    ultimo_folio: int | None
    filas_leidas: int
    filas_omitidas: list  # (row number, reason)


def limpiar_texto(valor):
    """Cell value as text, without extra spaces: "Rosedal  7 " -> "Rosedal 7".

    Whole numbers stored as numbers lose the ".0": 101.0 -> "101". Text such
    as "001" stays as written.
    """
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return re.sub(r"\s+", " ", str(valor)).strip()


def _normalizar_encabezado(valor):
    """Upper case, without accents: "Nº Folio" -> "Nº FOLIO", "Depto." too."""
    texto = unicodedata.normalize("NFKD", limpiar_texto(valor).upper())
    return "".join(c for c in texto if not unicodedata.combining(c))


def _a_folio(valor):
    texto = limpiar_texto(valor)
    if re.fullmatch(r"\d+", texto):
        return int(texto)
    return None


def _a_monto(valor):
    """A positive amount, or None: 2900, "2,900", "$2,900.00" -> 2900."""
    if isinstance(valor, int | float):
        monto = Decimal(str(valor))
    else:
        texto = limpiar_texto(valor).replace("$", "").replace(",", "")
        try:
            monto = Decimal(texto)
        except InvalidOperation:
            return None
    return monto if monto > 0 else None


def _buscar_columnas(encabezados):
    indices = {}
    for clave, palabra in COLUMNAS.items():
        for indice, encabezado in enumerate(encabezados):
            normalizado = _normalizar_encabezado(encabezado)
            if clave in COLUMNAS_EXACTAS:
                encontrada = normalizado == palabra
            else:
                encontrada = palabra in normalizado
            if encontrada:
                indices[clave] = indice
                break
    faltan = [COLUMNAS[c] for c in COLUMNAS if c not in indices]
    if faltan:
        raise ExcelInvalido(
            "Faltan columnas en la primera fila de la hoja: " + ", ".join(faltan)
        )
    return indices


def leer_excel(ruta):
    """Read the first sheet of the Excel at `ruta` and group it by unit.

    Hidden rows are read too: they are receipts of earlier months, and their
    units exist as well. The name and fee of a unit come from its row with
    the highest folio that has a maintenance amount.
    """
    try:
        libro = load_workbook(ruta, read_only=True, data_only=True)
    # Not a zip, wrong extension, missing parts inside, or unreadable file.
    except (BadZipFile, InvalidFileException, KeyError, OSError) as error:
        raise ExcelInvalido(f"No se pudo abrir el archivo como Excel: {error}")
    try:
        hoja = libro.worksheets[0]
        filas = hoja.iter_rows(values_only=True)
        encabezados = next(filas, None)
        if encabezados is None:
            raise ExcelInvalido("La primera hoja del Excel está vacía.")
        col = _buscar_columnas(encabezados)

        unidades = {}
        omitidas = []
        folios = []
        leidas = 0
        for numero, fila in enumerate(filas, start=2):
            celdas = list(fila) + [None] * (len(encabezados) - len(fila))
            if all(limpiar_texto(c) == "" for c in celdas):
                continue  # empty row: not a receipt
            leidas += 1
            folio = _a_folio(celdas[col["folio"]])
            if folio is not None:
                folios.append(folio)

            condominio = limpiar_texto(celdas[col["domicilio"]])
            depto = limpiar_texto(celdas[col["depto"]])
            nombre = limpiar_texto(celdas[col["nombre"]])
            motivo = _motivo_para_omitir(condominio, depto, nombre)
            if motivo:
                omitidas.append((numero, motivo))
                continue

            unidad = unidades.setdefault(
                (condominio, depto), UnidadLeida(condominio, depto)
            )
            unidad.nombres.add(nombre)
            cuota = _a_monto(celdas[col["mantenimiento"]])
            mes = _normalizar_encabezado(celdas[col["mes"]])
            if mes.startswith(MES_CUOTA_EXTRAORDINARIA):
                cuota = None
            if cuota is None:
                # A receipt of a special fee only: it tells the unit exists,
                # but not its maintenance fee.
                if not unidad.nombre:
                    unidad.nombre = nombre
                continue
            unidad.cuotas.add(cuota)
            orden = (folio if folio is not None else -1, numero)
            if orden > unidad._orden:
                unidad._orden = orden
                unidad.nombre = nombre
                unidad.cuota = cuota
    finally:
        libro.close()

    return ExcelLeido(
        unidades=sorted(
            unidades.values(), key=lambda u: (u.condominio, u.identificador)
        ),
        ultimo_folio=max(folios) if folios else None,
        filas_leidas=leidas,
        filas_omitidas=omitidas,
    )


def _motivo_para_omitir(condominio, depto, nombre):
    if not condominio:
        return "sin domicilio"
    if not depto:
        return "sin departamento"
    if not nombre:
        return "sin nombre de condómino"
    if len(condominio) > LARGO_NOMBRE_CONDOMINIO:
        return f"domicilio de más de {LARGO_NOMBRE_CONDOMINIO} caracteres"
    if len(depto) > LARGO_IDENTIFICADOR:
        return f"departamento de más de {LARGO_IDENTIFICADOR} caracteres"
    if len(nombre) > LARGO_NOMBRE_CONDOMINO:
        return f"nombre de más de {LARGO_NOMBRE_CONDOMINO} caracteres"
    return ""


@dataclass
class ResultadoImportacion:
    condominios_creados: int = 0
    unidades_creadas: int = 0
    cuotas_creadas: int = 0
    condominos_creados: int = 0
    # Things that already existed and were left as they were.
    ya_existian: int = 0
    folio_anterior: int | None = None
    folio_nuevo: int | None = None
    avisos: list = field(default_factory=list)


def importar(datos, administradora, vigente_desde, ultimo_folio=None):
    """Save what `leer_excel` read, for `administradora`.

    Call it inside `transaction.atomic()`: if anything fails, nothing is
    saved. Running it twice creates nothing new: an existing condominio,
    unit, fee or condomino is left untouched, so a fix made by hand in the
    panel is never overwritten.

    `ultimo_folio` is the last folio already used (None: leave the counter
    as it is). The counter can only be set while the administradora has
    issued no receipt in the system.
    """
    resultado = ResultadoImportacion()

    for leida in datos.unidades:
        condominio, creado = Condominio.objects.get_or_create(
            administradora=administradora,
            nombre=leida.condominio,
            defaults={"domicilio": leida.condominio},
        )
        resultado.condominios_creados += creado

        unidad, creada = Unidad.objects.get_or_create(
            condominio=condominio, identificador=leida.identificador
        )
        resultado.unidades_creadas += creada
        resultado.ya_existian += not creada

        if leida.cuota is None:
            resultado.avisos.append(
                f"{unidad}: sin mantenimiento en el Excel, no se creó la cuota."
            )
        elif unidad.cuotas.exists():
            resultado.ya_existian += 1
        else:
            CuotaUnidad.objects.create(
                unidad=unidad, monto=leida.cuota, vigente_desde=vigente_desde
            )
            resultado.cuotas_creadas += 1

        if unidad.condominos.exists():
            resultado.ya_existian += 1
        else:
            Condomino.objects.create(
                unidad=unidad, nombre=leida.nombre, fecha_inicio=vigente_desde
            )
            resultado.condominos_creados += 1

        if len(leida.nombres) > 1:
            resultado.avisos.append(
                f"{unidad}: {len(leida.nombres)} nombres distintos en el Excel; "
                f"se usó el del recibo más reciente."
            )
        if len(leida.cuotas) > 1:
            montos = ", ".join(str(m) for m in sorted(leida.cuotas))
            resultado.avisos.append(
                f"{unidad}: mantenimientos distintos en el Excel ({montos}); "
                f"se usó el del recibo más reciente ({leida.cuota})."
            )

    if ultimo_folio is not None:
        _fijar_folio(administradora, ultimo_folio, resultado)
    return resultado


def _fijar_folio(administradora, ultimo_folio, resultado):
    contador, _ = ContadorFolios.objects.select_for_update().get_or_create(
        administradora=administradora
    )
    resultado.folio_anterior = contador.ultimo_folio
    if contador.ultimo_folio == ultimo_folio:
        resultado.folio_nuevo = ultimo_folio
        return
    if Recibo.objects.filter(administradora=administradora).exists():
        raise FolioNoModificable(
            f"{administradora} ya emitió recibos en el sistema: el contador de "
            f"folios (último {contador.ultimo_folio}) ya no se puede cambiar."
        )
    contador.ultimo_folio = ultimo_folio
    contador.save(update_fields=["ultimo_folio"])
    resultado.folio_nuevo = ultimo_folio
