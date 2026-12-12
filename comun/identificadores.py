"""Allowlist de identificadores SQL y resolución de capas lógicas a bases físicas.

Los valores de datos SIEMPRE viajan como parámetros (%s). Los identificadores (bases y
tablas) no pueden parametrizarse en MySQL/SingleStore, por lo que solo se interpolan si
pertenecen a esta allowlist. Las capas lógicas BRONZE/SILVER/GOLD/CONTROL se resuelven a
`{PREFIJO}_{ENTORNO}_{CAPA}` (por ejemplo `MATRICULA_DEV_SILVER`).
"""

from __future__ import annotations

import re

CAPAS: tuple[str, ...] = ("BRONZE", "SILVER", "GOLD", "CONTROL")
ENTORNOS: tuple[str, ...] = ("DEV", "PROD")

SUFIJO_NUEVA = "_NVO"
SUFIJO_ANTERIOR = "_ANT"

TABLAS: dict[str, tuple[str, ...]] = {
    "BRONZE": ("STG_MATRICULA_CRUDA",),
    "SILVER": (
        "STG_MATRICULA",
        "TMP_MATRICULA_VALIDADA",
        "STG_MATRICULA_DEPURADA",
        "ERR_MATRICULA",
        "LKP_CARRERA",
    ),
    "GOLD": (
        "DIM_CARRERA",
        "DIM_ESTUDIANTE",
        "DIM_TIEMPO",
        "FACT_MATRICULA",
        "AGG_RESUMEN_CARRERA",
        "AGG_RESUMEN_SEMESTRE",
        "AGG_MATRICULA_DIARIA",
    ),
    "CONTROL": (
        "CTL_EJECUCION",
        "CTL_PROCESO",
        "CTL_EJECUCION_PROCESO",
        "AUD_BITACORA",
        "CTL_CALIDAD",
        "CTL_RECHAZO",
        "CTL_MIGRACION",
        "VIW_RESUMEN_EJECUCION",
        "VIW_SECUENCIA_EJECUCION",
    ),
}

# Tablas GOLD que se construyen en una copia `_NVO` y se publican por renombrado.
TABLAS_GOLD_PUBLICABLES: tuple[str, ...] = TABLAS["GOLD"]

_PATRON_PREFIJO = re.compile(r"^[A-Z][A-Z0-9]{0,19}$")
_MAX_TABLA = 25


class IdentificadorNoPermitido(ValueError):
    """Se intentó usar un identificador fuera de la allowlist."""


def validar_prefijo(prefijo: str) -> str:
    valor = prefijo.strip().upper()
    if not _PATRON_PREFIJO.match(valor):
        raise IdentificadorNoPermitido(f"Prefijo de base no permitido: {prefijo!r}")
    return valor


def validar_entorno(entorno: str) -> str:
    valor = entorno.strip().upper()
    if valor not in ENTORNOS:
        raise IdentificadorNoPermitido(f"Entorno no permitido: {entorno!r}")
    return valor


def nombre_base(prefijo: str, entorno: str, capa: str) -> str:
    capa_n = capa.strip().upper()
    if capa_n not in CAPAS:
        raise IdentificadorNoPermitido(f"Capa no permitida: {capa!r}")
    return f"{validar_prefijo(prefijo)}_{validar_entorno(entorno)}_{capa_n}"


def validar_tabla(capa: str, tabla: str) -> str:
    """Devuelve la tabla en mayúsculas si está permitida en la capa (admite sufijos de publicación)."""
    capa_n = capa.strip().upper()
    tabla_n = tabla.strip().upper()
    permitidas = TABLAS.get(capa_n)
    if permitidas is None:
        raise IdentificadorNoPermitido(f"Capa no permitida: {capa!r}")
    base = tabla_n
    if capa_n == "GOLD":
        for sufijo in (SUFIJO_NUEVA, SUFIJO_ANTERIOR):
            if tabla_n.endswith(sufijo):
                base = tabla_n[: -len(sufijo)]
                break
    if base not in permitidas or len(tabla_n) > _MAX_TABLA:
        raise IdentificadorNoPermitido(f"Tabla no permitida: {capa}.{tabla}")
    return tabla_n


def citar(identificador: str) -> str:
    """Cita con backticks un identificador ya validado."""
    if "`" in identificador:
        raise IdentificadorNoPermitido(f"Identificador inválido: {identificador!r}")
    return f"`{identificador}`"


class ResolutorCapas:
    """Traduce referencias lógicas `{{CAPA}}` y `{{CAPA.TABLA}}` a nombres físicos citados."""

    _PATRON = re.compile(r"\{\{\s*([A-Z]+)(?:\.([A-Z0-9_]+))?\s*\}\}")

    def __init__(self, prefijo: str, entorno: str) -> None:
        self.prefijo = validar_prefijo(prefijo)
        self.entorno = validar_entorno(entorno)

    def base(self, capa: str) -> str:
        return nombre_base(self.prefijo, self.entorno, capa)

    def tabla(self, capa: str, tabla: str) -> str:
        return f"{citar(self.base(capa))}.{citar(validar_tabla(capa, tabla))}"

    def renderizar(self, sql: str) -> str:
        def reemplazo(m: re.Match[str]) -> str:
            capa, tabla = m.group(1), m.group(2)
            if tabla is None:
                return citar(self.base(capa))
            return self.tabla(capa, tabla)

        resultado = self._PATRON.sub(reemplazo, sql)
        if "{{" in resultado or "}}" in resultado:
            raise IdentificadorNoPermitido("Plantilla SQL con referencias sin resolver")
        return resultado
