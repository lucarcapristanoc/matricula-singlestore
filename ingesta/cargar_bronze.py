"""CLI de carga manual (`carga_cli`) y de aplicación de DDL.

    python -m ingesta.cargar_bronze --ddl [--crear-bases]      # migraciones (CD)
    python -m ingesta.cargar_bronze --archivo data/landing/matricula.csv
    python -m ingesta.cargar_bronze --archivo ... --solo-bronze
    python -m ingesta.cargar_bronze --archivo ... --cod-ejecucion <uuid>   # reanudar corrida INICIADA
"""

from __future__ import annotations

import argparse
import json
import logging
import uuid
from pathlib import Path

from comun.conexion import sesion
from comun.config import cargar_configuracion
from comun.constantes import ESTADO_EXITOSO
from control.registro import RegistroControl
from ingesta.migraciones import aplicar_migraciones

ARCHIVO_DEFECTO = Path("data/landing/matricula.csv")


def aplicar_ddl(crear_bases: bool) -> list[str]:
    config = cargar_configuracion()
    with sesion(config) as cx:
        aplicadas = aplicar_migraciones(cx, config.resolutor, crear_bases=crear_bases)
        RegistroControl(cx, config.resolutor).asegurar_ejecucion_inicial()
    return aplicadas


def ejecutar_cli(ruta: Path, cod_ejecucion: str, solo_bronze: bool) -> dict:
    from orquestacion.pipeline import abrir_ejecucion, paso_bronze, paso_calidad, paso_transformaciones

    if not ruta.exists():
        raise FileNotFoundError(f"No existe {ruta}; generarlo con python -m generador.generar_matricula")
    with abrir_ejecucion(cod_ejecucion, nueva=True) as ctx:
        resultado = {"cod_ejecucion": cod_ejecucion, "clv_ejecucion": ctx.clv}
        resultado["bronze"] = paso_bronze(ctx, ruta, cod_proceso="carga_cli")
        if solo_bronze:
            ctx.registro.finalizar_ejecucion(ctx.clv, ESTADO_EXITOSO)
            return resultado
        transformacion = paso_transformaciones(ctx)
        resultado["calidad"] = paso_calidad(ctx, transformacion, ruta)
    return resultado


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Carga BRONZE y aplica DDL en SingleStore Helios.")
    parser.add_argument("--ddl", action="store_true", help="Aplica migraciones pendientes y termina")
    parser.add_argument("--crear-bases", action="store_true", help="Con --ddl: crea las 4 bases (administrador)")
    parser.add_argument("--archivo", type=Path, default=ARCHIVO_DEFECTO)
    parser.add_argument("--cod-ejecucion", default=None, help="UUID de corrida (default: nuevo)")
    parser.add_argument("--solo-bronze", action="store_true", help="Solo carga BRONZE (sin SILVER/GOLD)")
    args = parser.parse_args(argv)

    if args.ddl:
        aplicadas = aplicar_ddl(args.crear_bases)
        print(json.dumps({"migraciones_aplicadas": aplicadas}, ensure_ascii=False))
        return 0
    resultado = ejecutar_cli(args.archivo, args.cod_ejecucion or str(uuid.uuid4()), args.solo_bronze)
    print(json.dumps(resultado, ensure_ascii=False, default=str, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
