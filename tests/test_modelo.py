"""Pruebas del modelo de tiempo de traslado: variables, línea base, evaluación, MLflow y exportación."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from health_data.calidad.contratos import CATEGORIAS_CONEVAL
from health_data.config import DIR_MODELO_TIEMPO, PROCESSED_DATA_DIR
from health_data.modelo import entrenar as ent
from health_data.modelo.predecir import ModeloTiempo
from health_data.modelo.variables import VARIABLES, atributos_localidades, estimacion_formula, variables
from health_data.processing import ruteo

RAPIDO = {"max_iter": 30, "learning_rate": 0.1, "random_state": 0}


def proyecto_modelo(raiz: Path, municipios: int = 6, por_municipio: int = 8, semilla: int = 0) -> Path:
    """Tablas mínimas para entrenar: localidades en varios municipios, un centro de salud y un hospital por
    municipio, y rutas cuyo tiempo depende de la distancia y del aislamiento del origen (algo que aprender)."""
    rng = np.random.default_rng(semilla)
    procesados = raiz / "processed"
    procesados.mkdir(parents=True)
    localidades, establecimientos, rutas = [], [], []
    for m in range(1, municipios + 1):
        mun = f"{m:03d}"
        base_lat, base_lon = 29.0 + m * 0.3, -110.0 - m * 0.3
        for nivel, (tipo, nivel_atencion) in enumerate((("DE CONSULTA EXTERNA", "PRIMER NIVEL"), ("DE HOSPITALIZACION", "SEGUNDO NIVEL"))):
            establecimientos.append({"clues": f"SRSSA{m:04d}{nivel:02d}", "cvegeo": f"26{mun}0001", "nivel_atencion": nivel_atencion,
                                     "tipo_establecimiento": tipo, "lat": base_lat, "lon": base_lon})
        for i in range(1, por_municipio + 1):
            cvegeo = f"26{mun}{i:04d}"
            aislamiento = int(rng.integers(0, 5))
            lat, lon = base_lat + rng.uniform(0.05, 0.5), base_lon + rng.uniform(0.05, 0.5)
            localidades.append({"cvegeo": cvegeo, "tamano_localidad": int(rng.integers(1, 5)), "aislamiento": aislamiento})
            for est in establecimientos[-2:]:
                recta = ruteo.distancia_haversine(lat, lon, est["lat"], est["lon"])
                minutos = recta * 1.5 / 50 * 60 * (1 + 0.3 * aislamiento) + rng.normal(0, 1)
                rutas.append({
                    "cvegeo": cvegeo, "cve_mun": mun, "nivel": "primer" if "PRIMER" in est["nivel_atencion"] else "segundo",
                    "clues": est["clues"], "rango_candidato": 1, "latitud_origen": lat, "longitud_origen": lon,
                    "latitud_destino": est["lat"], "longitud_destino": est["lon"], "distancia_recta_km": float(recta),
                    "distancia_km": float(recta * 1.5), "tiempo_min": float(max(minutos, 1.0)), "consultado_en": "2026-10-16T10:00:00",
                })
    loc = pd.DataFrame(localidades)
    pd.DataFrame({"cvegeo": pd.Series(loc["cvegeo"], dtype="string"), "tamano_localidad": pd.Series(loc["tamano_localidad"], dtype="Int64")}).to_parquet(
        procesados / "inegi-pop-001_localidades.parquet", index=False)
    coneval = pd.DataFrame({"cvegeo": pd.Series(loc["cvegeo"], dtype="string")})
    for nombre, valores in CATEGORIAS_CONEVAL.items():
        coneval[nombre] = pd.Categorical([valores[min(a, len(valores) - 1)] for a in loc["aislamiento"]], categories=valores, ordered=True)
    coneval.to_parquet(procesados / "coneval-acc-001_localidades.parquet", index=False)
    est = pd.DataFrame(establecimientos)
    est.drop(columns=["lat", "lon"]).astype({"clues": "string", "cvegeo": "string"}).to_parquet(
        procesados / "salud-001_establecimientos.parquet", index=False)
    pd.DataFrame(rutas).astype({c: "string" for c in ("cvegeo", "cve_mun", "nivel", "clues", "consultado_en")}).to_parquet(
        procesados / ent.ARCHIVO_RUTAS, index=False)
    return procesados


# --------------------------------------------------------------------------
# Variables y línea base
# --------------------------------------------------------------------------


def test_variables_en_orden_y_atributos_desconocidos_vacios(tmp_path) -> None:
    procesados = proyecto_modelo(tmp_path)
    pares = pd.DataFrame({
        "cvegeo": ["260010001"], "cvegeo_destino": ["269999999"], "nivel": ["segundo"],
        "latitud_origen": [29.3], "longitud_origen": [-110.3], "latitud_destino": [29.6], "longitud_destino": [-110.6],
    })
    x = variables(pares, atributos_localidades(procesados))
    assert list(x.columns) == VARIABLES
    assert x["segundo_nivel"].iloc[0] == 1.0 and x["segundo_nivel"].dtype == "float64"
    assert x["delta_latitud"].iloc[0] == pytest.approx(0.3)
    assert x["tamano_localidad_destino"].isna().all() and x["tamano_localidad_origen"].notna().all()


def test_linea_base_es_la_formula_del_ruteo() -> None:
    lats, lons = np.array([29.0]), np.array([-110.0])
    destinos = pd.DataFrame({"clues": ["X"], "latitud": [29.5], "longitud": [-110.4]})
    for nivel in ("primer", "segundo"):
        _, _, esperado = ruteo.emparejar_mas_cercano(lats, lons, destinos, nivel)
        recta = ruteo.distancia_haversine(29.0, -110.0, 29.5, -110.4)
        assert estimacion_formula(np.array([recta]), np.array([nivel]))[0] == pytest.approx(esperado[0], abs=0.1)


# --------------------------------------------------------------------------
# Métricas y elección del ganador
# --------------------------------------------------------------------------


def test_metricas() -> None:
    m = ent.metricas(np.array([50.0, 70.0, 100.0]), np.array([55.0, 65.0, 130.0]), np.array(["primer", "primer", "segundo"]),
                     {"primer": 60.0, "segundo": 120.0})
    assert m["error_absoluto_medio_min"] == pytest.approx((5 + 5 + 30) / 3)
    assert m["acierto_umbral"] == pytest.approx(2 / 3)  # El tercero cruza el umbral del hospital por error


def test_elegir_prefiere_el_acierto_del_umbral_y_desempata_con_el_error() -> None:
    def total(acierto_base, error_base, acierto_gb, error_gb):
        return {"linea_base": {"acierto_umbral": acierto_base, "error_absoluto_medio_min": error_base},
                "gradient_boosting": {"acierto_umbral": acierto_gb, "error_absoluto_medio_min": error_gb}}

    assert ent.elegir(total(0.92, 14, 0.95, 9)) == "gradient_boosting"
    assert ent.elegir(total(0.96, 14, 0.95, 9)) == "linea_base"  # Menos error no basta si acierta menos el umbral
    assert ent.elegir(total(0.95, 14, 0.95, 9)) == "gradient_boosting"  # Empate: decide el error


# --------------------------------------------------------------------------
# Entrenamiento de punta a punta
# --------------------------------------------------------------------------


@pytest.fixture
def entrenado(tmp_path):
    procesados = proyecto_modelo(tmp_path)
    metadatos = ent.entrenar(
        procesados=procesados, directorio_modelo=tmp_path / "modelo", dir_mlflow=tmp_path / "mlflow", hiperparametros=RAPIDO
    )
    return tmp_path, procesados, metadatos


def test_entrena_registra_y_exporta(entrenado) -> None:
    raiz, _, metadatos = entrenado
    assert {p.name for p in (raiz / "modelo").iterdir()} == {"modelo.skops", "metricas.json", "metadatos.json", "FICHA.md", "referencia.json"}
    assert metadatos["campeon"] in ent.CANDIDATOS and metadatos["version_en_registro"] == 1
    assert metadatos["huella_datos"].startswith("sha256:") and metadatos["variables"] == VARIABLES
    ficha = (raiz / "modelo" / "FICHA.md").read_text(encoding="utf-8")
    assert f"**Se usa: `{metadatos['campeon']}`**" in ficha and "Validación cruzada agrupada por municipio" in ficha
    metricas = json.loads((raiz / "modelo" / "metricas.json").read_text(encoding="utf-8"))
    assert set(metricas["total"]) == set(ent.CANDIDATOS) and set(metricas["por_nivel"]) == {"primer", "segundo"}


def test_mlflow_tiene_el_experimento_y_la_version(entrenado) -> None:
    import mlflow
    from mlflow import MlflowClient

    raiz, _, metadatos = entrenado
    mlflow.set_tracking_uri(f"sqlite:///{(raiz / 'mlflow' / 'mlflow.db').as_posix()}")
    cliente = MlflowClient()
    corrida = cliente.get_run(metadatos["run_id"])
    assert corrida.data.tags["campeon"] == metadatos["campeon"]
    assert "gradient_boosting.acierto_umbral" in corrida.data.metrics
    assert [int(v.version) for v in cliente.search_model_versions(f"name='{ent.NOMBRE_EN_REGISTRO}'")] == [1]


def test_predecir_con_el_exportado(entrenado) -> None:
    raiz, procesados, metadatos = entrenado
    rutas = pd.read_parquet(procesados / ent.ARCHIVO_RUTAS)
    pares = rutas.assign(cvegeo_destino=rutas["cvegeo"].str[:5] + "0001")
    modelo = ModeloTiempo.cargar(raiz / "modelo", procesados)
    prediccion = modelo.predecir(pares)
    assert prediccion.shape == (len(rutas),) and (prediccion >= ruteo.TIEMPO_MINIMO_MIN).all()
    assert modelo.error_tipico_min == pytest.approx(metadatos["error_absoluto_medio_min"])


def test_si_gana_la_formula_se_usa_la_formula(entrenado) -> None:
    raiz, procesados, _ = entrenado
    archivo = raiz / "modelo" / "metadatos.json"
    metadatos = json.loads(archivo.read_text(encoding="utf-8"))
    archivo.write_text(json.dumps({**metadatos, "campeon": "linea_base"}), encoding="utf-8")
    modelo = ModeloTiempo.cargar(raiz / "modelo", procesados)
    rutas = pd.read_parquet(procesados / ent.ARCHIVO_RUTAS).assign(cvegeo_destino=None)
    assert modelo.modelo is None
    np.testing.assert_allclose(modelo.predecir(rutas), estimacion_formula(rutas["distancia_recta_km"], rutas["nivel"]))


def test_no_entrena_con_rutas_que_no_cumplen_su_contrato(tmp_path) -> None:
    procesados = proyecto_modelo(tmp_path)
    rutas = pd.read_parquet(procesados / ent.ARCHIVO_RUTAS)
    rutas.loc[0, "tiempo_min"] = -1.0
    rutas.to_parquet(procesados / ent.ARCHIVO_RUTAS, index=False)
    with pytest.raises(ent.ErrorDeCalidad):
        ent.entrenar(procesados=procesados, directorio_modelo=tmp_path / "m", dir_mlflow=tmp_path / "f", hiperparametros=RAPIDO)
    assert not (tmp_path / "m").exists()


# --------------------------------------------------------------------------
# El modelo exportado del proyecto
# --------------------------------------------------------------------------


def test_modelo_exportado_carga_y_predice_rutas_reales() -> None:
    """El modelo que está en git carga y, sobre rutas reales, se equivoca lo que dice su ficha (o menos: las vio)."""
    rutas_reales = PROCESSED_DATA_DIR / ent.ARCHIVO_RUTAS
    if not (DIR_MODELO_TIEMPO / "metadatos.json").exists() or not rutas_reales.exists():
        pytest.skip("Falta el modelo exportado o las rutas reales.")
    modelo = ModeloTiempo.cargar()
    rutas = ent.cargar_datos(PROCESSED_DATA_DIR).sample(2_000, random_state=0)
    error = np.mean(np.abs(modelo.predecir(rutas) - rutas["tiempo_min"].to_numpy()))
    assert error <= modelo.error_tipico_min
