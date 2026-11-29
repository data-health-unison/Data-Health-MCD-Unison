"""Carga el modelo exportado en ``models/tiempo_traslado/`` y predice tiempos de traslado.

Usa el ganador de la evaluación (``metadatos.json``): el gradient boosting o, si hubiera salido mejor, la
fórmula calibrada. No necesita MLflow.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from health_data.config import DIR_MODELO_TIEMPO, PROCESSED_DATA_DIR
from health_data.modelo.variables import VARIABLES, atributos_localidades, estimacion_formula, variables
from health_data.processing.ruteo import TIEMPO_MINIMO_MIN


@dataclass
class ModeloTiempo:
    """El modelo ganador, listo para predecir minutos de traslado entre pares origen–destino."""

    metadatos: dict[str, Any]
    atributos: pd.DataFrame
    modelo: Any = None  # El gradient boosting; None si ganó la fórmula

    @classmethod
    def cargar(cls, directorio: Path | None = None, procesados: Path | None = None) -> ModeloTiempo:
        from health_data.modelo.entrenar import TIPOS_CONFIABLES

        directorio = directorio or DIR_MODELO_TIEMPO
        metadatos = json.loads((directorio / "metadatos.json").read_text(encoding="utf-8"))
        modelo = None
        if metadatos["campeon"] == "gradient_boosting":
            import skops.io as sio

            modelo = sio.load(directorio / "modelo.skops", trusted=TIPOS_CONFIABLES)
        return cls(metadatos, atributos_localidades(procesados or PROCESSED_DATA_DIR), modelo)

    @property
    def error_tipico_min(self) -> float:
        """Error absoluto medio del ganador en la validación cruzada, para mostrar el "± X min"."""
        return float(self.metadatos["error_absoluto_medio_min"])

    def predecir(self, pares: pd.DataFrame) -> np.ndarray:
        """Minutos de traslado para cada par (ver ``variables.variables`` para las columnas que necesita)."""
        x = variables(pares, self.atributos)
        if self.modelo is None:
            return estimacion_formula(x["distancia_recta_km"].to_numpy(), pares["nivel"].to_numpy())
        return np.maximum(np.exp(self.modelo.predict(x[VARIABLES])), TIEMPO_MINIMO_MIN)
