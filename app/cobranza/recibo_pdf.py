"""The receipt PDF, laid out like the current Word receipt (R8, CA17).

Two parts, so the layout can be tested without reading any PDF:

- `disposicion(recibo)` is a pure function: it says which text goes where
  (in millimeters from the top left corner of the page) and which lines and
  boxes are drawn. The positions were measured on the current Word template
  (A5 landscape, 210 x 148 mm).
- `generar_pdf(recibo)` draws that layout with fpdf2 and returns the bytes.

The font is D-DIN Condensed (SIL Open Font License, files in `static/fuentes/`),
a free font very close to the DIN Condensed of the Word template, which is
commercial and cannot be published in this repository.
"""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from fpdf import FPDF

FUENTES = Path(__file__).resolve().parent / "static" / "fuentes"
FUENTE = "DDINCondensed"

ANCHO_PAGINA = 210
ALTO_PAGINA = 148

NEGRO = (0, 0, 0)
ROJO = (230, 0, 0)
AZUL = (68, 114, 196)
NARANJA = (237, 125, 49)
AZUL_MARCA_DE_AGUA = (205, 218, 241)

LEYENDA = (
    "El pago del presente recibo no exime de obligaciones contraídas con anterioridad."
)


@dataclass(frozen=True)
class Texto:
    """A text placed in a box: `x`, `y` is its top left corner, in mm.

    With `lineas` > 1 a long text wraps inside the box (like FECHA). With a
    single line, a text too long for `ancho` is printed smaller instead of
    overflowing into the next field.
    """

    nombre: str
    texto: str
    x: float
    y: float
    ancho: float
    alto: float
    tamano: float = 11
    negrita: bool = False
    color: tuple = NEGRO
    alinear: str = "L"
    lineas: int = 1


@dataclass(frozen=True)
class Linea:
    x1: float
    y1: float
    x2: float
    y2: float
    color: tuple
    grosor: float


@dataclass(frozen=True)
class Caja:
    x: float
    y: float
    ancho: float
    alto: float
    color: tuple
    grosor: float


@dataclass(frozen=True)
class Imagen:
    nombre: str
    x: float
    y: float
    ancho: float
    alto: float


@dataclass(frozen=True)
class Disposicion:
    textos: tuple
    lineas: tuple
    cajas: tuple
    imagenes: tuple

    def texto(self, nombre):
        """The Texto called `nombre` (used by the tests)."""
        return next(t for t in self.textos if t.nombre == nombre)


def pesos(monto):
    """An amount as "$4,150.00"; zero is printed "$ -", as in accounting."""
    if not monto:
        return "$ -"
    return f"${monto:,.2f}"


# Rows of the amounts table: top of the row, in mm.
FILA_MANTENIMIENTO = 70.8
FILA_EXTRAORDINARIA = 80.3
FILA_MORATORIO = 90.0
FILA_TOTAL = 99.7
FIN_TABLA = 104.2


