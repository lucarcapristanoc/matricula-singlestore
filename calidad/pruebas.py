"""Pruebas de calidad como código (equivalentes a los tests dbt de la especificación).

Cada prueba es una consulta que devuelve el número de filas que incumplen la regla. Las
pruebas GOLD se ejecutan sobre las copias `_NVO` antes de publicar: cualquier FAIL bloquea
la publicación. Los resultados se registran en CONTROL.CTL_CALIDAD.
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
    def t(tabla: str) -> str:
        return "{{GOLD." + tabla + SUFIJO_NUEVA + "}}"

    dc, de, dt, f = t("DIM_CARRERA"), t("DIM_ESTUDIANTE"), t("DIM_TIEMPO"), t("FACT_MATRICULA")
    arc, ars, amd = t("AGG_RESUMEN_CARRERA"), t("AGG_RESUMEN_SEMESTRE"), t("AGG_MATRICULA_DIARIA")
    pruebas: list[Prueba] = []
    for modelo, tabla, pk in (
        ("dim_carrera", dc, "CLV_CARRERA"),
        ("dim_estudiante", de, "CLV_ESTUDIANTE"),
        ("dim_tiempo", dt, "CLV_TIEMPO"),
        ("fact_matricula", f, "COD_MATRICULA"),
        ("agg_resumen_carrera", arc, "CLV_CARRERA"),
        ("agg_matricula_diaria", amd, "CLV_TIEMPO"),
    ):
        pruebas.append(Prueba(modelo, f"unique({pk.lower()})", _unico(tabla, pk)))
        pruebas.append(Prueba(modelo, f"not_null({pk.lower()})", _no_nulo(tabla, pk)))
    pruebas += [
        Prueba("agg_resumen_semestre", "unique_combination_of_columns(cod_ciclo, num_semestre)",
               _unico(ars, "COD_CICLO, NUM_SEMESTRE")),
        Prueba("dim_carrera", "unique(nom_carrera)", _unico(dc, "NOM_CARRERA")),
        Prueba("dim_estudiante", "unique(cod_estudiante)", _unico(de, "COD_ESTUDIANTE")),
        Prueba("fact_matricula", "relationships(clv_estudiante, dim_estudiante)",
               _relacion(f, "CLV_ESTUDIANTE", de, "CLV_ESTUDIANTE")),
        Prueba("fact_matricula", "relationships(clv_carrera, dim_carrera)",
               _relacion(f, "CLV_CARRERA", dc, "CLV_CARRERA")),
        Prueba("fact_matricula", "relationships(clv_tiempo, dim_tiempo)", _relacion(f, "CLV_TIEMPO", dt, "CLV_TIEMPO")),
        Prueba("agg_resumen_carrera", "relationships(clv_carrera, dim_carrera)",
               _relacion(arc, "CLV_CARRERA", dc, "CLV_CARRERA")),
        Prueba("agg_matricula_diaria", "relationships(clv_tiempo, dim_tiempo)",
               _relacion(amd, "CLV_TIEMPO", dt, "CLV_TIEMPO")),
        Prueba("dim_tiempo", "accepted_values(ind_fin_semana, ['0','1'])",
               f"SELECT COUNT(*) FROM {dt} WHERE IND_FIN_SEMANA NOT IN ('0', '1')"),
        Prueba("fact_matricula", "rows_equal(stg_matricula_depurada)",
               f"SELECT ABS((SELECT COUNT(*) FROM {f}) - "
               "(SELECT COUNT(*) FROM {{SILVER.STG_MATRICULA_DEPURADA}}))"),
    ]
    for modelo, tabla in (("agg_resumen_carrera", arc), ("agg_resumen_semestre", ars), ("agg_matricula_diaria", amd)):
        pruebas.append(Prueba(modelo, "sum_equal(cnt_matriculas, fact)",
                              _suma_igual(tabla, "CNT_MATRICULAS", "COUNT(*)", f)))
        pruebas.append(Prueba(modelo, "sum_equal(mto_ingresos, fact)",
                              _suma_igual(tabla, "MTO_INGRESOS", "SUM(MTO_PAGO)", f)))
    for modelo, tabla, pk in (("dim_carrera", dc, "CLV_CARRERA"), ("dim_estudiante", de, "CLV_ESTUDIANTE"),
                              ("dim_tiempo", dt, "CLV_TIEMPO")):
        pruebas.append(Prueba(modelo, "miembro_desconocido(-1)",
                              f"SELECT CASE WHEN COUNT(*) = 1 THEN 0 ELSE 1 END FROM {tabla} WHERE {pk} = -1"))
    for modelo, tabla in (("dim_carrera", dc), ("dim_estudiante", de), ("dim_tiempo", dt), ("fact_matricula", f),
                          ("agg_resumen_carrera", arc), ("agg_resumen_semestre", ars), ("agg_matricula_diaria", amd)):
        pruebas.append(Prueba(modelo, "not_null(clv_ejecucion)", _no_nulo(tabla, "CLV_EJECUCION")))
    pruebas.append(Prueba("fact_matricula", "claves_desconocidas(-1)",
                          f"SELECT COUNT(*) FROM {f} WHERE CLV_ESTUDIANTE = -1 OR CLV_CARRERA = -1 OR CLV_TIEMPO = -1",
                          severidad="warn"))
    return pruebas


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
