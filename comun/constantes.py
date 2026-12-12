"""Constantes del contrato funcional (ver diccionario_datos.md y DATA_QUALITY.md).

No modificar sin actualizar la documentación: el grano, los 16 campos y los 12 motivos de
rechazo son parte del contrato.
"""

from __future__ import annotations

from datetime import date

COD_PIPELINE = "matricula_medallion"
SEPARADOR = ";"
SEMILLA_DEFECTO = 42
TAMANIO_LOTE = 1000
UMBRAL_TASA_RECHAZO = 0.10

# Encabezado del sistema fuente (contrato externo), en orden.
CAMPOS_ORIGEN: tuple[str, ...] = (
    "ID_MATRICULA",
    "COD_ESTUDIANTE",
    "DNI",
    "NOMBRES",
    "APELLIDOS",
    "SEXO",
    "FECHA_NACIMIENTO",
    "FACULTAD",
    "CARRERA",
    "SEMESTRE",
    "CICLO",
    "CREDITOS",
    "PROMEDIO",
    "ESTADO",
    "FECHA_MATRICULA",
    "MONTO_PAGO",
)

# Nombres estándar FISI-UNMSM equivalentes (mismo orden).
CAMPOS_ESTANDAR: tuple[str, ...] = (
    "COD_MATRICULA",
    "COD_ESTUDIANTE",
    "COD_DNI",
    "NOM_NOMBRES",
    "NOM_APELLIDOS",
    "COD_SEXO",
    "FEC_NACIMIENTO",
    "NOM_FACULTAD",
    "NOM_CARRERA",
    "NUM_SEMESTRE",
    "COD_CICLO",
    "CNT_CREDITOS",
    "NUM_PROMEDIO",
    "COD_ESTADO",
    "FEC_MATRICULA",
    "MTO_PAGO",
)

NUM_CAMPOS = len(CAMPOS_ORIGEN)
assert NUM_CAMPOS == 16  # noqa: S101 - invariante del contrato

# Motivos de rechazo en orden de evaluación (solo se reporta el primero incumplido).
MOTIVOS_RECHAZO: tuple[str, ...] = (
    "ESTRUCTURA_INVALIDA",
    "ID_NULO",
    "DNI_INVALIDO",
    "FECHA_NAC_INVALIDA",
    "FECHA_MAT_INVALIDA",
    "SEXO_INVALIDO",
    "ESTADO_INVALIDO",
    "SEMESTRE_INVALIDO",
    "CREDITOS_INVALIDOS",
    "PROMEDIO_INVALIDO",
    "MONTO_INVALIDO",
    "EDAD_INVALIDA",
)
assert len(MOTIVOS_RECHAZO) == 12  # noqa: S101 - invariante del contrato

ESTADOS_VALIDOS: tuple[str, ...] = ("MATRICULADO", "RETIRADO", "EGRESADO")
SEXOS_VALIDOS: tuple[str, ...] = ("M", "F")

SEMESTRE_MIN, SEMESTRE_MAX = 1, 12
CREDITOS_MIN, CREDITOS_MAX = 0, 30
PROMEDIO_MIN, PROMEDIO_MAX = 0, 20
EDAD_MIN, EDAD_MAX = 15, 70

CLAVE_DESCONOCIDA = -1
TEXTO_DESCONOCIDO = "DESCONOCIDO"
FECHA_DESCONOCIDA = date(1000, 1, 1)
CLV_EJECUCION_INICIAL = 0
COD_EJECUCION_INICIAL = "INICIAL"

# Estados de ejecución y de paso.
ESTADO_INICIADO = "INICIADO"
ESTADO_EXITOSO = "EXITOSO"
ESTADO_FALLIDO = "FALLIDO"
ESTADO_OMITIDO = "OMITIDO"

# Tipos de fila de CONTROL.CTL_EVENTO (ADR 015).
TIPO_EJECUCION = "EJECUCION"
TIPO_PASO = "PASO"
TIPO_BITACORA = "BITACORA"
TIPO_CALIDAD = "CALIDAD"
TIPO_RECHAZO = "RECHAZO"
TIPO_MIGRACION = "MIGRACION"

# Catálogo de pasos (antes CONTROL.CTL_PROCESO; ADR 015 lo mueve a código para ahorrar una tabla).
# COD_PROCESO: (CLV_PROCESO, COD_CAPA, COD_HERRAMIENTA, NUM_ORDEN, padre, previo, descripción).
# 10 pasos del job de Dagster + carga_cli. COD_HERRAMIENTA según ADR 011.
PROCESOS: dict[str, tuple[int, str, str, int, str | None, str | None, str]] = {
    "bronze_matricula": (10, "BRONZE", "DAGSTER", 1, None, None, "Asset Dagster: carga del CSV en BRONZE"),
    "carga_lote": (11, "BRONZE", "SINGLESTORE", 2, "bronze_matricula", None,
                   "INSERT parametrizado por lotes de 1000 filas en STG_MATRICULA_CRUDA"),
    "dbt_build": (20, "SILVER", "DAGSTER", 3, None, "bronze_matricula",
                  "Asset Dagster: transformaciones SILVER y GOLD (SQL equivalente a dbt build)"),
    "lkp_carrera": (21, "SILVER", "PYTHON", 4, "dbt_build", None, "Seed del catálogo de carreras (temporal)"),
    "stg_matricula": (22, "SILVER", "SQL", 5, "dbt_build", None, "Separación de los 16 campos de la línea cruda"),
    "tmp_matricula_validada": (23, "SILVER", "PYTHON", 6, "dbt_build", "stg_matricula",
                               "Tipado y motivo de rechazo por línea (temporal)"),
    "stg_matricula_depurada": (24, "SILVER", "SQL", 7, "dbt_build", "tmp_matricula_validada",
                               "Upsert deduplicado por COD_MATRICULA"),
    "err_matricula": (25, "SILVER", "SQL", 8, "dbt_build", "tmp_matricula_validada",
                      "Rechazos por identidad de línea"),
    "fact_matricula": (29, "GOLD", "SQL", 9, "dbt_build", "stg_matricula_depurada",
                       "Hecho ancho con atributos de carrera, estudiante y tiempo"),
    "calidad_matricula": (40, "CONTROL", "DAGSTER", 10, None, "dbt_build",
                          "Asset Dagster: calidad, rechazos y conciliación"),
    "carga_cli": (50, "BRONZE", "PYTHON", 1, None, None, "Carga manual: python -m ingesta.cargar_bronze"),
}
