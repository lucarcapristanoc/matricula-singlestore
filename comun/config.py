"""Configuración desde variables de entorno (.env local fuera de Git o GitHub environments)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from comun.identificadores import ResolutorCapas, validar_entorno, validar_prefijo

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

    @property
    def resolutor(self) -> ResolutorCapas:
        return ResolutorCapas(self.prefijo, self.entorno)


def _cargar_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover - dependencia declarada
        return
    load_dotenv(override=False)


def cargar_configuracion(lectura: bool = False) -> Configuracion:
    """Lee la configuración. Con `lectura=True` usa el usuario de solo lectura del dashboard."""
    _cargar_dotenv()
    entorno = validar_entorno(os.getenv("MATRICULA_ENTORNO", "DEV"))
    prefijo = validar_prefijo(os.getenv("SINGLESTORE_DATABASE_PREFIX", "MATRICULA"))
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
    modo_ssl = os.getenv("SINGLESTORE_SSL_MODE", "VERIFY_IDENTITY").strip().upper()
    if modo_ssl not in MODOS_SSL:
        raise ConfiguracionIncompleta(f"SINGLESTORE_SSL_MODE debe ser uno de {MODOS_SSL}")
    if modo_ssl == "DESACTIVADO_LOCAL" and (host not in HOSTS_LOCALES or entorno != "DEV"):
        raise ConfiguracionIncompleta("DESACTIVADO_LOCAL solo se permite con host local y entorno DEV")
    return Configuracion(
        entorno=entorno,
        prefijo=prefijo,
        host=host,
        puerto=int(os.getenv("SINGLESTORE_PORT", "3306")),
        usuario=usuario,
        contrasena=contrasena,
        modo_ssl=modo_ssl,
        ssl_ca=os.getenv("SINGLESTORE_SSL_CA") or None,
    )


def resolutor_sin_conexion() -> ResolutorCapas:
    """Resolutor solo con entorno/prefijo (para renderizar SQL sin credenciales)."""
    _cargar_dotenv()
    return ResolutorCapas(
        os.getenv("SINGLESTORE_DATABASE_PREFIX", "MATRICULA"), os.getenv("MATRICULA_ENTORNO", "DEV")
    )
