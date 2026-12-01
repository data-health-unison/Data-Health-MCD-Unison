"""Pruebas de la tabla de entrenamiento del modelo: se arma solo con lo que SAKBÉ midió."""

from dataclasses import dataclass

import pandas as pd
import pytest
import sinteticos

from health_data.calidad import validar
from health_data.calidad.contratos import ARCHIVO_RUTAS, CANDIDATOS_RUTEO
from health_data.ingestion.sakbe import SakbeNoEnCache, SakbeSinRuta
from health_data.processing import rutas_entrenamiento, ruteo


@dataclass
class Linea:
    id_routing_net: int


@dataclass
class Ruta:
    long_km: float
    tiempo_min: float
    consultado_en: str = "2026-10-16T10:00:00"


class ClienteFalso:
    """Simula el caché: cada punto cae en una línea de la red; las rutas son las que se 'midieron'."""

    def __init__(self, lineas: dict, rutas: dict) -> None:
        self.lineas, self.rutas = lineas, rutas

    def buscar_linea(self, lat: float, lon: float) -> Linea:
        clave = (round(lat, 2), round(lon, 2))
        if clave not in self.lineas:
            raise SakbeSinRuta("Sin línea cercana")
        return Linea(self.lineas[clave])

    def calcular_ruta(self, origen: Linea, destino: Linea) -> Ruta:
        par = (origen.id_routing_net, destino.id_routing_net)
        if par not in self.rutas:
            raise SakbeNoEnCache("No está en caché")
        return Ruta(*self.rutas[par])


def _pop() -> pd.DataFrame:
    return pd.DataFrame(
        {"cvegeo": ["260010001", "260010002"], "cve_mun": ["001", "001"], "latitud": [29.0, 29.5], "longitud": [-110.0, -110.5]}
    )


def _salud() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "clues": ["SRSSA000001", "SRSSA000002", "SRSSA000003"],
            "nivel_atencion": ["PRIMER NIVEL", "PRIMER NIVEL", "SEGUNDO NIVEL"],
            "tipo_establecimiento": ["DE CONSULTA EXTERNA", "DE CONSULTA EXTERNA", "DE HOSPITALIZACION"],
            "latitud": [29.1, 29.5, 30.0],
            "longitud": [-110.1, -110.5, -111.0],
        }
    )


def test_guarda_todas_las_rutas_medidas_y_ninguna_inventada() -> None:
    lineas = {(29.0, -110.0): 1, (29.5, -110.5): 2, (29.1, -110.1): 3, (30.0, -111.0): 5}
    # Localidad 1 → los dos centros de salud y el hospital; localidad 2 solo al hospital (su centro está en su
    # mismo tramo: trayecto local, no se guarda). El centro 2 no tiene línea propia para la localidad 1.
    lineas[(29.5, -110.5)] = 2
    rutas = {(1, 3): (15.0, 18.0), (1, 2): (70.0, 60.0), (1, 5): (160.0, 120.0), (2, 5): (90.0, 80.0)}
    tabla = rutas_entrenamiento.construir(_pop(), _salud(), ClienteFalso(lineas, rutas))

    pares = set(zip(tabla["cvegeo"], tabla["clues"]))
    assert pares == {
        ("260010001", "SRSSA000001"), ("260010001", "SRSSA000002"), ("260010001", "SRSSA000003"),
        ("260010002", "SRSSA000003"),
    }
    assert ("260010002", "SRSSA000002") not in pares  # Trayecto local
    fila = tabla[(tabla["cvegeo"] == "260010001") & (tabla["clues"] == "SRSSA000001")].iloc[0]
    assert (fila["nivel"], fila["rango_candidato"], fila["tiempo_min"], fila["distancia_km"]) == ("primer", 1, 18.0, 15.0)
    assert fila["distancia_recta_km"] == pytest.approx(14.5, abs=0.5)
    assert list(tabla.columns) == rutas_entrenamiento.COLUMNAS_SALIDA


def test_sin_rutas_en_cache_queda_vacia() -> None:
    tabla = rutas_entrenamiento.construir(_pop(), _salud(), ClienteFalso({}, {}))
    assert tabla.empty and list(tabla.columns) == rutas_entrenamiento.COLUMNAS_SALIDA



def test_informa_el_avance_por_nivel(monkeypatch, caplog) -> None:
    """Lee solo del caché y en Windows con Docker tarda minutos: informa el avance para no parecer congelado."""
    monkeypatch.setattr(rutas_entrenamiento, "AVANCE_CADA_CACHE", 1)
    with caplog.at_level("INFO", logger="health_data.processing.rutas_entrenamiento"):
        rutas_entrenamiento.construir(_pop(), _salud(), ClienteFalso({}, {}))
    assert [r.getMessage() for r in caplog.records] == [
        "Rutas de entrenamiento (primer nivel): 1/2 localidades",
        "Rutas de entrenamiento (primer nivel): 2/2 localidades",
        "Rutas de entrenamiento (segundo nivel): 1/2 localidades",
        "Rutas de entrenamiento (segundo nivel): 2/2 localidades",
    ]


def test_usa_los_mismos_candidatos_que_el_ruteo() -> None:
    assert rutas_entrenamiento.CANDIDATOS == ruteo.CANDIDATOS_POR_NIVEL + ruteo.CANDIDATOS_DE_RESPALDO == CANDIDATOS_RUTEO


# --------------------------------------------------------------------------
# Contrato
# --------------------------------------------------------------------------


@pytest.fixture
def contexto(tmp_path):
    return sinteticos.proyecto(tmp_path)


def _errores(tabla, contexto) -> dict[str, str]:
    return {c.nombre: c.detalle for c in validar(tabla, ARCHIVO_RUTAS, contexto).errores}


def test_rutas_sanas_cumplen(contexto) -> None:
    assert _errores(sinteticos.rutas(), contexto) == {}


def test_ruta_repetida(contexto) -> None:
    tabla = pd.concat([sinteticos.rutas(), sinteticos.rutas().iloc[[0]]], ignore_index=True)
    assert "una sola ruta por localidad, nivel y destino" in _errores(tabla, contexto)


def test_origen_fuera_de_iter(contexto) -> None:
    tabla = sinteticos.rutas()
    tabla.loc[0, ["cvegeo", "cve_mun"]] = ["260990001", "099"]
    assert "origenes_en_iter" in _errores(tabla, contexto)


def test_destino_de_otro_nivel(contexto) -> None:
    tabla = sinteticos.rutas()
    tabla.loc[0, "clues"] = sinteticos.HOSPITAL  # Un hospital (sin consulta externa) como centro de salud
    assert "destinos_del_nivel" in _errores(tabla, contexto)


def test_tiempo_no_positivo(contexto) -> None:
    tabla = sinteticos.rutas()
    tabla.loc[0, "tiempo_min"] = 0.0
    assert "tiempo_min" in _errores(tabla, contexto)


def test_velocidad_imposible_es_advertencia(contexto) -> None:
    tabla = sinteticos.rutas()
    tabla.loc[0, "tiempo_min"] = 0.5  # 3 km en medio minuto: 360 km/h
    reporte = validar(tabla, ARCHIVO_RUTAS, contexto)
    assert reporte.paso and "velocidad_plausible" in [c.nombre for c in reporte.advertencias]
