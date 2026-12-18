"""Export the receipts to an Excel file (task 1B.12, H8).

One row per receipt, with the columns of the Excel the administradora uses
today (sheet "Base de Datos"), in the same order, so she can keep her
reports and her accountant gets the same file as before. Only the column
names were taken from her Excel: no data of it is in the code or the tests.

It is a readable copy, not a backup: the daily backups of the database and
the files are task 2.5.

The rows come from what each receipt copied when it was issued (CA18), so
the file says exactly what the PDF says: same folio, names and amounts.
"""

import datetime
from io import BytesIO

from django import forms
from django.utils import timezone
from django.utils.text import slugify
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from app.administradoras.formularios import SinDosPuntos
from app.cobranza.models import Recibo
from app.cobranza.periodo import mes_texto, meses_alrededor
from app.condominios.models import Condominio

# The sheet and the headers of the client's Excel, in its order.
NOMBRE_HOJA = "Base de Datos"
ENCABEZADOS = (
    "FECHA",
    "Nº FOLIO",
    "NOMBRE CONDOMINO",
    "DEPTO.",
    "DOMICILIO",
    "MANTENIMIENTO",
    "CUOTAS EXTRAORDINARIAS",
    "INTERESES MORATORIOS",
    "TOTAL",
    "MES",
    "TOTAL EN LETRA",
)
# Width of each column, in characters, so the file opens readable.
ANCHOS = (12, 10, 34, 9, 34, 16, 16, 16, 16, 30, 50)

