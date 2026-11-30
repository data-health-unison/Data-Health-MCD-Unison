"""Entrenamiento, evaluación, registro y exportación del modelo de tiempo de traslado (``make entrenar``).

1. Lee las rutas de entrenamiento y comprueba que cumplan su contrato de calidad.
2. Evalúa con validación cruzada **agrupada por municipio** (5 grupos): el modelo nunca se califica con un
   municipio que vio al entrenar. Compara contra la línea base, la fórmula calibrada del ruteo.
3. Elige el ganador: primero por acierto del lado del umbral (60 min al centro de salud y 120 al hospital, lo que
   decide si el acceso está comprometido); si empatan, por error absoluto medio.
4. Entrena el modelo final con todos los datos y lo registra en MLflow (experimento y Registro de Modelos, en una
   base SQLite local en ``models/mlflow/``).
5. Exporta a ``models/tiempo_traslado/`` (en git) el modelo, sus métricas, sus metadatos y su ficha. El tablero y
   la simulación cargan esa exportación; no necesitan MLflow.
"""

from __future__ import annotations

import os

os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import argparse  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import sys  # noqa: E402
from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.ensemble import HistGradientBoostingRegressor  # noqa: E402
from sklearn.model_selection import GroupKFold  # noqa: E402

from health_data import __version__  # noqa: E402
from health_data.calidad import Contexto, ErrorDeCalidad, validar_archivo  # noqa: E402
from health_data.config import (  # noqa: E402
    DIR_MLFLOW,
    DIR_MODELO_TIEMPO,
    PROCESSED_DATA_DIR,
    PROJECT_ROOT,
    RAW_DATA_DIR,
    cargar_configuracion,
)
from health_data.modelo.monitoreo import ARCHIVO_REFERENCIA, construir_referencia  # noqa: E402
from health_data.modelo.variables import VARIABLES, atributos_localidades, estimacion_formula, variables  # noqa: E402
from health_data.processing.ruteo import TIEMPO_MINIMO_MIN  # noqa: E402
from health_data.trazabilidad import estado_git, huella_datos, ruta_relativa  # noqa: E402

log = logging.getLogger("health_data.modelo")

ARCHIVO_RUTAS = "rutas_entrenamiento.parquet"
NOMBRE_EN_REGISTRO = "tiempo_traslado"
EXPERIMENTO = "tiempo_traslado"
ALIAS_CAMPEON = "campeon"
GRUPOS_VALIDACION = 5
HIPERPARAMETROS = {"max_iter": 400, "learning_rate": 0.05, "random_state": 0}
# Único tipo que skops pide declarar como confiable para el gradient boosting: lo entrenamos nosotros
TIPOS_CONFIABLES = ["sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor"]
TRAMOS_KM = (0.0, 10.0, 30.0, 60.0, np.inf)
CANDIDATOS = ("linea_base", "gradient_boosting")
DESCRIPCION_CANDIDATOS = {
    "linea_base": "Fórmula calibrada del ruteo: línea recta × factor de rodeo, a la velocidad de su tramo",
    "gradient_boosting": "Gradient boosting (HistGradientBoostingRegressor) sobre el logaritmo del tiempo",
}


# --------------------------------------------------------------------------
# Datos y métricas
# --------------------------------------------------------------------------


def cargar_datos(procesados: Path) -> pd.DataFrame:
    """Rutas de entrenamiento con la localidad del destino, después de comprobar su contrato."""
    cfg = cargar_configuracion()
    contexto = Contexto(
        procesados=procesados, crudos=RAW_DATA_DIR, excluidas=frozenset(cfg.localidades_excluidas), umbrales=cfg.umbrales
    )
    reporte = validar_archivo(procesados / ARCHIVO_RUTAS, contexto)
    if not reporte.paso:
        raise ErrorDeCalidad(reporte)
    rutas = pd.read_parquet(procesados / ARCHIVO_RUTAS)
    clues = pd.read_parquet(procesados / "salud-001_establecimientos.parquet", columns=["clues", "cvegeo"])
    destino = clues.astype({"cvegeo": "string"}).set_index("clues")["cvegeo"]
    rutas["cvegeo_destino"] = rutas["clues"].map(destino)
    # Como en la tabla final: ningún traslado dura menos que el mínimo del ruteo
    rutas["tiempo_min"] = rutas["tiempo_min"].clip(lower=TIEMPO_MINIMO_MIN)
    return rutas


def umbrales() -> dict[str, float]:
    u = cargar_configuracion().umbrales
    return {"primer": float(u.tiempo_critico_min), "segundo": float(u.tiempo_critico_segundo_nivel_min)}


