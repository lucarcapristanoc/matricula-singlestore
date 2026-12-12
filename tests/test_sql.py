"""SQL versionado: división, renderizado, checksum y reglas del repositorio."""

import re

from calidad.pruebas import pruebas_gold, pruebas_silver
from comun.identificadores import ResolutorCapas
from comun.sql import DIR_SQL, DIR_TRANSFORMACIONES, dividir_sentencias, leer_sql
from ingesta.migraciones import listar_migraciones

R = ResolutorCapas("MATRICULA", "DEV")


def _todos_los_sql():
    return sorted(DIR_SQL.rglob("*.sql")) + sorted(DIR_TRANSFORMACIONES.rglob("*.sql"))


def test_migraciones_numeradas_y_checksum_estable():
    migraciones = listar_migraciones()
    assert [m.version for m in migraciones] == sorted(m.version for m in migraciones)
    assert all(len(m.checksum) == 64 for m in migraciones)


def test_todas_las_plantillas_se_renderizan():
    for ruta in _todos_los_sql():
        for sentencia in dividir_sentencias(leer_sql(ruta)):
            sql = R.renderizar(sentencia.sql)
            assert "{{" not in sql and sql.strip()


def test_sin_truncate_ni_sintaxis_snowflake():
    prohibido = re.compile(r"\b(TRUNCATE|QUALIFY|VARIANT|COPY\s+INTO|TIMESTAMP_NTZ|CREATE\s+STAGE)\b", re.I)
    for ruta in _todos_los_sql():
        codigo = "\n".join(x for x in leer_sql(ruta).splitlines() if not x.strip().startswith("--"))
        assert not prohibido.search(codigo), ruta.name


def test_sql_en_mayusculas():
    palabras = re.compile(r"\b(select|from|where|insert|create|table|join|group by)\b")
    for ruta in _todos_los_sql():
        codigo = "\n".join(x.split("--")[0] for x in leer_sql(ruta).splitlines())
        codigo = re.sub(r"'[^']*'", "", codigo)
        assert not palabras.search(codigo), ruta.name


def test_division_respeta_opcional_y_literales():
    texto = "-- opcional\nCREATE VIEW X AS SELECT REPLACE(A, ';', '') FROM T;\nSELECT 2;\n"
    sentencias = dividir_sentencias(texto)
    assert [s.opcional for s in sentencias] == [True, False]
    assert "';'" in sentencias[0].sql


def test_catalogo_de_17_pasos():
    texto = leer_sql(DIR_SQL / "migraciones" / "002_ddl_control.sql")
    filas = re.findall(r"^\s*\((\d+), '([a-z_]+)'", texto, re.M)
    assert len(filas) == 17
    codigos = {c for _, c in filas}
    assert "carga_lote" in codigos and "copy_into" not in codigos


def test_pruebas_de_calidad_renderizan():
    for prueba in pruebas_silver() + pruebas_gold():
        assert "{{" not in R.renderizar(prueba.sql)
