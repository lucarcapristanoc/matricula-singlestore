"""Aplicación de migraciones DDL numeradas con checksum registrado en CONTROL.CTL_EVENTO (MIGRACION).

- `001_bases.sql` solo se aplica con `crear_bases=True` (requiere administrador).
- Una migración ya registrada con el mismo checksum se omite; con checksum distinto se
  detiene la ejecución (las migraciones aplicadas no se editan: crear una nueva).
- No hay transacciones DDL entre bases: cada sentencia es idempotente (IF NOT EXISTS).
- El DDL es columnstore (ADR 015): funciona igual en el tier compartido y en workspaces dedicados.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from comun.conexion import usuario_actual
from comun.constantes import CLV_EJECUCION_INICIAL, TIPO_MIGRACION
from comun.identificadores import ResolutorCapas
from comun.sanitizacion import sanitizar
from comun.sql import DIR_MIGRACIONES, DIR_SQL, dividir_sentencias, leer_sql

LOG = logging.getLogger(__name__)
_PATRON_ARCHIVO = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")
VERSION_BASES = 1


class ChecksumDistinto(RuntimeError):
    """Una migración aplicada fue modificada."""


@dataclass(frozen=True)
class Migracion:
    version: int
    ruta: Path

    @property
    def texto(self) -> str:
        return leer_sql(self.ruta)

    @property
    def checksum(self) -> str:
        # Normaliza saltos de línea para que el checksum no dependa del sistema operativo.
        return hashlib.sha256(self.texto.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def listar_migraciones(directorio: Path = DIR_MIGRACIONES) -> list[Migracion]:
    migraciones = []
    for ruta in sorted(directorio.glob("*.sql")):
        coincidencia = _PATRON_ARCHIVO.match(ruta.name)
        if not coincidencia:
            raise ValueError(f"Nombre de migración inválido: {ruta.name}")
        migraciones.append(Migracion(int(coincidencia.group(1)), ruta))
    versiones = [m.version for m in migraciones]
    if len(set(versiones)) != len(versiones):
        raise ValueError("Versiones de migración duplicadas")
    return migraciones


def _ejecutar_texto(conexion: Any, resolutor: ResolutorCapas, texto: str, nombre: str) -> None:
    with conexion.cursor() as cur:
        for sentencia in dividir_sentencias(texto):
            sql = resolutor.renderizar(sentencia.sql)
            try:
                cur.execute(sql)
            except Exception as error:
                if not sentencia.opcional:
                    raise
                LOG.warning("Sentencia opcional omitida en %s: %s", nombre, sanitizar(error, 300))
    conexion.commit()


def aplicar_migraciones(conexion: Any, resolutor: ResolutorCapas, crear_bases: bool = False) -> list[str]:
    """Aplica las migraciones pendientes y devuelve los nombres aplicados."""
    migraciones = listar_migraciones()
    aplicadas: list[str] = []
    if crear_bases and resolutor.base_unica:
        # En BASE_UNICA la base la asigna Helios; el usuario no tiene CREATE DATABASE (ADR 015).
        LOG.warning("Topología BASE_UNICA: se omite 001_bases.sql (la base %s ya existe)", resolutor.base_unica)
    elif crear_bases:
        bases = next(m for m in migraciones if m.version == VERSION_BASES)
        _ejecutar_texto(conexion, resolutor, bases.texto, bases.ruta.name)
    _ejecutar_texto(conexion, resolutor, leer_sql(DIR_SQL / "000_registro_migraciones.sql"), "000")

    tabla = resolutor.tabla("CONTROL", "CTL_EVENTO")
    with conexion.cursor() as cur:
        cur.execute(f"SELECT NUM_VERSION, COD_CHECKSUM FROM {tabla} WHERE COD_TIPO = %s", (TIPO_MIGRACION,))
        registradas = {int(v): c for v, c in cur.fetchall()}
    usuario = usuario_actual(conexion)

    for migracion in migraciones:
        if migracion.version == VERSION_BASES:
            continue
        previo = registradas.get(migracion.version)
        if previo == migracion.checksum:
            continue
        if previo is not None:
            raise ChecksumDistinto(
                f"{migracion.ruta.name} cambió tras aplicarse; crear una migración nueva en su lugar"
            )
        LOG.info("Aplicando migración %s", migracion.ruta.name)
        _ejecutar_texto(conexion, resolutor, migracion.texto, migracion.ruta.name)
        with conexion.cursor() as cur:
            cur.execute(
                f"INSERT INTO {tabla} (CLV_EJECUCION, COD_TIPO, NUM_VERSION, COD_PROCESO, COD_CHECKSUM, "
                "COD_USU_MODIF, FEC_REGISTRO) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    CLV_EJECUCION_INICIAL,
                    TIPO_MIGRACION,
                    migracion.version,
                    migracion.ruta.name,
                    migracion.checksum,
                    usuario,
                    datetime.now(UTC).replace(tzinfo=None),
                ),
            )
        conexion.commit()
        aplicadas.append(migracion.ruta.name)
    return aplicadas