def metricas(real: np.ndarray, prediccion: np.ndarray, nivel: np.ndarray, limites: dict[str, float]) -> dict[str, float]:
    """Error absoluto medio, error relativo mediano y acierto del lado del umbral (total y cerca del umbral)."""
    real, prediccion = np.asarray(real, float), np.asarray(prediccion, float)
    umbral = np.array([limites[n] for n in nivel], dtype=float)
    acierta = (prediccion > umbral) == (real > umbral)
    cerca = np.abs(real - umbral) < 0.5 * umbral  # Casos donde el lado del umbral es dudoso
    return {
        "filas": int(len(real)),
        "error_absoluto_medio_min": float(np.mean(np.abs(prediccion - real))),
        "error_relativo_mediano": float(np.median(np.abs(prediccion - real) / real)),
        "acierto_umbral": float(acierta.mean()),
        "acierto_cerca_del_umbral": float(acierta[cerca].mean()) if cerca.any() else float("nan"),
    }


def _modelo(hiperparametros: dict[str, Any]) -> HistGradientBoostingRegressor:
    return HistGradientBoostingRegressor(**hiperparametros)


def predecir_crudo(modelo: HistGradientBoostingRegressor, x: pd.DataFrame) -> np.ndarray:
    """El modelo predice el logaritmo del tiempo: se regresa a minutos, con el mínimo del ruteo."""
    return np.maximum(np.exp(modelo.predict(x[VARIABLES])), TIEMPO_MINIMO_MIN)


