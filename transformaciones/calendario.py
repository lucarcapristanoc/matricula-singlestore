"""Calendario (2000-2035) más el miembro desconocido -1.

Referencia de las reglas de tiempo; en el modelo de 5 tablas (ADR 015) no hay DIM_TIEMPO y los
atributos se calculan en `transformaciones/sql/gold/fact_matricula.sql` con el mismo rango y clave.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import astuple, dataclass
from datetime import date, timedelta

from comun.constantes import CLAVE_DESCONOCIDA, FECHA_DESCONOCIDA, TEXTO_DESCONOCIDO

ANIO_INICIO, ANIO_FIN = 2000, 2035

NOMBRES_MES = (
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SETIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE",
)
NOMBRES_DIA = ("LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES", "SABADO", "DOMINGO")


@dataclass(frozen=True)
class FilaTiempo:
    clv_tiempo: int
    fec_calendario: date
    ann_calendario: int | None
    mes_calendario: int | None
    sem_calendario: int | None
    num_trimestre: int | None
    nom_mes: str
    num_dia: int | None
    num_dia_semana: int | None
    nom_dia: str
    ind_fin_semana: str | None

    def como_tupla(self) -> tuple:
        return astuple(self)


def clave_tiempo(fecha: date) -> int:
    return fecha.year * 10000 + fecha.month * 100 + fecha.day


def fila_tiempo(fecha: date) -> FilaTiempo:
    iso = fecha.isocalendar()
    return FilaTiempo(
        clv_tiempo=clave_tiempo(fecha),
        fec_calendario=fecha,
        ann_calendario=fecha.year,
        mes_calendario=fecha.month,
        sem_calendario=iso.week,
        num_trimestre=(fecha.month - 1) // 3 + 1,
        nom_mes=NOMBRES_MES[fecha.month - 1],
        num_dia=fecha.day,
        num_dia_semana=iso.weekday,
        nom_dia=NOMBRES_DIA[iso.weekday - 1],
        ind_fin_semana="1" if iso.weekday >= 6 else "0",
    )


def fila_desconocida() -> FilaTiempo:
    return FilaTiempo(
        clv_tiempo=CLAVE_DESCONOCIDA,
        fec_calendario=FECHA_DESCONOCIDA,
        ann_calendario=None,
        mes_calendario=None,
        sem_calendario=None,
        num_trimestre=None,
        nom_mes=TEXTO_DESCONOCIDO,
        num_dia=None,
        num_dia_semana=None,
        nom_dia=TEXTO_DESCONOCIDO,
        ind_fin_semana=None,
    )


def generar_calendario(anio_inicio: int = ANIO_INICIO, anio_fin: int = ANIO_FIN) -> Iterator[FilaTiempo]:
    yield fila_desconocida()
    fecha, fin = date(anio_inicio, 1, 1), date(anio_fin, 12, 31)
    while fecha <= fin:
        yield fila_tiempo(fecha)
        fecha += timedelta(days=1)
