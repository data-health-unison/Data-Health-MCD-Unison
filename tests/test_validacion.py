"""Pruebas de la validación por línea de comandos (`make validar`)."""

from pathlib import Path

import pandas as pd
import sinteticos

from health_data import validacion
from health_data.calidad import Contexto


def test_validar_tabla_vacia(tmp_path) -> None:
    rep = validacion.validar_tabla_final(pd.DataFrame(), Contexto(tmp_path, tmp_path))
    assert not rep.paso
    assert [c.nombre for c in rep.errores] == ["filas"]


def test_validar_tabla_correcta(tmp_path) -> None:
    rep = validacion.validar_tabla_final(sinteticos.final(), sinteticos.proyecto(tmp_path))
    assert rep.paso and rep.errores == []


def _escribir_final(carpeta: Path, tabla: pd.DataFrame, monkeypatch) -> Path:
    """Tabla final en un proyecto sintético, que la CLI usa como contexto en vez del proyecto real."""
    contexto = sinteticos.proyecto(carpeta)
    monkeypatch.setattr(Contexto, "del_proyecto", classmethod(lambda cls: contexto))
    ruta = contexto.procesados / "accesibilidad_localidades.parquet"
    tabla.to_parquet(ruta, index=False)
    return ruta


def test_cli_termina_en_1_si_hay_errores(tmp_path, monkeypatch, capsys) -> None:
    mala = sinteticos.final()
    mala.loc[0, "primary_time_min"] = -1.0
    assert validacion.main(["--archivo", str(_escribir_final(tmp_path, mala, monkeypatch))]) == 1
    salida = capsys.readouterr().out
    assert "[FALLA]" in salida and "primary_time_min" in salida


def test_cli_termina_en_0_con_solo_advertencias(tmp_path, monkeypatch, capsys) -> None:
    lejana = sinteticos.final()
    lejana.loc[0, "secondary_time_min"] = 420.0
    assert validacion.main(["--archivo", str(_escribir_final(tmp_path, lejana, monkeypatch))]) == 0
    assert "[AVISO]" in capsys.readouterr().out


def test_cli_sin_tablas(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(validacion, "PROCESSED_DATA_DIR", tmp_path)
    assert validacion.main([]) == 1
    assert "make data" in capsys.readouterr().out
