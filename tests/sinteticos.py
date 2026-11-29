"""Tablas sintéticas que cumplen sus contratos, para que cada prueba les meta un defecto concreto.

Las tablas son coherentes entre sí: tres localidades de ITER, sus tres filas de CONEVAL, un centro de
salud y un hospital en CLUES, y la tabla final que une todo.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pandas as pd

from health_data.calidad.base import Contexto
from health_data.calidad.contratos import CATEGORIAS_CONEVAL

IDS = ["260010001", "260010002", "260020001"]
POBLACION = [100, 50, 200]
CENTRO_DE_SALUD, HOSPITAL = "SRSSA000001", "SRSSA000002"


def _texto(valores) -> pd.Series:
    return pd.Series(valores, dtype="string")


def _entero(valores) -> pd.Series:
    return pd.Series(valores, dtype="Int64")


def iter_() -> pd.DataFrame:
    n = len(IDS)
    return pd.DataFrame(
        {
            "cvegeo": _texto(IDS),
            "cve_ent": _texto(["26"] * n),
            "cve_mun": _texto([i[2:5] for i in IDS]),
            "cve_loc": _texto([i[5:] for i in IDS]),
            "municipio": _texto(["Aconchi", "Aconchi", "Agua Prieta"]),
            "localidad": _texto(["Aconchi", "La Estancia", "Agua Prieta"]),
            "localidad_original": _texto(["Aconchi", "La Estancia", "Agua Prieta"]),
            "latitud": [29.82, 29.85, 31.33],
            "longitud": [-110.23, -110.25, -109.55],
            "tamano_localidad": _entero([3, 2, 4]),
            "disponibilidad": _texto(["COMPLETA"] * n),
            "vivienda_colectiva": [False] * n,
            "poblacion_total": _entero(POBLACION),
            "poblacion_60_y_mas": _entero([10, 5, 20]),
            "pct_60_y_mas": [10.0, 10.0, 10.0],
            "poblacion_con_discapacidad": _entero([5, 2, 10]),
            "pct_con_discapacidad": [5.0, 4.0, 5.0],
            "poblacion_sin_afiliacion": _entero([20, 10, 40]),
            "pct_sin_afiliacion": [20.0, 20.0, 20.0],
            "poblacion_3_y_mas": _entero([95, 48, 190]),
            "poblacion_lengua_indigena": _entero([1, 0, 2]),
            "pct_lengua_indigena": [1.05, 0.0, 1.05],
            "viviendas_habitadas": _entero([30, 15, 60]),
            "viviendas_con_caracteristicas": _entero([30, 15, 60]),
            "viviendas_sin_auto_ni_moto": _entero([3, 3, 6]),
            "pct_viviendas_sin_auto_ni_moto": [10.0, 20.0, 10.0],
        }
    )


def clues() -> pd.DataFrame:
    objeto = lambda valores: pd.Series(valores, dtype="object")  # noqa: E731
    return pd.DataFrame(
        {
            "clues": _texto([CENTRO_DE_SALUD, HOSPITAL]),
            "nombre_unidad": _texto(["CENTRO DE SALUD ACONCHI", "HOSPITAL AGUA PRIETA"]),
            "nombre_comercial": _texto(["CS ACONCHI", "HG AGUA PRIETA"]),
            "clave_institucion": _texto(["SSA", "SSA"]),
            "institucion": objeto(["SECRETARIA DE SALUD"] * 2),
            "sector": _texto(["PUBLICO"] * 2),
            "institucion_administradora": objeto(["SECRETARIA DE SALUD"] * 2),
            "tipo_establecimiento": objeto(["DE CONSULTA EXTERNA", "DE HOSPITALIZACION"]),
            "tipologia": objeto(["RURAL DE 01 NUCLEO BASICO", "HOSPITAL GENERAL"]),
            "nivel_atencion": objeto(["PRIMER NIVEL", "SEGUNDO NIVEL"]),
            "estrato": objeto(["RURAL", "URBANO"]),
            "jurisdiccion": objeto(["HERMOSILLO", "CABORCA"]),
            "cvegeo": objeto([IDS[0], IDS[2]]),
            "cve_ent": objeto(["26", "26"]),
            "cve_mun": objeto([IDS[0][2:5], IDS[2][2:5]]),
            "cve_loc": objeto([IDS[0][5:], IDS[2][5:]]),
            "municipio": _texto(["ACONCHI", "AGUA PRIETA"]),
            "localidad": _texto(["ACONCHI", "AGUA PRIETA"]),
            "vialidad": _texto(["JUAREZ", None]),
            "numero_exterior": _texto([None, "10"]),
            "asentamiento": _texto(["CENTRO", "CENTRO"]),
            "codigo_postal": _texto(["84920", "84200"]),
            "fecha_inicio_operacion": pd.to_datetime(["2001-01-01", None]),
            "latitud": [29.82, 31.33],
            "longitud": [-110.23, -109.55],
            "fuente_coordenada": _texto(["CLUES", "VERIFICADA"]),
            "latitud_original": [29.82, 19.0],
            "longitud_original": [-110.23, -99.0],
            "observaciones": _texto([None, "APROBADA"]),
            "comentarios_validacion": _texto([None, None]),
        }
    )


def _categorias(indice: int) -> dict[str, pd.Categorical]:
    return {
        nombre: pd.Categorical([valores[indice]] * len(IDS), categories=valores, ordered=True)
        for nombre, valores in CATEGORIAS_CONEVAL.items()
    }


def coneval() -> pd.DataFrame:
    base = iter_()[["cvegeo", "cve_ent", "cve_mun", "cve_loc", "municipio", "localidad"]]
    return base.assign(**_categorias(0))


def final(routing_status: list[str] | None = None) -> pd.DataFrame:
    """Tabla final de las tres localidades; con ``routing_status`` se repite la primera fila con otros ids."""
    estados = routing_status or ["ok"] * len(IDS)
    n = len(estados)
    ids = IDS + [f"26003{i:04d}" for i in range(n - len(IDS))] if n > len(IDS) else IDS[:n]
    poblacion = (POBLACION + [10] * n)[:n]
    flotante = lambda v: [float(v)] * n  # noqa: E731
    return pd.DataFrame(
        {
            "locality_id": _texto(ids),
            "locality_name": _texto([f"Localidad {i}" for i in range(n)]),
            "municipality_name": _texto(["Aconchi"] * n),
            "population": pd.Series(poblacion, dtype="int64"),
            "latitude": flotante(29.82),
            "longitude": flotante(-110.23),
            "nearest_primary_clues": pd.Series([CENTRO_DE_SALUD] * n, dtype="object"),
            "primary_distance_km": flotante(2.5),
            "primary_time_min": flotante(5.0),
            "primary_method": pd.Series(["sakbe"] * n, dtype="object"),
            "nearest_secondary_clues": pd.Series([HOSPITAL] * n, dtype="object"),
            "secondary_distance_km": flotante(60.0),
            "secondary_time_min": flotante(50.0),
            "secondary_method": pd.Series(["sakbe"] * n, dtype="object"),
            "routing_status": pd.Series(estados, dtype="object"),
            "routing_consulted_at": pd.Series(["2026-10-16T10:00:00"] * n, dtype="object"),
            "disponibilidad": pd.Series(["COMPLETA"] * n, dtype="object"),
            "poblacion_60_y_mas": flotante(5),
            "pct_60_y_mas": flotante(10),
            "poblacion_con_discapacidad": flotante(2),
            "pct_con_discapacidad": flotante(4),
            "poblacion_sin_afiliacion": flotante(10),
            "pct_sin_afiliacion": flotante(20),
            "poblacion_lengua_indigena": flotante(0),
            "pct_lengua_indigena": flotante(0),
            "viviendas_habitadas": pd.Series([15] * n, dtype="int64"),
            "viviendas_sin_auto_ni_moto": flotante(3),
            "pct_viviendas_sin_auto_ni_moto": flotante(20),
            **{
                nombre: pd.Categorical([valores[0]] * n, categories=valores, ordered=True)
                for nombre, valores in CATEGORIAS_CONEVAL.items()
            },
            "pct_sin_auto": flotante(20),
            "poblacion_discapacidad": flotante(2),
        }
    )


def escribir_crudo_iter(carpeta: Path, total: int | None = None) -> Path:
    """Zip con el CSV de ITER: el total estatal y las localidades (solo las columnas que usa la regla)."""
    total = sum(POBLACION) if total is None else total
    filas = ["ENTIDAD,MUN,LOC,POBTOT", f"26,000,0000,{total}"]
    filas += [f"26,{i[2:5]},{i[5:]},{p}" for i, p in zip(IDS, POBLACION)]
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / "iter_26csv20.zip"
    with zipfile.ZipFile(ruta, "w") as comprimido:
        comprimido.writestr("ITER_26CSV20.csv", io.StringIO("\n".join(filas) + "\n").getvalue())
    return ruta


def proyecto(raiz: Path) -> Contexto:
    """Carpetas processed/ y raw/ con ITER, CLUES, CONEVAL y el crudo de ITER; devuelve su contexto."""
    procesados, crudos = raiz / "processed", raiz / "raw"
    procesados.mkdir(parents=True, exist_ok=True)
    iter_().to_parquet(procesados / "inegi-pop-001_localidades.parquet", index=False)
    clues().to_parquet(procesados / "salud-001_establecimientos.parquet", index=False)
    coneval().to_parquet(procesados / "coneval-acc-001_localidades.parquet", index=False)
    escribir_crudo_iter(crudos)
    return Contexto(procesados=procesados, crudos=crudos)


def rutas() -> pd.DataFrame:
    """Rutas de entrenamiento: cada localidad de ITER a su centro de salud y a su hospital."""
    filas = []
    for i, cvegeo in enumerate(IDS):
        for nivel, clues_destino, lat_d, lon_d, km, minutos in (
            ("primer", CENTRO_DE_SALUD, 29.82, -110.23, 3.0 + i, 6.0 + i),
            ("segundo", HOSPITAL, 31.33, -109.55, 190.0 + i, 150.0 + i),
        ):
            filas.append(
                {
                    "cvegeo": cvegeo, "cve_mun": cvegeo[2:5], "nivel": nivel, "clues": clues_destino,
                    "rango_candidato": 1, "latitud_origen": 29.85, "longitud_origen": -110.25,
                    "latitud_destino": lat_d, "longitud_destino": lon_d,
                    "distancia_recta_km": km * 0.8, "distancia_km": km, "tiempo_min": minutos,
                    "consultado_en": "2026-10-16T10:00:00",
                }
            )
    tabla = pd.DataFrame(filas)
    return tabla.astype({c: "string" for c in ("cvegeo", "cve_mun", "nivel", "clues", "consultado_en")})
