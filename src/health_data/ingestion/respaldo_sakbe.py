"""Respaldo y restauración del caché de SAKBÉ (data/interim/sakbe_cache.sqlite).

El caché guarda las respuestas de la API de Ruteo; regenerarlo cuesta días de cuota y sin él
nadie más puede reproducir la tabla final. No contiene los tokens, solo una huella corta de cada uno.

- ``make respaldo-sakbe`` crea una copia comprimida en data/respaldos/ y la registra en
  catalog/respaldos.csv. La copia se sube a mano a la carpeta compartida del equipo.
- ``make restaurar-sakbe ARCHIVO=...`` revisa que el archivo descargado sea un respaldo registrado
  e intacto, y lo coloca en data/interim/. No reemplaza un caché distinto sin ``--forzar``, y aun
  así guarda una copia del anterior.
- ``make restaurar-sakbe`` sin ARCHIVO baja el último respaldo publicado (columna ``url`` del
  registro, por ejemplo un archivo de un Release de GitHub), verifica su huella y lo coloca.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import requests

from health_data.config import PROJECT_ROOT
from health_data.ingestion.sakbe import ARCHIVO_CACHE, resumen_cache
from health_data.trazabilidad import huella, ruta_relativa

DIR_RESPALDOS = PROJECT_ROOT / "data" / "respaldos"
REGISTRO_RESPALDOS = PROJECT_ROOT / "catalog" / "respaldos.csv"
COLUMNAS_RESPALDOS = [
    "id_respaldo",
    "fecha_respaldo",
    "archivo",
    "huella_archivo",
    "huella_contenido",
    "respuestas",
    "exitosas",
    "primera_consulta",
    "ultima_consulta",
    "url",
    "notas",
]


class ErrorDeRespaldo(RuntimeError):
    """El respaldo no se pudo crear o restaurar sin riesgo."""


def leer_respaldos(registro: Path | None = None) -> list[dict[str, str]]:
    """Respaldos registrados en catalog/respaldos.csv."""
    registro = registro or REGISTRO_RESPALDOS
    if not registro.exists():
        return []
    with registro.open(newline="", encoding="utf-8") as archivo:
        return list(csv.DictReader(archivo))


def _registrar(fila: dict[str, str], registro: Path) -> None:
    nuevo = not registro.exists()
    registro.parent.mkdir(parents=True, exist_ok=True)
    with registro.open("a", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, COLUMNAS_RESPALDOS, lineterminator="\n")
        if nuevo:
            escritor.writeheader()
        escritor.writerow(fila)


def respaldar(
    origen: Path | None = None,
    destino_dir: Path | None = None,
    registro: Path | None = None,
) -> Path | None:
    """Comprime una copia del caché y la registra; None si es igual al último respaldo."""
    origen = origen or ARCHIVO_CACHE
    destino_dir = destino_dir or DIR_RESPALDOS
    registro = registro or REGISTRO_RESPALDOS
    if not origen.exists():
        raise ErrorDeRespaldo(f"No existe el caché {origen}.")

    destino_dir.mkdir(parents=True, exist_ok=True)
    fecha = datetime.now().astimezone()
    copia = destino_dir / f".sakbe_cache_{fecha:%Y%m%dT%H%M%S}.sqlite"
    # La API de respaldo de SQLite da una copia consistente aunque el caché esté abierto
    with sqlite3.connect(f"file:{origen.resolve().as_posix()}?mode=ro", uri=True) as fuente, \
            sqlite3.connect(copia) as destino:
        fuente.backup(destino)
    try:
        resumen = resumen_cache(copia)
        anteriores = leer_respaldos(registro)
        if anteriores and anteriores[-1]["huella_contenido"] == resumen["huella_contenido"]:
            print(
                f"El caché es igual al último respaldo ({anteriores[-1]['archivo']}, "
                f"{anteriores[-1]['fecha_respaldo']}); no hace falta otro."
            )
            return None
        comprimido = destino_dir / f"sakbe_cache_{fecha:%Y%m%dT%H%M%S}.sqlite.gz"
        with copia.open("rb") as entrada, gzip.open(comprimido, "wb") as salida:
            shutil.copyfileobj(entrada, salida)
    finally:
        copia.unlink(missing_ok=True)

    _registrar(
        {
            "id_respaldo": f"SAKBE_{fecha:%Y%m%dT%H%M%S}",
            "fecha_respaldo": fecha.isoformat(timespec="seconds"),
            "archivo": comprimido.name,
            "huella_archivo": huella(comprimido),
            "huella_contenido": resumen["huella_contenido"],
            "respuestas": str(resumen["respuestas"]),
            "exitosas": str(resumen["exitosas"]),
            "primera_consulta": resumen["primera_consulta"] or "",
            "ultima_consulta": resumen["ultima_consulta"] or "",
            "url": "",
            "notas": "",
        },
        registro,
    )
    return comprimido


def restaurar(
    archivo: Path,
    destino: Path | None = None,
    registro: Path | None = None,
    *,
    forzar: bool = False,
) -> Path:
    """Coloca un respaldo registrado como caché, después de verificar que esté intacto."""
    destino = destino or ARCHIVO_CACHE
    registro = registro or REGISTRO_RESPALDOS
    if not archivo.exists():
        raise ErrorDeRespaldo(f"No existe el archivo {archivo}.")

    actual = huella(archivo)
    fila = next((f for f in leer_respaldos(registro) if f["huella_archivo"] == actual), None)
    if fila is None:
        raise ErrorDeRespaldo(
            f"{archivo.name} no coincide con ningún respaldo de {registro.name}. "
            "Puede estar incompleto o ser de otra versión; vuelva a descargarlo."
        )

    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + ".restaurando")
    try:
        with gzip.open(archivo, "rb") as entrada, temporal.open("wb") as salida:
            shutil.copyfileobj(entrada, salida)
        resumen = resumen_cache(temporal)
        if resumen["huella_contenido"] != fila["huella_contenido"]:
            raise ErrorDeRespaldo(f"El contenido de {archivo.name} no es el registrado.")

        if destino.exists():
            existente = resumen_cache(destino)
            if existente["huella_contenido"] == fila["huella_contenido"]:
                print(f"{ruta_relativa(destino)} ya tiene este respaldo; no se cambió nada.")
                return destino
            if not forzar:
                raise ErrorDeRespaldo(
                    f"Ya existe {ruta_relativa(destino)} con {existente['respuestas']:,} respuestas, distinto "
                    "del respaldo. Use --forzar para reemplazarlo (se guarda una copia del actual)."
                )
            anterior = destino.with_name(f"{destino.stem}.anterior-{datetime.now():%Y%m%dT%H%M%S}{destino.suffix}")
            destino.rename(anterior)
            print(f"El caché anterior quedó en {ruta_relativa(anterior)}.")
        temporal.replace(destino)
    finally:
        temporal.unlink(missing_ok=True)
    return destino


def ultimo_publicado(registro: Path | None = None) -> dict[str, str] | None:
    """El respaldo más reciente que tiene URL de publicación, o None."""
    publicados = [f for f in leer_respaldos(registro) if f.get("url")]
    return publicados[-1] if publicados else None


def descargar_publicado(fila: dict[str, str], destino_dir: Path | None = None) -> Path:
    """Baja el respaldo de su URL a data/respaldos/ (si no estaba ya) y verifica su huella."""
    destino_dir = destino_dir or DIR_RESPALDOS
    destino_dir.mkdir(parents=True, exist_ok=True)
    archivo = destino_dir / fila["archivo"]
    if archivo.exists() and huella(archivo) == fila["huella_archivo"]:
        print(f"{ruta_relativa(archivo)} ya estaba descargado.")
        return archivo

    parcial = archivo.with_name(archivo.name + ".part")
    print(f"Descargando {fila['archivo']} de {fila['url']}...")
    try:
        with requests.get(fila["url"], stream=True, timeout=120) as respuesta:
            respuesta.raise_for_status()
            with parcial.open("wb") as salida:
                for bloque in respuesta.iter_content(chunk_size=1 << 20):
                    salida.write(bloque)
    except requests.RequestException as exc:
        parcial.unlink(missing_ok=True)
        raise ErrorDeRespaldo(f"No se pudo descargar {fila['url']}: {exc}") from exc
    if huella(parcial) != fila["huella_archivo"]:
        parcial.unlink(missing_ok=True)
        raise ErrorDeRespaldo(f"Lo descargado de {fila['url']} no tiene la huella registrada; no se usa.")
    parcial.replace(archivo)
    return archivo


def restaurar_publicado(
    destino: Path | None = None, registro: Path | None = None, *, forzar: bool = False, destino_dir: Path | None = None
) -> Path:
    """Baja el último respaldo publicado y lo coloca como caché."""
    fila = ultimo_publicado(registro)
    if fila is None:
        raise ErrorDeRespaldo(
            "No hay ningún respaldo publicado en catalog/respaldos.csv (columna url). Restaure uno descargado "
            "a mano con ARCHIVO=... o consulte SAKBÉ con `make rutas` (necesita tokens)."
        )
    archivo = descargar_publicado(fila, destino_dir)
    return restaurar(archivo, destino, registro, forzar=forzar)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m health_data.ingestion.respaldo_sakbe",
        description="Respalda o restaura el caché de SAKBÉ.",
    )
    sub = parser.add_subparsers(dest="accion", required=True)
    sub.add_parser("respaldar", help="Crea una copia comprimida en data/respaldos/ y la registra.")
    rest = sub.add_parser("restaurar", help="Coloca un respaldo en data/interim/ (sin archivo, baja el último publicado).")
    rest.add_argument("archivo", type=Path, nargs="?", help="Ruta del .sqlite.gz; si se omite, se baja el publicado.")
    rest.add_argument("--forzar", action="store_true", help="Reemplaza un caché distinto (guarda una copia).")
    args = parser.parse_args(argv)

    try:
        if args.accion == "respaldar":
            comprimido = respaldar()
            if comprimido is not None:
                fila = leer_respaldos()[-1]
                print(f"Respaldo: {ruta_relativa(comprimido)} ({comprimido.stat().st_size / 1e6:.1f} MB)")
                print(f"  Respuestas: {int(fila['respuestas']):,} ({int(fila['exitosas']):,} con ruta)")
                print(f"  Consultas del {fila['primera_consulta']} al {fila['ultima_consulta']}")
                print(f"  Huella: {fila['huella_archivo']}")
                print(f"Registrado en {ruta_relativa(REGISTRO_RESPALDOS)}.")
                print(
                    "Siguiente paso: publicar el archivo (por ejemplo, en el Release de la versión), anotar su URL en "
                    "la columna url del registro y hacer commit del registro."
                )
        else:
            destino = (
                restaurar(args.archivo, forzar=args.forzar) if args.archivo else restaurar_publicado(forzar=args.forzar)
            )
            resumen = resumen_cache(destino)
            print(f"Caché listo en {ruta_relativa(destino)}: {resumen['respuestas']:,} respuestas.")
    except ErrorDeRespaldo as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
