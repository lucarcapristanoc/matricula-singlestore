"""Carga append-only del CSV en BRONZE.STG_MATRICULA_CRUDA.

- Lee en streaming cada línea física UTF-8, excluye el encabezado, conserva las vacías y
  elimina únicamente el terminador de línea (`\\n` o `\\r\\n`).
- Identidad de línea: (NOM_ARCHIVO, NUM_FILA). NOM_ARCHIVO = `<COD_EJECUCION>/<nombre>`;
  NUM_FILA es el ordinal desde 1 después del encabezado. El SHA-256 del archivo se registra
  en el manifiesto local `data/manifiestos/<COD_EJECUCION>.json`.
- Inserta lotes parametrizados de 1000 filas, un commit por lote. Si la identidad ya tiene
  filas (reintento), compara el contenido existente por PK y solo inserta las faltantes; si
  difiere, se detiene: nunca sobrescribe. Nunca TRUNCATE ni DELETE.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import subprocess
import time
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path
from typing import Any

from comun.conexion import configurar_sesion_utc
from comun.constantes import CAMPOS_ORIGEN, COD_PIPELINE, SEPARADOR, TAMANIO_LOTE
from comun.identificadores import ResolutorCapas

LOG = logging.getLogger(__name__)
DIR_MANIFIESTOS = Path("data/manifiestos")
REINTENTOS_LOTE = 3
ENCABEZADO = SEPARADOR.join(CAMPOS_ORIGEN)


class ConflictoContenido(RuntimeError):
    """Una fila existente con la misma identidad tiene otro contenido."""


class ArchivoInvalido(ValueError):
    """El archivo no tiene el encabezado del contrato o no es UTF-8."""


@dataclass(frozen=True)
class ResultadoCarga:
    nom_archivo: str
    sha256: str
    lineas_archivo: int
    insertadas: int
    existentes: int
    filas_bronze: int
    segundos: float


def _quitar_terminador(linea: bytes) -> bytes:
    if linea.endswith(b"\r\n"):
        return linea[:-2]
    if linea.endswith(b"\n"):
        return linea[:-1]
    return linea


def leer_lineas(ruta: Path) -> Iterator[tuple[int, str]]:
    """Genera (NUM_FILA, contenido) por línea física, sin el encabezado."""
    with ruta.open("rb") as archivo:
        primera = archivo.readline()
        encabezado = _quitar_terminador(primera).decode("utf-8-sig", errors="strict")
        if encabezado != ENCABEZADO:
            raise ArchivoInvalido("El encabezado no coincide con los 16 campos del contrato")
        for numero, cruda in enumerate(archivo, start=1):
            try:
                yield numero, _quitar_terminador(cruda).decode("utf-8", errors="strict")
            except UnicodeDecodeError as error:
                raise ArchivoInvalido(f"Línea {numero} no es UTF-8 válido") from error


def sha256_archivo(ruta: Path) -> str:
    digest = hashlib.sha256()
    with ruta.open("rb") as archivo:
        for bloque in iter(lambda: archivo.read(1 << 20), b""):
            digest.update(bloque)
    return digest.hexdigest()


def lotes(iterable: Iterable, tamanio: int = TAMANIO_LOTE) -> Iterator[list]:
    iterador = iter(iterable)
    while lote := list(islice(iterador, tamanio)):
        yield lote


def identidad_archivo(cod_ejecucion: str, ruta: Path) -> str:
    nombre = f"{cod_ejecucion}/{ruta.name}"
    if len(nombre) > 255:
        raise ArchivoInvalido("Identidad de archivo excede 255 caracteres")
    return nombre


def comparar_lote(lote: list[tuple[int, str]], existentes: dict[int, str | None]) -> list[tuple[int, str]]:
    """Devuelve las filas faltantes; falla si alguna existente difiere del archivo."""
    faltantes = []
    for numero, contenido in lote:
        if numero in existentes:
            if existentes[numero] != contenido:
                raise ConflictoContenido(f"NUM_FILA {numero} ya existe con otro contenido")
        else:
            faltantes.append((numero, contenido))
    return faltantes


def _commit_git() -> str | None:
    if os.getenv("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    try:
        salida = subprocess.run(  # noqa: S603 - comando fijo sin entrada del usuario
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5, check=False  # noqa: S607
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return salida.stdout.strip() or None


def escribir_manifiesto(cod_ejecucion: str, ruta: Path, nom_archivo: str, sha256: str,
                        directorio: Path = DIR_MANIFIESTOS) -> Path:
    """Registra/verifica la identidad del archivo. Un reintento con otro SHA-256 se rechaza."""
    directorio.mkdir(parents=True, exist_ok=True)
    destino = directorio / f"{cod_ejecucion}.json"
    if destino.exists():
        previo = json.loads(destino.read_text(encoding="utf-8"))
        if previo.get("sha256") != sha256 or previo.get("nom_archivo") != nom_archivo:
            raise ConflictoContenido("El reintento usa un archivo distinto al registrado en el manifiesto")
        return destino
    resumen_generador = ruta.parent / "_resumen.json"
    resumen = json.loads(resumen_generador.read_text(encoding="utf-8")) if resumen_generador.exists() else {}
    manifiesto = {
        "cod_ejecucion": cod_ejecucion,
        "nom_archivo": nom_archivo,
        "archivo": ruta.name,
        "sha256": sha256,
        "semilla": resumen.get("semilla"),
        "lineas_esperadas": resumen.get("lineas_totales"),
        "commit": _commit_git(),
        "fec_registro_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    destino.write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return destino


class CargadorBronze:
    def __init__(self, conexion: Any, resolutor: ResolutorCapas, usuario: str) -> None:
        self.cx = conexion
        self.tabla = resolutor.tabla("BRONZE", "STG_MATRICULA_CRUDA")
        self.usuario = usuario

    def _contar(self, nom_archivo: str) -> int:
        with self.cx.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) FROM {self.tabla} WHERE NOM_ARCHIVO = %s", (nom_archivo,))
            return int(cur.fetchone()[0])

    def _existentes(self, nom_archivo: str, desde: int, hasta: int) -> dict[int, str | None]:
        with self.cx.cursor() as cur:
            cur.execute(
                f"SELECT NUM_FILA, DES_CONTENIDO FROM {self.tabla} "
                "WHERE NOM_ARCHIVO = %s AND NUM_FILA BETWEEN %s AND %s",
                (nom_archivo, desde, hasta),
            )
            return {int(n): c for n, c in cur.fetchall()}

    def _insertar(self, filas: list[tuple[int, str]], nom_archivo: str, fec_carga: datetime, clv: int) -> None:
        with self.cx.cursor() as cur:
            cur.executemany(
                f"INSERT INTO {self.tabla} (DES_CONTENIDO, NOM_ARCHIVO, NUM_FILA, COD_USU_MODIF, FEC_CARGA, "
                "COD_PIPELINE, CLV_EJECUCION) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [(c, nom_archivo, n, self.usuario, fec_carga, COD_PIPELINE, clv) for n, c in filas],
            )

    def _procesar_lote(self, lote: list[tuple[int, str]], nom_archivo: str, fec_carga: datetime,
                       clv: int, verificar: bool) -> tuple[int, int]:
        """Devuelve (insertadas, existentes) con reintentos que verifican antes de reinsertar."""
        for intento in range(1, REINTENTOS_LOTE + 1):
            try:
                faltantes = lote
                if verificar:
                    faltantes = comparar_lote(lote, self._existentes(nom_archivo, lote[0][0], lote[-1][0]))
                if faltantes:
                    self._insertar(faltantes, nom_archivo, fec_carga, clv)
                self.cx.commit()
                return len(faltantes), len(lote) - len(faltantes)
            except ConflictoContenido:
                self.cx.rollback()
                raise
            except Exception:
                LOG.warning("Lote desde NUM_FILA %s falló (intento %s)", lote[0][0], intento)
                with contextlib.suppress(Exception):  # la conexión puede estar caída; se reconecta abajo
                    self.cx.rollback()
                if intento == REINTENTOS_LOTE:
                    raise
                time.sleep(2**intento)
                self.cx.ping(reconnect=True)
                configurar_sesion_utc(self.cx)
                verificar = True  # el commit pudo haberse aplicado: verificar por PK
        raise AssertionError("inalcanzable")

    def cargar(self, ruta: Path, cod_ejecucion: str, clv_ejecucion: int, fec_carga: datetime,
               tamanio_lote: int = TAMANIO_LOTE) -> ResultadoCarga:
        inicio = time.perf_counter()
        ruta = Path(ruta)
        sha256 = sha256_archivo(ruta)
        nom_archivo = identidad_archivo(cod_ejecucion, ruta)
        escribir_manifiesto(cod_ejecucion, ruta, nom_archivo, sha256)
        verificar = self._contar(nom_archivo) > 0
        if verificar:
            LOG.info("La identidad %s ya tiene filas: reintento con verificación por PK", nom_archivo)
        lineas = insertadas = existentes = 0
        for lote in lotes(leer_lineas(ruta), tamanio_lote):
            nuevas, previas = self._procesar_lote(lote, nom_archivo, fec_carga, clv_ejecucion, verificar)
            lineas += len(lote)
            insertadas += nuevas
            existentes += previas
        filas_bronze = self._contar(nom_archivo)
        if filas_bronze != lineas:
            raise ConflictoContenido(f"BRONZE tiene {filas_bronze} filas para {nom_archivo}; el archivo tiene {lineas}")
        return ResultadoCarga(nom_archivo, sha256, lineas, insertadas, existentes, filas_bronze,
                              round(time.perf_counter() - inicio, 3))


def resultado_como_dict(resultado: ResultadoCarga) -> dict:
    return asdict(resultado)
