import re
from typing import Final

# El backend guarda solo la abreviatura; el frontend decide cómo mostrarla.
PROGRAM_CODES: Final = frozenset(
    {
        "DGE11",
        "LAM01",
        "LAP05",
        "LCB16",
        "LCE04",
        "LE03",
        "LGDM17",
        "LI06",
        "LM14",
        "LN07",
        "LO13",
        "MAU15",
        "MGE10",
        "MPEM08",
        "MSP09",
        "T1",
    }
)

RFID_MAX_LENGTH: Final = 64
_WHITESPACE: Final = re.compile(r"\s+")


def normalize_rfid(value: str) -> str:
    """Normaliza la credencial antes de guardarla o buscarla.

    Los ceros a la izquierda son relleno, no parte de la credencial: ``00012``
    y ``12`` representan la misma credencial numérica. Se conserva un ``0``
    cuando la entrada es solo ceros.
    """
    normalized = _WHITESPACE.sub("", value).upper()
    if normalized.isdigit():
        normalized = normalized.lstrip("0") or "0"
    if not normalized or len(normalized) > RFID_MAX_LENGTH:
        raise ValueError("La credencial RFID no es válida")
    return normalized


def mask_rfid(value: str | None) -> str | None:
    """Expone solo los últimos 4 caracteres; nunca devuelve la credencial completa."""
    if not value:
        return None
    if len(value) <= 4:
        return "*" * len(value)
    return f"{'*' * (len(value) - 4)}{value[-4:]}"
