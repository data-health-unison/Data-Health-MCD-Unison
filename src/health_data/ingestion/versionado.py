"""Versionado de los datos crudos con DVC (solo el equipo; el público descarga de los sitios oficiales).

Git guarda un puntero por crudo (data/raw/<archivo>.dvc) con su huella y tamaño; los archivos viven en
un almacén que cada quien configura en su máquina (.dvc/config.local, fuera de git). Así cada commit y
cada tag fijan exactamente qué crudos se usaron, sin subir datos al repositorio.

- ``make configurar-almacen RUTA=...``: apunta DVC al almacén, una carpeta local (su copia de referencia se sube
  a mano a la carpeta compartida del equipo en Google Drive); también acepta s3://, gs://, etc.
- ``make versionar-crudos``: después de descargar una versión nueva de una fuente, revisa que cada crudo
  vigente de catalog/ingestions.csv tenga la huella registrada y actualiza su puntero.
- ``make subir-crudos``: sube al almacén los crudos de los punteros actuales.
- ``make bajar-crudos``: baja del almacén los crudos exactos del commit en el que estás y comprueba sus
  huellas contra el catálogo de ese mismo commit.

Requiere DVC: ``make install-datos``.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

from health_data.config import PROJECT_ROOT
from health_data.ingestion.descarga import REGISTRO, leer_registro
from health_data.trazabilidad import huella, ruta_relativa

NOMBRE_ALMACEN = "equipo"


class ErrorDeVersionado(Exception):
    """Algo impide versionar, subir o bajar los crudos; el mensaje dice qué hacer."""


def crudos_vigentes(filas: list[dict[str, str]] | None = None) -> dict[str, str]:
    """Crudo vigente de cada fuente (su última descarga correcta): ruta relativa -> huella SHA-256."""
    ultima: dict[str, dict[str, str]] = {}
    for fila in leer_registro() if filas is None else filas:
        if fila.get("estado", "ok") == "ok":
            ultima[fila["id_fuente"]] = fila
    return {f["ruta_crudo"]: f["huella"] for f in ultima.values()}


def punteros(raiz: Path | None = None) -> set[str]:
    """Crudos con puntero de DVC en data/raw, como rutas relativas del crudo (sin el ``.dvc``)."""
    raiz = raiz or PROJECT_ROOT
    return {ruta_relativa(p.with_suffix(""), raiz) for p in (raiz / "data" / "raw").glob("*.dvc")}


def leer_puntero(ruta: Path) -> dict[str, str]:
    """Campos ``md5``, ``size`` y ``path`` de un puntero de DVC de un solo archivo."""
    return dict(re.findall(r"^[- ] (md5|size|path): (.+)$", ruta.read_text(encoding="utf-8"), re.MULTILINE))


def revisar_huellas(vigentes: dict[str, str], raiz: Path | None = None) -> list[str]:
    """Problemas de los crudos vigentes en disco: faltantes o con una huella distinta a la registrada."""
    raiz = raiz or PROJECT_ROOT
    problemas = []
    for ruta, esperada in sorted(vigentes.items()):
        archivo = raiz / ruta
        if not archivo.exists():
            problemas.append(f"{ruta}: no existe")
        elif huella(archivo) != esperada:
            problemas.append(f"{ruta}: su huella no es la registrada en {ruta_relativa(REGISTRO)}")
    return problemas


def _dvc(*argumentos: str, capturar: bool = False) -> subprocess.CompletedProcess[str]:
    if importlib.util.find_spec("dvc") is None:
        raise ErrorDeVersionado("DVC no está instalado; instálalo con: make install-datos")
    entorno = {**os.environ, "DVC_NO_ANALYTICS": "1"}
    return subprocess.run(
        [sys.executable, "-m", "dvc", *argumentos],
        cwd=PROJECT_ROOT,
        env=entorno,
        text=True,
        capture_output=capturar,
        check=False,
    )


def _exigir_almacen() -> None:
    if _dvc("remote", "default", capturar=True).returncode != 0:
        raise ErrorDeVersionado(
            'No hay almacén configurado. Configúralo una vez con: make configurar-almacen RUTA="..."'
        )


def _correr(*argumentos: str) -> None:
    if _dvc(*argumentos).returncode != 0:
        raise ErrorDeVersionado(f"falló: dvc {' '.join(argumentos)}")


def configurar_almacen(ruta: str) -> str:
    """Apunta DVC al almacén solo en esta máquina. Una carpeta local se guarda como ruta absoluta."""
    if "://" not in ruta:
        carpeta = Path(ruta).expanduser().resolve()
        if not carpeta.parent.exists():
            raise ErrorDeVersionado(f"no existe la carpeta {carpeta.parent}; revisa la ruta")
        ruta = str(carpeta)
    _correr("remote", "add", "--local", "--default", "--force", NOMBRE_ALMACEN, ruta)
    return ruta


def versionar() -> list[str]:
    """Actualiza los punteros de los crudos vigentes y quita los de crudos que ya no lo son."""
    vigentes = crudos_vigentes()
    problemas = revisar_huellas(vigentes)
    if problemas:
        raise ErrorDeVersionado("no se versiona nada:\n  " + "\n  ".join(problemas))
    _correr("add", "--quiet", *sorted(vigentes))
    for viejo in sorted(punteros() - set(vigentes)):
        _correr("remove", "--quiet", f"{viejo}.dvc")
    return sorted(vigentes)


def subir() -> None:
    """Sube al almacén los crudos de los punteros actuales."""
    _exigir_almacen()
    _correr("push")


def bajar() -> None:
    """Baja del almacén los crudos de este commit y los compara con el catálogo de este commit."""
    _exigir_almacen()
    _correr("pull")
    problemas = revisar_huellas(crudos_vigentes())
    if problemas:
        raise ErrorDeVersionado(
            "los crudos bajados no coinciden con el catálogo:\n  " + "\n  ".join(problemas)
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m health_data.ingestion.versionado",
        description="Versiona los datos crudos con DVC y los sube o baja del almacén del equipo.",
    )
    sub = parser.add_subparsers(dest="accion", required=True)
    almacen = sub.add_parser("almacen", help="Configura el almacén en esta máquina.")
    almacen.add_argument(
        "ruta",
        help="Carpeta local (p. ej. ~/almacen-crudos/dvc) o s3://, gs://, ...",
    )
    sub.add_parser("versionar", help="Actualiza los punteros de los crudos vigentes.")
    sub.add_parser("subir", help="Sube los crudos al almacén.")
    sub.add_parser("bajar", help="Baja los crudos de este commit y verifica sus huellas.")
    args = parser.parse_args(argv)

    try:
        if args.accion == "almacen":
            ruta = configurar_almacen(args.ruta)
            print(f"Almacén configurado en esta máquina: {ruta}")
            print("Queda en .dvc/config.local (fuera de git). Sigue: make subir-crudos o make bajar-crudos")
        elif args.accion == "versionar":
            crudos = versionar()
            print(f"Punteros al día para {len(crudos)} crudos. Sigue:")
            print("  git add data/raw catalog/ingestions.csv && git commit")
            print("  make subir-crudos")
        elif args.accion == "subir":
            subir()
            print("Crudos en el almacén.")
        else:
            bajar()
            print("Crudos bajados y verificados contra catalog/ingestions.csv.")
    except ErrorDeVersionado as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
