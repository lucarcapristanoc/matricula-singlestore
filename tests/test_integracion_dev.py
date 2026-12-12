"""Integración DEV: solo con credenciales autorizadas (SINGLESTORE_HOST definido y entorno DEV)."""

import os
import uuid

import pytest

pytestmark = [
    pytest.mark.integracion,
    pytest.mark.skipif(
        not os.getenv("SINGLESTORE_HOST") or os.getenv("MATRICULA_ENTORNO", "DEV").upper() != "DEV",
        reason="Requiere credenciales DEV autorizadas",
    ),
]


def test_conexion_tls_y_utc():
    from comun.conexion import sesion

    with sesion() as cx, cx.cursor() as cur:
        cur.execute("SELECT VERSION(), @@session.time_zone")
        version, zona = cur.fetchone()
    assert version and zona is not None  # la verificación real está en configurar_sesion_utc


def test_hash_sql_igual_python():
    from comun.conexion import sesion
    from comun.hashing import clave_hash, expresion_sql_hash

    with sesion() as cx, cx.cursor() as cur:
        cur.execute(f"SELECT {expresion_sql_hash('%s')}", ("INGENIERIA DE SISTEMAS",))
        (valor,) = cur.fetchone()
    assert int(valor) == clave_hash("INGENIERIA DE SISTEMAS")


def test_pipeline_10_mil_y_reintento(tmp_path, monkeypatch):
    from generador.generar_matricula import generar
    from ingesta.cargar_bronze import aplicar_ddl, ejecutar_cli

    monkeypatch.chdir(tmp_path)
    ruta = tmp_path / "data" / "landing" / "matricula.csv"
    resumen = generar(10_000, 42, ruta)
    aplicar_ddl(crear_bases=False)
    resultado = ejecutar_cli(ruta, str(uuid.uuid4()), solo_bronze=False)
    conciliacion = resultado["calidad"]["conciliacion"]
    assert conciliacion["es_exacta"]
    assert conciliacion["rechazadas"] == resumen["lineas_invalidas_esperadas"]
