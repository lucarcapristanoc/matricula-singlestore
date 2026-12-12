"""Reglas de calidad de SILVER (función pura, sin red).

Evalúa los 12 motivos en orden y devuelve solo el primero incumplido. Fechas: formato
estricto `DD/MM/YYYY` o `YYYY-MM-DD` validado con `datetime.strptime` y roundtrip. Números:
regex y `Decimal` antes de convertir, con límites de la columna destino para evitar desbordes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from comun.constantes import (
    CAMPOS_ESTANDAR,
    CREDITOS_MAX,
    CREDITOS_MIN,
    EDAD_MAX,
    EDAD_MIN,
    ESTADOS_VALIDOS,
    NUM_CAMPOS,
    PROMEDIO_MAX,
    PROMEDIO_MIN,
    SEMESTRE_MAX,
    SEMESTRE_MIN,
    SEPARADOR,
    SEXOS_VALIDOS,
)

LONGITUD_MAXIMA_CAMPO = 255
_ENTERO = re.compile(r"^-?\d{1,18}$")
_DECIMAL = re.compile(r"^-?\d{1,18}(\.\d{1,18})?$")
_DNI = re.compile(r"^\d{8}$")
_FECHA_DMY = re.compile(r"^\d{2}/\d{2}/\d{4}$")
_FECHA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MAX_MONTO = Decimal("9999999999999999.99")  # DECIMAL(18,2)
_DOS_DECIMALES = Decimal("0.01")


@dataclass(frozen=True)
class RegistroValidado:
    """Fila tipada para TMP_MATRICULA_VALIDADA (campos None si no aplican)."""

    cod_matricula: str | None
    cod_estudiante: str | None
    cod_dni: str | None
    nom_nombres: str | None
    nom_apellidos: str | None
    cod_sexo: str | None
    fec_nacimiento: date | None
    nom_facultad: str | None
    nom_carrera: str | None
    num_semestre: int | None
    cod_ciclo: str | None
    cnt_creditos: int | None
    num_promedio: Decimal | None
    cod_estado: str | None
    fec_matricula: date | None
    mto_pago: Decimal | None
    num_edad: int | None
    cod_motivo_rechazo: str | None

    @property
    def es_valido(self) -> bool:
        return self.cod_motivo_rechazo is None


def contar_campos(contenido: str | None) -> int:
    """Equivalente a CHAR_LENGTH(x) - CHAR_LENGTH(REPLACE(x, ';', '')) + 1; 0 si es NULL."""
    if contenido is None:
        return 0
    return contenido.count(SEPARADOR) + 1


def dividir_campos(contenido: str | None) -> list[str]:
    """Equivalente a TRIM(SUBSTRING_INDEX(SUBSTRING_INDEX(x, ';', n), ';', -1)) para n = 1..16."""
    if contenido is None:
        return [""] * NUM_CAMPOS
    partes = contenido.split(SEPARADOR)
    # SUBSTRING_INDEX repite el último campo cuando hay menos separadores que n.
    # TRIM de SQL solo quita espacios: se replica con strip(" ").
    return [(partes[n] if n < len(partes) else partes[-1]).strip(" ") for n in range(NUM_CAMPOS)]


def normalizar_espacios(texto: str) -> str:
    return " ".join(texto.split())


def normalizar_titulo(texto: str) -> str:
    return normalizar_espacios(texto).title()


def normalizar_mayusculas(texto: str) -> str:
    return normalizar_espacios(texto).upper()


def parsear_fecha(texto: str) -> date | None:
    """Acepta solo DD/MM/YYYY o YYYY-MM-DD válidos (roundtrip exacto, año >= 1000)."""
    for patron, formato in ((_FECHA_DMY, "%d/%m/%Y"), (_FECHA_ISO, "%Y-%m-%d")):
        if patron.match(texto):
            try:
                valor = datetime.strptime(texto, formato).date()
            except ValueError:
                return None
            if valor.strftime(formato) != texto or valor.year < 1000:
                return None
            return valor
    return None


def parsear_entero(texto: str, minimo: int, maximo: int) -> int | None:
    if not _ENTERO.match(texto):
        return None
    valor = int(texto)
    return valor if minimo <= valor <= maximo else None


def parsear_promedio(texto: str) -> Decimal | None:
    normalizado = texto.replace(",", ".")
    if not _DECIMAL.match(normalizado):
        return None
    try:
        valor = Decimal(normalizado)
    except InvalidOperation:
        return None
    if not (PROMEDIO_MIN <= valor <= PROMEDIO_MAX):
        return None
    return valor.quantize(_DOS_DECIMALES, rounding=ROUND_HALF_UP)


def parsear_monto(texto: str) -> Decimal | None:
    """No acepta coma (ni decimal ni de miles), símbolos de moneda ni negativos."""
    if not _DECIMAL.match(texto):
        return None
    try:
        valor = Decimal(texto).quantize(_DOS_DECIMALES, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None
    if valor < 0 or valor > _MAX_MONTO:
        return None
    return valor


def edad_cumplida(nacimiento: date, referencia: date) -> int:
    return referencia.year - nacimiento.year - ((referencia.month, referencia.day) < (nacimiento.month, nacimiento.day))


def _rechazo(motivo: str) -> RegistroValidado:
    return RegistroValidado(*([None] * 17), cod_motivo_rechazo=motivo)


def validar_linea(contenido: str | None) -> RegistroValidado:
    """Valida una línea cruda de BRONZE y devuelve el registro tipado o el primer motivo."""
    if contar_campos(contenido) != NUM_CAMPOS:
        return _rechazo("ESTRUCTURA_INVALIDA")
    campos = dict(zip(CAMPOS_ESTANDAR, dividir_campos(contenido), strict=True))
    return validar_campos(campos)


def validar_campos(c: dict[str, str]) -> RegistroValidado:
    """Valida los 16 campos ya separados y recortados (nombres estándar)."""
    if any(len(v) > LONGITUD_MAXIMA_CAMPO for v in c.values()):
        return _rechazo("ESTRUCTURA_INVALIDA")
    if not c["COD_MATRICULA"]:
        return _rechazo("ID_NULO")
    if not _DNI.match(c["COD_DNI"]):
        return _rechazo("DNI_INVALIDO")
    fec_nacimiento = parsear_fecha(c["FEC_NACIMIENTO"])
    if fec_nacimiento is None:
        return _rechazo("FECHA_NAC_INVALIDA")
    fec_matricula = parsear_fecha(c["FEC_MATRICULA"])
    if fec_matricula is None:
        return _rechazo("FECHA_MAT_INVALIDA")
    sexo = c["COD_SEXO"].upper()
    if sexo not in SEXOS_VALIDOS:
        return _rechazo("SEXO_INVALIDO")
    estado = c["COD_ESTADO"].upper()
    if estado not in ESTADOS_VALIDOS:
        return _rechazo("ESTADO_INVALIDO")
    semestre = parsear_entero(c["NUM_SEMESTRE"], SEMESTRE_MIN, SEMESTRE_MAX)
    if semestre is None:
        return _rechazo("SEMESTRE_INVALIDO")
    creditos = parsear_entero(c["CNT_CREDITOS"], CREDITOS_MIN, CREDITOS_MAX)
    if creditos is None:
        return _rechazo("CREDITOS_INVALIDOS")
    promedio = parsear_promedio(c["NUM_PROMEDIO"])
    if promedio is None:
        return _rechazo("PROMEDIO_INVALIDO")
    monto = parsear_monto(c["MTO_PAGO"])
    if monto is None:
        return _rechazo("MONTO_INVALIDO")
    edad = edad_cumplida(fec_nacimiento, fec_matricula)
    if not (EDAD_MIN <= edad <= EDAD_MAX):
        return _rechazo("EDAD_INVALIDA")
    return RegistroValidado(
        cod_matricula=c["COD_MATRICULA"],
        cod_estudiante=c["COD_ESTUDIANTE"],
        cod_dni=c["COD_DNI"],
        nom_nombres=normalizar_titulo(c["NOM_NOMBRES"]),
        nom_apellidos=normalizar_titulo(c["NOM_APELLIDOS"]),
        cod_sexo=sexo,
        fec_nacimiento=fec_nacimiento,
        nom_facultad=normalizar_mayusculas(c["NOM_FACULTAD"]),
        nom_carrera=normalizar_mayusculas(c["NOM_CARRERA"]),
        num_semestre=semestre,
        cod_ciclo=c["COD_CICLO"],
        cnt_creditos=creditos,
        num_promedio=promedio,
        cod_estado=estado,
        fec_matricula=fec_matricula,
        mto_pago=monto,
        num_edad=edad,
        cod_motivo_rechazo=None,
    )
