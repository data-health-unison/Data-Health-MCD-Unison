"""Tabla de entrenamiento del modelo de tiempo de traslado: cada ruta SAKBÉ medida, una por fila.

El ruteo mide, por localidad y nivel de atención, la ruta por carretera hacia sus establecimientos
candidatos (los más cercanos en línea recta) y se queda con la más rápida. Aquí se recorren los mismos
candidatos **solo con el caché** (no gasta cuota) y se guardan **todas** las rutas medidas, no solo la
mejor: son los ejemplos etiquetados del modelo. La etiqueta es el tiempo de SAKBÉ.

No se incluyen los "trayectos locales" (origen y destino sobre el mismo tramo carretero): el ruteo los
calcula con una fórmula, no son una medición de SAKBÉ.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from health_data.calidad import guardar_validado
from health_data.config import PROCESSED_DATA_DIR, PROJECT_ROOT, RAW_DATA_DIR, cargar_configuracion, ensure_directories
from health_data.ingestion.sakbe import ARCHIVO_CACHE, ClienteSakbe, SakbeError
from health_data.niveles import es_primer_nivel, es_segundo_nivel
from health_data.processing.ruteo import (
    ARCHIVO_POP,
    ARCHIVO_SALUD,
    AVANCE_CADA_CACHE,
    CANDIDATOS_DE_RESPALDO,
    CANDIDATOS_POR_NIVEL,
    candidatos_mas_cercanos,
    distancia_haversine,
    excluir_localidades,
)

log = logging.getLogger(__name__)

# El caché de SAKBÉ es el "crudo" de esta tabla; el pipeline la omite si no existe
ARCHIVO_CRUDO = ARCHIVO_CACHE
ARCHIVO_SALIDA = PROCESSED_DATA_DIR / "rutas_entrenamiento.parquet"
SALIDAS = (ARCHIVO_SALIDA,)  # Archivos que genera; el pipeline los revisa
NIVELES = {"primer": es_primer_nivel, "segundo": es_segundo_nivel}
# Mismos candidatos que prueba el ruteo: los más cercanos y los de respaldo
CANDIDATOS = CANDIDATOS_POR_NIVEL + CANDIDATOS_DE_RESPALDO

COLUMNAS_SALIDA = [
    "cvegeo",
    "cve_mun",
    "nivel",
    "clues",
    "rango_candidato",
    "latitud_origen",
    "longitud_origen",
    "latitud_destino",
    "longitud_destino",
    "distancia_recta_km",
    "distancia_km",
    "tiempo_min",
    "consultado_en",
]

__all__ = ["ARCHIVO_CRUDO", "ARCHIVO_SALIDA", "SALIDAS", "construir", "main"]

# RAW_DATA_DIR y PROJECT_ROOT se importan para que las pruebas puedan redirigir las rutas
_ = (RAW_DATA_DIR, PROJECT_ROOT)


def _ruta_en_cache(cliente: ClienteSakbe, lat: float, lon: float, lat_f: float, lon_f: float):
    """(distancia_km, tiempo_min, consultado_en) si SAKBÉ la midió y está en caché; None si no."""
    try:
        origen = cliente.buscar_linea(lat, lon)
        destino = cliente.buscar_linea(lat_f, lon_f)
        if destino.id_routing_net == origen.id_routing_net:
            return None  # Trayecto local: el ruteo lo calcula con una fórmula, no es una medición
        ruta = cliente.calcular_ruta(origen, destino)
    except SakbeError:  # Sin ruta, no consultada (no está en caché) u otra respuesta sin tiempo
        return None
    return ruta.long_km, ruta.tiempo_min, ruta.consultado_en


def construir(pop: pd.DataFrame, salud: pd.DataFrame, cliente: ClienteSakbe) -> pd.DataFrame:
    """Una fila por ruta medida entre una localidad y uno de sus establecimientos candidatos."""
    salud = salud.dropna(subset=["latitud", "longitud"])
    lats = pop["latitud"].to_numpy(dtype=float)
    lons = pop["longitud"].to_numpy(dtype=float)
    filas = []
    for nivel, es_del_nivel in NIVELES.items():
        destinos = salud[es_del_nivel(salud)].reset_index(drop=True)
        indices = candidatos_mas_cercanos(lats, lons, destinos, CANDIDATOS)
        for i, localidad in enumerate(pop.itertuples(index=False)):
            if (i + 1) % AVANCE_CADA_CACHE == 0 or i + 1 == len(pop):
                log.info("Rutas de entrenamiento (%s nivel): %d/%d localidades", nivel, i + 1, len(pop))
            for rango, j in enumerate(indices[i], start=1):
                destino = destinos.iloc[j]
                medida = _ruta_en_cache(cliente, lats[i], lons[i], float(destino["latitud"]), float(destino["longitud"]))
                if medida is None:
                    continue
                distancia, tiempo, consultado_en = medida
                filas.append(
                    {
                        "cvegeo": localidad.cvegeo,
                        "cve_mun": localidad.cve_mun,
                        "nivel": nivel,
                        "clues": destino["clues"],
                        "rango_candidato": rango,
                        "latitud_origen": lats[i],
                        "longitud_origen": lons[i],
                        "latitud_destino": float(destino["latitud"]),
                        "longitud_destino": float(destino["longitud"]),
                        "distancia_km": float(distancia),
                        "tiempo_min": float(tiempo),
                        "consultado_en": consultado_en,
                    }
                )
    tabla = pd.DataFrame(filas)
    if tabla.empty:
        return pd.DataFrame(columns=COLUMNAS_SALIDA)
    tabla["distancia_recta_km"] = distancia_haversine(
        tabla["latitud_origen"].to_numpy(), tabla["longitud_origen"].to_numpy(),
        tabla["latitud_destino"].to_numpy(), tabla["longitud_destino"].to_numpy(),
    ).round(3)
    tabla = tabla.astype({"cvegeo": "string", "cve_mun": "string", "nivel": "string", "clues": "string", "consultado_en": "string"})
    tabla["rango_candidato"] = tabla["rango_candidato"].astype("int64")
    return tabla[COLUMNAS_SALIDA].sort_values(["cvegeo", "nivel", "rango_candidato"]).reset_index(drop=True)


def main() -> None:
    """Reconstruye la tabla desde el caché de SAKBÉ y la guarda si cumple su contrato."""
    ensure_directories()
    if not ARCHIVO_CACHE.exists():
        raise FileNotFoundError(f"Falta el caché de SAKBÉ: {ARCHIVO_CACHE}. `make restaurar-sakbe` lo baja.")
    pop = excluir_localidades(pd.read_parquet(ARCHIVO_POP), cargar_configuracion().localidades_excluidas)
    salud = pd.read_parquet(ARCHIVO_SALUD)
    cliente = ClienteSakbe(solo_cache=True)
    try:
        tabla = construir(pop, salud, cliente)
    finally:
        cliente.cerrar()
    guardar_validado(tabla, ARCHIVO_SALIDA)

    por_nivel = tabla["nivel"].value_counts().to_dict()
    velocidad = (tabla["distancia_km"] / (tabla["tiempo_min"] / 60)).replace(np.inf, np.nan)
    print(f"Rutas medidas: {len(tabla):,} ({por_nivel.get('primer', 0):,} a centros de salud, {por_nivel.get('segundo', 0):,} a hospitales)")
    print(f"Localidades con al menos una ruta: {tabla['cvegeo'].nunique():,}")
    print(f"Velocidad media implícita: {velocidad.median():.1f} km/h (mediana)")
    print(f"Tabla guardada en: {ARCHIVO_SALIDA.relative_to(PROJECT_ROOT).as_posix()}")


if __name__ == "__main__":
    main()
