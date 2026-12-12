"""Transformaciones SILVER por CLV_EJECUCION (SQL versionado ejecutado por Python, ADR 011)."""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from comun.identificadores import ResolutorCapas
from comun.sql import plantilla
from transformaciones.validacion import normalizar_mayusculas, validar_linea

RUTA_SEED = Path(__file__).resolve().parent / "seeds" / "lkp_carrera.csv"
TAMANIO_PAGINA = 20_000
TAMANIO_LOTE_TMP = 5_000

COLUMNAS_TMP = (
    "COD_MATRICULA", "COD_ESTUDIANTE", "COD_DNI", "NOM_NOMBRES", "NOM_APELLIDOS", "COD_SEXO",
    "FEC_NACIMIENTO", "NOM_FACULTAD", "NOM_CARRERA", "NUM_SEMESTRE", "COD_CICLO", "CNT_CREDITOS",
    "NUM_PROMEDIO", "COD_ESTADO", "FEC_MATRICULA", "MTO_PAGO", "NUM_EDAD", "COD_MOTIVO_RECHAZO",
    "DES_CONTENIDO", "NOM_ARCHIVO", "NUM_FILA", "CLV_EJECUCION", "FEC_CARGA",
)


@dataclass(frozen=True)
class ResultadoValidacion:
    leidas: int
    validas: int
    rechazos: dict[str, int]

    @property
    def rechazadas(self) -> int:
        return sum(self.rechazos.values())


@dataclass(frozen=True)
class ResultadoDepuracion:
    validas: int
    ganadoras: int
    insertadas: int
    actualizadas: int

    @property
    def sin_cambio(self) -> int:
        return self.ganadoras - self.insertadas - self.actualizadas

    @property
    def duplicadas_descartadas(self) -> int:
        return self.validas - self.ganadoras


def leer_seed(ruta: Path = RUTA_SEED) -> list[tuple[str, str]]:
    with ruta.open(encoding="utf-8", newline="") as archivo:
        filas = [
            (normalizar_mayusculas(f["nom_facultad"]), normalizar_mayusculas(f["nom_carrera"]))
            for f in csv.DictReader(archivo)
        ]
    carreras = [c for _, c in filas]
    if len(set(carreras)) != len(carreras):
        raise ValueError("lkp_carrera.csv tiene carreras duplicadas")
    return filas


def _recrear_temporal(cx: Any, r: ResolutorCapas, tabla: str, plantilla_ddl: str) -> str:
    """Crea la tabla TEMPORARY de sesión (ADR 015) y devuelve su nombre físico citado."""
    nombre = r.tabla("SILVER", tabla)
    with cx.cursor() as cur:
        cur.execute(f"DROP TEMPORARY TABLE IF EXISTS {nombre}")
        cur.execute(plantilla(plantilla_ddl, r))
    return nombre


def cargar_lkp_carrera(cx: Any, r: ResolutorCapas) -> int:
    """Seed en tabla TEMPORARY de sesión: vive mientras dure la conexión de datos (no es BRONZE)."""
    filas = leer_seed()
    tabla = _recrear_temporal(cx, r, "LKP_CARRERA", "lkp_carrera.sql")
    with cx.cursor() as cur:
        cur.executemany(f"INSERT INTO {tabla} (NOM_FACULTAD, NOM_CARRERA) VALUES (%s, %s)", filas)
    cx.commit()
    return len(filas)


def contar_estructura_sql(cx: Any, r: ResolutorCapas, clv: int) -> tuple[int, int]:
    """(líneas, estructuras inválidas) calculadas en el motor con SUBSTRING_INDEX/REPLACE."""
    with cx.cursor() as cur:
        cur.execute(plantilla("stg_matricula_conteo.sql", r), {"clv_ejecucion": clv})
        lineas, invalidas = cur.fetchone()
    return int(lineas or 0), int(invalidas or 0)


