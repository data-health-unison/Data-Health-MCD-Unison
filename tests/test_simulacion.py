"""Pruebas de la simulación "¿y si se abre un centro aquí?" con un modelo cuyo efecto se calcula a mano."""

import numpy as np
import pandas as pd
import pytest
import sinteticos

from health_data import simulacion
from health_data.calidad import validar
from health_data.config import Umbrales


class ModeloFalso:
    """10 min a cualquier sitio, salvo que se le diga otra cosa."""

    error_tipico_min = 9.4

    def __init__(self, minutos: float = 10.0) -> None:
        self.minutos, self.pedidos = minutos, 0

    def predecir(self, pares: pd.DataFrame) -> np.ndarray:
        self.pedidos += len(pares)
        return np.full(len(pares), self.minutos)


def _tabla() -> pd.DataFrame:
    """Cinco localidades: dos sin problema, una lejos del centro de salud, una lejos del hospital y una lejana."""
    return pd.DataFrame(
        {
            "locality_id": ["260010001", "260010002", "260010003", "260010004", "260700001"],
            "locality_name": ["Pueblo", "Rancho del centro", "Rancho del hospital", "Ejido", "Lejana"],
            "municipality_name": ["A", "A", "A", "A", "B"],
            "population": [500, 40, 60, 150, 30],
            "latitude": [29.00, 29.10, 29.20, 29.05, 31.50],  # Lejana: a más de 250 km
            "longitude": [-110.00, -110.10, -110.20, -110.05, -113.00],
            "primary_time_min": [10.0, 90.0, 20.0, 15.0, 100.0],
            "secondary_time_min": [30.0, 60.0, 200.0, 40.0, 300.0],
            "poblacion_60_y_mas": [50.0, 4.0, 6.0, 15.0, 3.0],
            "poblacion_con_discapacidad": [5.0, 1.0, 2.0, 3.0, 1.0],
            "poblacion_sin_afiliacion": [10.0, 5.0, 10.0, 20.0, 5.0],
            "poblacion_lengua_indigena": [0.0, 0.0, 1.0, 0.0, 0.0],
            "pct_viviendas_sin_auto_ni_moto": [10.0, 50.0, 50.0, 20.0, 60.0],
        }
    )


U = Umbrales()  # 60 min al centro de salud y 120 al hospital


def test_un_hospital_rescata_a_quien_le_falta_el_hospital() -> None:
    r = simulacion.simular(_tabla(), ModeloFalso(), "260010001", "segundo", umbrales=U)
    assert r.antes == {"personas": 130, "localidades": 3}
    assert r.beneficiadas["locality_name"].tolist() == ["Rancho del hospital"]
    assert r.personas_beneficiadas == 60
    # Lejana está fuera del radio: no cambia
    assert "Lejana" not in r.mas_rapidas["locality_name"].tolist()
    assert r.grupos["poblacion_60_y_mas"] == 6


def test_un_centro_de_salud_no_rescata_a_quien_le_falta_el_hospital() -> None:
    r = simulacion.simular(_tabla(), ModeloFalso(), "260010001", "primer", umbrales=U)
    assert r.beneficiadas["locality_name"].tolist() == ["Rancho del centro"]
    assert r.despues["personas"] == 130 - 40


def test_si_el_sitio_queda_mas_lejos_nada_cambia() -> None:
    r = simulacion.simular(_tabla(), ModeloFalso(minutos=500.0), "260010001", "segundo", umbrales=U)
    assert r.personas_beneficiadas == 0 and r.mas_rapidas.empty


def test_sitio_inexistente() -> None:
    with pytest.raises(KeyError, match="260999999"):
        simulacion.simular(_tabla(), ModeloFalso(), "260999999", "primer", umbrales=U)


def test_el_ranking_coincide_con_la_simulacion_de_cada_sitio() -> None:
    tabla = _tabla()
    ranking = simulacion.ranking(tabla, ModeloFalso(), "segundo", poblacion_minima=100, umbrales=U)
    # Candidatas de 100 habitantes o más: Pueblo (500) y Ejido (150). Las dos rescatan al rancho del hospital; en el
    # empate decide la clave, y Pueblo va primero
    assert ranking["localidad"].tolist() == ["Pueblo", "Ejido"]
    assert ranking["rango"].tolist() == [1, 2]
    for fila in ranking.itertuples():
        assert simulacion.simular(tabla, ModeloFalso(), fila.cvegeo, "segundo", umbrales=U).personas_beneficiadas == fila.personas_beneficiadas


def test_el_ranking_solo_predice_contra_las_rescatables() -> None:
    """Solo pueden beneficiarse las comprometidas por ese nivel: el modelo no se usa para las demás."""
    modelo = ModeloFalso()
    simulacion.ranking(_tabla(), modelo, "primer", poblacion_minima=100, umbrales=U)
    assert modelo.pedidos == 2  # Rancho del centro × 2 candidatas; Lejana queda fuera del radio


def test_ranking_cumple_su_contrato(tmp_path) -> None:
    contexto = sinteticos.proyecto(tmp_path)
    final = sinteticos.final()
    final.loc[0, ["primary_time_min", "population"]] = [90.0, 100]  # Una comprometida por el centro de salud
    final.to_parquet(contexto.procesados / "accesibilidad_localidades.parquet", index=False)
    ranking = simulacion.ranking(final, ModeloFalso(), "primer", poblacion_minima=50, umbrales=U)
    ranking = ranking.astype({c: "string" for c in ("nivel", "cvegeo", "localidad", "municipio")})
    reporte = validar(ranking, simulacion.ARCHIVO_SALIDA.name, contexto)
    assert reporte.paso, [f"{c.nombre}: {c.detalle}" for c in reporte.errores]
