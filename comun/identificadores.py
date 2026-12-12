"""Allowlist de identificadores SQL y resolución de capas lógicas a bases físicas.

Los valores de datos SIEMPRE viajan como parámetros (%s). Los identificadores (bases y
tablas) no pueden parametrizarse en MySQL/SingleStore, por lo que solo se interpolan si
pertenecen a esta allowlist. Las capas lógicas BRONZE/SILVER/GOLD/CONTROL se resuelven a
`{PREFIJO}_{ENTORNO}_{CAPA}` (por ejemplo `MATRICULA_DEV_SILVER`).

Topologías (ADR 015):
- BASES (por defecto): una base por capa, `MATRICULA_DEV_SILVER`.`ERR_MATRICULA`.
- BASE_UNICA (tier compartido de Helios, una sola base): las capas viven como prefijo de tabla
  dentro de la base asignada, `db_x`.`MATRICULA_DEV_SILVER__ERR_MATRICULA`.
"""

from __future__ import annotations

import re

CAPAS: tuple[str, ...] = ("BRONZE", "SILVER", "GOLD", "CONTROL")
ENTORNOS: tuple[str, ...] = ("DEV", "PROD")

SUFIJO_NUEVA = "_NVO"
SUFIJO_ANTERIOR = "_ANT"

# Modelo de 5 tablas persistentes (ADR 015): cabe en el plan Free de Helios (10 objetos por base,
# vistas incluidas) dejando espacio para la copia `_NVO`/`_ANT` durante la publicación de GOLD.
TABLAS_PERSISTENTES: dict[str, tuple[str, ...]] = {
    "BRONZE": ("STG_MATRICULA_CRUDA",),
    "SILVER": ("STG_MATRICULA_DEPURADA", "ERR_MATRICULA"),
    "GOLD": ("FACT_MATRICULA",),
    "CONTROL": ("CTL_EVENTO",),
}

# Tablas TEMPORARY de sesión (no cuentan en el límite de objetos; desaparecen al cerrar la conexión).
TABLAS_TEMPORALES: dict[str, tuple[str, ...]] = {
    "SILVER": ("TMP_MATRICULA_VALIDADA", "LKP_CARRERA"),
}

TABLAS: dict[str, tuple[str, ...]] = {
    capa: persistentes + TABLAS_TEMPORALES.get(capa, ()) for capa, persistentes in TABLAS_PERSISTENTES.items()
}

# Tablas GOLD que se construyen en una copia `_NVO` y se publican por renombrado.
TABLAS_GOLD_PUBLICABLES: tuple[str, ...] = TABLAS["GOLD"]

_PATRON_PREFIJO = re.compile(r"^[A-Z][A-Z0-9]{0,19}$")
_PATRON_BASE_UNICA = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_MAX_TABLA = 25
_MAX_IDENTIFICADOR = 64  # límite de SingleStore para nombres de tabla
SEPARADOR_CAPA = "__"
TOPOLOGIAS: tuple[str, ...] = ("BASES", "BASE_UNICA")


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


def validar_topologia(topologia: str) -> str:
    valor = topologia.strip().upper()
    if valor not in TOPOLOGIAS:
        raise IdentificadorNoPermitido(f"Topología no permitida: {topologia!r}")
    return valor


def validar_base_unica(base: str) -> str:
    """La base asignada por Helios se usa tal cual (distingue mayúsculas), solo si es un identificador simple."""
    valor = base.strip()
    if not _PATRON_BASE_UNICA.match(valor):
        raise IdentificadorNoPermitido(f"Base única no permitida: {base!r}")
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

    def __init__(self, prefijo: str, entorno: str, base_unica: str | None = None) -> None:
        self.prefijo = validar_prefijo(prefijo)
        self.entorno = validar_entorno(entorno)
        self.base_unica = validar_base_unica(base_unica) if base_unica else None

    @property
    def topologia(self) -> str:
        return "BASE_UNICA" if self.base_unica else "BASES"

    def base(self, capa: str) -> str:
        nombre = nombre_base(self.prefijo, self.entorno, capa)  # valida la capa en ambas topologías
        return self.base_unica or nombre

    def nombre_tabla(self, capa: str, tabla: str) -> str:
        """Nombre físico de la tabla (sin base ni comillas)."""
        logica = validar_tabla(capa, tabla)
        if not self.base_unica:
            return logica
        fisica = f"{nombre_base(self.prefijo, self.entorno, capa)}{SEPARADOR_CAPA}{logica}"
        if len(fisica) > _MAX_IDENTIFICADOR:
            raise IdentificadorNoPermitido(f"Nombre físico excede {_MAX_IDENTIFICADOR} caracteres: {fisica}")
        return fisica

    def tabla(self, capa: str, tabla: str) -> str:
        return f"{citar(self.base(capa))}.{citar(self.nombre_tabla(capa, tabla))}"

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