def disposicion(recibo):
    """Every field of the receipt with its position (CA17)."""
    textos = [
        # Header: labels on the left of the blue box, values inside it.
        Texto("etiqueta_fecha", "FECHA", 120, 21.5, 34, 8, 14, alinear="R"),
        Texto("etiqueta_folio", "FOLIO", 120, 30.7, 34, 6.8, 14, alinear="R"),
        Texto("etiqueta_importe", "IMPORTE", 120, 37.5, 34, 6.1, 14, alinear="R"),
        Texto("fecha", recibo.fecha_texto, 157, 20.7, 23, 10, 13, lineas=2),
        Texto(
            "folio",
            str(recibo.folio),
            156,
            30.7,
            24.6,
            6.8,
            13,
            negrita=True,
            color=ROJO,
            alinear="C",
        ),
        Texto("importe", pesos(recibo.total), 156, 37.5, 24.6, 6.1, 13, alinear="C"),
        # Owner and condominio.
        Texto("etiqueta_condomino", "CONDOMINO:", 25.8, 48.5, 35, 6.6, negrita=True),
        Texto("condomino", recibo.nombre_condomino, 63.8, 48.5, 115, 6.6),
        Texto("etiqueta_condominio", "CONDOMINIO:", 25.8, 55.1, 35, 6.6, negrita=True),
        Texto("condominio", recibo.domicilio, 63.8, 55.1, 88, 6.6),
        Texto("etiqueta_depto", "DEPTO.", 154.3, 55.1, 15, 6.6, negrita=True),
        Texto("depto", recibo.depto, 168.5, 55.1, 11.5, 6.6, alinear="C"),
        Texto("leyenda", LEYENDA, 23.7, 64.6, 156, 6),
        # Amounts.
        Texto(
            "etiqueta_mantenimiento",
            "CUOTA DE\nMANTENIMIENTO",
            25.8,
            FILA_MANTENIMIENTO + 0.4,
            38,
            9,
            negrita=True,
            lineas=2,
        ),
        Texto(
            "mantenimiento",
            pesos(recibo.mantenimiento),
            67.5,
            FILA_MANTENIMIENTO,
            60,
            9.5,
        ),
        Texto("etiqueta_mes", "MES", 128, FILA_MANTENIMIENTO, 16, 9.5, negrita=True),
        Texto("mes", recibo.mes_texto, 146, FILA_MANTENIMIENTO, 34, 9.5, 10),
        Texto(
            "etiqueta_extraordinaria",
            "CUOTA\nEXTRAORDINARIA",
            25.8,
            FILA_EXTRAORDINARIA + 0.4,
            38,
            9,
            negrita=True,
            lineas=2,
        ),
        Texto(
            "extraordinaria",
            pesos(recibo.extraordinaria),
            67.5,
            FILA_EXTRAORDINARIA,
            60,
            9.7,
        ),
        Texto(
            "etiqueta_moratorio",
            "PENALIDAD\nMORATORIA",
            25.8,
            FILA_MORATORIO + 0.4,
            38,
            9,
            negrita=True,
            lineas=2,
        ),
        Texto("moratorio", pesos(recibo.moratorio), 67.5, FILA_MORATORIO, 60, 9.7),
        Texto(
            "etiqueta_total",
            "TOTAL",
            25.8,
            FILA_TOTAL,
            38,
            FIN_TABLA - FILA_TOTAL,
            negrita=True,
        ),
        Texto(
            "total_en_letra",
            recibo.total_en_letra,
            67.5,
            FILA_TOTAL,
            112,
            FIN_TABLA - FILA_TOTAL,
        ),
    ]

    administradora = recibo.administradora
    if administradora.firmante:
        textos.append(
            Texto(
                "firmante",
                administradora.firmante,
                70,
                116.3,
                70,
                4.4,
                negrita=True,
                alinear="C",
            )
        )
    if administradora.puesto_firmante:
        textos.append(
            Texto(
                "puesto_firmante",
                administradora.puesto_firmante,
                70,
                120.7,
                70,
                4.4,
                negrita=True,
                alinear="C",
            )
        )

    lineas = [
        Linea(61.4, 55.1, 180.4, 55.1, AZUL, 0.2),
        Linea(64.6, FILA_EXTRAORDINARIA, 180.4, FILA_EXTRAORDINARIA, AZUL, 0.5),
        Linea(64.6, FILA_MORATORIO, 180.4, FILA_MORATORIO, AZUL, 0.5),
        Linea(64.6, FILA_TOTAL, 180.4, FILA_TOTAL, AZUL, 0.5),
    ]
    cajas = [
        # The blue box of FECHA, FOLIO and IMPORTE, one cell each.
        Caja(156, 20.5, 24.6, 10.2, AZUL, 0.2),
        Caja(156, 30.7, 24.6, 6.8, AZUL, 0.2),
        Caja(156, 37.5, 24.6, 6.1, AZUL, 0.2),
        # The orange frames of the owner and of the amounts.
        Caja(23.7, 48.5, 156.7, 13.2, NARANJA, 0.3),
        Caja(
            23.7,
            FILA_MANTENIMIENTO,
            156.7,
            FIN_TABLA - FILA_MANTENIMIENTO,
            NARANJA,
            0.3,
        ),
    ]

    imagenes = []
    if administradora.logo:
        imagenes.append(Imagen("logo", 30, 20, 95, 15))
    if administradora.firma:
        imagenes.append(Imagen("firma", 73.5, 106.5, 51, 9.5))

    return Disposicion(tuple(textos), tuple(lineas), tuple(cajas), tuple(imagenes))


