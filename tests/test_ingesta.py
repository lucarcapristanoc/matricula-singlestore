"""Ingesta BRONZE sin red: lectura de líneas físicas, lotes y reintento sin duplicar."""

import re
from datetime import datetime

import pytest

from comun.constantes import CAMPOS_ORIGEN
from comun.identificadores import ResolutorCapas
from ingesta.bronze import (
    ArchivoInvalido,
    CargadorBronze,
    ConflictoContenido,
    comparar_lote,
    leer_lineas,
    lotes,
)

ENCABEZADO = ";".join(CAMPOS_ORIGEN)


class CursorFalso:
    def __init__(self, bd):
        self.bd = bd
        self._resultado = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql, parametros=None):
        if sql.startswith("SELECT COUNT(*)"):
            self._resultado = [(sum(1 for (a, _) in self.bd.filas if a == parametros[0]),)]
        elif sql.startswith("SELECT NUM_FILA"):
            nom, desde, hasta = parametros
            self._resultado = [(n, c) for (a, n), (c, _) in self.bd.filas.items() if a == nom and desde <= n <= hasta]
        else:
            raise AssertionError(sql)

    def executemany(self, sql, filas):
        assert re.match(r"INSERT INTO `MATRICULA_DEV_BRONZE`\.`STG_MATRICULA_CRUDA`", sql)
        for contenido, nom, num, *_resto, clv in filas:
            if (nom, num) in self.bd.filas:
                raise AssertionError("PK duplicada: el cargador no debe sobrescribir")
            self.bd.pendientes[(nom, num)] = (contenido, clv)

    def fetchone(self):
        return self._resultado[0]

    def fetchall(self):
        return self._resultado


class ConexionFalsa:
    def __init__(self):
        self.filas = {}
        self.pendientes = {}

    def cursor(self):
        return CursorFalso(self)

    def commit(self):
        self.filas.update(self.pendientes)
        self.pendientes.clear()

    def rollback(self):
        self.pendientes.clear()


@pytest.fixture
def csv(tmp_path):
    ruta = tmp_path / "landing" / "matricula.csv"
    ruta.parent.mkdir()
    ruta.write_bytes((ENCABEZADO + "\r\nA;B\r\n\r\nC;D\nultima").encode("utf-8"))
    return ruta


def test_lineas_fisicas(csv):
    assert list(leer_lineas(csv)) == [(1, "A;B"), (2, ""), (3, "C;D"), (4, "ultima")]


def test_encabezado_invalido(tmp_path):
    ruta = tmp_path / "x.csv"
    ruta.write_text("OTRO\nA\n", encoding="utf-8")
    with pytest.raises(ArchivoInvalido):
        list(leer_lineas(ruta))


def test_lotes():
    assert [len(x) for x in lotes(range(2500), 1000)] == [1000, 1000, 500]


def test_comparar_lote():
    assert comparar_lote([(1, "a"), (2, "b")], {1: "a"}) == [(2, "b")]
    with pytest.raises(ConflictoContenido):
        comparar_lote([(1, "a")], {1: "otro"})


def test_reintento_no_duplica(csv, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cx = ConexionFalsa()
    cargador = CargadorBronze(cx, ResolutorCapas("MATRICULA", "DEV"), "usr")
    primero = cargador.cargar(csv, "corrida-1", 7, datetime(2026, 12, 5), tamanio_lote=2)
    assert (primero.insertadas, primero.existentes, primero.filas_bronze) == (4, 0, 4)
    segundo = cargador.cargar(csv, "corrida-1", 7, datetime(2026, 12, 5), tamanio_lote=2)
    assert (segundo.insertadas, segundo.existentes, segundo.filas_bronze) == (0, 4, 4)
    assert cx.filas[("corrida-1/matricula.csv", 2)][0] == ""  # la vacía se conserva


def test_reintento_parcial_completa_faltantes(csv, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cx = ConexionFalsa()
    cx.filas[("corrida-2/matricula.csv", 1)] = ("A;B", 9)
    resultado = CargadorBronze(cx, ResolutorCapas("MATRICULA", "DEV"), "usr").cargar(
        csv, "corrida-2", 9, datetime(2026, 12, 5))
    assert (resultado.insertadas, resultado.existentes) == (3, 1)


def test_reintento_con_contenido_distinto_falla(csv, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cx = ConexionFalsa()
    cx.filas[("corrida-3/matricula.csv", 1)] = ("distinto", 9)
    with pytest.raises(ConflictoContenido):
        CargadorBronze(cx, ResolutorCapas("MATRICULA", "DEV"), "usr").cargar(
            csv, "corrida-3", 9, datetime(2026, 12, 5))
