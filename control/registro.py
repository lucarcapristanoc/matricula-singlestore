"""Registro en CONTROL: corridas, pasos, bitácora, calidad y rechazos.

Usa una conexión propia (autocommit lógico por operación) para que los eventos de control
no se mezclen con las transacciones de datos. Un `FALLIDO` nunca se sobrescribe.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from comun.constantes import (
    CLV_EJECUCION_INICIAL,
    COD_EJECUCION_INICIAL,
    COD_PIPELINE,
    ESTADO_EXITOSO,
    ESTADO_FALLIDO,
    ESTADO_INICIADO,
)
from comun.identificadores import ResolutorCapas
from comun.sanitizacion import sanitizar

HORAS_BLOQUEO_CONCURRENCIA = 6


def ahora_utc() -> datetime:
    """DATETIME(6) en UTC sin zona (los valores se envían como parámetros)."""
    return datetime.now(UTC).replace(tzinfo=None)


class EjecucionNoReutilizable(RuntimeError):
    """La corrida ya terminó (EXITOSO o FALLIDO): crear una nueva."""


class EjecucionConcurrente(RuntimeError):
    """Hay otra corrida INICIADA reciente; se bloquea para no publicar en paralelo."""


@dataclass
class ResultadoPaso:
    filas: int | None = None
    mensaje: str | None = None
    detalle: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ResultadoCalidad:
    nom_modelo: str
    nom_regla: str
    cod_resultado: str  # PASS / FAIL / WARN
    cnt_filas_fallidas: int | None = None


class RegistroControl:
    def __init__(self, conexion: Any, resolutor: ResolutorCapas) -> None:
        self.cx = conexion
        self.r = resolutor
        self._procesos: dict[str, tuple[int, str]] | None = None

    # ------------------------------------------------------------------ utilidades
    def _t(self, tabla: str) -> str:
        return self.r.tabla("CONTROL", tabla)

    def _ejecutar(self, sql: str, parametros: Sequence | None = None) -> int:
        with self.cx.cursor() as cur:
            filas = cur.execute(sql, parametros)
        self.cx.commit()
        return filas

    def _consultar(self, sql: str, parametros: Sequence | None = None) -> list[tuple]:
        with self.cx.cursor() as cur:
            cur.execute(sql, parametros)
            return list(cur.fetchall())

    def clv_proceso(self, cod_proceso: str) -> int:
        if self._procesos is None:
            filas = self._consultar(f"SELECT COD_PROCESO, CLV_PROCESO, COD_CAPA FROM {self._t('CTL_PROCESO')}")
            self._procesos = {cod: (int(clv), capa) for cod, clv, capa in filas}
        if cod_proceso not in self._procesos:
            raise KeyError(f"Proceso no catalogado en CTL_PROCESO: {cod_proceso}")
        return self._procesos[cod_proceso][0]

    # ------------------------------------------------------------------ ejecuciones
    def asegurar_ejecucion_inicial(self) -> None:
        """Garantiza la fila INICIAL con clave 0 (asignación explícita verificada, ADR 010)."""
        tabla = self._t("CTL_EJECUCION")
        sql_clave = f"SELECT CLV_EJECUCION FROM {tabla} WHERE COD_EJECUCION = %s"
        filas = self._consultar(sql_clave, (COD_EJECUCION_INICIAL,))
        if not filas:
            self._ejecutar(
                f"INSERT INTO {tabla} (CLV_EJECUCION, COD_EJECUCION, COD_PIPELINE, COD_ESTADO, FEC_INICIO, FEC_FIN) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (CLV_EJECUCION_INICIAL, COD_EJECUCION_INICIAL, COD_PIPELINE, ESTADO_EXITOSO,
                 datetime(2026, 1, 1), datetime(2026, 1, 1)),
            )
            filas = self._consultar(sql_clave, (COD_EJECUCION_INICIAL,))
        if int(filas[0][0]) != CLV_EJECUCION_INICIAL:
            self._ejecutar(
                f"UPDATE {tabla} SET CLV_EJECUCION = %s WHERE COD_EJECUCION = %s",
                (CLV_EJECUCION_INICIAL, COD_EJECUCION_INICIAL),
            )
        verificacion = self._consultar(
            f"SELECT COD_EJECUCION FROM {tabla} WHERE CLV_EJECUCION = %s", (CLV_EJECUCION_INICIAL,)
        )
        if verificacion != [(COD_EJECUCION_INICIAL,)]:
            raise RuntimeError("No se pudo reservar CLV_EJECUCION = 0 para INICIAL; ver ADR 010")

    def verificar_sin_concurrencia(self, cod_ejecucion: str) -> None:
        limite = ahora_utc() - timedelta(hours=HORAS_BLOQUEO_CONCURRENCIA)
        otras = self._consultar(
            f"SELECT COD_EJECUCION FROM {self._t('CTL_EJECUCION')} "
            "WHERE COD_ESTADO = %s AND COD_EJECUCION <> %s AND FEC_INICIO >= %s",
            (ESTADO_INICIADO, cod_ejecucion, limite),
        )
        if otras:
            raise EjecucionConcurrente(f"Corrida en curso: {otras[0][0]}. Reintentar cuando termine.")

    def iniciar_ejecucion(self, cod_ejecucion: str) -> int:
        """Crea (o reanuda si sigue INICIADA) la corrida y devuelve CLV_EJECUCION."""
        if cod_ejecucion == COD_EJECUCION_INICIAL or not cod_ejecucion or len(cod_ejecucion) > 64:
            raise ValueError("COD_EJECUCION inválido")
        tabla = self._t("CTL_EJECUCION")
        self.verificar_sin_concurrencia(cod_ejecucion)
        self._ejecutar(
            f"INSERT IGNORE INTO {tabla} (COD_EJECUCION, COD_PIPELINE, COD_ESTADO, FEC_INICIO) VALUES (%s, %s, %s, %s)",
            (cod_ejecucion, COD_PIPELINE, ESTADO_INICIADO, ahora_utc()),
        )
        ((clv, estado),) = self._consultar(
            f"SELECT CLV_EJECUCION, COD_ESTADO FROM {tabla} WHERE COD_EJECUCION = %s", (cod_ejecucion,)
        )
        if estado != ESTADO_INICIADO:
            raise EjecucionNoReutilizable(f"La corrida {cod_ejecucion} ya terminó en estado {estado}")
        return int(clv)

    def estado_ejecucion(self, clv_ejecucion: int) -> str:
        filas = self._consultar(
            f"SELECT COD_ESTADO FROM {self._t('CTL_EJECUCION')} WHERE CLV_EJECUCION = %s", (clv_ejecucion,)
        )
        return str(filas[0][0]) if filas else ""

    def finalizar_ejecucion(self, clv_ejecucion: int, estado: str) -> None:
        self._ejecutar(
            f"UPDATE {self._t('CTL_EJECUCION')} SET COD_ESTADO = %s, FEC_FIN = %s "
            "WHERE CLV_EJECUCION = %s AND COD_ESTADO <> %s",
            (estado, ahora_utc(), clv_ejecucion, ESTADO_FALLIDO),
        )

    def actualizar_conteos(self, clv_ejecucion: int, conteos: Mapping[str, int | None]) -> None:
        permitidas = ("CNT_LEIDAS", "CNT_INSERTADAS", "CNT_ACTUALIZADAS", "CNT_RECHAZADAS", "CNT_CONCILIADAS")
        columnas = [c for c in conteos if c in permitidas]
        if len(columnas) != len(conteos):
            raise ValueError(f"Conteos no permitidos: {set(conteos) - set(permitidas)}")
        if not columnas:
            return
        asignaciones = ", ".join(f"{c} = %s" for c in columnas)
        self._ejecutar(
            f"UPDATE {self._t('CTL_EJECUCION')} SET {asignaciones}, FEC_FIN = %s WHERE CLV_EJECUCION = %s",
            [conteos[c] for c in columnas] + [ahora_utc(), clv_ejecucion],
        )

    # ------------------------------------------------------------------ pasos
    def _bitacora(self, clv: int, capa: str, cod_proceso: str, estado: str,
                  filas: int | None, duracion_ms: int | None, mensaje: str | None) -> None:
        self._ejecutar(
            f"INSERT INTO {self._t('AUD_BITACORA')} (CLV_EJECUCION, COD_CAPA, COD_PROCESO, COD_ESTADO, "
            "CNT_FILAS, CNT_DURACION_MS, FEC_REGISTRO, DES_MENSAJE) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (clv, capa, cod_proceso, estado, filas, duracion_ms, ahora_utc(),
             sanitizar(mensaje) if mensaje else None),
        )

    def registrar_paso(self, clv: int, cod_proceso: str, estado: str, inicio: datetime,
                       fin: datetime | None = None, filas: int | None = None, mensaje: str | None = None) -> None:
        duracion = int((fin - inicio).total_seconds() * 1000) if fin else None
        self._ejecutar(
            f"INSERT INTO {self._t('CTL_EJECUCION_PROCESO')} (CLV_EJECUCION, CLV_PROCESO, COD_ESTADO, FEC_INICIO, "
            "FEC_FIN, CNT_DURACION_MS, CNT_FILAS, DES_MENSAJE) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE COD_ESTADO = VALUES(COD_ESTADO), FEC_INICIO = VALUES(FEC_INICIO), "
            "FEC_FIN = VALUES(FEC_FIN), CNT_DURACION_MS = VALUES(CNT_DURACION_MS), "
            "CNT_FILAS = VALUES(CNT_FILAS), DES_MENSAJE = VALUES(DES_MENSAJE)",
            (clv, self.clv_proceso(cod_proceso), estado, inicio, fin, duracion, filas,
             sanitizar(mensaje) if mensaje else None),
        )

    @contextmanager
    def paso(self, clv: int, cod_proceso: str, capa_bitacora: str,
             bitacora: bool = True) -> Iterator[ResultadoPaso]:
        """Registra INICIADO y luego EXITOSO o FALLIDO (marcando también la corrida)."""
        inicio = ahora_utc()
        reloj = time.perf_counter()
        self.registrar_paso(clv, cod_proceso, ESTADO_INICIADO, inicio)
        if bitacora:
            self._bitacora(clv, capa_bitacora, cod_proceso, ESTADO_INICIADO, None, None, None)
        resultado = ResultadoPaso()
        try:
            yield resultado
        except Exception as error:
            duracion = int((time.perf_counter() - reloj) * 1000)
            mensaje = f"{type(error).__name__}: {sanitizar(error, 3500)}"
            self.registrar_paso(clv, cod_proceso, ESTADO_FALLIDO, inicio, ahora_utc(), resultado.filas, mensaje)
            if bitacora:
                self._bitacora(clv, capa_bitacora, cod_proceso, ESTADO_FALLIDO, resultado.filas, duracion, mensaje)
            self.finalizar_ejecucion(clv, ESTADO_FALLIDO)
            raise
        duracion = int((time.perf_counter() - reloj) * 1000)
        mensaje = resultado.mensaje or (json.dumps(resultado.detalle, ensure_ascii=False, default=str)
                                        if resultado.detalle else None)
        self.registrar_paso(clv, cod_proceso, ESTADO_EXITOSO, inicio, ahora_utc(), resultado.filas, mensaje)
        if bitacora:
            self._bitacora(clv, capa_bitacora, cod_proceso, ESTADO_EXITOSO, resultado.filas, duracion, mensaje)

    # ------------------------------------------------------------------ calidad y rechazos
    def registrar_calidad(self, clv: int, resultados: Sequence[ResultadoCalidad]) -> None:
        if not resultados:
            return
        fecha = ahora_utc()
        with self.cx.cursor() as cur:
            cur.executemany(
                f"INSERT INTO {self._t('CTL_CALIDAD')} (CLV_EJECUCION, NOM_MODELO, NOM_REGLA, COD_RESULTADO, "
                "CNT_FILAS_FALLIDAS, FEC_REGISTRO) VALUES (%s, %s, %s, %s, %s, %s)",
                [(clv, r.nom_modelo[:100], r.nom_regla[:200], r.cod_resultado, r.cnt_filas_fallidas, fecha)
                 for r in resultados],
            )
        self.cx.commit()

    def registrar_rechazos(self, clv: int, conteos: Mapping[str, int]) -> None:
        if not conteos:
            return
        fecha = ahora_utc()
        with self.cx.cursor() as cur:
            cur.execute(f"DELETE FROM {self._t('CTL_RECHAZO')} WHERE CLV_EJECUCION = %s", (clv,))
            cur.executemany(
                f"INSERT INTO {self._t('CTL_RECHAZO')} (CLV_EJECUCION, COD_MOTIVO_RECHAZO, CNT_FILAS, FEC_REGISTRO) "
                "VALUES (%s, %s, %s, %s)",
                [(clv, motivo, int(cantidad), fecha) for motivo, cantidad in sorted(conteos.items())],
            )
        self.cx.commit()
