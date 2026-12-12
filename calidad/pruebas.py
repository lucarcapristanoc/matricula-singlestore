"""Pruebas de calidad como código (equivalentes a los tests dbt de la especificación).

Cada prueba es una consulta que devuelve el número de filas que incumplen la regla. Las
pruebas GOLD se ejecutan sobre la copia `FACT_MATRICULA_NVO` antes de publicar: cualquier FAIL
bloquea la publicación. Los resultados se registran en CONTROL.CTL_EVENTO (COD_TIPO = 'CALIDAD').
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from comun.constantes import (
    CREDITOS_MAX,
    CREDITOS_MIN,
    ESTADOS_VALIDOS,
    MOTIVOS_RECHAZO,
    PROMEDIO_MAX,
    PROMEDIO_MIN,
    SEMESTRE_MAX,
    SEMESTRE_MIN,
    SEXOS_VALIDOS,
    UMBRAL_TASA_RECHAZO,
)
from comun.identificadores import SUFIJO_NUEVA, ResolutorCapas
from control.registro import ResultadoCalidad


@dataclass(frozen=True)
class Prueba:
    nom_modelo: str
    nom_regla: str
    sql: str  # plantilla con {{CAPA.TABLA}} y parámetros %(clv_ejecucion)s
    severidad: str = "error"  # error -> FAIL; warn -> WARN


def _lista(valores: Sequence[str]) -> str:
    # Literales constantes del contrato (no entrada externa).
    return ", ".join(f"'{v}'" for v in valores)


def _unico(tabla: str, columnas: str) -> str:
    return f"SELECT COUNT(*) FROM (SELECT {columnas} FROM {tabla} GROUP BY {columnas} HAVING COUNT(*) > 1) X"


def _no_nulo(tabla: str, columna: str) -> str:
    return f"SELECT COUNT(*) FROM {tabla} WHERE {columna} IS NULL"


def _relacion(origen: str, columna: str, destino: str, columna_destino: str) -> str:
    return (
        f"SELECT COUNT(*) FROM {origen} O LEFT JOIN {destino} D ON D.{columna_destino} = O.{columna} "
        f"WHERE O.{columna} IS NOT NULL AND D.{columna_destino} IS NULL"
    )


def _suma_igual(agregado: str, columna_agg: str, expresion_fact: str, fact: str) -> str:
    return (
        f"SELECT CASE WHEN (SELECT COALESCE(SUM({columna_agg}), 0) FROM {agregado}) = "
        f"(SELECT COALESCE({expresion_fact}, 0) FROM {fact}) THEN 0 ELSE 1 END"
    )


def pruebas_silver() -> list[Prueba]:
    dep = "{{SILVER.STG_MATRICULA_DEPURADA}}"
    tmp = "{{SILVER.TMP_MATRICULA_VALIDADA}}"
    err = "{{SILVER.ERR_MATRICULA}}"
    m = "stg_matricula_depurada"
    return [
        Prueba(m, "unique(cod_matricula)", _unico(dep, "COD_MATRICULA")),
        Prueba(m, "not_null(cod_matricula)", _no_nulo(dep, "COD_MATRICULA")),
        Prueba(m, "accepted_values(cod_sexo)",
               f"SELECT COUNT(*) FROM {dep} WHERE COD_SEXO NOT IN ({_lista(SEXOS_VALIDOS)})"),
        Prueba(m, "accepted_values(cod_estado)",
               f"SELECT COUNT(*) FROM {dep} WHERE COD_ESTADO NOT IN ({_lista(ESTADOS_VALIDOS)})"),
        Prueba(m, f"accepted_range(num_promedio, {PROMEDIO_MIN}, {PROMEDIO_MAX})",
               f"SELECT COUNT(*) FROM {dep} WHERE NUM_PROMEDIO < {PROMEDIO_MIN} OR NUM_PROMEDIO > {PROMEDIO_MAX}"),
        Prueba(m, f"accepted_range(cnt_creditos, {CREDITOS_MIN}, {CREDITOS_MAX})",
               f"SELECT COUNT(*) FROM {dep} WHERE CNT_CREDITOS < {CREDITOS_MIN} OR CNT_CREDITOS > {CREDITOS_MAX}"),
        Prueba(m, f"accepted_range(num_semestre, {SEMESTRE_MIN}, {SEMESTRE_MAX})",
               f"SELECT COUNT(*) FROM {dep} WHERE NUM_SEMESTRE < {SEMESTRE_MIN} OR NUM_SEMESTRE > {SEMESTRE_MAX}"),
        Prueba(m, "accepted_range(mto_pago, min_value=0)", f"SELECT COUNT(*) FROM {dep} WHERE MTO_PAGO < 0"),
        Prueba(m, "relationships(nom_carrera, lkp_carrera.nom_carrera)",
               _relacion(dep, "NOM_CARRERA", "{{SILVER.LKP_CARRERA}}", "NOM_CARRERA")),
        Prueba("tmp_matricula_validada", "accepted_values(cod_motivo_rechazo)",
               f"SELECT COUNT(*) FROM {tmp} WHERE CLV_EJECUCION = %(clv_ejecucion)s "
               f"AND COD_MOTIVO_RECHAZO NOT IN ({_lista(MOTIVOS_RECHAZO)})"),
        Prueba("err_matricula", "not_null(cod_motivo_rechazo)", _no_nulo(err, "COD_MOTIVO_RECHAZO")),
        Prueba("tmp_matricula_validada", "assert_tasa_rechazo_menor_10",
               f"SELECT CASE WHEN COUNT(*) > 0 AND SUM(CASE WHEN COD_MOTIVO_RECHAZO IS NOT NULL THEN 1 ELSE 0 END) "
               f"> {UMBRAL_TASA_RECHAZO} * COUNT(*) "
               f"THEN SUM(CASE WHEN COD_MOTIVO_RECHAZO IS NOT NULL THEN 1 ELSE 0 END) ELSE 0 END "
               f"FROM {tmp} WHERE CLV_EJECUCION = %(clv_ejecucion)s"),
    ]


def pruebas_gold() -> list[Prueba]:
    """Pruebas sobre la copia `FACT_MATRICULA_NVO` antes de publicar (hecho ancho, ADR 015).

    Sustituyen a las de dimensiones y agregados: las dimensiones son atributos degenerados del
    hecho, así que se comprueba que cada clave tenga un único atributo (dimensión consistente).
    """
    f = "{{GOLD.FACT_MATRICULA" + SUFIJO_NUEVA + "}}"
    m = "fact_matricula"

    def _clave_con_un_atributo(clave: str, atributos: str) -> str:
        # La clave -1 (desconocido) agrupa valores distintos a propósito: se excluye.
        return (
            f"SELECT COUNT(*) FROM (SELECT {clave} FROM {f} WHERE {clave} <> -1 GROUP BY {clave} "
            f"HAVING COUNT(DISTINCT {atributos}) > 1) X"
        )

    return [
        Prueba(m, "unique(cod_matricula)", _unico(f, "COD_MATRICULA")),
        Prueba(m, "not_null(cod_matricula)", _no_nulo(f, "COD_MATRICULA")),
        Prueba(m, "rows_equal(stg_matricula_depurada)",
               f"SELECT ABS((SELECT COUNT(*) FROM {f}) - "
               "(SELECT COUNT(*) FROM {{SILVER.STG_MATRICULA_DEPURADA}}))"),
        Prueba(m, "sum_equal(mto_pago, stg_matricula_depurada)",
               f"SELECT CASE WHEN (SELECT COALESCE(SUM(MTO_PAGO), 0) FROM {f}) = "
               "(SELECT COALESCE(SUM(MTO_PAGO), 0) FROM {{SILVER.STG_MATRICULA_DEPURADA}}) THEN 0 ELSE 1 END"),
        Prueba(m, "dimension_consistente(clv_carrera -> nom_carrera, nom_facultad)",
               _clave_con_un_atributo("CLV_CARRERA", "NOM_CARRERA, NOM_FACULTAD")),
        Prueba(m, "dimension_consistente(clv_estudiante -> cod_estudiante)",
               _clave_con_un_atributo("CLV_ESTUDIANTE", "COD_ESTUDIANTE")),
        Prueba(m, "dimension_consistente(clv_tiempo -> fec_matricula)",
               _clave_con_un_atributo("CLV_TIEMPO", "FEC_MATRICULA")),
        Prueba(m, "accepted_values(ind_fin_semana, ['0','1'])",
               f"SELECT COUNT(*) FROM {f} WHERE IND_FIN_SEMANA NOT IN ('0', '1')"),
        Prueba(m, "not_null(clv_ejecucion)", _no_nulo(f, "CLV_EJECUCION")),
        Prueba(m, "claves_desconocidas(-1)",
               f"SELECT COUNT(*) FROM {f} WHERE CLV_ESTUDIANTE = -1 OR CLV_CARRERA = -1 OR CLV_TIEMPO = -1",
               severidad="warn"),
    ]


def ejecutar_pruebas(cx: Any, r: ResolutorCapas, pruebas: Sequence[Prueba], clv: int) -> list[ResultadoCalidad]:
    resultados = []
    with cx.cursor() as cur:
        for prueba in pruebas:
            sql = r.renderizar(prueba.sql)
            if "%(clv_ejecucion)s" in sql:
                cur.execute(sql, {"clv_ejecucion": clv})
            else:
                cur.execute(sql)
            fallidas = int(cur.fetchone()[0] or 0)
            codigo = "PASS" if fallidas == 0 else ("WARN" if prueba.severidad == "warn" else "FAIL")
            resultados.append(ResultadoCalidad(prueba.nom_modelo, prueba.nom_regla, codigo, fallidas))
    return resultados


def hay_fallos(resultados: Sequence[ResultadoCalidad]) -> bool:
    return any(r.cod_resultado == "FAIL" for r in resultados)
