"""Monitoreo del modelo de tiempo de traslado (``make monitorear`` y paso del pipeline).

Un modelo puede empeorar sin que nadie lo note: si cambian los datos que recibe, o si cambia la realidad que
predice (la red carretera se actualiza cada 15 de diciembre). Este monitor revisa dos cosas contra la
**referencia** que se guarda al entrenar (``models/tiempo_traslado/referencia.json``):

1. **Deriva de los datos (drift):** para cada variable del modelo, el PSI (population stability index) entre su
   distribución al entrenar y la actual. Menos de 0.1, estable; de 0.1 a 0.2, advertencia; 0.2 o más, conviene
   reentrenar. Se puede medir siempre.
2. **Desempeño con rutas nuevas:** solo con las rutas que SAKBÉ midió **después** de entrenar (las de
   entrenamiento ya las conoce el modelo). Avisa si el acierto del umbral baja o el error sube más allá de lo
   que dice su ficha. Si no hay suficientes rutas nuevas, lo dice: se medirá al volver a rutear.

El resultado son advertencias con una recomendación, no errores: un modelo que empeora no invalida los datos,
pide reentrenar (``make entrenar``). Los umbrales están en ``config/fuentes_health.yaml``.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from health_data.config import DIR_MODELO_TIEMPO, PROCESSED_DATA_DIR, PROJECT_ROOT, Umbrales, cargar_configuracion
from health_data.modelo.variables import ATRIBUTOS, VARIABLES

ARCHIVO_REFERENCIA = "referencia.json"
DIR_MONITOREO = PROCESSED_DATA_DIR / "monitoreo"
# Variables que se comparan por frecuencia de cada valor; las demás, por deciles de su distribución al entrenar
CATEGORICAS = ["segundo_nivel", *[f"{a}_{lado}" for a in ATRIBUTOS for lado in ("origen", "destino")]]
VACIO = "vacío"
EPSILON = 1e-4  # Para que una categoría que no aparece no haga infinito el PSI

ESTABLE, AVISO, REENTRENAR, SIN_DATOS = "estable", "aviso", "reentrenar", "sin_datos"
ORDEN_ESTADOS = [ESTABLE, SIN_DATOS, AVISO, REENTRENAR]


# --------------------------------------------------------------------------
# Distribuciones y PSI
# --------------------------------------------------------------------------


def _proporciones_categoricas(serie: pd.Series) -> dict[str, float]:
    valores = serie.map(lambda v: VACIO if pd.isna(v) else str(int(v)) if float(v).is_integer() else str(v))
    return {k: float(v) for k, v in valores.value_counts(normalize=True).sort_index().items()}


def _cortes(serie: pd.Series) -> list[float]:
    cortes = np.unique(np.nanquantile(serie.to_numpy(float), np.linspace(0, 1, 11)))
    return [float(c) for c in cortes]


def _proporciones_numericas(serie: pd.Series, cortes: list[float]) -> list[float]:
    """Proporción en cada tramo entre cortes; los extremos quedan abiertos para valores fuera del rango original."""
    limites = [-np.inf, *cortes[1:-1], np.inf]
    conteo, _ = np.histogram(serie.dropna().to_numpy(float), bins=limites)
    total = conteo.sum()
    return [float(c / total) if total else 0.0 for c in conteo]


def psi(esperadas: list[float] | dict[str, float], observadas: list[float] | dict[str, float]) -> float:
    """Population stability index: Σ (o − e) · ln(o / e). 0 es igual; 0.2 o más es un cambio fuerte."""
    if isinstance(esperadas, dict):
        claves = sorted(set(esperadas) | set(observadas))
        e = np.array([esperadas.get(k, 0.0) for k in claves])
        o = np.array([observadas.get(k, 0.0) for k in claves])
    else:
        e, o = np.asarray(esperadas, float), np.asarray(observadas, float)
    e, o = np.clip(e, EPSILON, None), np.clip(o, EPSILON, None)
    return float(np.sum((o - e) * np.log(o / e)))


def distribuciones(x: pd.DataFrame) -> dict[str, dict[str, Any]]:
    """Distribución de referencia de cada variable del modelo."""
    resultado: dict[str, dict[str, Any]] = {}
    for variable in VARIABLES:
        if variable in CATEGORICAS:
            resultado[variable] = {"tipo": "categorica", "proporciones": _proporciones_categoricas(x[variable])}
        else:
            cortes = _cortes(x[variable])
            resultado[variable] = {"tipo": "numerica", "cortes": cortes, "proporciones": _proporciones_numericas(x[variable], cortes)}
    return resultado


# --------------------------------------------------------------------------
# Referencia (se guarda al entrenar)
# --------------------------------------------------------------------------


def construir_referencia(rutas: pd.DataFrame, x: pd.DataFrame, evaluacion: dict[str, Any], campeon: str) -> dict[str, Any]:
    """Lo que el monitor compara después: distribuciones, hasta cuándo son las rutas y el desempeño esperado."""
    return {
        "creada_en": datetime.now().astimezone().isoformat(timespec="seconds"),
        "filas": int(len(rutas)),
        "consultado_hasta": str(rutas["consultado_en"].max()),
        "campeon": campeon,
        "desempeno": evaluacion["total"][campeon],
        "variables": distribuciones(x),
    }


# --------------------------------------------------------------------------
# Monitoreo
# --------------------------------------------------------------------------


def _estado_psi(valor: float, u: Umbrales) -> str:
    if valor >= u.monitoreo_psi_reentrenar:
        return REENTRENAR
    return AVISO if valor >= u.monitoreo_psi_aviso else ESTABLE


def deriva(x: pd.DataFrame, referencia: dict[str, Any], u: Umbrales) -> dict[str, dict[str, Any]]:
    """PSI de cada variable contra su distribución al entrenar."""
    resultado = {}
    for variable, ref in referencia["variables"].items():
        if variable not in x.columns:
            continue
        if ref["tipo"] == "categorica":
            valor = psi(ref["proporciones"], _proporciones_categoricas(x[variable]))
        else:
            valor = psi(ref["proporciones"], _proporciones_numericas(x[variable], ref["cortes"]))
        resultado[variable] = {"psi": round(valor, 4), "estado": _estado_psi(valor, u)}
    return resultado


def desempeno(
    rutas: pd.DataFrame, modelo: Any, referencia: dict[str, Any], u: Umbrales, limites: dict[str, float]
) -> dict[str, Any]:
    """Métricas del modelo solo con las rutas medidas después de entrenar, contra las de su ficha."""
    from health_data.modelo.entrenar import metricas

    nuevas = rutas[rutas["consultado_en"].astype(str) > referencia["consultado_hasta"]]
    resultado: dict[str, Any] = {"rutas_nuevas": int(len(nuevas)), "referencia": referencia["desempeno"]}
    if len(nuevas) < u.monitoreo_rutas_nuevas_minimas:
        resultado["estado"] = SIN_DATOS
        resultado["detalle"] = (
            f"{len(nuevas):,} rutas nuevas desde el entrenamiento (se necesitan {u.monitoreo_rutas_nuevas_minimas}); "
            "el desempeño se medirá al volver a rutear con `make rutas`."
        )
        return resultado

    actuales = metricas(nuevas["tiempo_min"].to_numpy(float), modelo.predecir(nuevas), nuevas["nivel"].to_numpy(), limites)
    ref = referencia["desempeno"]
    caida = ref["acierto_umbral"] - actuales["acierto_umbral"]
    aumento = actuales["error_absoluto_medio_min"] / ref["error_absoluto_medio_min"] - 1
    empeora = caida >= u.monitoreo_caida_acierto or aumento >= u.monitoreo_aumento_error
    resultado |= {
        "metricas": actuales,
        "caida_acierto": round(caida, 4),
        "aumento_error": round(aumento, 4),
        "estado": REENTRENAR if empeora else ESTABLE,
        "detalle": (
            f"Con {len(nuevas):,} rutas nuevas: acierto del umbral {actuales['acierto_umbral']:.1%} "
            f"(al entrenar, {ref['acierto_umbral']:.1%}) y error medio {actuales['error_absoluto_medio_min']:.1f} min "
            f"(al entrenar, {ref['error_absoluto_medio_min']:.1f})."
        ),
    }
    return resultado


def monitorear(
    rutas: pd.DataFrame, x: pd.DataFrame, modelo: Any, referencia: dict[str, Any], *, umbrales: Umbrales | None = None,
    limites: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Deriva y desempeño, con un estado general y la recomendación que corresponde."""
    from health_data.modelo.entrenar import umbrales as umbrales_de_tiempo

    u = umbrales or cargar_configuracion().umbrales
    por_variable = deriva(x, referencia, u)
    rendimiento = desempeno(rutas, modelo, referencia, u, limites or umbrales_de_tiempo())
    peor_variable = max(por_variable, key=lambda v: por_variable[v]["psi"]) if por_variable else None
    estado_deriva = max((d["estado"] for d in por_variable.values()), key=ORDEN_ESTADOS.index, default=ESTABLE)

    avisos = []
    movidas = [v for v, d in por_variable.items() if d["estado"] != ESTABLE]
    if movidas:
        avisos.append(
            f"Cambiaron los datos de {len(movidas)} variables del modelo (la que más: {peor_variable}, PSI "
            f"{por_variable[peor_variable]['psi']:.2f})."
        )
    if rendimiento["estado"] == REENTRENAR:
        avisos.append(f"El modelo empeoró con rutas nuevas. {rendimiento['detalle']}")

    estado = max([estado_deriva, rendimiento["estado"]], key=ORDEN_ESTADOS.index)
    recomendaciones = {
        ESTABLE: "Ninguna: el modelo sigue vigente.",
        SIN_DATOS: "Ninguna por ahora. Al volver a rutear (después de cada actualización de la red, el 15 de diciembre), correr `make data`: el monitor medirá el desempeño con las rutas nuevas.",
        AVISO: "Revisar qué cambió en los datos; si el cambio es real, reentrenar con `make entrenar`.",
        REENTRENAR: "Reentrenar con `make entrenar` y revisar la ficha del modelo nuevo.",
    }
    return {
        "fecha": datetime.now().astimezone().isoformat(timespec="seconds"),
        "estado": estado,
        "recomendacion": recomendaciones[estado],
        "avisos": avisos,
        "deriva": {"estado": estado_deriva, "psi_maximo": por_variable[peor_variable]["psi"] if peor_variable else 0.0,
                   "variable_con_mas_cambio": peor_variable, "por_variable": por_variable},
        "desempeno": rendimiento,
        "referencia": {"creada_en": referencia["creada_en"], "filas": referencia["filas"], "consultado_hasta": referencia["consultado_hasta"]},
    }


