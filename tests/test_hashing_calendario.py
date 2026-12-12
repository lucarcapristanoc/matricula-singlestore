import hashlib
from datetime import date

from comun.hashing import clave_hash, detectar_colisiones, expresion_sql_hash
from generador.generar_matricula import cargar_catalogo
from transformaciones.calendario import clave_tiempo, fila_tiempo, generar_calendario


def test_hash_determinista_positivo_y_cabe_en_bigint():
    valor = "INGENIERIA DE SISTEMAS"
    esperado = int(hashlib.sha256(valor.encode()).hexdigest()[:15], 16)
    assert clave_hash(valor) == clave_hash(f"  {valor} ") == esperado
    assert 0 <= esperado < 2**60 < 2**63 - 1


def test_sin_colisiones_en_catalogo():
    assert detectar_colisiones(c for _, c in cargar_catalogo()) == {}


def test_expresion_sql():
    assert expresion_sql_hash("NOM_CARRERA") == (
        "CAST(CONV(SUBSTRING(SHA2(TRIM(NOM_CARRERA), 256), 1, 15), 16, 10) AS SIGNED)"
    )


def test_calendario():
    filas = list(generar_calendario())
    assert filas[0].clv_tiempo == -1 and filas[0].fec_calendario == date(1000, 1, 1)
    assert len(filas) == 1 + (date(2035, 12, 31) - date(2000, 1, 1)).days + 1
    assert len({f.clv_tiempo for f in filas}) == len(filas)
    sabado = fila_tiempo(date(2026, 12, 5))
    assert sabado.ind_fin_semana == "1" and sabado.nom_dia == "SABADO" and sabado.num_dia_semana == 6
    assert fila_tiempo(date(2026, 9, 1)).nom_mes == "SETIEMBRE"
    assert fila_tiempo(date(2027, 1, 1)).sem_calendario == 53  # semana ISO
    assert clave_tiempo(date(2026, 3, 31)) == 20260331
