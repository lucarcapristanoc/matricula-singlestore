"""Clave sustituta determinista.

SHA-256 sobre UTF-8 del valor normalizado (NFC, sin espacios en los extremos); los primeros
15 dígitos hexadecimales se convierten a entero positivo (< 2**60, cabe en BIGINT firmado).
La clave -1 queda reservada para el miembro desconocido y nunca se produce.

Equivalente SQL (sobre valores ya normalizados en SILVER, ASCII y en NFC):
    CAST(CONV(SUBSTRING(SHA2(TRIM(valor), 256), 1, 15), 16, 10) AS SIGNED)
"""

from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Iterable

DIGITOS_HEX = 15


def normalizar_clave(valor: str) -> str:
    return unicodedata.normalize("NFC", valor).strip()


def clave_hash(valor: str) -> int:
    digest = hashlib.sha256(normalizar_clave(valor).encode("utf-8")).hexdigest()
    return int(digest[:DIGITOS_HEX], 16)


def expresion_sql_hash(columna: str) -> str:
    """Expresión SQL equivalente a `clave_hash` (la columna debe venir de la allowlist)."""
    return f"CAST(CONV(SUBSTRING(SHA2(TRIM({columna}), 256), 1, {DIGITOS_HEX}), 16, 10) AS SIGNED)"


def detectar_colisiones(valores: Iterable[str]) -> dict[int, set[str]]:
    vistos: dict[int, set[str]] = {}
    for valor in valores:
        vistos.setdefault(clave_hash(valor), set()).add(normalizar_clave(valor))
    return {clave: grupo for clave, grupo in vistos.items() if len(grupo) > 1}
