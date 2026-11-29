"""Variables de un par origen–destino, iguales para entrenar y para simular.

Solo entran datos que se conocen también para un sitio hipotético, porque en la simulación el destino es una
localidad donde todavía no hay establecimiento: la geometría del par, el nivel de atención y, del origen y del
destino, qué tan aislada está su localidad (CONEVAL) y su tamaño (ITER).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from health_data.calidad.contratos import CATEGORIAS_CONEVAL
from health_data.processing.ruteo import (
    FACTOR_SINUOSIDAD,
    TIEMPO_MINIMO_MIN,
    distancia_haversine,
    estimar_velocidad_promedio,
)

ATRIBUTOS = [*CATEGORIAS_CONEVAL, "tamano_localidad"]
VARIABLES = [
    "distancia_recta_km",
    "segundo_nivel",
    "latitud_origen",
    "longitud_origen",
    "latitud_destino",
    "longitud_destino",
    "delta_latitud",
    "delta_longitud",
    *[f"{a}_origen" for a in ATRIBUTOS],
    *[f"{a}_destino" for a in ATRIBUTOS],
]
NIVELES = ("primer", "segundo")


def atributos_localidades(procesados: Path) -> pd.DataFrame:
    """Por cvegeo: las categorías de CONEVAL (como código ordinal, 0 = mejor acceso) y el tamaño de ITER."""
    iter_ = pd.read_parquet(procesados / "inegi-pop-001_localidades.parquet", columns=["cvegeo", "tamano_localidad"])
    coneval = pd.read_parquet(procesados / "coneval-acc-001_localidades.parquet", columns=["cvegeo", *CATEGORIAS_CONEVAL])
    tabla = iter_.merge(coneval, on="cvegeo", how="left")
    for columna in CATEGORIAS_CONEVAL:
        tabla[columna] = tabla[columna].cat.codes.astype("float64").replace(-1.0, np.nan)
    tabla["tamano_localidad"] = tabla["tamano_localidad"].astype("float64")
    return tabla.set_index("cvegeo")[ATRIBUTOS]


def variables(pares: pd.DataFrame, atributos: pd.DataFrame) -> pd.DataFrame:
    """Variables del modelo para cada par.

    ``pares`` necesita: cvegeo (origen), cvegeo_destino, nivel, latitud_origen, longitud_origen,
    latitud_destino y longitud_destino. Un atributo desconocido queda vacío; el modelo lo admite.
    """
    x = pd.DataFrame(index=pares.index)
    x["distancia_recta_km"] = distancia_haversine(
        pares["latitud_origen"].to_numpy(float), pares["longitud_origen"].to_numpy(float),
        pares["latitud_destino"].to_numpy(float), pares["longitud_destino"].to_numpy(float),
    )
    x["segundo_nivel"] = (pares["nivel"] == "segundo").astype("float64").to_numpy()
    for columna in ("latitud_origen", "longitud_origen", "latitud_destino", "longitud_destino"):
        x[columna] = pares[columna].to_numpy(float)
    x["delta_latitud"] = x["latitud_destino"] - x["latitud_origen"]
    x["delta_longitud"] = x["longitud_destino"] - x["longitud_origen"]
    for lado, clave in (("origen", "cvegeo"), ("destino", "cvegeo_destino")):
        unidos = atributos.reindex(pares[clave].to_numpy())
        for atributo in ATRIBUTOS:
            x[f"{atributo}_{lado}"] = unidos[atributo].to_numpy()
    return x[VARIABLES]


def estimacion_formula(distancia_recta_km: np.ndarray, nivel: np.ndarray) -> np.ndarray:
    """Línea base: la fórmula calibrada del ruteo (línea recta × factor de rodeo, a la velocidad de su tramo)."""
    distancia_recta_km = np.asarray(distancia_recta_km, dtype=float)
    nivel = np.asarray(nivel)
    tiempo = np.full(distancia_recta_km.shape, np.nan)
    for n in NIVELES:
        es = nivel == n
        carretera = distancia_recta_km[es] * FACTOR_SINUOSIDAD[n]
        tiempo[es] = carretera / estimar_velocidad_promedio(carretera, n) * 60.0
    return np.maximum(tiempo, TIEMPO_MINIMO_MIN)
