"""Construcción de GOLD en una copia `_NVO`, validación y publicación por renombrado (ADR 013, 015).

GOLD es un único hecho ancho (FACT_MATRICULA) reconstruido completo desde SILVER acumulado. La
tabla publicada no se toca hasta que la calidad pasa; si falla, queda la `_NVO` para diagnóstico
y GOLD sigue mostrando la última versión publicada. Con una sola tabla, la publicación es un
renombrado por tabla (sin ventana inconsistente entre tablas). Requiere que LKP_CARRERA
(temporal de sesión) esté cargada en la misma conexión.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from comun.constantes import COD_PIPELINE
from comun.identificadores import SUFIJO_ANTERIOR, SUFIJO_NUEVA, TABLAS_GOLD_PUBLICABLES, ResolutorCapas
from comun.sql import DIR_TRANSFORMACIONES, dividir_sentencias, leer_sql

MODELOS_GOLD: tuple[tuple[str, str], ...] = (("fact_matricula", "FACT_MATRICULA"),)


def _ejecutar(cx: Any, sql: str, parametros: dict | None = None) -> None:
    with cx.cursor() as cur:
        cur.execute(sql, parametros)


def preparar_copia(cx: Any, r: ResolutorCapas, tabla: str) -> None:
    nueva = r.tabla("GOLD", tabla + SUFIJO_NUEVA)
    _ejecutar(cx, f"DROP TABLE IF EXISTS {nueva}")
    _ejecutar(cx, f"CREATE TABLE {nueva} LIKE {r.tabla('GOLD', tabla)}")


def contar(cx: Any, r: ResolutorCapas, tabla: str) -> int:
    with cx.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM {r.tabla('GOLD', tabla)}")
        return int(cur.fetchone()[0])


def construir_modelo(
    cx: Any, r: ResolutorCapas, modelo: str, tabla: str, usuario: str, fecha: datetime, clv: int
) -> int:
    """Construye `<tabla>_NVO` y devuelve su número de filas."""
    preparar_copia(cx, r, tabla)
    parametros = {"usuario": usuario, "fecha": fecha, "pipeline": COD_PIPELINE, "clv_ejecucion": clv}
    texto = leer_sql(DIR_TRANSFORMACIONES / "gold" / f"{modelo}.sql")
    for sentencia in dividir_sentencias(texto):
        _ejecutar(cx, r.renderizar(sentencia.sql), parametros)
    cx.commit()
    return contar(cx, r, tabla + SUFIJO_NUEVA)


def publicar(cx: Any, r: ResolutorCapas) -> None:
    """Sustituye cada tabla publicada por su `_NVO` (renombrado)."""
    for tabla in TABLAS_GOLD_PUBLICABLES:
        actual = r.tabla("GOLD", tabla)
        nueva = r.tabla("GOLD", tabla + SUFIJO_NUEVA)
        anterior = r.tabla("GOLD", tabla + SUFIJO_ANTERIOR)
        _ejecutar(cx, f"DROP TABLE IF EXISTS {anterior}")
        _ejecutar(cx, f"ALTER TABLE {actual} RENAME TO {anterior}")
        _ejecutar(cx, f"ALTER TABLE {nueva} RENAME TO {actual}")
        _ejecutar(cx, f"DROP TABLE {anterior}")
    cx.commit()
