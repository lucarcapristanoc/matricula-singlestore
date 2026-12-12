"""Registro en CONTROL.CTL_EVENTO: corridas, pasos, bitácora, calidad y rechazos (ADR 015).

Una sola tabla con filas tipadas por COD_TIPO (EJECUCION, PASO, BITACORA, CALIDAD, RECHAZO;
MIGRACION la escribe `ingesta.migraciones`). Usa una conexión propia (autocommit lógico por
operación) para que los eventos de control no se mezclen con las transacciones de datos.
Un `FALLIDO` nunca se sobrescribe.

CLV_EJECUCION no es AUTO_INCREMENT: se asigna como MAX + 1 entre las corridas y 0 queda
reservada para INICIAL. La unicidad de COD_EJECUCION se comprueba aquí (columnstore sin UNIQUE
secundaria). Dos corridas nuevas simultáneas podrían obtener la misma clave; lo impide
`verificar_sin_concurrencia` y la concurrencia 1 del job de Dagster.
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
    PROCESOS,
    TIPO_BITACORA,
    TIPO_CALIDAD,
    TIPO_EJECUCION,
    TIPO_PASO,
    TIPO_RECHAZO,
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
        self.tabla = resolutor.tabla("CONTROL", "CTL_EVENTO")

    # ------------------------------------------------------------------ utilidades
    def _ejecutar(self, sql: str, parametros: Sequence | None = None) -> int:
        with self.cx.cursor() as cur:
            filas = cur.execute(sql, parametros)
        self.cx.commit()
        return filas

    def _consultar(self, sql: str, parametros: Sequence | None = None) -> list[tuple]:
        with self.cx.cursor() as cur:
            cur.execute(sql, parametros)
            return list(cur.fetchall())

    @staticmethod
    def capa_proceso(cod_proceso: str) -> str:
        if cod_proceso not in PROCESOS:
            raise KeyError(f"Proceso no catalogado en comun.constantes.PROCESOS: {cod_proceso}")
        return PROCESOS[cod_proceso][1]

    # ------------------------------------------------------------------ ejecuciones
    def buscar_ejecucion(self, cod_ejecucion: str) -> tuple[int, str] | None:
        """(CLV_EJECUCION, COD_ESTADO) de la corrida, o None si no existe."""
        filas = self._consultar(
            f"SELECT CLV_EJECUCION, COD_ESTADO FROM {self.tabla} WHERE COD_TIPO = %s AND COD_EJECUCION = %s",
            (TIPO_EJECUCION, cod_ejecucion),
        )
        if len(filas) > 1:
            raise RuntimeError(f"COD_EJECUCION duplicado en CTL_EVENTO: {cod_ejecucion}")
        return (int(filas[0][0]), str(filas[0][1])) if filas else None

    def _insertar_ejecucion(
        self, clv: int, cod_ejecucion: str, estado: str, inicio: datetime, fin: datetime | None
    ) -> None:
        self._ejecutar(
            f"INSERT INTO {self.tabla} (CLV_EJECUCION, COD_TIPO, COD_EJECUCION, COD_PIPELINE, COD_ESTADO, "
            "FEC_INICIO, FEC_FIN, FEC_REGISTRO) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (clv, TIPO_EJECUCION, cod_ejecucion, COD_PIPELINE, estado, inicio, fin, ahora_utc()),
        )

    def asegurar_ejecucion_inicial(self) -> None:
        """Garantiza la corrida INICIAL con clave 0 (lo construido fuera de Dagster, p. ej. el CD)."""
        existente = self.buscar_ejecucion(COD_EJECUCION_INICIAL)
        if existente is None:
            fecha = datetime(2026, 1, 1)
            self._insertar_ejecucion(CLV_EJECUCION_INICIAL, COD_EJECUCION_INICIAL, ESTADO_EXITOSO, fecha, fecha)
        elif existente[0] != CLV_EJECUCION_INICIAL:
            self._ejecutar(
                f"UPDATE {self.tabla} SET CLV_EJECUCION = %s WHERE COD_TIPO = %s AND COD_EJECUCION = %s",
                (CLV_EJECUCION_INICIAL, TIPO_EJECUCION, COD_EJECUCION_INICIAL),
            )
        if self.buscar_ejecucion(COD_EJECUCION_INICIAL) != (CLV_EJECUCION_INICIAL, ESTADO_EXITOSO):
            raise RuntimeError("No se pudo reservar CLV_EJECUCION = 0 para INICIAL; ver ADR 015")

    def verificar_sin_concurrencia(self, cod_ejecucion: str) -> None:
        limite = ahora_utc() - timedelta(hours=HORAS_BLOQUEO_CONCURRENCIA)
        otras = self._consultar(
            f"SELECT COD_EJECUCION FROM {self.tabla} "
            "WHERE COD_TIPO = %s AND COD_ESTADO = %s AND COD_EJECUCION <> %s AND FEC_INICIO >= %s",
            (TIPO_EJECUCION, ESTADO_INICIADO, cod_ejecucion, limite),
        )
        if otras:
            raise EjecucionConcurrente(f"Corrida en curso: {otras[0][0]}. Reintentar cuando termine.")

    def iniciar_ejecucion(self, cod_ejecucion: str) -> int:
        """Crea (o reanuda si sigue INICIADA) la corrida y devuelve CLV_EJECUCION."""
        if cod_ejecucion == COD_EJECUCION_INICIAL or not cod_ejecucion or len(cod_ejecucion) > 64:
            raise ValueError("COD_EJECUCION inválido")
        self.verificar_sin_concurrencia(cod_ejecucion)
        if self.buscar_ejecucion(cod_ejecucion) is None:
            ((siguiente,),) = self._consultar(
                f"SELECT COALESCE(MAX(CLV_EJECUCION), 0) + 1 FROM {self.tabla} WHERE COD_TIPO = %s",
                (TIPO_EJECUCION,),
            )
            self._insertar_ejecucion(int(siguiente), cod_ejecucion, ESTADO_INICIADO, ahora_utc(), None)
        clv, estado = self.buscar_ejecucion(cod_ejecucion)  # type: ignore[misc]
        if estado != ESTADO_INICIADO:
            raise EjecucionNoReutilizable(f"La corrida {cod_ejecucion} ya terminó en estado {estado}")
        return clv

    def estado_ejecucion(self, clv_ejecucion: int) -> str:
        filas = self._consultar(
            f"SELECT COD_ESTADO FROM {self.tabla} WHERE COD_TIPO = %s AND CLV_EJECUCION = %s",
            (TIPO_EJECUCION, clv_ejecucion),
        )
        return str(filas[0][0]) if filas else ""

    def finalizar_ejecucion(self, clv_ejecucion: int, estado: str) -> None:
        self._ejecutar(
            f"UPDATE {self.tabla} SET COD_ESTADO = %s, FEC_FIN = %s "
            "WHERE COD_TIPO = %s AND CLV_EJECUCION = %s AND COD_ESTADO <> %s",
            (estado, ahora_utc(), TIPO_EJECUCION, clv_ejecucion, ESTADO_FALLIDO),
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
            f"UPDATE {self.tabla} SET {asignaciones}, FEC_FIN = %s WHERE COD_TIPO = %s AND CLV_EJECUCION = %s",
            [conteos[c] for c in columnas] + [ahora_utc(), TIPO_EJECUCION, clv_ejecucion],
        )

    # ------------------------------------------------------------------ pasos
    def _bitacora(
        self,
        clv: int,
        capa: str,
        cod_proceso: str,
        estado: str,
        filas: int | None,
        duracion_ms: int | None,
        mensaje: str | None,
    ) -> None:
        self._ejecutar(
            f"INSERT INTO {self.tabla} (CLV_EJECUCION, COD_TIPO, COD_CAPA, COD_PROCESO, COD_ESTADO, CNT_FILAS, "
            "CNT_DURACION_MS, FEC_REGISTRO, DES_MENSAJE) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                clv,
                TIPO_BITACORA,
                capa,
                cod_proceso,
                estado,
                filas,
                duracion_ms,
                ahora_utc(),
                sanitizar(mensaje) if mensaje else None,
            ),
        )

    def registrar_paso(
        self,
        clv: int,
        cod_proceso: str,
        estado: str,
        inicio: datetime,
        fin: datetime | None = None,
        filas: int | None = None,
        mensaje: str | None = None,
    ) -> None:
        """Estado actual del paso en la corrida: una fila PASO por (CLV_EJECUCION, COD_PROCESO)."""
        capa = self.capa_proceso(cod_proceso)
        duracion = int((fin - inicio).total_seconds() * 1000) if fin else None
        texto = sanitizar(mensaje) if mensaje else None
        clave = (TIPO_PASO, clv, cod_proceso)
        existe = self._consultar(
            f"SELECT 1 FROM {self.tabla} WHERE COD_TIPO = %s AND CLV_EJECUCION = %s AND COD_PROCESO = %s", clave
        )
        if existe:
            self._ejecutar(
                f"UPDATE {self.tabla} SET COD_ESTADO = %s, FEC_INICIO = %s, FEC_FIN = %s, CNT_DURACION_MS = %s, "
                "CNT_FILAS = %s, DES_MENSAJE = %s, FEC_REGISTRO = %s "
                "WHERE COD_TIPO = %s AND CLV_EJECUCION = %s AND COD_PROCESO = %s",
                (estado, inicio, fin, duracion, filas, texto, ahora_utc(), *clave),
            )
            return
        self._ejecutar(
            f"INSERT INTO {self.tabla} (CLV_EJECUCION, COD_TIPO, COD_PROCESO, COD_CAPA, COD_ESTADO, FEC_INICIO, "
            "FEC_FIN, CNT_DURACION_MS, CNT_FILAS, DES_MENSAJE, FEC_REGISTRO) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (clv, TIPO_PASO, cod_proceso, capa, estado, inicio, fin, duracion, filas, texto, ahora_utc()),
        )

    @contextmanager
    def paso(self, clv: int, cod_proceso: str, capa_bitacora: str, bitacora: bool = True) -> Iterator[ResultadoPaso]:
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
        mensaje = resultado.mensaje or (
            json.dumps(resultado.detalle, ensure_ascii=False, default=str) if resultado.detalle else None
        )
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
                f"INSERT INTO {self.tabla} (CLV_EJECUCION, COD_TIPO, NOM_MODELO, NOM_REGLA, COD_ESTADO, CNT_FILAS, "
                "FEC_REGISTRO) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [
                    (
                        clv,
                        TIPO_CALIDAD,
                        r.nom_modelo[:100],
                        r.nom_regla[:200],
                        r.cod_resultado,
                        r.cnt_filas_fallidas,
                        fecha,
                    )
                    for r in resultados
                ],
            )
        self.cx.commit()

    def registrar_rechazos(self, clv: int, conteos: Mapping[str, int]) -> None:
        if not conteos:
            return
        fecha = ahora_utc()
        with self.cx.cursor() as cur:
            cur.execute(f"DELETE FROM {self.tabla} WHERE COD_TIPO = %s AND CLV_EJECUCION = %s", (TIPO_RECHAZO, clv))
            cur.executemany(
                f"INSERT INTO {self.tabla} (CLV_EJECUCION, COD_TIPO, COD_MOTIVO_RECHAZO, CNT_FILAS, FEC_REGISTRO) "
                "VALUES (%s, %s, %s, %s, %s)",
                [(clv, TIPO_RECHAZO, motivo, int(cantidad), fecha) for motivo, cantidad in sorted(conteos.items())],
            )
        self.cx.commit()