def _leer_imagen(archivo):
    """The bytes of a FileField image, or None if its file is missing."""
    try:
        with archivo.open("rb") as abierto:
            return BytesIO(abierto.read())
    except FileNotFoundError:
        return None


def _marca_de_agua(pdf):
    """The light blue "PAGADO" across the receipt, behind the text."""
    centro_x, centro_y = 103.4, 75.1
    pdf.set_font(FUENTE, "", 100)
    # Same length as in the Word receipt: about 95 mm along the diagonal.
    tamano = 100 * 95 / pdf.get_string_width("PAGADO")
    pdf.set_font(FUENTE, "", tamano)
    ancho = pdf.get_string_width("PAGADO")
    alto_letra = tamano * 0.3528 * 0.7  # points to mm, capital height
    pdf.set_text_color(*AZUL_MARCA_DE_AGUA)
    with pdf.rotation(50, x=centro_x, y=centro_y):
        pdf.text(centro_x - ancho / 2, centro_y + alto_letra / 2, "PAGADO")


def _escribir(pdf, texto):
    estilo = "B" if texto.negrita else ""
    pdf.set_text_color(*texto.color)
    tamano = texto.tamano
    pdf.set_font(FUENTE, estilo, tamano)
    if texto.lineas == 1:
        # Too long for its box: smaller, never over the next field.
        while tamano > 6 and pdf.get_string_width(texto.texto) > texto.ancho - 1:
            tamano -= 0.5
            pdf.set_font(FUENTE, estilo, tamano)
        pdf.set_xy(texto.x, texto.y)
        pdf.cell(texto.ancho, texto.alto, texto.texto, align=texto.alinear)
    else:
        pdf.set_xy(texto.x, texto.y)
        pdf.multi_cell(
            texto.ancho,
            texto.alto / texto.lineas,
            texto.texto,
            align=texto.alinear,
            max_line_height=texto.alto / texto.lineas,
        )


def generar_pdf(recibo):
    """The receipt as PDF bytes."""
    capas = disposicion(recibo)
    pdf = FPDF(orientation="L", unit="mm", format=(ALTO_PAGINA, ANCHO_PAGINA))
    pdf.set_auto_page_break(False)
    pdf.set_margins(0, 0, 0)
    pdf.set_title(f"Recibo {recibo.folio}")
    pdf.set_author(recibo.administradora.nombre)
    pdf.set_creation_date(recibo.fecha_emision)
    pdf.add_font(FUENTE, "", FUENTES / "D-DINCondensed.ttf")
    pdf.add_font(FUENTE, "B", FUENTES / "D-DINCondensed-Bold.ttf")
    pdf.add_page()
    pdf.c_margin = 0.8

    _marca_de_agua(pdf)

    archivos = {
        "logo": recibo.administradora.logo,
        "firma": recibo.administradora.firma,
    }
    for imagen in capas.imagenes:
        datos = _leer_imagen(archivos[imagen.nombre])
        if datos is not None:
            pdf.image(
                datos,
                x=imagen.x,
                y=imagen.y,
                w=imagen.ancho,
                h=imagen.alto,
                keep_aspect_ratio=True,
            )

    for caja in capas.cajas:
        pdf.set_draw_color(*caja.color)
        pdf.set_line_width(caja.grosor)
        pdf.rect(caja.x, caja.y, caja.ancho, caja.alto)
    for linea in capas.lineas:
        pdf.set_draw_color(*linea.color)
        pdf.set_line_width(linea.grosor)
        pdf.line(linea.x1, linea.y1, linea.x2, linea.y2)

    for texto in capas.textos:
        _escribir(pdf, texto)

    return bytes(pdf.output())
