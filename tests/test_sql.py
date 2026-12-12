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


def test_catalogo_de_pasos_en_codigo():
    from comun.constantes import PROCESOS

    assert len(PROCESOS) == 11
    claves = [v[0] for v in PROCESOS.values()]
    assert len(set(claves)) == len(claves)
    for padre_previo in (v[4:6] for v in PROCESOS.values()):
        assert all(p is None or p in PROCESOS for p in padre_previo)
    assert "carga_lote" in PROCESOS and "copy_into" not in PROCESOS


def test_modelo_de_5_tablas_persistentes():
    """ADR 015: el DDL crea exactamente las 5 tablas persistentes, sin vistas ni rowstore/reference."""
    from comun.identificadores import TABLAS_PERSISTENTES

    creadas = []
    textos = [leer_sql(DIR_SQL / "000_registro_migraciones.sql")]
    textos += [m.texto for m in listar_migraciones() if m.version != 1]
    for texto in textos:
        codigo = "\n".join(x.split("--")[0] for x in texto.splitlines())
        assert not re.search(r"\b(CREATE\s+VIEW|ROWSTORE|REFERENCE|UNIQUE\s+KEY)\b", codigo)
        creadas += re.findall(r"CREATE TABLE IF NOT EXISTS \{\{(\w+)\.(\w+)\}\}", codigo)
    esperadas = {(capa, tabla) for capa, tablas in TABLAS_PERSISTENTES.items() for tabla in tablas}
    assert len(creadas) == 5 and set(creadas) == esperadas


def test_temporales_son_temporary():
    for nombre in ("tmp_matricula_validada.sql", "lkp_carrera.sql"):
        assert "CREATE TEMPORARY TABLE" in leer_sql(DIR_TRANSFORMACIONES / nombre)


def test_pruebas_de_calidad_renderizan():
    for prueba in pruebas_silver() + pruebas_gold():
        assert "{{" not in R.renderizar(prueba.sql)
