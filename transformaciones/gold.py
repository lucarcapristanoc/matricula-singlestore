"""Construcción de GOLD en copias `_NVO`, validación y publicación por renombrado (ADR 013).

GOLD se reconstruye completo desde SILVER acumulado. Las tablas publicadas no se tocan hasta
que la calidad pasa; si falla, quedan las `_NVO` para diagnóstico y GOLD sigue mostrando la
última versión publicada. No hay atomicidad entre tablas: durante el renombrado la corrida
está INICIADA y el dashboard muestra "mantenimiento".
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from comun.constantes import COD_PIPELINE
from comun.identificadores import SUFIJO_ANTERIOR, SUFIJO_NUEVA, TABLAS_GOLD_PUBLICABLES, ResolutorCapas
from comun.sql import DIR_TRANSFORMACIONES, dividir_sentencias, leer_sql
from transformaciones.calendario import generar_calendario

# Orden de construcción (dependencias: dimensiones → hecho → agregados).
MODELOS_GOLD: tuple[tuple[str, str], ...] = (
    ("dim_carrera", "DIM_CARRERA"),
    ("dim_estudiante", "DIM_ESTUDIANTE"),
    ("dim_tiempo", "DIM_TIEMPO"),
    ("fact_matricula", "FACT_MATRICULA"),
    ("agg_resumen_carrera", "AGG_RESUMEN_CARRERA"),
    ("agg_resumen_semestre", "AGG_RESUMEN_SEMESTRE"),
    ("agg_matricula_diaria", "AGG_MATRICULA_DIARIA"),
)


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


def _construir_dim_tiempo(cx: Any, r: ResolutorCapas, auditoria: tuple) -> None:
    tabla = r.tabla("GOLD", "DIM_TIEMPO" + SUFIJO_NUEVA)
    sql = (
        f"INSERT INTO {tabla} (CLV_TIEMPO, FEC_CALENDARIO, ANN_CALENDARIO, MES_CALENDARIO, SEM_CALENDARIO, "
        "NUM_TRIMESTRE, NOM_MES, NUM_DIA, NUM_DIA_SEMANA, NOM_DIA, IND_FIN_SEMANA, COD_USU_MODIF, FEC_MODIF, "
        "FEC_CARGA, COD_PIPELINE, CLV_EJECUCION) VALUES (" + ", ".join(["%s"] * 16) + ")"
    )
    filas = [fila.como_tupla() + auditoria for fila in generar_calendario()]
    with cx.cursor() as cur:
        for inicio in range(0, len(filas), 2000):
            cur.executemany(sql, filas[inicio : inicio + 2000])


def construir_modelo(cx: Any, r: ResolutorCapas, modelo: str, tabla: str, usuario: str,
                     fecha: datetime, clv: int) -> int:
    """Construye `<tabla>_NVO` y devuelve su número de filas."""
    preparar_copia(cx, r, tabla)
    if modelo == "dim_tiempo":
        _construir_dim_tiempo(cx, r, (usuario, fecha, fecha, COD_PIPELINE, clv))
    else:
        parametros = {"usuario": usuario, "fecha": fecha, "pipeline": COD_PIPELINE, "clv_ejecucion": clv}
        texto = leer_sql(DIR_TRANSFORMACIONES / "gold" / f"{modelo}.sql")
        for sentencia in dividir_sentencias(texto):
            _ejecutar(cx, r.renderizar(sentencia.sql), parametros)
    cx.commit()
    return contar(cx, r, tabla + SUFIJO_NUEVA)


def publicar(cx: Any, r: ResolutorCapas) -> None:
    """Sustituye cada tabla publicada por su `_NVO` (renombrado; no atómico entre tablas)."""
    for tabla in TABLAS_GOLD_PUBLICABLES:
        actual = r.tabla("GOLD", tabla)
        nueva = r.tabla("GOLD", tabla + SUFIJO_NUEVA)
        anterior = r.tabla("GOLD", tabla + SUFIJO_ANTERIOR)
        _ejecutar(cx, f"DROP TABLE IF EXISTS {anterior}")
        _ejecutar(cx, f"ALTER TABLE {actual} RENAME TO {anterior}")
        _ejecutar(cx, f"ALTER TABLE {nueva} RENAME TO {actual}")
        _ejecutar(cx, f"DROP TABLE {anterior}")
    cx.commit()
