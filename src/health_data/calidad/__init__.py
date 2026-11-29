"""Contratos de calidad de las tablas del proyecto.

Cada tabla de data/processed tiene un contrato (``contratos.py``): un esquema de pandera con sus
columnas, tipos, nulos, claves únicas, rangos y categorías, y reglas propias, también entre tablas.

- ``validar``: comprueba una tabla en memoria y devuelve su reporte.
- ``guardar_validado``: la comprueba antes de guardarla; si tiene errores lanza ``ErrorDeCalidad``
  y no toca el archivo que ya existía.
- ``validar_archivo``: comprueba un archivo ya guardado (por ejemplo, una salida reutilizada).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import pandera.pandas as pa
from pandera.errors import SchemaErrors

from health_data.calidad.base import (
    SEVERIDAD_ADVERTENCIA,
    SEVERIDAD_ERROR,
    Comprobacion,
    Contexto,
    Contrato,
    ErrorDeCalidad,
    ReporteValidacion,
)
from health_data.trazabilidad import guardar_parquet

__all__ = [
    "SEVERIDAD_ADVERTENCIA",
    "SEVERIDAD_ERROR",
    "Comprobacion",
    "Contexto",
    "Contrato",
    "ErrorDeCalidad",
    "ReporteValidacion",
    "contrato_de",
    "explicar",
    "guardar_validado",
    "validar",
    "validar_archivo",
]

EJEMPLOS = 3  # Valores de ejemplo que se muestran por falla


def contrato_de(archivo: str | Path) -> Contrato | None:
    """Contrato registrado para un archivo de data/processed (por su nombre), o None."""
    from health_data.calidad.contratos import CONTRATOS

    return CONTRATOS.get(Path(archivo).name)


def explicar(archivo: str | Path, nombre: str) -> str:
    """Qué revisa la comprobación ``nombre`` del contrato de ``archivo``, en una línea."""
    contrato = contrato_de(archivo)
    if contrato is None:
        return ""
    if nombre == "columnas":
        return "Están todas las columnas del contrato y ninguna de más."
    if nombre in ("filas", "archivo", "lectura", "contrato"):
        return "La tabla existe, se puede leer y tiene filas."
    if nombre in contrato.esquema.columns:
        return f"Columna `{nombre}`: {_describir_columna(contrato.esquema.columns[nombre])}."
    for r in contrato.reglas:
        if getattr(r, "nombre_regla", None) == nombre:
            return r.explicacion
    return nombre  # Reglas de tabla completa del esquema: su nombre ya es la explicación


def _describir_columna(columna: pa.Column) -> str:
    partes = [str(columna.dtype) if columna.dtype is not None else "cualquier tipo"]
    if not columna.nullable:
        partes.append("sin nulos")
    if columna.unique:
        partes.append("sin repetidos")
    partes += [c.error or c.name for c in columna.checks]
    return ", ".join(partes)


def _ejemplos(valores: pd.Series) -> str:
    unicos = list(dict.fromkeys(map(str, valores)))
    texto = ", ".join(unicos[:EJEMPLOS])
    return texto + ("…" if len(unicos) > EJEMPLOS else "")


def _comprobar_esquema(tabla: pd.DataFrame, esquema: pa.DataFrameSchema) -> list[Comprobacion]:
    """Una comprobación por columna del esquema, más la estructura y las reglas de tabla completa."""
    try:
        esquema.validate(tabla, lazy=True)
        fallas = pd.DataFrame(columns=["schema_context", "column", "check", "failure_case", "index"])
    except SchemaErrors as exc:
        fallas = exc.failure_cases

    comprobaciones = []
    de_tabla = fallas[fallas["schema_context"] != "Column"]
    faltan = de_tabla.loc[de_tabla["check"] == "column_in_dataframe", "failure_case"].astype(str).tolist()
    sobran = de_tabla.loc[de_tabla["check"] == "column_in_schema", "failure_case"].astype(str).tolist()
    detalle = (
        f"Las {len(esquema.columns)} columnas del contrato, sin columnas de más."
        if not (faltan or sobran)
        else "; ".join(
            filter(None, [faltan and f"faltan: {', '.join(faltan)}", sobran and f"no están en el contrato: {', '.join(sobran)}"])
        )
    )
    comprobaciones.append(Comprobacion("columnas", not (faltan or sobran), detalle))

    for nombre, columna in esquema.columns.items():
        if nombre in faltan:
            continue
        propias = fallas[(fallas["schema_context"] == "Column") & (fallas["column"] == nombre)]
        if propias.empty:
            comprobaciones.append(Comprobacion(nombre, True, _describir_columna(columna)))
            continue
        motivos = []
        for check, grupo in propias.groupby("check", sort=False):
            etiqueta = {"field_uniqueness": "valores repetidos", "not_nullable": "nulos"}.get(str(check), str(check))
            if str(check).startswith("dtype("):
                motivos.append(f"tipo {grupo['failure_case'].iloc[0]} (se esperaba {columna.dtype})")
            else:
                motivos.append(f"{etiqueta}: {len(grupo):,} filas (por ejemplo {_ejemplos(grupo['failure_case'])})")
        comprobaciones.append(Comprobacion(nombre, False, "; ".join(motivos), valor=len(propias)))

    for check in esquema.checks:
        etiqueta = check.error or check.name
        propias = de_tabla[de_tabla["check"] == etiqueta]
        comprobaciones.append(
            Comprobacion(etiqueta, propias.empty, "Se cumple." if propias.empty else f"{len(propias):,} filas no lo cumplen.")
        )
    return comprobaciones


def validar(
    tabla: pd.DataFrame,
    archivo: str | Path,
    contexto: Contexto | None = None,
    *,
    extras: tuple[Comprobacion, ...] = (),
) -> ReporteValidacion:
    """Comprueba una tabla contra el contrato de su archivo."""
    nombre = Path(archivo).name
    reporte = ReporteValidacion(nombre_dataset=nombre)
    contrato = contrato_de(nombre)
    if contrato is None:
        reporte.agregar(
            Comprobacion("contrato", False, f"{nombre} no tiene contrato en calidad/contratos.py.", severidad=SEVERIDAD_ADVERTENCIA)
        )
        return reporte
    if tabla.empty:
        reporte.agregar(Comprobacion("filas", False, "La tabla está vacía."))
        return reporte

    contexto = contexto or Contexto.del_proyecto()
    for comprobacion in _comprobar_esquema(tabla, contrato.esquema):
        reporte.agregar(comprobacion)
    for regla in contrato.reglas:
        try:
            reporte.agregar(regla(tabla, contexto))
        except Exception as exc:  # Una regla que no se puede evaluar no debe ocultar las demás
            reporte.agregar(Comprobacion(getattr(regla, "__name__", "regla"), False, f"No se pudo evaluar: {exc}"))
    for comprobacion in extras:
        reporte.agregar(comprobacion)
    return reporte


def guardar_validado(
    tabla: pd.DataFrame,
    ruta: Path,
    *,
    contexto: Contexto | None = None,
    extras: tuple[Comprobacion, ...] = (),
    git: dict[str, Any] | None = None,
) -> ReporteValidacion:
    """Guarda la tabla solo si cumple su contrato; si no, lanza ErrorDeCalidad sin tocar ``ruta``."""
    reporte = validar(tabla, ruta, contexto, extras=extras)
    if not reporte.paso:
        raise ErrorDeCalidad(reporte)
    guardar_parquet(tabla, ruta, git=git)
    return reporte


def validar_archivo(ruta: Path, contexto: Contexto | None = None) -> ReporteValidacion:
    """Comprueba un archivo ya guardado contra su contrato."""
    reporte = ReporteValidacion(nombre_dataset=ruta.name)
    if not ruta.exists():
        reporte.agregar(Comprobacion("archivo", False, f"No existe {ruta.name}."))
        return reporte
    contrato = contrato_de(ruta)
    try:
        tabla = gpd.read_parquet(ruta) if contrato is not None and contrato.geografica else pd.read_parquet(ruta)
    except Exception as exc:
        reporte.agregar(Comprobacion("lectura", False, f"No se pudo leer {ruta.name}: {exc}"))
        return reporte
    return validar(tabla, ruta, contexto)
