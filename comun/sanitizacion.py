"""Sanitización de mensajes de error antes de registrarlos (sin secretos ni datos personales)."""

from __future__ import annotations

import re

LONGITUD_MAXIMA = 4000

_PATRONES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(password|passwd|pwd|contrase[nñ]a|secret|token|api[_-]?key)\s*[=:]\s*\S+"), r"\1=***"),
    (re.compile(r"(?i)(mysql|singlestore)://[^\s@]+@"), r"\1://***@"),
    (re.compile(r"\b\d{8}\b"), "********"),  # posibles DNI
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "***@***"),
)


def sanitizar(mensaje: object, longitud: int = LONGITUD_MAXIMA) -> str:
    texto = str(mensaje)
    for patron, reemplazo in _PATRONES:
        texto = patron.sub(reemplazo, texto)
    return texto[:longitud]
