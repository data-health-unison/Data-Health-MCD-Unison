"""Reproduce la tabla final desde cero, sin tokens de SAKBÉ.

Es el comando de la "ruta corta" del README:

1. Si no hay caché de SAKBÉ, baja el último respaldo publicado (catalog/respaldos.csv) y verifica su
   huella. Con el caché, el ruteo usa las rutas ya consultadas y no gasta cuota.
2. Corre el pipeline completo: descarga las fuentes públicas (INEGI, Secretaría de Salud, CONEVAL), las
   procesa, valida cada tabla contra su contrato y deja el manifiesto y el reporte de calidad.

Termina con código 1 si algo falla o si alguna tabla no cumple su contrato.

Uso: ``make reproducir``, o con Docker: ``docker compose run --rm app python -m health_data.reproducir``.
"""

from __future__ import annotations

import argparse
import logging
import sys

from health_data import pipeline
from health_data.ingestion.respaldo_sakbe import ErrorDeRespaldo, restaurar_publicado
from health_data.ingestion.sakbe import ARCHIVO_CACHE


def asegurar_cache() -> bool:
    """True si hay caché de SAKBÉ (el que ya estaba o el publicado, recién restaurado)."""
    if ARCHIVO_CACHE.exists():
        print(f"Caché de SAKBÉ: ya existe ({ARCHIVO_CACHE.name}); se usa ese.")
        return True
    print("Caché de SAKBÉ: no existe; se baja el último respaldo publicado.")
    try:
        restaurar_publicado()
    except ErrorDeRespaldo as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m health_data.reproducir",
        description="Reproduce la tabla final desde cero: restaura el caché de SAKBÉ publicado y corre el pipeline.",
    )
    parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")

    if not asegurar_cache():
        print(
            "Sin el caché, el ruteo no tiene rutas: la tabla final no se puede reproducir. Revise el error de arriba.",
            file=sys.stderr,
        )
        return 1
    return pipeline.main([])


if __name__ == "__main__":
    sys.exit(main())
