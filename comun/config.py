"""Configuración desde variables de entorno (.env local fuera de Git o GitHub environments)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from comun.identificadores import (
    TOPOLOGIAS,
    IdentificadorNoPermitido,
    ResolutorCapas,
    validar_entorno,
    validar_prefijo,
    validar_topologia,
)

MODOS_SSL = ("VERIFY_IDENTITY", "VERIFY_CA", "DESACTIVADO_LOCAL")
HOSTS_LOCALES = ("127.0.0.1", "localhost", "::1")


class ConfiguracionIncompleta(RuntimeError):
    """Faltan variables obligatorias para conectarse."""


@dataclass(frozen=True)
class Configuracion:
    entorno: str
    prefijo: str
    host: str
    puerto: int
    usuario: str
    contrasena: str = field(repr=False)
    modo_ssl: str = "VERIFY_IDENTITY"
    ssl_ca: str | None = None
    timeout_seg: int = 30
    # Base por defecto al conectar; obligatoria en el tier compartido (Free/Shared) de Helios.
    base_defecto: str | None = None
    # BASES (una base por capa) o BASE_UNICA (capas como prefijo de tabla en base_defecto). ADR 015.
    topologia: str = "BASES"

    @property
    def resolutor(self) -> ResolutorCapas:
        base_unica = self.base_defecto if self.topologia == "BASE_UNICA" else None
        return ResolutorCapas(self.prefijo, self.entorno, base_unica)


def _cargar_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover - dependencia declarada
        return
    load_dotenv(override=False)


def _env(nombre: str, defecto: str) -> str:
    """Lee una variable tratando vacío como no definida.

    GitHub Actions exporta `${{ vars.X }}` como cadena vacía cuando la variable no existe
    en el environment; `os.getenv(nombre, defecto)` devolvería "" en lugar del defecto.
    """
    valor = os.getenv(nombre, "").strip()
    return valor or defecto


def cargar_configuracion(lectura: bool = False) -> Configuracion:
    """Lee la configuración. Con `lectura=True` usa el usuario de solo lectura del dashboard."""
    _cargar_dotenv()
    entorno = validar_entorno(_env("MATRICULA_ENTORNO", "DEV"))
    prefijo = validar_prefijo(_env("SINGLESTORE_DATABASE_PREFIX", "MATRICULA"))
    host = os.getenv("SINGLESTORE_HOST", "").strip()
    if lectura:
        usuario = os.getenv("SINGLESTORE_LECTURA_USER", "").strip()
        contrasena = os.getenv("SINGLESTORE_LECTURA_PASSWORD", "")
    else:
        usuario = os.getenv("SINGLESTORE_USER", "").strip()
        contrasena = os.getenv("SINGLESTORE_PASSWORD", "")
    faltantes = [
        nombre
        for nombre, valor in (("SINGLESTORE_HOST", host), ("usuario", usuario), ("contraseña", contrasena))
        if not valor
    ]
    if faltantes:
        raise ConfiguracionIncompleta("Faltan variables de conexión: " + ", ".join(faltantes))
    modo_ssl = _env("SINGLESTORE_SSL_MODE", "VERIFY_IDENTITY").upper()
    if modo_ssl not in MODOS_SSL:
        raise ConfiguracionIncompleta(f"SINGLESTORE_SSL_MODE debe ser uno de {MODOS_SSL}")
    if modo_ssl == "DESACTIVADO_LOCAL" and (host not in HOSTS_LOCALES or entorno != "DEV"):
        raise ConfiguracionIncompleta("DESACTIVADO_LOCAL solo se permite con host local y entorno DEV")
    base_defecto = _base_defecto()
    topologia = _topologia(base_defecto)
    return Configuracion(
        entorno=entorno,
        prefijo=prefijo,
        host=host,
        puerto=int(_env("SINGLESTORE_PORT", "3306")),
        usuario=usuario,
        contrasena=contrasena,
        modo_ssl=modo_ssl,
        ssl_ca=os.getenv("SINGLESTORE_SSL_CA") or None,
        base_defecto=base_defecto,
        topologia=topologia,
    )


def _topologia(base_defecto: str | None) -> str:
    try:
        topologia = validar_topologia(_env("MATRICULA_TOPOLOGIA", "BASES"))
    except IdentificadorNoPermitido as error:
        raise ConfiguracionIncompleta(f"MATRICULA_TOPOLOGIA debe ser uno de {TOPOLOGIAS}") from error
    if topologia == "BASE_UNICA" and not base_defecto:
        raise ConfiguracionIncompleta("MATRICULA_TOPOLOGIA=BASE_UNICA requiere SINGLESTORE_DATABASE")
    return topologia


def _base_defecto() -> str | None:
    valor = os.getenv("SINGLESTORE_DATABASE", "").strip()
    if not valor:
        return None
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", valor):
        raise ConfiguracionIncompleta("SINGLESTORE_DATABASE no es un identificador válido")
    return valor


def resolutor_sin_conexion() -> ResolutorCapas:
    """Resolutor solo con entorno/prefijo (para renderizar SQL sin credenciales)."""
    _cargar_dotenv()
    base_defecto = _base_defecto()
    base_unica = base_defecto if _topologia(base_defecto) == "BASE_UNICA" else None
    return ResolutorCapas(
        _env("SINGLESTORE_DATABASE_PREFIX", "MATRICULA"), _env("MATRICULA_ENTORNO", "DEV"), base_unica
    )
