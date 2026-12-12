"""Reglas de SILVER: 12 motivos, orden de evaluación y fixtures de DATA_QUALITY.md."""

from datetime import date
from decimal import Decimal

import pytest

from comun.constantes import MOTIVOS_RECHAZO
from transformaciones.validacion import (
    contar_campos,
    dividir_campos,
    edad_cumplida,
    parsear_fecha,
    validar_linea,
)

BASE = [
    "MAT00000001", "20260000001", "01234567", "JUAN CARLOS", "QUISPE FLORES", "M", "15/07/2003",
    "FACULTAD DE MEDICINA", "MEDICINA HUMANA", "3", "2026-I", "20", "15.50", "MATRICULADO",
    "10/02/2026", "1250.00",
]


def linea(**cambios: str) -> str:
    indices = {"id": 0, "dni": 2, "nom": 3, "ape": 4, "sexo": 5, "fnac": 6, "car": 8, "sem": 9,
               "cred": 11, "prom": 12, "estado": 13, "fmat": 14, "monto": 15}
    campos = list(BASE)
    for clave, valor in cambios.items():
        campos[indices[clave]] = valor
    return ";".join(campos)


def test_linea_limpia_es_valida_y_tipada():
    v = validar_linea(linea())
    assert v.es_valido
    assert v.cod_dni == "01234567"  # DNI con cero inicial se conserva como texto
    assert v.fec_nacimiento == date(2003, 7, 15)
    assert v.num_promedio == Decimal("15.50")
    assert v.mto_pago == Decimal("1250.00")
    assert v.num_edad == 22
    assert v.nom_nombres == "Juan Carlos"


@pytest.mark.parametrize(
    ("contenido", "motivo"),
    [
        ("", "ESTRUCTURA_INVALIDA"),  # línea vacía
        (None, "ESTRUCTURA_INVALIDA"),
        (";".join(BASE[:15]), "ESTRUCTURA_INVALIDA"),  # truncada a 15 campos
        (linea(id=""), "ID_NULO"),
        (linea(dni=""), "DNI_INVALIDO"),
        (linea(dni="1234567"), "DNI_INVALIDO"),
        (linea(dni="12AB5678"), "DNI_INVALIDO"),
        (linea(fnac="31/02/2003"), "FECHA_NAC_INVALIDA"),  # fecha imposible
        (linea(fnac="03-07-2002"), "FECHA_NAC_INVALIDA"),
        (linea(fnac=""), "FECHA_NAC_INVALIDA"),
        (linea(fmat="32/03/2026"), "FECHA_MAT_INVALIDA"),
        (linea(sexo="X"), "SEXO_INVALIDO"),
        (linea(sexo=""), "SEXO_INVALIDO"),
        (linea(estado="M"), "ESTADO_INVALIDO"),
        (linea(estado="Activo"), "ESTADO_INVALIDO"),
        (linea(estado="??"), "ESTADO_INVALIDO"),
        (linea(sem="0"), "SEMESTRE_INVALIDO"),
        (linea(sem="15"), "SEMESTRE_INVALIDO"),
        (linea(sem="III"), "SEMESTRE_INVALIDO"),
        (linea(cred="-4"), "CREDITOS_INVALIDOS"),
        (linea(cred="999"), "CREDITOS_INVALIDOS"),
        (linea(cred="veinte"), "CREDITOS_INVALIDOS"),
        (linea(prom="25.0"), "PROMEDIO_INVALIDO"),
        (linea(prom="-3"), "PROMEDIO_INVALIDO"),
        (linea(prom="n/a"), "PROMEDIO_INVALIDO"),
        (linea(monto="S/ 1250"), "MONTO_INVALIDO"),
        (linea(monto="-80.00"), "MONTO_INVALIDO"),
        (linea(monto=""), "MONTO_INVALIDO"),
        (linea(monto="1,250.50"), "MONTO_INVALIDO"),  # separador de miles
        (linea(monto="99999999999999999.00"), "MONTO_INVALIDO"),  # desborde DECIMAL(18,2)
        (linea(fnac="01/01/2015"), "EDAD_INVALIDA"),
        (linea(fnac="01/01/1950"), "EDAD_INVALIDA"),
    ],
)
def test_motivos(contenido, motivo):
    assert validar_linea(contenido).cod_motivo_rechazo == motivo


def test_cubre_los_12_motivos():
    assert len(MOTIVOS_RECHAZO) == 12


def test_solo_reporta_el_primer_motivo():
    assert validar_linea(linea(dni="", sexo="X", monto="")).cod_motivo_rechazo == "DNI_INVALIDO"


@pytest.mark.parametrize(
    "cambios",
    [
        {"prom": "15,5"},  # coma decimal
        {"fnac": "2003-07-15"},  # ISO
        {"fmat": "2026-02-10"},
        {"sexo": "m"},
        {"estado": "matriculado"},
        {"estado": "RETIRADO "},
        {"nom": "  juan   carlos "},
        {"car": "medicina  humana"},
    ],
)
def test_mutaciones_recuperables(cambios):
    v = validar_linea(linea(**cambios))
    assert v.es_valido
    assert v.nom_carrera == "MEDICINA HUMANA"
    assert v.nom_nombres == "Juan Carlos"


def test_coma_decimal_tipada():
    assert validar_linea(linea(prom="15,5")).num_promedio == Decimal("15.50")


def test_fechas_estrictas():
    assert parsear_fecha("29/02/2024") == date(2024, 2, 29)
    assert parsear_fecha("29/02/2026") is None
    assert parsear_fecha("1/2/2026") is None
    assert parsear_fecha("2026-2-10") is None
    assert parsear_fecha("10/02/0999") is None


def test_edad_cumplida_antes_y_despues_del_cumpleanos():
    assert edad_cumplida(date(2000, 3, 10), date(2026, 3, 9)) == 25
    assert edad_cumplida(date(2000, 3, 10), date(2026, 3, 10)) == 26


def test_division_equivale_a_substring_index():
    assert contar_campos(None) == 0
    assert contar_campos("") == 1
    assert dividir_campos("a;b")[5] == "b"  # SUBSTRING_INDEX repite el último campo
    assert dividir_campos(" a ;b")[0] == "a"
