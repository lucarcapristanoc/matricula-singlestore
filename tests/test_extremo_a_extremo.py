"""Simulación local (sin red): generador → validación → deduplicación → conciliación exacta."""

from datetime import datetime

from calidad.conciliacion import Conciliacion
from generador.generar_matricula import generar
from ingesta.bronze import leer_lineas
from transformaciones.validacion import validar_linea


def test_rechazos_coinciden_con_resumen_y_concilian(tmp_path):
    salida = tmp_path / "matricula.csv"
    resumen = generar(20000, 42, salida)
    fec_carga = datetime(2026, 12, 5)
    nom_archivo = "corrida/matricula.csv"

    rechazadas = 0
    candidatas: dict[str, tuple] = {}
    validas = 0
    for num_fila, contenido in leer_lineas(salida):
        v = validar_linea(contenido)
        if not v.es_valido:
            rechazadas += 1
            continue
        validas += 1
        orden = (-fec_carga.timestamp(), nom_archivo, num_fila)
        if v.cod_matricula not in candidatas or orden < candidatas[v.cod_matricula]:
            candidatas[v.cod_matricula] = orden

    assert rechazadas == resumen["lineas_invalidas_esperadas"]
    ganadoras = len(candidatas)
    conciliacion = Conciliacion(
        leidas=resumen["lineas_totales"], rechazadas=rechazadas, ganadoras=ganadoras,
        duplicadas_descartadas=validas - ganadoras, insertadas=ganadoras, actualizadas=0, sin_cambio=0,
    )
    assert conciliacion.es_exacta
    assert 0.03 <= conciliacion.tasa_rechazo <= 0.08
