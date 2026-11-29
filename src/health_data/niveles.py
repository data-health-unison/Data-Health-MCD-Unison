"""Qué establecimientos cuentan como primer y segundo nivel de atención en el análisis.

- Primer nivel (centro de salud): los de primer nivel y cualquier establecimiento de consulta
  externa. Por eso la consulta externa de un hospital también cuenta como centro de salud.
- Segundo nivel (hospital): los de segundo o tercer nivel y cualquier establecimiento de
  hospitalización.

La usan el ruteo, para elegir los destinos, y las reglas de calidad, para comprobarlos.
"""

from __future__ import annotations

import pandas as pd


def es_primer_nivel(establecimientos: pd.DataFrame) -> pd.Series:
    """Establecimientos que cuentan como centro de salud."""
    return establecimientos["nivel_atencion"].str.contains("PRIMER", na=False) | establecimientos[
        "tipo_establecimiento"
    ].str.contains("CONSULTA EXTERNA", na=False)


def es_segundo_nivel(establecimientos: pd.DataFrame) -> pd.Series:
    """Establecimientos que cuentan como hospital."""
    return establecimientos["nivel_atencion"].str.contains("SEGUNDO|TERCER", na=False) | establecimientos[
        "tipo_establecimiento"
    ].str.contains("HOSPITALIZACION", na=False)