def _fila_tmp(nom_archivo: str, num_fila: int, contenido: str | None, fec_carga: datetime, clv: int) -> tuple:
    v = validar_linea(contenido)
    return (
        v.cod_matricula, v.cod_estudiante, v.cod_dni, v.nom_nombres, v.nom_apellidos, v.cod_sexo,
        v.fec_nacimiento, v.nom_facultad, v.nom_carrera, v.num_semestre, v.cod_ciclo, v.cnt_creditos,
        v.num_promedio, v.cod_estado, v.fec_matricula, v.mto_pago, v.num_edad, v.cod_motivo_rechazo,
        contenido, nom_archivo, num_fila, clv, fec_carga,
    )


def validar_ejecucion(cx: Any, r: ResolutorCapas, clv: int) -> ResultadoValidacion:
    """Carga en TMP_MATRICULA_VALIDADA (TEMPORARY de sesión, se recrea vacía) las líneas tipadas."""
    tmp = _recrear_temporal(cx, r, "TMP_MATRICULA_VALIDADA", "tmp_matricula_validada.sql")
    sql_pagina = plantilla("bronze_pagina.sql", r)
    sql_insert = (
        f"INSERT INTO {tmp} ({', '.join(COLUMNAS_TMP)}) VALUES ({', '.join(['%s'] * len(COLUMNAS_TMP))})"
    )
    cx.commit()

    rechazos: Counter[str] = Counter()
    leidas = 0
    ultimo_archivo, ultima_fila = "", 0
    pendientes: list[tuple] = []
    while True:
        with cx.cursor() as cur:
            cur.execute(sql_pagina, {"clv_ejecucion": clv, "nom_archivo": ultimo_archivo,
                                     "num_fila": ultima_fila, "limite": TAMANIO_PAGINA})
            pagina = cur.fetchall()
        if not pagina:
            break
        for nom_archivo, num_fila, contenido, fec_carga in pagina:
            fila = _fila_tmp(nom_archivo, int(num_fila), contenido, fec_carga, clv)
            leidas += 1
            if fila[17] is not None:
                rechazos[fila[17]] += 1
            pendientes.append(fila)
            if len(pendientes) >= TAMANIO_LOTE_TMP:
                with cx.cursor() as cur:
                    cur.executemany(sql_insert, pendientes)
                cx.commit()
                pendientes.clear()
        ultimo_archivo, ultima_fila = pagina[-1][0], int(pagina[-1][1])
    if pendientes:
        with cx.cursor() as cur:
            cur.executemany(sql_insert, pendientes)
        cx.commit()
    return ResultadoValidacion(leidas, leidas - sum(rechazos.values()), dict(rechazos))


def publicar_rechazos(cx: Any, r: ResolutorCapas, clv: int) -> int:
    with cx.cursor() as cur:
        cur.execute(plantilla("err_matricula.sql", r), {"clv_ejecucion": clv})
        cur.execute(f"SELECT COUNT(*) FROM {r.tabla('SILVER', 'ERR_MATRICULA')} WHERE CLV_EJECUCION = %s", (clv,))
        (total,) = cur.fetchone()
    cx.commit()
    return int(total)


def depurar(cx: Any, r: ResolutorCapas, clv: int) -> ResultadoDepuracion:
    """Clasifica y aplica el upsert de las ganadoras en una transacción."""
    tmp = r.tabla("SILVER", "TMP_MATRICULA_VALIDADA")
    parametros = {"clv_ejecucion": clv}
    try:
        with cx.cursor() as cur:
            cur.execute(
                f"SELECT COUNT(*) FROM {tmp} WHERE CLV_EJECUCION = %s AND COD_MOTIVO_RECHAZO IS NULL", (clv,)
            )
            (validas,) = cur.fetchone()
            cur.execute(plantilla("depurada_clasificacion.sql", r), parametros)
            ganadoras, insertadas, actualizadas = cur.fetchone()
            cur.execute(plantilla("depurada_upsert.sql", r), parametros)
        cx.commit()
    except Exception:
        cx.rollback()
        raise
    return ResultadoDepuracion(int(validas or 0), int(ganadoras or 0), int(insertadas or 0), int(actualizadas or 0))
