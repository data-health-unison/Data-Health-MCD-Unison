"""Paquete con los datos procesados que necesita el tablero, para desplegarlo sin correr el pipeline.

En la nube (Streamlit Community Cloud), ``data/processed/`` no existe: no está en git. Correr ahí el pipeline
completo sería lento y frágil. En cambio, se publica junto con cada versión un paquete con lo que el tablero lee:
la tabla final, el ranking de la simulación, la cartografía, las tablas que usa el modelo y el manifiesto y el
reporte de calidad de esa corrida.

- ``make paquete-tablero`` lo crea en ``data/paquetes/`` y lo registra en ``catalog/paquetes_tablero.csv``
  con su huella. El archivo se adjunta al Release de la versión y su URL se anota en el registro.
- El tablero llama a ``asegurar_datos()`` al arrancar: si falta la tabla final y está activada la variable
  ``HEALTH_DATA_DATOS_PUBLICADOS=1``, baja el último paquete publicado, verifica su huella y lo extrae.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import tarfile
from datetime import datetime
from pathlib import Path

import requests

from health_data import __version__
from health_data.config import ARCHIVO_TABLA_FINAL, PROCESSED_DATA_DIR, PROJECT_ROOT
from health_data.trazabilidad import huella, ruta_relativa

DIR_PAQUETES = PROJECT_ROOT / "data" / "paquetes"
REGISTRO_PAQUETES = PROJECT_ROOT / "catalog" / "paquetes_tablero.csv"
VARIABLE_ACTIVACION = "HEALTH_DATA_DATOS_PUBLICADOS"
COLUMNAS_REGISTRO = ["id_paquete", "version", "fecha", "archivo", "huella_archivo", "archivos", "url", "notas"]
# Lo que lee el tablero, relativo a data/processed/
CONTENIDO = [
    "accesibilidad_localidades.parquet",
    "simulacion_ubicaciones.parquet",
    "inegi-pop-001_localidades.parquet",
    "coneval-acc-001_localidades.parquet",
    "geografia/sonora_municipios.geojson",
    "geografia/mexico_entidades.geojson",
    "manifiesto.json",
    "reportes/ultimo.md",
]


class ErrorDePaquete(RuntimeError):
    """El paquete no se pudo crear, descargar o extraer sin riesgo."""


def leer_registro(registro: Path | None = None) -> list[dict[str, str]]:
    registro = registro or REGISTRO_PAQUETES
    if not registro.exists():
        return []
    with registro.open(newline="", encoding="utf-8") as archivo:
        return list(csv.DictReader(archivo))


def _escribir_registro(filas: list[dict[str, str]], registro: Path) -> None:
    registro.parent.mkdir(parents=True, exist_ok=True)
    with registro.open("w", newline="", encoding="utf-8") as archivo:
        escritor = csv.DictWriter(archivo, COLUMNAS_REGISTRO, lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(filas)


def empaquetar(procesados: Path | None = None, destino_dir: Path | None = None, registro: Path | None = None) -> Path:
    """Crea ``tablero_v<versión>.tar.gz`` con los datos del tablero y lo registra con su huella."""
    procesados = procesados or PROCESSED_DATA_DIR
    destino_dir = destino_dir or DIR_PAQUETES
    registro = registro or REGISTRO_PAQUETES
    faltan = [c for c in CONTENIDO if not (procesados / c).exists()]
    if faltan:
        raise ErrorDePaquete(f"Faltan archivos para el paquete: {', '.join(faltan)}. Corra `make data` primero.")

    destino_dir.mkdir(parents=True, exist_ok=True)
    archivo = destino_dir / f"tablero_v{__version__}.tar.gz"
    with tarfile.open(archivo, "w:gz") as paquete:
        for contenido in CONTENIDO:
            # Dentro del paquete, las rutas son relativas a la raíz del proyecto: data/processed/...
            paquete.add(procesados / contenido, arcname=f"data/processed/{contenido}")

    fecha = datetime.now().astimezone()
    filas = [f for f in leer_registro(registro) if f["version"] != __version__]  # Un paquete por versión
    filas.append(
        {
            "id_paquete": f"TABLERO_v{__version__}",
            "version": __version__,
            "fecha": fecha.isoformat(timespec="seconds"),
            "archivo": archivo.name,
            "huella_archivo": huella(archivo),
            "archivos": str(len(CONTENIDO)),
            "url": "",
            "notas": "",
        }
    )
    _escribir_registro(filas, registro)
    return archivo


def _extraer(archivo: Path, raiz: Path) -> None:
    """Extrae solo archivos regulares dentro de data/processed/ (el filtro "data" evita rutas peligrosas)."""
    with tarfile.open(archivo, "r:gz") as paquete:
        for miembro in paquete.getmembers():
            if not miembro.name.startswith("data/processed/") or ".." in Path(miembro.name).parts:
                raise ErrorDePaquete(f"El paquete trae una ruta inesperada: {miembro.name}")
        paquete.extractall(raiz, filter="data")


def asegurar_datos(
    *, raiz: Path | None = None, registro: Path | None = None, forzar: bool = False, destino_dir: Path | None = None
) -> bool:
    """Si falta la tabla final, baja el último paquete publicado, verifica su huella y lo extrae.

    Solo actúa con ``HEALTH_DATA_DATOS_PUBLICADOS=1`` (o ``forzar``), para que en una computadora con el
    pipeline nunca se mezclen datos publicados con los propios. Devuelve True si los datos quedaron listos.
    """
    raiz = raiz or PROJECT_ROOT
    tabla_final = raiz / ARCHIVO_TABLA_FINAL.relative_to(PROJECT_ROOT)
    if tabla_final.exists():
        return True
    if not (forzar or os.environ.get(VARIABLE_ACTIVACION) == "1"):
        return False
    publicados = [f for f in leer_registro(registro) if f.get("url")]
    if not publicados:
        raise ErrorDePaquete("No hay ningún paquete del tablero publicado en catalog/paquetes_tablero.csv (columna url).")
    fila = publicados[-1]

    destino_dir = destino_dir or (raiz / "data" / "paquetes")
    destino_dir.mkdir(parents=True, exist_ok=True)
    archivo = destino_dir / fila["archivo"]
    if not (archivo.exists() and huella(archivo) == fila["huella_archivo"]):
        parcial = archivo.with_name(archivo.name + ".part")
        try:
            with requests.get(fila["url"], stream=True, timeout=120) as respuesta:
                respuesta.raise_for_status()
                with parcial.open("wb") as salida:
                    for bloque in respuesta.iter_content(chunk_size=1 << 20):
                        salida.write(bloque)
        except requests.RequestException as exc:
            parcial.unlink(missing_ok=True)
            raise ErrorDePaquete(f"No se pudo descargar {fila['url']}: {exc}") from exc
        if huella(parcial) != fila["huella_archivo"]:
            parcial.unlink(missing_ok=True)
            raise ErrorDePaquete(f"Lo descargado de {fila['url']} no tiene la huella registrada; no se usa.")
        parcial.replace(archivo)
    _extraer(archivo, raiz)
    return tabla_final.exists()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m health_data.paquete_tablero", description="Paquete de datos del tablero.")
    sub = parser.add_subparsers(dest="accion", required=True)
    sub.add_parser("crear", help="Crea el paquete de esta versión en data/paquetes/ y lo registra.")
    sub.add_parser("descargar", help="Baja y extrae el último paquete publicado si falta la tabla final.")
    args = parser.parse_args(argv)
    try:
        if args.accion == "crear":
            archivo = empaquetar()
            fila = leer_registro()[-1]
            print(f"Paquete: {ruta_relativa(archivo)} ({archivo.stat().st_size / 1e6:.1f} MB, {fila['archivos']} archivos)")
            print(f"  Huella: {fila['huella_archivo']}")
            print("Siguiente paso: adjuntarlo al Release de la versión y anotar su URL en catalog/paquetes_tablero.csv.")
        else:
            listo = asegurar_datos(forzar=True)
            print("Datos del tablero listos." if listo else "No se pudieron dejar listos los datos del tablero.")
            return 0 if listo else 1
    except ErrorDePaquete as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
