"""Checks on the uploaded proof files (R19) and their fingerprint.

The type is checked twice: by the extension of the name and by the first
bytes of the content (its "signature"). A .docx renamed to .jpg has the
right extension but not the right signature, so it is refused too. This
needs no extra library.
"""

import hashlib

from django.core.exceptions import ValidationError

TAMANO_MAXIMO = 10 * 1024 * 1024  # 10 MB (R19)

# Accepted extensions and the format each one must contain.
EXTENSIONES = {
    ".jpg": "jpg",
    ".jpeg": "jpg",
    ".png": "png",
    ".heic": "heic",
    ".heif": "heic",
    ".pdf": "pdf",
}

# HEIC/HEIF files start with an "ftyp" box whose brand names the format.
MARCAS_HEIC = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}

MENSAJE_TIPO = (
    "Solo se aceptan fotos (JPG, PNG o HEIC) y archivos PDF. "
    "Si tu comprobante está en otro formato, toma una foto de la pantalla."
)


def formato_por_contenido(cabecera):
    """The format given by the first bytes of a file, or None if unknown."""
    if cabecera.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if cabecera.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if cabecera.startswith(b"%PDF-"):
        return "pdf"
    if cabecera[4:8] == b"ftyp" and cabecera[8:12] in MARCAS_HEIC:
        return "heic"
    return None


def validar_archivo_comprobante(archivo):
    """Raise ValidationError unless the file is a JPG, PNG, HEIC or PDF (R19).

    Also refuses empty files and files over TAMANO_MAXIMO.
    """
    if archivo.size == 0:
        raise ValidationError("El archivo está vacío.", code="vacio")
    if archivo.size > TAMANO_MAXIMO:
        raise ValidationError(
            "El archivo pesa más de 10 MB. Envía una foto o un PDF más ligero.",
            code="demasiado_grande",
        )

    nombre = archivo.name.lower()
    extension = nombre[nombre.rfind(".") :] if "." in nombre else ""
    esperado = EXTENSIONES.get(extension)

    archivo.seek(0)
    cabecera = archivo.read(16)
    archivo.seek(0)

    if esperado is None or formato_por_contenido(cabecera) != esperado:
        raise ValidationError(MENSAJE_TIPO, code="tipo_no_permitido")


def huella_de(archivo):
    """SHA-256 of the file content, read in chunks (base of CA11, task 1.6)."""
    sha = hashlib.sha256()
    archivo.seek(0)
    for bloque in archivo.chunks():
        sha.update(bloque)
    archivo.seek(0)
    return sha.hexdigest()