def cargar_referencia(directorio: Path | None = None) -> dict[str, Any]:
    return json.loads(((directorio or DIR_MODELO_TIEMPO) / ARCHIVO_REFERENCIA).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    """Monitorea el modelo exportado con las rutas actuales y guarda el resultado en data/processed/monitoreo/."""
    from health_data.modelo.entrenar import cargar_datos
    from health_data.modelo.predecir import ModeloTiempo
    from health_data.modelo.variables import atributos_localidades, variables

    rutas = cargar_datos(PROCESSED_DATA_DIR)
    x = variables(rutas, atributos_localidades(PROCESSED_DATA_DIR))
    resultado = monitorear(rutas, x, ModeloTiempo.cargar(), cargar_referencia())

    DIR_MONITOREO.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(resultado, ensure_ascii=False, indent=2) + "\n"
    for archivo in (DIR_MONITOREO / "ultimo.json", DIR_MONITOREO / f"{datetime.now():%Y%m%dT%H%M%S}.json"):
        archivo.write_text(texto, encoding="utf-8")

    print(f"Monitoreo del modelo: {resultado['estado']}")
    print(f"  Deriva: {resultado['deriva']['estado']} (PSI máximo {resultado['deriva']['psi_maximo']:.3f}, en {resultado['deriva']['variable_con_mas_cambio']})")
    print(f"  Desempeño: {resultado['desempeno']['detalle']}")
    print(f"  Recomendación: {resultado['recomendacion']}")
    print(f"Guardado en {(DIR_MONITOREO / 'ultimo.json').relative_to(PROJECT_ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
