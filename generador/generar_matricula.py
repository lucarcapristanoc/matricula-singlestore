"""Generador reproducible del CSV sintético de matrícula con basura intencional.

Uso:
    python -m generador.generar_matricula --filas 10000 --semilla 42 --salida data/landing/matricula.csv

La misma semilla produce el mismo archivo byte a byte. Escribe en streaming (UTF-8, `\\n`) y,
al terminar, `_resumen.json` junto al CSV con los conteos esperados que usan la ingesta, la
calidad y el monitoreo para comparar.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import time
from collections import Counter
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

from comun.constantes import CAMPOS_ORIGEN, SEMILLA_DEFECTO, SEPARADOR

RAIZ = Path(__file__).resolve().parents[1]
RUTA_SEED = RAIZ / "transformaciones" / "seeds" / "lkp_carrera.csv"
SALIDA_DEFECTO = Path("data/landing/matricula.csv")

TASA_MUTACION = 0.07
TASA_TRUNCADA = 0.005
TASA_DUPLICADO = 0.01
TASA_VACIA = 0.001
TAMANIO_BLOQUE = 10_000

FNAC_INICIO, FNAC_FIN = date(1975, 1, 1), date(2008, 12, 31)
FMAT_INICIO, FMAT_FIN = date(2026, 1, 5), date(2026, 3, 31)
CICLO = "2026-I"

NOMBRES_M = (
    "JUAN", "CARLOS", "LUIS", "JOSE", "JORGE", "MIGUEL", "PEDRO", "DIEGO", "ANDRES", "RICARDO",
    "FERNANDO", "ALBERTO", "MANUEL", "RAUL", "CESAR", "VICTOR", "HUGO", "OSCAR", "MARTIN", "RENZO",
)
NOMBRES_F = (
    "MARIA", "ANA", "ROSA", "LUCIA", "CARMEN", "SOFIA", "VALERIA", "CAMILA", "PATRICIA", "ELENA",
    "GABRIELA", "DANIELA", "PAOLA", "ANDREA", "CLAUDIA", "VERONICA", "MILAGROS", "FIORELLA", "KAREN", "JULIA",
)
APELLIDOS = (
    "QUISPE", "FLORES", "SANCHEZ", "RODRIGUEZ", "GARCIA", "ROJAS", "MAMANI", "HUAMAN", "CHAVEZ", "TORRES",
    "RAMIREZ", "DIAZ", "CASTILLO", "VARGAS", "MENDOZA", "ESPINOZA", "GUTIERREZ", "RAMOS", "CRUZ", "LOPEZ",
    "PEREZ", "GONZALES", "SALAZAR", "CASTRO", "VASQUEZ", "CORDOVA", "PAREDES", "HUAMANI", "AGUILAR", "LEON",
)

# Índices de campo (orden del contrato).
I_ID, I_EST, I_DNI, I_NOM, I_APE, I_SEXO, I_FNAC, I_FAC, I_CAR = range(9)
I_SEM, I_CICLO, I_CRED, I_PROM, I_ESTADO, I_FMAT, I_MONTO = range(9, 16)

Mutador = Callable[[list[str]], None]


def _fijar(indice: int, valor: str) -> Mutador:
    def aplicar(campos: list[str]) -> None:
        campos[indice] = valor

    return aplicar


def _transformar(indices: tuple[int, ...], funcion: Callable[[str], str]) -> Mutador:
    def aplicar(campos: list[str]) -> None:
        for i in indices:
            campos[i] = funcion(campos[i])

    return aplicar


def _espacios(texto: str) -> str:
    return "  " + "   ".join(texto.split()) + " "


def _iso(texto: str) -> str:
    dia, mes, anio = texto.split("/")
    return f"{anio}-{mes}-{dia}"


NOMBRE_COMPLETO = (I_NOM, I_APE)

# tipo -> [(variante, es_valida, mutador)]. Las válidas son recuperables en SILVER.
# Los registros limpios ya están en MAYÚSCULAS: la variante MAYUSCULAS deja el texto igual.
MUTACIONES: dict[str, list[tuple[str, bool, Mutador]]] = {
    "nombre": [
        ("MAYUSCULAS", True, _transformar(NOMBRE_COMPLETO, str.upper)),
        ("MINUSCULAS", True, _transformar(NOMBRE_COMPLETO, str.lower)),
        ("ESPACIOS", True, _transformar(NOMBRE_COMPLETO, _espacios)),
        ("TITULO", True, _transformar(NOMBRE_COMPLETO, str.title)),
    ],
    "carrera": [
        ("MAYUSCULAS", True, _transformar((I_CAR,), str.upper)),
        ("MINUSCULAS", True, _transformar((I_CAR,), str.lower)),
        ("ESPACIOS", True, _transformar((I_CAR,), _espacios)),
        ("TITULO", True, _transformar((I_CAR,), str.title)),
    ],
    "estado": [
        ("MINUSCULAS", True, _fijar(I_ESTADO, "matriculado")),
        ("ESPACIO_FINAL", True, _fijar(I_ESTADO, "RETIRADO ")),
        ("M", False, _fijar(I_ESTADO, "M")),
        ("ACTIVO", False, _fijar(I_ESTADO, "Activo")),
        ("INTERROGACION", False, _fijar(I_ESTADO, "??")),
        ("VACIO", False, _fijar(I_ESTADO, "")),
    ],
    "sexo": [
        ("MINUSCULA", True, _transformar((I_SEXO,), str.lower)),
        ("X", False, _fijar(I_SEXO, "X")),
        ("VACIO", False, _fijar(I_SEXO, "")),
    ],
    "dni": [
        ("VACIO", False, _fijar(I_DNI, "")),
        ("CORTO", False, _transformar((I_DNI,), lambda v: v[:7])),
        ("LETRAS", False, _transformar((I_DNI,), lambda v: v[:2] + "AB" + v[4:])),
    ],
    "fecha_nacimiento": [
        ("ISO", True, _transformar((I_FNAC,), _iso)),
        ("IMPOSIBLE", False, _fijar(I_FNAC, "31/02/2003")),
        ("VACIA", False, _fijar(I_FNAC, "")),
        ("GUIONES", False, _fijar(I_FNAC, "03-07-2002")),
    ],
    "fecha_matricula": [
        ("ISO", True, _transformar((I_FMAT,), _iso)),
        ("IMPOSIBLE", False, _fijar(I_FMAT, "32/03/2026")),
        ("VACIA", False, _fijar(I_FMAT, "")),
    ],
    "promedio": [
        ("COMA_DECIMAL", True, _transformar((I_PROM,), lambda v: v.replace(".", ","))),
        ("FUERA_RANGO", False, _fijar(I_PROM, "25.0")),
        ("NEGATIVO", False, _fijar(I_PROM, "-3")),
        ("VACIO", False, _fijar(I_PROM, "")),
        ("NA", False, _fijar(I_PROM, "n/a")),
    ],
    "creditos": [
        ("NEGATIVO", False, _fijar(I_CRED, "-4")),
        ("FUERA_RANGO", False, _fijar(I_CRED, "999")),
        ("TEXTO", False, _fijar(I_CRED, "veinte")),
        ("VACIO", False, _fijar(I_CRED, "")),
    ],
    "semestre": [
        ("CERO", False, _fijar(I_SEM, "0")),
        ("FUERA_RANGO", False, _fijar(I_SEM, "15")),
        ("ROMANO", False, _fijar(I_SEM, "III")),
        ("VACIO", False, _fijar(I_SEM, "")),
    ],
    "monto": [
        ("MONEDA", False, _fijar(I_MONTO, "S/ 1250")),
        ("NEGATIVO", False, _fijar(I_MONTO, "-80.00")),
        ("VACIO", False, _fijar(I_MONTO, "")),
        ("MILES", False, _fijar(I_MONTO, "1,250.50")),
    ],
}
TIPOS_MUTACION = tuple(MUTACIONES)
assert len(TIPOS_MUTACION) == 11  # noqa: S101 - contrato del generador


def cargar_catalogo(ruta: Path = RUTA_SEED) -> list[tuple[str, str]]:
    """Lee el seed `lkp_carrera.csv` (única fuente de verdad del catálogo)."""
    with ruta.open(encoding="utf-8", newline="") as archivo:
        filas = [(f["nom_facultad"].strip(), f["nom_carrera"].strip()) for f in csv.DictReader(archivo)]
    if not filas:
        raise ValueError(f"Catálogo vacío: {ruta}")
    return filas


def _fecha(rng: random.Random, inicio: date, fin: date) -> date:
    return inicio + timedelta(days=rng.randint(0, (fin - inicio).days))


def _registro_limpio(i: int, rng: random.Random, catalogo: list[tuple[str, str]]) -> list[str]:
    semestre = rng.randint(1, 10)
    anio_ingreso = 2026 - (semestre - 1) // 2
    sexo = "M" if rng.random() < 0.5 else "F"
    nombres_base = NOMBRES_M if sexo == "M" else NOMBRES_F
    nombres = " ".join(rng.sample(nombres_base, rng.randint(1, 2)))
    apellidos = f"{rng.choice(APELLIDOS)} {rng.choice(APELLIDOS)}"
    facultad, carrera = rng.choice(catalogo)
    r_estado = rng.random()
    estado = "MATRICULADO" if r_estado < 0.85 else ("RETIRADO" if r_estado < 0.95 else "EGRESADO")
    return [
        f"MAT{i + 1:08d}",
        f"{anio_ingreso}{i + 1:07d}",
        f"{rng.randint(0, 99_999_999):08d}",
        nombres,
        apellidos,
        sexo,
        _fecha(rng, FNAC_INICIO, FNAC_FIN).strftime("%d/%m/%Y"),
        facultad,
        carrera,
        str(semestre),
        CICLO,
        str(rng.randint(12, 26)),
        f"{rng.uniform(8, 20):.2f}",
        estado,
        _fecha(rng, FMAT_INICIO, FMAT_FIN).strftime("%d/%m/%Y"),
        f"{rng.uniform(200, 2500):.2f}",
    ]


def generar(filas: int, semilla: int, salida: str | Path) -> dict:
    """Genera el CSV y `_resumen.json`; devuelve el resumen."""
    if filas < 0:
        raise ValueError("--filas debe ser >= 0")
    inicio = time.perf_counter()
    salida = Path(salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(semilla)
    catalogo = cargar_catalogo()
    sha = hashlib.sha256()

    mutaciones: Counter[str] = Counter()
    mutaciones_detalle: Counter[str] = Counter()
    lineas_totales = duplicados = truncadas = vacias = mutados = invalidas = 0

    with salida.open("wb") as archivo:
        bloque: list[str] = [SEPARADOR.join(CAMPOS_ORIGEN)]

        def volcar() -> None:
            datos = ("\n".join(bloque) + "\n").encode("utf-8")
            sha.update(datos)
            archivo.write(datos)
            bloque.clear()

        for i in range(filas):
            campos = _registro_limpio(i, rng, catalogo)
            rechazo = False
            sorteo = rng.random()
            if sorteo < TASA_TRUNCADA:
                linea = SEPARADOR.join(campos[:15])
                truncadas += 1
                rechazo = True
            else:
                if sorteo < TASA_TRUNCADA + TASA_MUTACION:
                    tipo = rng.choice(TIPOS_MUTACION)
                    variante, valida, mutar = rng.choice(MUTACIONES[tipo])
                    mutar(campos)
                    mutados += 1
                    mutaciones[tipo] += 1
                    mutaciones_detalle[f"{tipo}.{variante}"] += 1
                    rechazo = not valida
                linea = SEPARADOR.join(campos)
            bloque.append(linea)
            lineas_totales += 1
            invalidas += rechazo
            if rng.random() < TASA_DUPLICADO:
                bloque.append(linea)
                lineas_totales += 1
                duplicados += 1
                invalidas += rechazo
            if rng.random() < TASA_VACIA:
                bloque.append("")
                lineas_totales += 1
                vacias += 1
                invalidas += 1
            if len(bloque) >= TAMANIO_BLOQUE:
                volcar()
        if bloque:
            volcar()

    resumen = {
        "archivo": salida.name,
        "semilla": semilla,
        "filas_registros": filas,
        "lineas_totales": lineas_totales,
        "lineas_no_vacias": lineas_totales - vacias,
        "duplicados_esperados": duplicados,
        "estructuras_invalidas": truncadas + vacias,
        "lineas_vacias": vacias,
        "registros_mutados": mutados,
        "mutaciones": dict(sorted(mutaciones.items())),
        "mutaciones_detalle": dict(sorted(mutaciones_detalle.items())),
        "lineas_invalidas_esperadas": invalidas,
        "tasa_rechazo_esperada": round(invalidas / lineas_totales, 6) if lineas_totales else 0.0,
        "sha256": sha.hexdigest(),
        "segundos_generacion": round(time.perf_counter() - inicio, 3),
    }
    (salida.parent / "_resumen.json").write_text(
        json.dumps(resumen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return resumen


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Genera el CSV sintético de matrícula.")
    parser.add_argument("--filas", type=int, default=1_000_000, help="Registros base (default 1000000)")
    parser.add_argument("--semilla", type=int, default=SEMILLA_DEFECTO, help="Semilla (default 42)")
    parser.add_argument("--salida", type=Path, default=SALIDA_DEFECTO, help="Ruta del CSV")
    args = parser.parse_args(argv)
    resumen = generar(args.filas, args.semilla, args.salida)
    print(json.dumps({k: v for k, v in resumen.items() if k != "mutaciones_detalle"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