def evaluar(
    rutas: pd.DataFrame, x: pd.DataFrame, hiperparametros: dict[str, Any], limites: dict[str, float]
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Validación cruzada agrupada por municipio de origen; devuelve métricas y predicciones fuera de muestra."""
    y = rutas["tiempo_min"].to_numpy(float)
    nivel = rutas["nivel"].to_numpy()
    fuera_de_muestra = np.zeros(len(rutas))
    for entrenamiento, prueba in GroupKFold(n_splits=GRUPOS_VALIDACION).split(x, y, rutas["cve_mun"]):
        modelo = _modelo(hiperparametros).fit(x.iloc[entrenamiento], np.log(y[entrenamiento]))
        fuera_de_muestra[prueba] = predecir_crudo(modelo, x.iloc[prueba])

    predicciones = pd.DataFrame(
        {
            "real": y,
            "nivel": nivel,
            "distancia_recta_km": x["distancia_recta_km"].to_numpy(),
            "linea_base": estimacion_formula(x["distancia_recta_km"].to_numpy(), nivel),
            "gradient_boosting": fuera_de_muestra,
        }
    )
    predicciones["tramo"] = pd.cut(
        predicciones["distancia_recta_km"], TRAMOS_KM, labels=["< 10 km", "10–30 km", "30–60 km", "> 60 km"], right=False
    )

    resultado: dict[str, Any] = {"total": {}, "por_nivel": {}, "por_tramo": {}}
    for candidato in CANDIDATOS:
        resultado["total"][candidato] = metricas(y, predicciones[candidato], nivel, limites)
        for clave, columna in (("por_nivel", "nivel"), ("por_tramo", "tramo")):
            # Los tramos salen en orden de distancia (es una categoría ordenada), no alfabético
            for valor, grupo in predicciones.groupby(columna, sort=True, observed=True):
                resultado[clave].setdefault(str(valor), {})[candidato] = metricas(
                    grupo["real"], grupo[candidato], grupo["nivel"].to_numpy(), limites
                )
    return resultado, predicciones


def elegir(totales: dict[str, dict[str, float]]) -> str:
    """El de mayor acierto del umbral; si empatan (a 4 decimales), el de menor error absoluto medio."""
    return max(
        CANDIDATOS,
        key=lambda c: (round(totales[c]["acierto_umbral"], 4), -totales[c]["error_absoluto_medio_min"]),
    )


# --------------------------------------------------------------------------
# MLflow, exportación y ficha
# --------------------------------------------------------------------------


def _metricas_planas(evaluacion: dict[str, Any]) -> dict[str, float]:
    planas = {}
    for candidato, valores in evaluacion["total"].items():
        for nombre, valor in valores.items():
            if nombre != "filas" and np.isfinite(valor):
                planas[f"{candidato}.{nombre}"] = valor
    return planas


def registrar_en_mlflow(
    modelo: HistGradientBoostingRegressor,
    x: pd.DataFrame,
    evaluacion: dict[str, Any],
    metadatos: dict[str, Any],
    dir_mlflow: Path,
) -> dict[str, Any]:
    """Registra el experimento y la versión del modelo; devuelve run_id y versión en el registro."""
    import mlflow
    from mlflow import MlflowClient

    dir_mlflow.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{(dir_mlflow / 'mlflow.db').resolve().as_posix()}")
    cliente = MlflowClient()
    if cliente.get_experiment_by_name(EXPERIMENTO) is None:
        cliente.create_experiment(EXPERIMENTO, artifact_location=(dir_mlflow / "artefactos").resolve().as_uri())
    mlflow.set_experiment(EXPERIMENTO)

    with mlflow.start_run(run_name=f"v{__version__}-{metadatos['commit'][:7] if metadatos['commit'] else 'sin-commit'}") as corrida:
        mlflow.log_params({**metadatos["hiperparametros"], "variables": len(VARIABLES), "grupos_validacion": GRUPOS_VALIDACION, "filas": metadatos["filas"]})
        mlflow.set_tags(
            {
                "version_proyecto": __version__,
                "commit": metadatos["commit"] or "",
                "cambios_sin_commit": str(metadatos["cambios_sin_commit"]),
                "huella_datos": metadatos["huella_datos"],
                "campeon": metadatos["campeon"],
            }
        )
        mlflow.log_metrics(_metricas_planas(evaluacion))
        mlflow.log_dict(evaluacion, "evaluacion.json")
        info = mlflow.sklearn.log_model(
            modelo,
            name="modelo",
            registered_model_name=NOMBRE_EN_REGISTRO,
            input_example=x[VARIABLES].head(5),
            skops_trusted_types=TIPOS_CONFIABLES,
        )
        version = info.registered_model_version
        if metadatos["campeon"] == "gradient_boosting":
            cliente.set_registered_model_alias(NOMBRE_EN_REGISTRO, ALIAS_CAMPEON, version)
        return {"run_id": corrida.info.run_id, "version_en_registro": int(version)}


def _tabla_metricas(filas: dict[str, dict[str, dict[str, float]]], titulo: str) -> list[str]:
    lineas = [
        f"| {titulo} | Modelo | Error medio (min) | Error relativo mediano | Acierto del umbral | Acierto cerca del umbral | Rutas |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for grupo, por_candidato in filas.items():
        for candidato in CANDIDATOS:
            m = por_candidato[candidato]
            cerca = "—" if not np.isfinite(m["acierto_cerca_del_umbral"]) else f"{m['acierto_cerca_del_umbral']:.1%}"
            lineas.append(
                f"| {grupo} | {candidato} | {m['error_absoluto_medio_min']:.1f} | {m['error_relativo_mediano']:.1%} | "
                f"{m['acierto_umbral']:.1%} | {cerca} | {m['filas']:,} |"
            )
    return lineas


def generar_ficha(metadatos: dict[str, Any], evaluacion: dict[str, Any]) -> str:
    """Ficha del modelo (model card) en Markdown."""
    t = evaluacion["total"]
    campeon = metadatos["campeon"]
    otro = "linea_base" if campeon == "gradient_boosting" else "gradient_boosting"
    mejora = t[otro]["error_absoluto_medio_min"] - t[campeon]["error_absoluto_medio_min"]
    lineas = [
        "# Ficha del modelo: tiempo de traslado por carretera",
        "",
        "Archivo generado por `make entrenar`. No editar a mano.",
        "",
        "## Qué hace",
        "",
        "Predice cuántos minutos se tarda en automóvil, por carretera, de una localidad de Sonora a otro punto del estado,",
        "sin consultar la API de Ruteo de INEGI (SAKBÉ). Lo usa la simulación \"¿y si se abre un centro de salud aquí?\"",
        "del tablero, donde el destino es una localidad que todavía no tiene establecimiento. **No reemplaza al ruteo**: la",
        "tabla final y sus cifras siguen saliendo de las rutas medidas por SAKBÉ.",
        "",
        "## Resultado",
        "",
        f"**Se usa: `{campeon}`** ({DESCRIPCION_CANDIDATOS[campeon]}). En validación cruzada por municipio acierta el lado del",
        f"umbral en el {t[campeon]['acierto_umbral']:.1%} de las rutas, contra {t[otro]['acierto_umbral']:.1%} de `{otro}`, con",
        f"un error medio de {t[campeon]['error_absoluto_medio_min']:.1f} min ({abs(mejora):.1f} min {'menos' if mejora >= 0 else 'más'}).",
        "",
        "## Datos",
        "",
        f"- **Entrenamiento:** `data/processed/{ARCHIVO_RUTAS}`, {metadatos['filas']:,} rutas medidas por SAKBÉ entre localidades",
        "  y sus establecimientos candidatos. Cumplen su contrato de calidad (`references/reglas_de_calidad.md`).",
        f"- **Huella de los datos:** `{metadatos['huella_datos']}`.",
        "- **Etiqueta:** el tiempo de SAKBÉ, con el mínimo de 3 min de la tabla final.",
        "",
        "## Variables",
        "",
        "Solo las que también se conocen para un sitio hipotético:",
        "",
        "- Geometría del par: distancia en línea recta, coordenadas de origen y destino y su diferencia.",
        "- Nivel de atención del destino (centro de salud u hospital).",
        "- Del origen y del destino: las categorías de aislamiento de CONEVAL (grado de accesibilidad, transporte público,",
        "  tiempo al centro de servicios y distancia a carretera pavimentada) y el tamaño de la localidad (ITER).",
        "",
        "## Cómo se evaluó",
        "",
        f"- **Validación cruzada agrupada por municipio de origen** ({GRUPOS_VALIDACION} grupos): cada ruta se predice con un modelo",
        "  que nunca vio su municipio, porque localidades vecinas comparten carreteras y casi las mismas rutas.",
        "- **Línea base:** la fórmula calibrada del ruteo. Ojo: se calibró con estas mismas rutas, así que su evaluación",
        "  le es favorable.",
        "- **Métrica principal: acierto del lado del umbral** (60 min al centro de salud y 120 al hospital), que es lo",
        "  que decide si una localidad tiene acceso comprometido. Se reporta también cerca del umbral (rutas a menos de la",
        "  mitad del umbral de distancia de él), donde la decisión es más difícil.",
        "",
        "### En total",
        "",
        *_tabla_metricas({"Todas": t}, "Conjunto"),
        "",
        "### Por nivel de atención",
        "",
        *_tabla_metricas(evaluacion["por_nivel"], "Nivel"),
        "",
        "### Por distancia en línea recta",
        "",
        *_tabla_metricas(evaluacion["por_tramo"], "Tramo"),
        "",
        "## Limitaciones",
        "",
        "- **SAKBÉ mide desde la red carretera**, no desde la localidad. El tramo entre una localidad alejada y la carretera",
        "  no está en las etiquetas, así que el modelo tampoco lo predice.",
        "- **Condiciones óptimas:** como SAKBÉ, sin tráfico, semáforos, clima ni paradas. El tiempo real puede ser mayor.",
        "- **Solo Sonora**, y solo hacia puntos parecidos a los de entrenamiento (localidades con carretera cercana). Para",
        "  un sitio muy apartado de la red, la predicción es menos confiable.",
        "- **Red carretera de 2026** (consultas del 16 al 18 de octubre). Si la red cambia, hay que volver a rutear y entrenar.",
        "",
        "## Monitoreo y reentrenamiento",
        "",
        "Al entrenar se guarda `referencia.json`: la distribución de cada variable, hasta cuándo son las rutas y el",
        "desempeño de esta tabla. En cada `make data` (o con `make monitorear`) se compara contra ella:",
        "",
        "- **Deriva de los datos:** PSI de cada variable. 0.1 o más es advertencia; 0.2 o más, conviene reentrenar.",
        "- **Desempeño con rutas nuevas:** solo con las rutas medidas después de entrenar. Si el acierto del umbral baja",
        "  2 puntos o más, o el error medio sube 20 % o más, conviene reentrenar.",
        "",
        "**Cuándo reentrenar (`make entrenar`):** cuando el monitor lo recomiende; cada vez que se vuelva a rutear; y,",
        "como rutina, después de la actualización anual de la Red Nacional de Caminos (INEGI la publica el 15 de",
        "diciembre).",
        "",
        "## Versión",
        "",
        f"- Proyecto {metadatos['version_proyecto']} · commit `{(metadatos['commit'] or 'sin registrar')[:7]}`"
        + (" (con cambios sin commit)" if metadatos["cambios_sin_commit"] else ""),
        f"- MLflow: experimento `{EXPERIMENTO}`, modelo `{NOMBRE_EN_REGISTRO}` versión {metadatos.get('version_en_registro', '—')}"
        + (f", alias `{ALIAS_CAMPEON}`" if campeon == "gradient_boosting" else ""),
        f"- Hiperparámetros: {', '.join(f'{k}={v}' for k, v in metadatos['hiperparametros'].items())}",
        f"- Entrenado el {metadatos['entrenado_en'][:16].replace('T', ' ')}",
        "",
        "Créditos: las rutas de entrenamiento provienen de la API de Ruteo (SAKBÉ v3.1) del Instituto Nacional de",
        "Estadística y Geografía (INEGI).",
    ]
    return "\n".join(lineas) + "\n"


def exportar(
    modelo: HistGradientBoostingRegressor,
    metadatos: dict[str, Any],
    evaluacion: dict[str, Any],
    directorio: Path,
    referencia: dict[str, Any] | None = None,
) -> None:
    """Modelo (formato seguro skops), métricas, metadatos, ficha y referencia del monitoreo en ``directorio``."""
    import skops.io as sio

    directorio.mkdir(parents=True, exist_ok=True)
    if referencia is not None:
        (directorio / ARCHIVO_REFERENCIA).write_text(json.dumps(referencia, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sio.dump(modelo, directorio / "modelo.skops")
    (directorio / "metricas.json").write_text(json.dumps(evaluacion, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (directorio / "metadatos.json").write_text(json.dumps(metadatos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (directorio / "FICHA.md").write_text(generar_ficha(metadatos, evaluacion), encoding="utf-8")


def entrenar(
    *,
    procesados: Path | None = None,
    directorio_modelo: Path | None = None,
    dir_mlflow: Path | None = None,
    hiperparametros: dict[str, Any] | None = None,
    usar_mlflow: bool = True,
) -> dict[str, Any]:
    """Evalúa, elige, entrena, registra y exporta. Devuelve los metadatos del modelo exportado."""
    procesados = procesados or PROCESSED_DATA_DIR
    directorio_modelo = directorio_modelo or DIR_MODELO_TIEMPO
    dir_mlflow = dir_mlflow or DIR_MLFLOW
    hiperparametros = hiperparametros or HIPERPARAMETROS
    limites = umbrales()

    rutas = cargar_datos(procesados)
    x = variables(rutas, atributos_localidades(procesados))
    evaluacion, _ = evaluar(rutas, x, hiperparametros, limites)
    campeon = elegir(evaluacion["total"])
    modelo = _modelo(hiperparametros).fit(x, np.log(rutas["tiempo_min"].to_numpy(float)))

    git = estado_git()
    metadatos: dict[str, Any] = {
        "nombre": NOMBRE_EN_REGISTRO,
        "campeon": campeon,
        "descripcion_campeon": DESCRIPCION_CANDIDATOS[campeon],
        "variables": VARIABLES,
        "hiperparametros": hiperparametros,
        "umbrales_min": limites,
        "filas": int(len(rutas)),
        "huella_datos": huella_datos(procesados / ARCHIVO_RUTAS),
        "error_absoluto_medio_min": evaluacion["total"][campeon]["error_absoluto_medio_min"],
        "acierto_umbral": evaluacion["total"][campeon]["acierto_umbral"],
        "version_proyecto": __version__,
        "commit": git.get("commit"),
        "cambios_sin_commit": bool(git.get("cambios_sin_commit")),
        "entrenado_en": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    if usar_mlflow:
        metadatos |= registrar_en_mlflow(modelo, x, evaluacion, metadatos, dir_mlflow)
    exportar(modelo, metadatos, evaluacion, directorio_modelo, construir_referencia(rutas, x, evaluacion, campeon))
    return metadatos


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m health_data.modelo.entrenar", description=__doc__.splitlines()[0])
    parser.add_argument("--sin-mlflow", action="store_true", help="No registra en MLflow (solo evalúa y exporta).")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        metadatos = entrenar(usar_mlflow=not args.sin_mlflow)
    except ErrorDeCalidad as exc:
        print(f"Error: las rutas de entrenamiento no cumplen su contrato: {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f"Error: {exc}. Corra `make data` primero.", file=sys.stderr)
        return 1

    ficha = DIR_MODELO_TIEMPO / "FICHA.md"
    print(f"Rutas de entrenamiento: {metadatos['filas']:,}")
    print(f"Ganador: {metadatos['campeon']} · acierto del umbral {metadatos['acierto_umbral']:.1%} · "
          f"error medio {metadatos['error_absoluto_medio_min']:.1f} min")
    if "version_en_registro" in metadatos:
        print(f"MLflow: modelo `{NOMBRE_EN_REGISTRO}` versión {metadatos['version_en_registro']} (corrida {metadatos['run_id'][:8]})")
    print(f"Exportado en {ruta_relativa(DIR_MODELO_TIEMPO, PROJECT_ROOT)}/ · ficha en {ruta_relativa(ficha, PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
