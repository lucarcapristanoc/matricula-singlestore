"""Generador: reproducibilidad byte a byte, contrato de columnas y resumen."""

import hashlib
import json

from comun.constantes import CAMPOS_ORIGEN
from generador.generar_matricula import cargar_catalogo, generar


def _sha(ruta):
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def test_reproducible_byte_a_byte(tmp_path):
    a = generar(3000, 42, tmp_path / "a" / "m.csv")
    b = generar(3000, 42, tmp_path / "b" / "m.csv")
    assert _sha(tmp_path / "a" / "m.csv") == _sha(tmp_path / "b" / "m.csv") == a["sha256"] == b["sha256"]
    c = generar(3000, 7, tmp_path / "c" / "m.csv")
    assert c["sha256"] != a["sha256"]


def test_encabezado_utf8_y_saltos_unix(tmp_path):
    salida = tmp_path / "m.csv"
    generar(500, 42, salida)
    datos = salida.read_bytes()
    assert b"\r\n" not in datos
    assert datos.decode("utf-8").split("\n")[0] == ";".join(CAMPOS_ORIGEN)


def test_resumen_consistente(tmp_path):
    salida = tmp_path / "m.csv"
    resumen = generar(20000, 42, salida)
    lineas = salida.read_text(encoding="utf-8").split("\n")[1:-1]
    assert len(lineas) == resumen["lineas_totales"]
    assert resumen["lineas_totales"] == 20000 + resumen["duplicados_esperados"] + resumen["lineas_vacias"]
    assert sum(1 for linea in lineas if linea == "") == resumen["lineas_vacias"]
    assert resumen["registros_mutados"] == sum(resumen["mutaciones"].values())
    assert len(resumen["mutaciones"]) <= 11
    assert 0.03 <= resumen["tasa_rechazo_esperada"] <= 0.08
    en_disco = json.loads((tmp_path / "_resumen.json").read_text(encoding="utf-8"))
    assert en_disco["lineas_invalidas_esperadas"] == resumen["lineas_invalidas_esperadas"]


def test_catalogo_desde_seed():
    catalogo = cargar_catalogo()
    carreras = [c for _, c in catalogo]
    assert len(carreras) == len(set(carreras))
    assert all(c == c.upper() and c.isascii() for c in carreras)
