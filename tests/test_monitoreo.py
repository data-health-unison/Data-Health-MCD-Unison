"""Pruebas del monitoreo del modelo, con escenarios simulados: datos que cambian y rutas nuevas."""

import json

import numpy as np
import pandas as pd
import pytest

from health_data import pipeline, reporte_calidad
from health_data.config import DIR_MODELO_TIEMPO, PROCESSED_DATA_DIR, Umbrales
from health_data.modelo import monitoreo as mon
from health_data.modelo.variables import VARIABLES

U = Umbrales()
LIMITES = {"primer": 60.0, "segundo": 120.0}


def _x(n: int = 2_000, semilla: int = 0, escala_distancia: float = 1.0, proporcion_hospital: float = 0.5) -> pd.DataFrame:
    rng = np.random.default_rng(semilla)
    x = pd.DataFrame({v: rng.normal(0, 1, n) for v in VARIABLES})
    x["distancia_recta_km"] = rng.gamma(2.0, 10.0, n) * escala_distancia
    x["segundo_nivel"] = (rng.random(n) < proporcion_hospital).astype(float)
    for v in mon.CATEGORICAS:
        if v != "segundo_nivel":
            x[v] = rng.integers(0, 5, n).astype(float)
    return x


def _rutas(n: int, consultado_en: str, semilla: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(semilla)
    return pd.DataFrame({
        "tiempo_min": rng.uniform(5, 200, n), "nivel": rng.choice(["primer", "segundo"], n),
        "consultado_en": consultado_en, "distancia_recta_km": rng.uniform(1, 100, n),
    })


class ModeloFalso:
    """Predice el tiempo real más un sesgo: con sesgo 0 acierta todo; con un sesgo grande, empeora."""

    def __init__(self, sesgo: float = 0.0) -> None:
        self.sesgo = sesgo

    def predecir(self, pares: pd.DataFrame) -> np.ndarray:
        return pares["tiempo_min"].to_numpy(float) + self.sesgo


def _referencia(x: pd.DataFrame, consultado_hasta: str = "2026-10-18T19:00:23") -> dict:
    evaluacion = {"total": {"gradient_boosting": {"acierto_umbral": 0.95, "error_absoluto_medio_min": 9.4, "filas": 100}}}
    rutas = pd.DataFrame({"consultado_en": [consultado_hasta] * len(x)})
    return mon.construir_referencia(rutas, x, evaluacion, "gradient_boosting")


# --------------------------------------------------------------------------
# PSI y deriva
# --------------------------------------------------------------------------


def test_psi() -> None:
    assert mon.psi([0.5, 0.5], [0.5, 0.5]) == pytest.approx(0.0)
    assert mon.psi([0.5, 0.5], [0.9, 0.1]) > 0.2
    assert mon.psi({"a": 0.5, "b": 0.5}, {"a": 0.5, "c": 0.5}) > 0.2  # Una categoría que no existía


def test_mismos_datos_no_derivan() -> None:
    x = _x()
    deriva = mon.deriva(x, _referencia(x), U)
    assert all(d["estado"] == mon.ESTABLE for d in deriva.values())


def test_detecta_distancias_mas_largas() -> None:
    """Como si cambiaran los destinos (un catálogo de CLUES nuevo con menos establecimientos)."""
    deriva = mon.deriva(_x(semilla=1, escala_distancia=3.0), _referencia(_x()), U)
    assert deriva["distancia_recta_km"]["estado"] == mon.REENTRENAR
    assert deriva["segundo_nivel"]["estado"] == mon.ESTABLE


def test_detecta_otra_mezcla_de_niveles() -> None:
    deriva = mon.deriva(_x(semilla=1, proporcion_hospital=0.9), _referencia(_x()), U)
    assert deriva["segundo_nivel"]["estado"] == mon.REENTRENAR


def test_muestra_nueva_de_la_misma_poblacion_es_estable() -> None:
    """Otra muestra de la misma distribución no debe hacer saltar la alarma."""
    deriva = mon.deriva(_x(semilla=7), _referencia(_x(semilla=0)), U)
    assert all(d["estado"] == mon.ESTABLE for d in deriva.values()), {v: d["psi"] for v, d in deriva.items()}


# --------------------------------------------------------------------------
# Desempeño con rutas nuevas
# --------------------------------------------------------------------------


def test_sin_rutas_nuevas_no_concluye() -> None:
    rutas = _rutas(500, "2026-10-17T10:00:00")  # Todas de antes del entrenamiento
    r = mon.desempeno(rutas, ModeloFalso(), _referencia(_x()), U, LIMITES)
    assert r["estado"] == mon.SIN_DATOS and r["rutas_nuevas"] == 0


def test_pocas_rutas_nuevas_no_concluye() -> None:
    rutas = pd.concat([_rutas(500, "2026-10-17T10:00:00"), _rutas(50, "2026-12-20T10:00:00")])
    assert mon.desempeno(rutas, ModeloFalso(), _referencia(_x()), U, LIMITES)["estado"] == mon.SIN_DATOS


def test_rutas_nuevas_y_el_modelo_sigue_bien() -> None:
    rutas = _rutas(1_000, "2026-12-20T10:00:00")
    r = mon.desempeno(rutas, ModeloFalso(sesgo=2.0), _referencia(_x()), U, LIMITES)
    assert r["estado"] == mon.ESTABLE and r["rutas_nuevas"] == 1_000


def test_rutas_nuevas_y_el_modelo_empeora() -> None:
    """Como si la red carretera cambiara: el modelo subestima 40 minutos."""
    rutas = _rutas(1_000, "2026-12-20T10:00:00")
    r = mon.desempeno(rutas, ModeloFalso(sesgo=-40.0), _referencia(_x()), U, LIMITES)
    assert r["estado"] == mon.REENTRENAR and r["aumento_error"] > U.monitoreo_aumento_error


def test_monitorear_junta_todo_con_su_recomendacion() -> None:
    x = _x()
    rutas = _rutas(1_000, "2026-12-20T10:00:00")
    resultado = mon.monitorear(rutas, x, ModeloFalso(sesgo=-40.0), _referencia(x), umbrales=U, limites=LIMITES)
    assert resultado["estado"] == mon.REENTRENAR and "make entrenar" in resultado["recomendacion"]
    assert any("empeoró" in a for a in resultado["avisos"])


# --------------------------------------------------------------------------
# En el pipeline y en el reporte
# --------------------------------------------------------------------------


def _resultado_reentrenar() -> dict:
    x = _x()
    return mon.monitorear(_rutas(1_000, "2026-12-20T10:00:00"), x, ModeloFalso(sesgo=-40.0), _referencia(x), umbrales=U, limites=LIMITES)


def test_el_aviso_llega_al_manifiesto_y_al_reporte() -> None:
    from datetime import datetime

    resultado = _resultado_reentrenar()
    manifiesto = pipeline.construir_manifiesto(
        inicio=datetime.now().astimezone(), segundos=1.0, argumentos={}, git={"commit": "a" * 40, "rama": "main", "cambios_sin_commit": []},
        descargas={}, pasos=[], monitoreo=resultado,
    )
    assert manifiesto["resultado"] == "con_advertencias"
    assert any(a.startswith("Modelo de tiempo de traslado: El modelo empeoró") for a in manifiesto["advertencias"])
    texto = reporte_calidad.generar(manifiesto)
    assert "## Monitoreo del modelo" in texto and "❌ Conviene reentrenar" in texto


def test_monitoreo_real_estable() -> None:
    """Con los datos del proyecto, el modelo recién entrenado está estable y sin rutas nuevas."""
    if not (DIR_MODELO_TIEMPO / mon.ARCHIVO_REFERENCIA).exists() or not (PROCESSED_DATA_DIR / "rutas_entrenamiento.parquet").exists():
        pytest.skip("Falta el modelo exportado o las rutas reales.")
    from health_data.modelo.entrenar import cargar_datos
    from health_data.modelo.predecir import ModeloTiempo
    from health_data.modelo.variables import atributos_localidades, variables

    rutas = cargar_datos(PROCESSED_DATA_DIR)
    x = variables(rutas, atributos_localidades(PROCESSED_DATA_DIR))
    resultado = mon.monitorear(rutas, x, ModeloTiempo.cargar(), mon.cargar_referencia())
    assert resultado["deriva"]["estado"] == mon.ESTABLE
    assert resultado["desempeno"]["estado"] in (mon.SIN_DATOS, mon.ESTABLE)
    json.dumps(resultado)  # Se puede guardar tal cual en el manifiesto
