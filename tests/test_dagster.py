import pytest

dg = pytest.importorskip("dagster")


def test_definiciones_validas():
    from orquestacion.definiciones import defs

    repo = defs.get_repository_def()
    job = repo.get_job("pipeline_matricula")
    assert {n.name for n in job.graph.node_defs} >= {"bronze_matricula", "dbt_build", "calidad_matricula"}
    programacion = repo.get_schedule_def("programacion_semanal")
    assert programacion.cron_schedule == "0 7 * * 1"
    assert programacion.execution_timezone == "America/Lima"
    assert programacion.default_status == dg.DefaultScheduleStatus.RUNNING
    assert repo.get_sensor_def("sensor_archivo_nuevo").default_status == dg.DefaultSensorStatus.STOPPED