# The accounting format of the client's Excel: "$ 1,500.00", and "$ -"
# for zero, like the receipts. The cells hold numbers, not text.
FORMATO_MONEDA = '_-"$"* #,##0.00_-;\\-"$"* #,##0.00_-;_-"$"* "-"??_-;_-@_-'
FORMATO_FECHA = "DD/MM/YYYY"
COLUMNAS_MONEDA = range(6, 10)  # MANTENIMIENTO to TOTAL (1 = column A)

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Months offered by the month list: two years back, nothing ahead (a
# receipt is never issued in the future). Older periods: use the range.
MESES_ATRAS = 24

MES = "mes"
RANGO = "rango"

# Longest range, both ends included: a year, also a leap one. One file
# stays light, and a longer period is exported in several files.
MAXIMO_DIAS = 366

# A text starting with one of these may be read as a formula by Excel or
# another spreadsheet ("formula injection"): a name typed "=1+1" by the
# staff must stay a name. Such cells are stored as plain text.
INICIOS_DE_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _a_mes(valor):
    """ "2026-12" -> date(2026, 12, 1)."""
    anio, mes = valor.split("-")
    return datetime.date(int(anio), int(mes), 1)


def _fin_de_mes(primer_dia):
    siguiente = (primer_dia + datetime.timedelta(days=31)).replace(day=1)
    return siguiente - datetime.timedelta(days=1)


class CondominioConBaja(forms.ModelChoiceField):
    def label_from_instance(self, condominio):
        if condominio.fecha_baja:
            return f"{condominio.nombre} (dado de baja)"
        return condominio.nombre


class ExportarRecibosForm(SinDosPuntos, forms.Form):
    """Which receipts to export: a month or a date range, one or all condominios.

    The dates are the **issue dates** of the receipts (FECHA in the file),
    as in the client's Excel, where each row is captured the day the
    payment is received.
    """

    periodo = forms.ChoiceField(
        label="Periodo",
        choices=((MES, "Un mes"), (RANGO, "Un rango de fechas")),
        widget=forms.RadioSelect,
        initial=MES,
    )
    mes = forms.ChoiceField(label="Mes", required=False)
    desde = forms.DateField(
        label="Desde",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    hasta = forms.DateField(
        label="Hasta",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    condominio = CondominioConBaja(
        label="Condominio",
        queryset=Condominio.objects.none(),
        required=False,
        empty_label="Todos",
    )

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        # Only the user's own condominios (R21). Deactivated ones too: their
        # receipts still exist and belong to the accounting.
        self.fields["condominio"].queryset = Condominio.objects.para_usuario(
            usuario
        ).order_by("nombre")
        hoy = timezone.localdate()
        meses = meses_alrededor(hoy, MESES_ATRAS, 0)
        self.fields["mes"].choices = [
            (f"{mes:%Y-%m}", mes_texto(mes)) for mes in reversed(meses)
        ]
        self.fields["mes"].initial = f"{hoy:%Y-%m}"

    def clean(self):
        datos = super().clean()
        if datos.get("periodo") == RANGO:
            desde, hasta = datos.get("desde"), datos.get("hasta")
            if not desde:
                self.add_error("desde", "Indica la fecha de inicio del rango.")
            if not hasta:
                self.add_error("hasta", "Indica la fecha de fin del rango.")
            if desde and hasta and desde > hasta:
                self.add_error(
                    "hasta", "La fecha de fin no puede ser anterior a la de inicio."
                )
            elif desde and hasta and (hasta - desde).days + 1 > MAXIMO_DIAS:
                self.add_error(
                    "hasta",
                    f"El rango no puede pasar de {MAXIMO_DIAS} días (un año): "
                    "exporta un periodo más largo en varios archivos.",
                )
        elif datos.get("periodo") == MES and not datos.get("mes"):
            self.add_error("mes", "Elige un mes.")
        return datos

    @property
    def fechas(self):
        """(first day, last day) of the chosen period, both included."""
        datos = self.cleaned_data
        if datos["periodo"] == RANGO:
            return datos["desde"], datos["hasta"]
        primero = _a_mes(datos["mes"])
        return primero, _fin_de_mes(primero)

    def nombre_archivo(self):
        """recibos-2026-12.xlsx, recibos-2026-12-01-a-2026-12-15.xlsx, and the
        condominio at the end when only one is exported."""
        datos = self.cleaned_data
        if datos["periodo"] == RANGO:
            nombre = f"recibos-{datos['desde']:%Y-%m-%d}-a-{datos['hasta']:%Y-%m-%d}"
        else:
            nombre = f"recibos-{datos['mes']}"
        condominio = datos.get("condominio")
        if condominio:
            sufijo = slugify(condominio.nombre)
            nombre = f"{nombre}-{sufijo}" if sufijo else nombre
        return f"{nombre}.xlsx"


def recibos_a_exportar(usuario, desde, hasta, condominio=None):
    """The user's receipts issued between `desde` and `hasta` (included).

    One query, whatever the number of receipts: only the copied fields are
    read, never the unit or the condominio (CA18). Ordered by folio, as the
    client's Excel.
    """
    recibos = Recibo.objects.para_usuario(usuario).filter(
        fecha_emision__date__gte=desde, fecha_emision__date__lte=hasta
    )
    if condominio is not None:
        recibos = recibos.filter(unidad__condominio=condominio)
    return recibos.only(
        "folio",
        "fecha_emision",
        "tipo",
        "nombre_condomino",
        "depto",
        "domicilio",
        "mantenimiento",
        "extraordinaria",
        "moratorio",
        "total",
        "total_en_letra",
        "meses",
        "parcialidad",
        "nota",
    ).order_by("folio")


def fila_de(recibo):
    """The values of one receipt, in the order of ENCABEZADOS."""
    return (
        timezone.localdate(recibo.fecha_emision),
        recibo.folio,
        recibo.nombre_condomino,
        recibo.depto,
        recibo.domicilio,
        recibo.mantenimiento,
        recibo.extraordinaria,
        recibo.moratorio,
        recibo.total,
        recibo.mes_texto,
        recibo.total_en_letra,
    )


def libro_de_recibos(recibos):
    """The .xlsx file of `recibos`, as bytes. No receipts: only the headers."""
    libro = Workbook()
    hoja = libro.active
    hoja.title = NOMBRE_HOJA
    hoja.append(ENCABEZADOS)
    for celda in hoja[1]:
        celda.font = Font(bold=True)
    # The headers stay visible while scrolling down.
    hoja.freeze_panes = "A2"
    for indice, ancho in enumerate(ANCHOS, start=1):
        hoja.column_dimensions[get_column_letter(indice)].width = ancho

    for numero, recibo in enumerate(recibos, start=2):
        hoja.append(fila_de(recibo))
        for celda in hoja[numero]:
            if isinstance(celda.value, str) and celda.value.startswith(
                INICIOS_DE_FORMULA
            ):
                # Same text on screen, but a string, never a formula.
                celda.data_type = "s"
        hoja.cell(row=numero, column=1).number_format = FORMATO_FECHA
        for columna in COLUMNAS_MONEDA:
            hoja.cell(row=numero, column=columna).number_format = FORMATO_MONEDA

    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
