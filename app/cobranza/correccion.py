"""Correcting an issued receipt, keeping its folio (H7, R4, task 2.8).

The `Recibo` row is always the version in force, so every list, the Excel
and the owner's private link show the corrected data by themselves. What it
said before is copied to `VersionRecibo`, with its PDF, before changing it.

`corregir_recibo` does everything or nothing, like `emitir_recibos`. The
folio, the issue date, the condominio and the unit never change, and the
folio counter is not touched.
"""

from django.core.files.base import ContentFile
from django.db import transaction

from .letra import total_en_letra
from .models import Recibo, VersionRecibo
from .recibo_pdf import generar_pdf

# What a correction may change; the total comes from the amounts (R6).
CAMPOS_CORREGIBLES = (
    "nombre_condomino",
    "mantenimiento",
    "extraordinaria",
    "moratorio",
    "meses",
    "parcialidad",
    "nota",
)


class VersionDesactualizada(Exception):
    """Someone else corrected the receipt since the form was opened."""


class SinCambios(ValueError):
    """The data sent are those the receipt already has."""


def corregir_recibo(recibo, usuario, cambios, motivo, version):
    """Issue a new version of `recibo` with `cambios`; returns it.

    `cambios` maps some of CAMPOS_CORREGIBLES to their new value. `version`
    is the one the user was looking at: if it is no longer the current one,
    nothing is overwritten. Raises VersionDesactualizada, SinCambios or
    ValueError without changing anything.
    """
    ajenos = set(cambios) - set(CAMPOS_CORREGIBLES)
    if ajenos:
        raise ValueError(f"No se pueden corregir: {', '.join(sorted(ajenos))}.")
    motivo = motivo.strip()
    if not motivo:
        raise ValueError("Una corrección necesita un motivo.")

    escrito = None
    try:
        with transaction.atomic():
            # The row stays locked until the end: a second correction waits
            # here, and then finds another version number.
            actual = (
                Recibo.objects.select_for_update(of=("self",))
                .select_related("administradora")
                .get(pk=recibo.pk)
            )
            if actual.version != version:
                raise VersionDesactualizada
            if all(getattr(actual, campo) == v for campo, v in cambios.items()):
                raise SinCambios

            VersionRecibo.archivar(actual, usuario, motivo)

            for campo, valor in cambios.items():
                setattr(actual, campo, valor)
            actual.total = (
                actual.mantenimiento + actual.extraordinaria + actual.moratorio
            )
            if actual.total <= 0:
                raise ValueError("El total del recibo debe ser mayor que cero.")
            actual.total_en_letra = total_en_letra(actual.total)
            actual.version += 1
            # The owner has the old one: the new one has to be sent (H4).
            actual.estado_envio = Recibo.EstadoEnvio.PENDIENTE
            # A new random file name: the archived PDF is not overwritten.
            actual.pdf.save("recibo.pdf", ContentFile(generar_pdf(actual)), save=False)
            escrito = actual.pdf.name
            actual.save(
                update_fields=[
                    *CAMPOS_CORREGIBLES,
                    "total",
                    "total_en_letra",
                    "version",
                    "estado_envio",
                    "pdf",
                ]
            )
    except Exception:
        # Files are not part of the database transaction.
        if escrito:
            Recibo._meta.get_field("pdf").storage.delete(escrito)
        raise
    return actual
