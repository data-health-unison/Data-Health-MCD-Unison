"""Simulación "¿y si se abre un centro de salud aquí?".

Se elige una localidad existente y un nivel de atención (centro de salud u hospital). Con el modelo de tiempo de
traslado (``models/tiempo_traslado/``) se predice cuánto tardaría cada localidad cercana en llegar a ese sitio
nuevo. Cada una se queda con el menor entre su tiempo actual y el predicho, y se recalcula el acceso comprometido
con los mismos umbrales del análisis.

- ``simular``: el efecto de abrir en un sitio: quién deja de tener acceso comprometido y quién llega más rápido.
- ``ranking``: para cada localidad candidata (100 habitantes o más), cuántas personas dejarían de tener acceso
  comprometido si ahí se abriera. Lo calcula ``make data`` y queda en
  ``data/processed/simulacion_ubicaciones.parquet``; el tablero solo lo lee.

Una ubicación a la vez: los beneficios de dos sitios no se suman, porque pueden beneficiar a las mismas
localidades. Solo se consideran localidades a menos de ``RADIO_MAX_KM`` en línea recta del sitio, la distancia
hasta donde el modelo tiene ejemplos de entrenamiento.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from health_data import analisis
from health_data.config import ARCHIVO_TABLA_FINAL, PROCESSED_DATA_DIR, PROJECT_ROOT, Umbrales, cargar_configuracion
from health_data.processing.ruteo import distancia_haversine

log = logging.getLogger("health_data.simulacion")

# El 99 % de las rutas de entrenamiento está a menos de 113 km en línea recta y la más larga, a 181 km
RADIO_MAX_KM = 150.0
ARCHIVO_SALIDA = PROCESSED_DATA_DIR / "simulacion_ubicaciones.parquet"
SALIDAS = (ARCHIVO_SALIDA,)
NIVELES_SIMULACION = {
    "primer": ("primary_time_min", "centro de salud"),
    "segundo": ("secondary_time_min", "hospital"),
}
GRUPOS = list(analisis.GRUPOS_VULNERABLES)
CANDIDATAS_POR_LOTE = 150  # Para no armar de golpe millones de pares al predecir


@dataclass
class ResultadoSimulacion:
    """Efecto de abrir un establecimiento de ``nivel`` en la localidad ``sitio``."""

    sitio: dict[str, Any]
    nivel: str
    antes: dict[str, int]
    despues: dict[str, int]
    beneficiadas: pd.DataFrame  # Dejan de tener acceso comprometido
    mas_rapidas: pd.DataFrame  # Llegan más rápido, estén o no comprometidas
    grupos: dict[str, int] = field(default_factory=dict)  # Personas de cada grupo vulnerable que dejan de estarlo

    @property
    def personas_beneficiadas(self) -> int:
        return self.antes["personas"] - self.despues["personas"]


def _umbrales(umbral_primer: float | None, umbral_segundo: float | None, umbrales: Umbrales | None) -> dict[str, Any]:
    return {"umbral_primer": umbral_primer, "umbral_segundo": umbral_segundo, "umbrales": umbrales}


def _pares(origenes: pd.DataFrame, destinos: pd.DataFrame, nivel: str) -> pd.DataFrame:
    """Pares origen–destino con las columnas que necesita el modelo, en el orden origen × destino."""
    o = origenes.loc[origenes.index.repeat(len(destinos))].reset_index(drop=True)
    d = destinos.loc[np.tile(destinos.index.to_numpy(), len(origenes))].reset_index(drop=True)
    return pd.DataFrame(
        {
            "cvegeo": o["locality_id"].to_numpy(),
            "cvegeo_destino": d["locality_id"].to_numpy(),
            "nivel": nivel,
            "latitud_origen": o["latitude"].to_numpy(float),
            "longitud_origen": o["longitude"].to_numpy(float),
            "latitud_destino": d["latitude"].to_numpy(float),
            "longitud_destino": d["longitude"].to_numpy(float),
        }
    )


def tiempos_al_sitio(tabla: pd.DataFrame, modelo: Any, sitio_id: str, nivel: str, radio_km: float = RADIO_MAX_KM) -> pd.Series:
    """Minutos predichos de cada localidad al sitio; vacío para las que están fuera del radio."""
    sitio = tabla.loc[tabla["locality_id"] == sitio_id]
    if sitio.empty:
        raise KeyError(f"La localidad {sitio_id} no está en la tabla final.")
    distancia = distancia_haversine(
        tabla["latitude"].to_numpy(float), tabla["longitude"].to_numpy(float),
        float(sitio["latitude"].iloc[0]), float(sitio["longitude"].iloc[0]),
    )
    cerca = tabla.loc[distancia <= radio_km]
    tiempos = pd.Series(np.nan, index=tabla.index)
    if not cerca.empty:
        tiempos.loc[cerca.index] = modelo.predecir(_pares(cerca, sitio, nivel))
    return tiempos


def _resumen(t: pd.DataFrame, comprometidas: pd.Series) -> dict[str, int]:
    return {"personas": int(t.loc[comprometidas, "population"].sum()), "localidades": int(comprometidas.sum())}


def simular(
    tabla: pd.DataFrame,
    modelo: Any,
    sitio_id: str,
    nivel: str,
    *,
    umbral_primer: float | None = None,
    umbral_segundo: float | None = None,
    umbrales: Umbrales | None = None,
    radio_km: float = RADIO_MAX_KM,
) -> ResultadoSimulacion:
    """Qué pasaría con el acceso de cada localidad si se abriera un establecimiento de ``nivel`` en ``sitio_id``."""
    columna = NIVELES_SIMULACION[nivel][0]
    u = _umbrales(umbral_primer, umbral_segundo, umbrales)
    t = analisis.preparar_tabla(tabla)
    al_sitio = tiempos_al_sitio(t, modelo, sitio_id, nivel, radio_km)

    nueva = t.copy()
    nueva[columna] = np.fmin(t[columna].to_numpy(float), al_sitio.to_numpy(float))
    antes = analisis.acceso_comprometido(t, **u)
    despues = analisis.acceso_comprometido(nueva, **u)
    deja = antes & ~despues
    mas_rapida = nueva[columna] < t[columna]

    columnas = ["locality_id", "locality_name", "municipality_name", "population", "latitude", "longitude"]
    def detalle(mascara: pd.Series) -> pd.DataFrame:
        return t.loc[mascara, columnas].assign(
            tiempo_actual_min=t.loc[mascara, columna], tiempo_simulado_min=nueva.loc[mascara, columna]
        ).sort_values("population", ascending=False)

    sitio = t.loc[t["locality_id"] == sitio_id].iloc[0]
    return ResultadoSimulacion(
        sitio={c: sitio[c] for c in columnas},
        nivel=nivel,
        antes=_resumen(t, antes),
        despues=_resumen(nueva, despues),
        beneficiadas=detalle(deja),
        mas_rapidas=detalle(mas_rapida),
        grupos={g: int(t.loc[deja, g].sum()) for g in GRUPOS if g in t.columns},
    )


def ranking(
    tabla: pd.DataFrame,
    modelo: Any,
    nivel: str,
    *,
    poblacion_minima: int | None = None,
    radio_km: float = RADIO_MAX_KM,
    umbrales: Umbrales | None = None,
) -> pd.DataFrame:
    """Localidades candidatas ordenadas por cuántas personas dejarían de tener acceso comprometido."""
    columna = NIVELES_SIMULACION[nivel][0]
    umbrales = umbrales or cargar_configuracion().umbrales
    poblacion_minima = umbrales.poblacion_min_localidad if poblacion_minima is None else poblacion_minima
    u1, u2 = analisis.umbral_critico("primer", umbrales), analisis.umbral_critico("segundo", umbrales)

    t = analisis.preparar_tabla(tabla).reset_index(drop=True)
    comprometidas = t[analisis.acceso_comprometido(t, umbrales=umbrales)]
    candidatas = t[t["population"] >= poblacion_minima]
    otro = "secondary_time_min" if nivel == "primer" else "primary_time_min"
    umbral, umbral_otro = (u1, u2) if nivel == "primer" else (u2, u1)
    # Solo pueden salir del acceso comprometido las que lo tienen por este nivel y no por el otro
    rescatables = comprometidas[(comprometidas[columna] > umbral) & (comprometidas[otro] <= umbral_otro)]

    filas = []
    for inicio in range(0, len(candidatas), CANDIDATAS_POR_LOTE):
        lote = candidatas.iloc[inicio:inicio + CANDIDATAS_POR_LOTE]
        if rescatables.empty:
            break
        pares = _pares(rescatables, lote, nivel)
        distancia = distancia_haversine(
            pares["latitud_origen"].to_numpy(), pares["longitud_origen"].to_numpy(),
            pares["latitud_destino"].to_numpy(), pares["longitud_destino"].to_numpy(),
        )
        cerca = distancia <= radio_km
        prediccion = np.full(len(pares), np.inf)
        if cerca.any():
            prediccion[cerca] = modelo.predecir(pares.loc[cerca])
        rescata = (prediccion <= umbral).reshape(len(rescatables), len(lote))
        for j, (_, candidata) in enumerate(lote.iterrows()):
            beneficiadas = rescatables[rescata[:, j]]
            filas.append(
                {
                    "nivel": nivel,
                    "cvegeo": candidata["locality_id"],
                    "localidad": candidata["locality_name"],
                    "municipio": candidata["municipality_name"],
                    "poblacion": int(candidata["population"]),
                    "latitud": float(candidata["latitude"]),
                    "longitud": float(candidata["longitude"]),
                    "personas_beneficiadas": int(beneficiadas["population"].sum()),
                    "localidades_beneficiadas": int(len(beneficiadas)),
                    **{f"{g}_beneficiada": int(beneficiadas[g].sum()) for g in GRUPOS if g in beneficiadas.columns},
                }
            )
    resultado = pd.DataFrame(filas)
    if resultado.empty:
        return resultado
    resultado = resultado[resultado["personas_beneficiadas"] > 0]
    resultado = resultado.sort_values(["personas_beneficiadas", "localidades_beneficiadas", "cvegeo"], ascending=[False, False, True])
    return resultado.assign(rango=np.arange(1, len(resultado) + 1)).reset_index(drop=True)


def main() -> None:
    """Calcula el ranking de ubicaciones de los dos niveles y lo guarda si cumple su contrato."""
    from health_data.calidad import guardar_validado
    from health_data.modelo.predecir import ModeloTiempo

    modelo = ModeloTiempo.cargar()
    tabla = pd.read_parquet(ARCHIVO_TABLA_FINAL)
    resultado = pd.concat([ranking(tabla, modelo, nivel) for nivel in NIVELES_SIMULACION], ignore_index=True)
    resultado = resultado.astype({c: "string" for c in ("nivel", "cvegeo", "localidad", "municipio")})
    guardar_validado(resultado, ARCHIVO_SALIDA)
    for nivel, (_, nombre) in NIVELES_SIMULACION.items():
        mejor = resultado[resultado["nivel"] == nivel].head(1)
        if not mejor.empty:
            m = mejor.iloc[0]
            print(f"Mejor ubicación para un {nombre}: {m['localidad']} ({m['municipio']}), {m['personas_beneficiadas']:,} personas")
    print(f"Ranking guardado en: {Path(ARCHIVO_SALIDA).relative_to(PROJECT_ROOT).as_posix()}")


if __name__ == "__main__":
    main()
