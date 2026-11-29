"""Cada diccionario de references/ explica exactamente las columnas que tiene su tabla.

El contrato (calidad/contratos.py) dice qué columnas hay y qué debe cumplir cada una; el diccionario
dice qué significa cada una y se escribe a mano. Si alguien agrega, quita o renombra una columna en el
contrato y no en el diccionario (o al revés), esta prueba falla y dice cuál.
"""

import re

import pytest

from health_data.calidad.contratos import CONTRATOS
from health_data.config import PROJECT_ROOT

REFERENCIAS = PROJECT_ROOT / "references"


def columnas_del_diccionario(texto: str, archivo: str) -> list[str]:
    """Columnas de la tabla «| Columna | ...» del diccionario.

    Si el diccionario describe varias tablas (como el del Marco Geoestadístico), se toma la tabla que está
    bajo el encabezado con el nombre del archivo.
    """
    seccion = re.search(rf"^#+ `?{re.escape(archivo)}`?\s*$", texto, re.M)
    if seccion:
        texto = texto[seccion.end():]
    lineas = texto.splitlines()
    inicio = next(i for i, linea in enumerate(lineas) if re.match(r"^\|\s*Columna\s*\|", linea))
    columnas = []
    for linea in lineas[inicio + 2:]:  # Después del encabezado y de la línea |---|
        if not linea.startswith("|"):
            break
        columnas.append(linea.split("|")[1].strip().strip("`"))
    return columnas


@pytest.mark.parametrize("contrato", CONTRATOS.values(), ids=lambda c: c.archivo)
def test_diccionario_tiene_las_columnas_del_contrato(contrato) -> None:
    assert contrato.diccionario, f"{contrato.archivo} no dice cuál es su diccionario en contratos.py"
    ruta = REFERENCIAS / contrato.diccionario
    assert ruta.exists(), f"No existe references/{contrato.diccionario}"

    en_diccionario = columnas_del_diccionario(ruta.read_text(encoding="utf-8"), contrato.archivo)
    en_contrato = list(contrato.esquema.columns)

    faltan = [c for c in en_contrato if c not in en_diccionario]
    sobran = [c for c in en_diccionario if c not in en_contrato]
    repetidas = sorted({c for c in en_diccionario if en_diccionario.count(c) > 1})
    assert not (faltan or sobran or repetidas), (
        f"references/{contrato.diccionario} no coincide con el contrato de {contrato.archivo}: "
        f"faltan {faltan}, sobran {sobran}, repetidas {repetidas}. Actualice el diccionario."
    )


def test_lee_la_seccion_de_cada_tabla() -> None:
    """En un diccionario con varias tablas, cada una se lee desde su propia sección."""
    texto = """# Diccionario

### a.parquet

| Columna | Tipo |
|---|---|
| `x` | texto |

### b.parquet

| Columna | Tipo |
|---|---|
| y | entero |
| z | entero |
"""
    assert columnas_del_diccionario(texto, "a.parquet") == ["x"]
    assert columnas_del_diccionario(texto, "b.parquet") == ["y", "z"]
    assert columnas_del_diccionario(texto, "otra.parquet") == ["x"]
