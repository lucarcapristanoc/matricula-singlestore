"""Pasos del pipeline, independientes de Dagster (los usan la CLI y los assets).

bronze_matricula → dbt_build (SQL equivalente: SILVER, GOLD, calidad bloqueante, publicación)
→ calidad_matricula (CTL_RECHAZO, CTL_CALIDAD, conciliación y estado final).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from calidad.conciliacion import Conciliacion, evaluar_tasa
from calidad.pruebas import ejecutar_pruebas, hay_fallos, pruebas_gold, pruebas_silver
from comun.conexion import conectar, usuario_actual
from comun.config import Configuracion, cargar_configuracion
from comun.constantes import ESTADO_EXITOSO, ESTADO_INICIADO
from comun.identificadores import ResolutorCapas
from control.registro import RegistroControl, ResultadoCalidad, ahora_utc
from ingesta.bronze import CargadorBronze
from transformaciones import gold, silver

LOG = logging.getLogger(__name__)
DIR_ARTEFACTOS = Path("artefactos")


class CalidadBloqueante(RuntimeError):
    """Una prueba de calidad o la conciliación falló: no se publica GOLD."""


@dataclass
class ContextoEjecucion:
    config: Configuracion
    r: ResolutorCapas
    cx: Any
    registro: RegistroControl
    cod_ejecucion: str
    clv: int
    usuario: str


@contextmanager
def abrir_ejecucion(cod_ejecucion: str, nueva: bool) -> Iterator[ContextoEjecucion]:
    """Abre conexiones de datos y de control. `nueva=True` crea la corrida en CTL_EJECUCION."""
    config = cargar_configuracion()
    r = config.resolutor
    cx_datos = conectar(config)
    cx_control = conectar(config)
    try:
        registro = RegistroControl(cx_control, r)
        if nueva:
            registro.asegurar_ejecucion_inicial()
            clv = registro.iniciar_ejecucion(cod_ejecucion)
        else:
            clv = _clv_existente(registro, cod_ejecucion)
        yield ContextoEjecucion(config, r, cx_datos, registro, cod_ejecucion, clv, usuario_actual(cx_datos))
    finally:
        cx_datos.close()
        cx_control.close()


def _clv_existente(registro: RegistroControl, cod_ejecucion: str) -> int:
    filas = registro._consultar(
        f"SELECT CLV_EJECUCION, COD_ESTADO FROM {registro._t('CTL_EJECUCION')} WHERE COD_EJECUCION = %s",
        (cod_ejecucion,),
    )
    if not filas:
        raise RuntimeError(f"No existe la corrida {cod_ejecucion}")
    clv, estado = filas[0]
    if estado != ESTADO_INICIADO:
        raise RuntimeError(f"La corrida {cod_ejecucion} está {estado}; no se continúa")
    return int(clv)


def _guardar_artefacto(cod_ejecucion: str, nombre: str, datos: dict) -> Path:
    destino = DIR_ARTEFACTOS / cod_ejecucion / nombre
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(datos, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return destino


# ---------------------------------------------------------------------------- BRONZE
def paso_bronze(ctx: ContextoEjecucion, ruta: Path, cod_proceso: str = "bronze_matricula") -> dict:
    with ctx.registro.paso(ctx.clv, cod_proceso, "BRONZE") as padre:
        with ctx.registro.paso(ctx.clv, "carga_lote", "BRONZE", bitacora=False) as lote:
            resultado = CargadorBronze(ctx.cx, ctx.r, ctx.usuario).cargar(ruta, ctx.cod_ejecucion, ctx.clv, ahora_utc())
            lote.filas = resultado.insertadas
            lote.detalle = {"existentes": resultado.existentes, "segundos": resultado.segundos}
        padre.filas = resultado.filas_bronze
        padre.detalle = {"nom_archivo": resultado.nom_archivo, "sha256": resultado.sha256,
                         "insertadas": resultado.insertadas, "existentes": resultado.existentes}
        ctx.registro.actualizar_conteos(ctx.clv, {"CNT_LEIDAS": resultado.filas_bronze})
    datos = asdict(resultado)
    _guardar_artefacto(ctx.cod_ejecucion, "bronze.json", datos)
    return datos


# ---------------------------------------------------------------------------- SILVER + GOLD
def paso_transformaciones(ctx: ContextoEjecucion) -> dict:
    reg, clv = ctx.registro, ctx.clv
    resultados: list[ResultadoCalidad] = []
    with reg.paso(clv, "dbt_build", "SILVER_GOLD") as padre:
        with reg.paso(clv, "lkp_carrera", "SILVER", bitacora=False) as p:
            p.filas = silver.cargar_lkp_carrera(ctx.cx, ctx.r)
        with reg.paso(clv, "stg_matricula", "SILVER", bitacora=False) as p:
            lineas_sql, estructura_sql = silver.contar_estructura_sql(ctx.cx, ctx.r, clv)
            p.filas = lineas_sql
            p.detalle = {"estructura_invalida_sql": estructura_sql}
        with reg.paso(clv, "tmp_matricula_validada", "SILVER", bitacora=False) as p:
            validacion = silver.validar_ejecucion(ctx.cx, ctx.r, clv)
            p.filas = validacion.leidas
            p.detalle = {"validas": validacion.validas, "rechazadas": validacion.rechazadas}
        resultados.append(ResultadoCalidad(
            "stg_matricula", "estructura_sql_igual_python",
            "PASS" if estructura_sql == validacion.rechazos.get("ESTRUCTURA_INVALIDA", 0) else "WARN",
            abs(estructura_sql - validacion.rechazos.get("ESTRUCTURA_INVALIDA", 0)),
        ))
        with reg.paso(clv, "stg_matricula_depurada", "SILVER", bitacora=False) as p:
            depuracion = silver.depurar(ctx.cx, ctx.r, clv)
            p.filas = depuracion.insertadas + depuracion.actualizadas
            p.detalle = asdict(depuracion) | {"sin_cambio": depuracion.sin_cambio}
        with reg.paso(clv, "err_matricula", "SILVER", bitacora=False) as p:
            rechazadas = silver.publicar_rechazos(ctx.cx, ctx.r, clv)
            p.filas = rechazadas

        resultados += ejecutar_pruebas(ctx.cx, ctx.r, pruebas_silver(), clv)

        fecha = ahora_utc()
        filas_gold: dict[str, int] = {}
        for modelo, tabla in gold.MODELOS_GOLD:
            with reg.paso(clv, modelo, "GOLD", bitacora=False) as p:
                filas_gold[modelo] = gold.construir_modelo(ctx.cx, ctx.r, modelo, tabla, ctx.usuario, fecha, clv)
                p.filas = filas_gold[modelo]
        resultados += ejecutar_pruebas(ctx.cx, ctx.r, pruebas_gold(), clv)

        conciliacion = Conciliacion(
            leidas=lineas_sql,
            rechazadas=rechazadas,
            ganadoras=depuracion.ganadoras,
            duplicadas_descartadas=depuracion.duplicadas_descartadas,
            insertadas=depuracion.insertadas,
            actualizadas=depuracion.actualizadas,
            sin_cambio=depuracion.sin_cambio,
        )
        resultados.append(ResultadoCalidad(
            "ctl_ejecucion", "conciliacion(leidas = rechazadas + ganadoras + duplicadas)",
            "PASS" if conciliacion.es_exacta else "FAIL", abs(conciliacion.leidas - conciliacion.conciliadas),
        ))
        reg.registrar_calidad(clv, resultados)
        if hay_fallos(resultados):
            fallos = [f"{r.nom_modelo}:{r.nom_regla}" for r in resultados if r.cod_resultado == "FAIL"]
            raise CalidadBloqueante("Publicación bloqueada por calidad: " + "; ".join(fallos)[:3000])

        gold.publicar(ctx.cx, ctx.r)
        reg.actualizar_conteos(clv, {
            "CNT_INSERTADAS": conciliacion.insertadas,
            "CNT_ACTUALIZADAS": conciliacion.actualizadas,
            "CNT_RECHAZADAS": conciliacion.rechazadas,
            "CNT_CONCILIADAS": conciliacion.conciliadas,
        })
        padre.filas = filas_gold.get("fact_matricula")
        padre.detalle = {"conciliacion": conciliacion.como_dict(), "publicado": True}

    datos = {"conciliacion": conciliacion.como_dict(), "rechazos": validacion.rechazos, "filas_gold": filas_gold,
             "calidad": [asdict(r) for r in resultados]}
    _guardar_artefacto(ctx.cod_ejecucion, "transformacion.json", datos)
    return datos


# ---------------------------------------------------------------------------- CALIDAD
def _resumen_generador(ruta: Path | None) -> dict:
    if ruta is None:
        return {}
    resumen = ruta.parent / "_resumen.json"
    return json.loads(resumen.read_text(encoding="utf-8")) if resumen.exists() else {}


def paso_calidad(ctx: ContextoEjecucion, transformacion: dict, ruta: Path | None = None) -> dict:
    reg, clv, r = ctx.registro, ctx.clv, ctx.r
    with reg.paso(clv, "calidad_matricula", "CONTROL") as p:
        with ctx.cx.cursor() as cur:
            cur.execute(
                f"SELECT COD_MOTIVO_RECHAZO, COUNT(*) FROM {r.tabla('SILVER', 'ERR_MATRICULA')} "
                "WHERE CLV_EJECUCION = %s GROUP BY COD_MOTIVO_RECHAZO", (clv,))
            rechazos = {m: int(c) for m, c in cur.fetchall()}
            cur.execute(f"SELECT COUNT(*) FROM {r.tabla('BRONZE', 'STG_MATRICULA_CRUDA')} WHERE CLV_EJECUCION = %s",
                        (clv,))
            (leidas,) = cur.fetchone()
            cur.execute(
                f"SELECT COUNT(*), COUNT(DISTINCT COD_MATRICULA) FROM {r.tabla('SILVER', 'TMP_MATRICULA_VALIDADA')} "
                "WHERE CLV_EJECUCION = %s AND COD_MOTIVO_RECHAZO IS NULL", (clv,))
            validas, ganadoras = cur.fetchone()
        ctx.cx.commit()
        previa = transformacion["conciliacion"]
        conciliacion = Conciliacion(
            leidas=int(leidas), rechazadas=sum(rechazos.values()), ganadoras=int(ganadoras),
            duplicadas_descartadas=int(validas) - int(ganadoras), insertadas=previa["insertadas"],
            actualizadas=previa["actualizadas"], sin_cambio=previa["sin_cambio"],
        )
        reg.registrar_rechazos(clv, rechazos)
        resultados = [
            ResultadoCalidad("ctl_ejecucion", "conciliacion_final", "PASS" if conciliacion.es_exacta else "FAIL",
                             abs(conciliacion.leidas - conciliacion.conciliadas)),
            ResultadoCalidad("ctl_ejecucion", "tasa_rechazo_corrida <= 0.10", evaluar_tasa(conciliacion.tasa_rechazo),
                             conciliacion.rechazadas),
        ]
        resumen = _resumen_generador(ruta)
        if resumen:
            esperadas = resumen.get("lineas_invalidas_esperadas")
            resultados.append(ResultadoCalidad(
                "generador", "rechazos_igual_resumen", "PASS" if esperadas == conciliacion.rechazadas else "WARN",
                abs((esperadas or 0) - conciliacion.rechazadas)))
            resultados.append(ResultadoCalidad(
                "generador", "lineas_igual_resumen", "PASS" if resumen.get("lineas_totales") == conciliacion.leidas
                else "WARN", abs((resumen.get("lineas_totales") or 0) - conciliacion.leidas)))
        reg.registrar_calidad(clv, resultados)
        reg.actualizar_conteos(clv, {"CNT_LEIDAS": conciliacion.leidas, "CNT_RECHAZADAS": conciliacion.rechazadas,
                                     "CNT_CONCILIADAS": conciliacion.conciliadas})
        p.filas = conciliacion.rechazadas
        p.detalle = conciliacion.como_dict()
        if hay_fallos(resultados):
            raise CalidadBloqueante("Conciliación o tasa de rechazo fuera de contrato")
    reg.finalizar_ejecucion(clv, ESTADO_EXITOSO)
    datos = {"conciliacion": conciliacion.como_dict(), "rechazos": rechazos,
             "calidad": [asdict(x) for x in resultados]}
    _guardar_artefacto(ctx.cod_ejecucion, "calidad.json", datos)
    return datos
