# ADR 011 — SQL versionado ejecutado por Python en lugar de dbt (por ahora)

Estado: aceptada como alternativa; dbt sigue siendo el objetivo condicionado.

## Contexto
La especificación pide dbt solo si un adaptador comunitario compatible con SingleStore/MySQL supera
parse, seed, build, tests, contratos e incremental. No hay credenciales DEV para comprobarlo.

## Decisión
- Las transformaciones viven en `transformaciones/sql/*.sql` (plantillas con `{{CAPA.TABLA}}` y
  parámetros `%(nombre)s`) y se ejecutan desde `transformaciones/silver.py` y `gold.py`.
- La validación de tipos y reglas se hace en Python (`transformaciones/validacion.py`): fechas con
  `strptime` + roundtrip, números con regex + `Decimal`. Así se evitan las conversiones permisivas de
  MySQL (fechas imposibles, desbordes) y la lógica es testeable sin red.
- Los tests dbt de la especificación están en `calidad/pruebas.py` con los mismos nombres
  (`unique`, `accepted_values`, `relationships`, `assert_tasa_rechazo_menor_10`, …) y se registran en
  `CTL_CALIDAD`. Artefactos JSON en `artefactos/<COD_EJECUCION>/`.
- El asset y el paso conservan el nombre `dbt_build`; `COD_HERRAMIENTA` refleja la herramienta real
  (`SQL`, `PYTHON`, `SINGLESTORE`).

## Para migrar a dbt
Probar el adaptador en DEV; si pasa, portar cada plantilla a `models/` con `columnas_auditoria`,
fijar versiones en `pyproject.toml` y cambiar `COD_HERRAMIENTA` a `DBT` con una migración nueva.
