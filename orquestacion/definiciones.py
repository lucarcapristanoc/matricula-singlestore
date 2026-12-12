"""Definiciones Dagster: bronze_matricula → dbt_build → calidad_matricula.

    dagster dev -m orquestacion.definiciones

El COD_EJECUCION es el run_id de Dagster y se comparte entre los tres assets. `dbt_build`
conserva el nombre del contrato aunque ejecuta el SQL versionado equivalente (ADR 011).
Concurrencia: tag `matricula/concurrencia` limitado a 1 en `orquestacion/dagster.yaml`, más
el bloqueo en CONTROL (`RegistroControl.verificar_sin_concurrencia`).
"""

from pathlib import Path

import dagster as dg

from orquestacion.pipeline import abrir_ejecucion, paso_bronze, paso_calidad, paso_transformaciones

DIR_LANDING = Path("data/landing")
TAG_CONCURRENCIA = {"matricula/concurrencia": "pipeline_matricula"}


class ConfigBronze(dg.Config):
    archivo: str = str(DIR_LANDING / "matricula.csv")
    generar_si_falta: bool = False
    filas: int = 1_000_000
    semilla: int = 42


@dg.asset(name="bronze_matricula", group_name="matricula", description="Carga append-only del CSV en BRONZE")
def bronze_matricula(context: dg.AssetExecutionContext, config: ConfigBronze) -> dict:
    ruta = Path(config.archivo)
    if not ruta.exists():
        if not config.generar_si_falta:
            raise dg.Failure(f"No existe {ruta}")
        from generador.generar_matricula import generar

        context.log.info("Generando %s registros con semilla %s", config.filas, config.semilla)
        generar(config.filas, config.semilla, ruta)
    with abrir_ejecucion(context.run_id, nueva=True) as ctx:
        resultado = paso_bronze(ctx, ruta)
    context.add_output_metadata({"filas_bronze": resultado["filas_bronze"], "sha256": resultado["sha256"]})
    return {"archivo": str(ruta), **resultado}


@dg.asset(name="dbt_build", group_name="matricula",
          description="SILVER y GOLD con SQL versionado; pruebas bloqueantes y publicación")
def dbt_build(context: dg.AssetExecutionContext, bronze_matricula: dict) -> dict:
    with abrir_ejecucion(context.run_id, nueva=False) as ctx:
        resultado = paso_transformaciones(ctx)
    context.add_output_metadata({"conciliacion_exacta": resultado["conciliacion"]["es_exacta"]})
    return {"archivo": bronze_matricula["archivo"], **resultado}


@dg.asset(name="calidad_matricula", group_name="matricula",
          description="CTL_CALIDAD, CTL_RECHAZO y conciliación en CTL_EJECUCION")
def calidad_matricula(context: dg.AssetExecutionContext, dbt_build: dict) -> dict:
    with abrir_ejecucion(context.run_id, nueva=False) as ctx:
        resultado = paso_calidad(ctx, dbt_build, Path(dbt_build["archivo"]))
    context.add_output_metadata({"tasa_rechazo": resultado["conciliacion"]["tasa_rechazo"]})
    return resultado


pipeline_matricula = dg.define_asset_job(
    name="pipeline_matricula",
    selection=[bronze_matricula, dbt_build, calidad_matricula],
    tags=TAG_CONCURRENCIA,
)

programacion_semanal = dg.ScheduleDefinition(
    name="programacion_semanal",
    job=pipeline_matricula,
    cron_schedule="0 7 * * 1",
    execution_timezone="America/Lima",
    default_status=dg.DefaultScheduleStatus.RUNNING,
)


@dg.sensor(name="sensor_archivo_nuevo", job=pipeline_matricula, minimum_interval_seconds=300,
           default_status=dg.DefaultSensorStatus.STOPPED)
def sensor_archivo_nuevo(context: dg.SensorEvaluationContext):
    archivos = sorted(DIR_LANDING.glob("*.csv"), key=lambda p: p.stat().st_mtime)
    if not archivos:
        return dg.SkipReason("Sin CSV en data/landing")
    ultimo = archivos[-1]
    estado = ultimo.stat()
    clave = f"{ultimo.name}:{int(estado.st_mtime)}:{estado.st_size}"
    if context.cursor == clave:
        return dg.SkipReason("Sin archivos nuevos")
    context.update_cursor(clave)
    return dg.RunRequest(
        run_key=clave,
        run_config={"ops": {"bronze_matricula": {"config": {"archivo": str(ultimo)}}}},
    )


defs = dg.Definitions(
    assets=[bronze_matricula, dbt_build, calidad_matricula],
    jobs=[pipeline_matricula],
    schedules=[programacion_semanal],
    sensors=[sensor_archivo_nuevo],
)
