"""Lectura, renderizado y división de archivos SQL versionados."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from comun.identificadores import ResolutorCapas

RAIZ = Path(__file__).resolve().parents[1]
DIR_SQL = RAIZ / "sql"
DIR_MIGRACIONES = DIR_SQL / "migraciones"
DIR_TRANSFORMACIONES = RAIZ / "transformaciones" / "sql"

_FIN_SENTENCIA = re.compile(r";\s*$")
_MARCA_OPCIONAL = "-- opcional"


@dataclass(frozen=True)
class Sentencia:
    sql: str
    opcional: bool = False


def dividir_sentencias(texto: str) -> list[Sentencia]:
    """Divide por `;` al final de línea. Un comentario `-- opcional` marca la siguiente sentencia.

    Convención del repositorio: ningún literal de texto termina una línea con `;`.
    """
    sentencias: list[Sentencia] = []
    actual: list[str] = []
    opcional = False
    for linea in texto.splitlines():
        limpia = linea.strip()
        if not actual and limpia.lower() == _MARCA_OPCIONAL:
            opcional = True
            continue
        if not actual and (not limpia or limpia.startswith("--")):
            continue
        actual.append(linea)
        if _FIN_SENTENCIA.search(linea) and not limpia.startswith("--"):
            cuerpo = "\n".join(actual).rstrip()
            sentencias.append(Sentencia(cuerpo[: cuerpo.rfind(";")].rstrip(), opcional))
            actual, opcional = [], False
    if any(linea.strip() and not linea.strip().startswith("--") for linea in actual):
        sentencias.append(Sentencia("\n".join(actual).strip(), opcional))
    return sentencias


def leer_sql(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


def plantilla(nombre: str, resolutor: ResolutorCapas) -> str:
    """Renderiza una plantilla de transformaciones/sql (una sola sentencia)."""
    return resolutor.renderizar(leer_sql(DIR_TRANSFORMACIONES / nombre)).strip().rstrip(";")
