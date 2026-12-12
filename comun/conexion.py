"""Conexión PyMySQL a SingleStore Helios con TLS verificado y sesión en UTC."""

from __future__ import annotations

import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from comun.config import Configuracion, cargar_configuracion


class ZonaHorariaNoUTC(RuntimeError):
    """La sesión no quedó en UTC tras `SET time_zone`."""


def _contexto_ssl(config: Configuracion) -> ssl.SSLContext:
    contexto = ssl.create_default_context(cafile=config.ssl_ca) if config.ssl_ca else ssl.create_default_context()
    contexto.verify_mode = ssl.CERT_REQUIRED
    contexto.check_hostname = config.modo_ssl == "VERIFY_IDENTITY"
    contexto.minimum_version = ssl.TLSVersion.TLSv1_2
    return contexto


def configurar_sesion_utc(conexion: Any) -> None:
    """Fija UTC y lo verifica por su efecto: SingleStore acepta el SET pero `@@time_zone`
    puede seguir mostrando `SYSTEM`, así que se compara NOW() con UTC_TIMESTAMP()."""
    with conexion.cursor() as cur:
        cur.execute("SET time_zone = '+00:00'")
        cur.execute("SELECT @@session.time_zone, TIMESTAMPDIFF(SECOND, UTC_TIMESTAMP(), NOW())")
        zona, desfase = cur.fetchone()
    if abs(int(desfase or 0)) > 1:
        raise ZonaHorariaNoUTC(f"La sesión no está en UTC (time_zone={zona}, desfase={desfase} s)")


def conectar(config: Configuracion | None = None, lectura: bool = False) -> Any:
    """Abre una conexión; las consultas usan nombres totalmente calificados.

    La base por defecto (SINGLESTORE_DATABASE) solo se fija si está configurada: el tier compartido la exige.
    """
    import pymysql

    config = config or cargar_configuracion(lectura=lectura)
    conexion = pymysql.connect(
        host=config.host,
        port=config.puerto,
        user=config.usuario,
        password=config.contrasena,
        database=config.base_defecto,
        ssl=None if config.modo_ssl == "DESACTIVADO_LOCAL" else _contexto_ssl(config),
        connect_timeout=config.timeout_seg,
        read_timeout=None,
        charset="utf8mb4",
        autocommit=False,
    )
    configurar_sesion_utc(conexion)
    return conexion


@contextmanager
def sesion(config: Configuracion | None = None, lectura: bool = False) -> Iterator[Any]:
    conexion = conectar(config, lectura=lectura)
    try:
        yield conexion
    finally:
        conexion.close()


def usuario_actual(conexion: Any) -> str:
    with conexion.cursor() as cur:
        cur.execute("SELECT CURRENT_USER()")
        (usuario,) = cur.fetchone()
    return str(usuario)[:255]
