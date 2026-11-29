"""Validación de las tablas de data/processed contra sus contratos de calidad.

Los contratos están en ``health_data.calidad.contratos``. Este módulo es la entrada por línea de
comandos (``make validar``) y conserva las funciones de antes para la tabla final.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

from health_data.calidad import (
    Comprobacion,
    Contexto,
    ReporteValidacion,
    validar,
    validar_archivo,
)
from health_data.calidad.contratos import ARCHIVO_FINAL, CONTRATOS
from health_data.config import ARCHIVO_TABLA_FINAL, PROCESSED_DATA_DIR

__all__ = ["Comprobacion", "ReporteValidacion", "main", "validar_archivo_procesado", "validar_tabla_final"]


def validar_tabla_final(tabla: pd.DataFrame, contexto: Contexto | None = None) -> ReporteValidacion:
    """Valida la tabla final de accesibilidad contra su contrato."""
    return validar(tabla, ARCHIVO_FINAL, contexto)


def validar_archivo_procesado(ruta: Path | None = None, contexto: Contexto | None = None) -> ReporteValidacion:
    """Lee un archivo de data/processed (por omisión, la tabla final) y lo valida."""
    return validar_archivo(ruta or ARCHIVO_TABLA_FINAL, contexto)


def main(argv: list[str] | None = None) -> int:
    """Valida cada tabla de data/processed que tenga contrato; código 1 si alguna tiene errores."""
    parser = argparse.ArgumentParser(
        prog="python -m health_data.validacion",
        description="Valida las tablas de data/processed contra sus contratos de calidad.",
    )
    parser.add_argument("--archivo", type=Path, default=None, help="Valida solo este archivo.")
    parser.add_argument("--verboso", action="store_true", help="Muestra también las comprobaciones que se cumplen.")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.CRITICAL, format="%(message)s")

    rutas = [args.archivo] if args.archivo else [PROCESSED_DATA_DIR / nombre for nombre in CONTRATOS]
    reportes = [validar_archivo(ruta) for ruta in rutas if args.archivo or ruta.exists()]
    if not reportes:
        print("No hay tablas que validar en data/processed; corra `make data` primero.")
        return 1

    for reporte in reportes:
        estado = "PASA" if reporte.paso else "FALLA"
        print(f"[{estado}] {reporte.resumen()}")
        for comprobacion in reporte.comprobaciones if args.verboso else reporte.fallidas:
            print(f"    [{comprobacion.simbolo}] {comprobacion.nombre}: {comprobacion.detalle}")

    errores = sum(len(r.errores) for r in reportes)
    advertencias = sum(len(r.advertencias) for r in reportes)
    print(f"\n{len(reportes)} tablas: {errores} errores y {advertencias} advertencias.")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
