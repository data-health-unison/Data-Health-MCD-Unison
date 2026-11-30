"""Pruebas del pipeline principal."""

import json
import sys
import types

import pandas as pd
import pytest
import sinteticos

from health_data import pipeline
from health_data.calidad import Comprobacion, Contexto, ErrorDeCalidad, ReporteValidacion
from health_data.pipeline import ensure_directories
from health_data.trazabilidad import guardar_parquet

GIT = {"commit": "a" * 40, "rama": "main", "cambios_sin_commit": []}
FINAL = "accesibilidad_localidades.parquet"


def test_ensure_directories() -> None:
    """Comprueba que los directorios puedan crearse."""
    ensure_directories()


def _ruteo_falso(llamadas: list[str]):
    return lambda: llamadas.append("ruteo") or pipeline.Paso("ruteo", pipeline.ESTADO_EJECUTADO)


def _salida(manifiesto: dict, nombre: str = FINAL) -> dict:
    return next(s for s in manifiesto["salidas"] if s["ruta"].endswith(nombre))


def _paso(manifiesto: dict, nombre: str) -> dict:
    return next(p for p in manifiesto["pasos"] if p["nombre"] == nombre)


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    """Proyecto temporal con ITER, CLUES y CONEVAL sintéticos (que cumplen sus contratos)."""
    monkeypatch.setattr(pipeline, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(pipeline, "RAW_DATA_DIR", tmp_path / "raw")
    monkeypatch.setattr(pipeline, "INTERIM_DATA_DIR", tmp_path / "interim")
    monkeypatch.setattr(pipeline, "PROCESSED_DATA_DIR", tmp_path / "processed")
    # Sin procesamientos reales: no deben tocar data/ del proyecto
    monkeypatch.setattr(pipeline, "PROCESAMIENTOS", ())
    monkeypatch.setattr(pipeline, "estado_git", lambda *_: GIT)
    monkeypatch.setattr(pipeline, "ARCHIVO_TABLA_FINAL", tmp_path / "processed" / FINAL)
    monkeypatch.setattr(pipeline, "ARCHIVO_MANIFIESTO", tmp_path / "processed" / "manifiesto.json")
    monkeypatch.setattr(pipeline, "ensure_directories", lambda: None)
    monkeypatch.setattr(pipeline, "paso_cartografia", lambda **_: None)
    monkeypatch.setattr(pipeline, "paso_descargas", lambda **_: {})
    # Sin la tabla de entrenamiento real: lee el caché y las tablas de data/ del proyecto
    monkeypatch.setattr(
        pipeline, "paso_rutas_entrenamiento", lambda *_: pipeline.Paso("rutas de entrenamiento", pipeline.ESTADO_OMITIDO)
    )
    monkeypatch.setattr(pipeline, "paso_simulacion", lambda *_: pipeline.Paso("ranking de ubicaciones", pipeline.ESTADO_OMITIDO))
    monkeypatch.setattr(pipeline, "paso_monitoreo", lambda: (pipeline.Paso("monitoreo del modelo", pipeline.ESTADO_OMITIDO), None))
    sinteticos.proyecto(tmp_path)
    return tmp_path


def _guardar_final(tabla: pd.DataFrame, git: dict = GIT) -> None:
    guardar_parquet(tabla, pipeline.ARCHIVO_TABLA_FINAL, git=git)


def _procesador(monkeypatch, raiz, nombre: str, tabla: pd.DataFrame, archivo: str) -> types.ModuleType:
    """Módulo de procesamiento falso cuyo crudo y salida ya existen."""
    modulo = types.ModuleType(nombre)
    modulo.ARCHIVO_CRUDO = raiz / "raw" / f"{nombre}.zip"
    modulo.ARCHIVO_CRUDO.touch()
    modulo.SALIDAS = (raiz / "processed" / archivo,)
    tabla.to_parquet(modulo.SALIDAS[0], index=False)
    modulo.main = lambda: None
    monkeypatch.setitem(sys.modules, nombre, modulo)
    return modulo


# --------------------------------------------------------------------------
# Recorrido y validación
# --------------------------------------------------------------------------


def test_run_pipeline_valida_y_registra_en_manifiesto(entorno, monkeypatch) -> None:
    """Sin insumos no hay ruteo, pero se valida la tabla existente; un error de calidad da resultado error."""
    llamadas = []
    monkeypatch.setattr(pipeline, "paso_ruteo", _ruteo_falso(llamadas))
    (entorno / "processed" / "salud-001_establecimientos.parquet").unlink()
    # Cobertura de 33 %: error (mínimo 95 %)
    sinteticos.final(["ok", "sin_ruta", "sin_ruta"]).to_parquet(pipeline.ARCHIVO_TABLA_FINAL, index=False)

    manifiesto = pipeline.run_pipeline()

    assert llamadas == []
    assert manifiesto["resultado"] == "error"
    ruteo = _paso(manifiesto, "ruteo")
    assert ruteo["estado"] == "omitido" and ruteo["tablas"] == [FINAL]
    (tabla,) = manifiesto["calidad"]["tablas"]
    assert tabla["paso"] is False
    assert "cobertura_ruteo_sakbe" in [e["nombre"] for e in tabla["errores"]]
    assert any(a.startswith(f"ERROR en {FINAL}") for a in manifiesto["advertencias"])
    salida = _salida(manifiesto)
    assert salida["filas"] == 3 and salida["huella"].startswith("sha256:")
    # Escrita sin guardar_parquet: no tiene sello y se avisa
    assert salida["sello"] is None
    assert any("antes de existir el sello" in a for a in manifiesto["advertencias"])


def test_run_pipeline_siempre_recalcula_ruteo(entorno, monkeypatch) -> None:
    """Con insumos procesados el ruteo se recalcula aunque la tabla ya exista, y su salida se valida."""
    llamadas = []
    monkeypatch.setattr(pipeline, "paso_ruteo", _ruteo_falso(llamadas))
    _guardar_final(sinteticos.final())

    manifiesto = pipeline.run_pipeline()

    assert llamadas == ["ruteo"]
    assert manifiesto["resultado"] == "ok"
    assert manifiesto["calidad"]["paso"] is True and manifiesto["calidad"]["errores"] == 0
    assert _paso(manifiesto, "ruteo")["tablas"] == [FINAL]


def test_paso_ruteo_usa_solo_cache(monkeypatch) -> None:
    """El pipeline llama al ruteo sin argumentos: nunca con --sakbe (no gasta cuota)."""
    from health_data.processing import ruteo

    recibidos = []
    monkeypatch.setattr(ruteo, "main", lambda argv=None: recibidos.append(argv) or 0)
    pipeline.paso_ruteo()
    assert recibidos == [None]


def test_fuente_invalida_detiene_el_ruteo(entorno, monkeypatch) -> None:
    """Si ITER no cumple su contrato, el ruteo no corre y la corrida termina en error."""
    llamadas = []
    monkeypatch.setattr(pipeline, "paso_ruteo", _ruteo_falso(llamadas))
    mala = sinteticos.iter_()
    mala.loc[0, "poblacion_total"] = pd.NA
    _procesador(monkeypatch, entorno, "iter_falso", mala, "inegi-pop-001_localidades.parquet")
    monkeypatch.setattr(pipeline, "PROCESAMIENTOS", (("INEGI-POP-001", "iter_falso"),))

    manifiesto = pipeline.run_pipeline()

    assert llamadas == []
    ruteo = _paso(manifiesto, "ruteo")
    assert ruteo["estado"] == "omitido" and "INEGI-POP-001" in ruteo["detalle"]
    assert manifiesto["resultado"] == "error"
    assert any("ERROR en inegi-pop-001_localidades.parquet · poblacion_total" in a for a in manifiesto["advertencias"])


def test_error_de_calidad_al_procesar_queda_registrado(entorno, monkeypatch) -> None:
    """Un procesador que lanza ErrorDeCalidad: el paso falla y su reporte queda en el manifiesto."""
    reporte = ReporteValidacion("salud-001_establecimientos.parquet")
    reporte.agregar(Comprobacion("clues", False, "valores repetidos: 1 filas"))
    modulo = _procesador(monkeypatch, entorno, "clues_falso", sinteticos.clues(), "salud-001_establecimientos.parquet")

    def falla():
        raise ErrorDeCalidad(reporte)

    modulo.main = falla
    monkeypatch.setattr(pipeline, "PROCESAMIENTOS", (("SALUD-001", "clues_falso"),))
    monkeypatch.setattr(pipeline, "paso_ruteo", _ruteo_falso([]))
    manifiesto = pipeline.run_pipeline(reprocesar=True)

    paso = _paso(manifiesto, "procesar SALUD-001")
    assert paso["estado"] == "fallido" and "no se guardó" in paso["detalle"]
    assert manifiesto["calidad"]["tablas"][0]["errores"][0]["nombre"] == "clues"
    assert _paso(manifiesto, "ruteo")["estado"] == "omitido"
    assert manifiesto["resultado"] == "error"


def test_descarga_fallida_no_se_procesa(entorno, monkeypatch) -> None:
    """Un crudo que no se pudo verificar (por ejemplo, cambió después de descargarse) no se procesa."""
    llamadas = []
    modulo = _procesador(monkeypatch, entorno, "clues_falso", sinteticos.clues(), "salud-001_establecimientos.parquet")
    modulo.main = lambda: llamadas.append("main")
    monkeypatch.setattr(pipeline, "PROCESAMIENTOS", (("SALUD-001", "clues_falso"),))
    monkeypatch.setattr(
        pipeline,
        "paso_descargas",
        lambda **_: {"SALUD-001": {"id_fuente": "SALUD-001", "estado": "fallido", "error": "la huella no es la registrada"}},
    )
    monkeypatch.setattr(pipeline, "paso_ruteo", _ruteo_falso([]))

    manifiesto = pipeline.run_pipeline(reprocesar=True)

    assert llamadas == []
    paso = _paso(manifiesto, "procesar SALUD-001")
    assert paso["estado"] == "omitido" and "descarga falló" in paso["detalle"]
    assert _paso(manifiesto, "ruteo")["estado"] == "omitido"
    assert manifiesto["resultado"] == "error"


def test_cartografia_fallida_no_invalida_los_datos(entorno, monkeypatch) -> None:
    def sin_red(**_):
        raise ConnectionError("sin internet")

    monkeypatch.setattr(pipeline, "paso_cartografia", sin_red)
    monkeypatch.setattr(pipeline, "paso_ruteo", _ruteo_falso([]))
    _guardar_final(sinteticos.final())
    manifiesto = pipeline.run_pipeline()
    assert _paso(manifiesto, "cartografia")["estado"] == "fallido"
    assert manifiesto["resultado"] == "ok"


def test_resultado_con_advertencias(entorno, monkeypatch) -> None:
    monkeypatch.setattr(pipeline, "paso_ruteo", _ruteo_falso([]))
    lejana = sinteticos.final()
    lejana.loc[0, "secondary_time_min"] = 420.0
    _guardar_final(lejana)
    assert pipeline.run_pipeline()["resultado"] == "con_advertencias"


@pytest.mark.parametrize(("resultado", "codigo"), [("ok", 0), ("con_advertencias", 0), ("error", 1)])
def test_codigo_de_salida(monkeypatch, resultado, codigo) -> None:
    """`make data` falla (código 1) solo si algo invalida los datos."""
    monkeypatch.setattr(pipeline, "run_pipeline", lambda **_: {"resultado": resultado})
    monkeypatch.setattr(pipeline.logging, "basicConfig", lambda **_: None)
    assert pipeline.main([]) == codigo


# --------------------------------------------------------------------------
# Manifiesto
# --------------------------------------------------------------------------


def test_manifiesto_registra_corrida_y_guarda_historial(entorno, monkeypatch) -> None:
    """El manifiesto dice versión y commit, y cada corrida queda también en el historial."""
    from health_data import __version__

    monkeypatch.setattr(pipeline, "estado_git", lambda *_: {**GIT, "cambios_sin_commit": ["app.py"]})
    _guardar_final(sinteticos.final())

    manifiesto = pipeline.run_pipeline()

    corrida = manifiesto["corrida"]
    assert corrida["version"] == __version__ and corrida["commit"] == GIT["commit"]
    assert corrida["cambios_sin_commit"] == ["app.py"]
    assert any("cambios sin commit" in a for a in manifiesto["advertencias"])
    salida = _salida(manifiesto)
    assert salida["sello"]["commit"] == GIT["commit"] and salida["al_dia"] is True
    historial = entorno / "processed" / "manifiestos" / f"{manifiesto['id_corrida']}.json"
    assert json.loads(historial.read_text(encoding="utf-8")) == json.loads(
        pipeline.ARCHIVO_MANIFIESTO.read_text(encoding="utf-8")
    )
    # Las rutas son relativas al proyecto
    assert "/Users/" not in pipeline.ARCHIVO_MANIFIESTO.read_text(encoding="utf-8")


def test_salida_de_otro_commit_se_avisa(entorno) -> None:
    _guardar_final(sinteticos.final(), git={**GIT, "commit": "b" * 40})
    manifiesto = pipeline.run_pipeline()
    assert _salida(manifiesto)["al_dia"] is False
    assert any("con el commit bbbbbbb" in a for a in manifiesto["advertencias"])


def test_paso_que_falla_queda_registrado(entorno, monkeypatch) -> None:
    """Un paso que falla queda en el manifiesto con su error, y la corrida termina en error."""

    def ruteo_roto():
        return pipeline._ejecutar("ruteo", lambda: 1 / 0)

    monkeypatch.setattr(pipeline, "paso_ruteo", ruteo_roto)
    manifiesto = pipeline.run_pipeline()
    ruteo = _paso(manifiesto, "ruteo")
    assert ruteo["estado"] == "fallido" and "ZeroDivisionError" in ruteo["detalle"]
    assert any("Falló el paso «ruteo»" in a for a in manifiesto["advertencias"])
    assert manifiesto["resultado"] == "error"


# --------------------------------------------------------------------------
# Procesamiento por fuente
# --------------------------------------------------------------------------


def test_procesamiento_reutiliza_omite_o_ejecuta(tmp_path, monkeypatch) -> None:
    """Sin crudo ni salidas se omite; con todas las salidas se reutiliza (y se valida); si falta una, se procesa."""
    llamadas = []
    modulo = types.ModuleType("procesador_falso")
    modulo.ARCHIVO_CRUDO = tmp_path / "crudo.zip"
    modulo.SALIDAS = (tmp_path / "a.parquet", tmp_path / "b.parquet")
    modulo.main = lambda: llamadas.append("main")
    monkeypatch.setitem(sys.modules, "procesador_falso", modulo)
    contexto = Contexto(tmp_path, tmp_path)

    def procesar(**k):
        return pipeline.paso_procesamiento("X-001", "procesador_falso", contexto=contexto, **k)

    assert procesar().estado == "omitido"
    modulo.ARCHIVO_CRUDO.touch()
    pd.DataFrame({"a": [1]}).to_parquet(modulo.SALIDAS[0])
    assert procesar().estado == "ejecutado"
    pd.DataFrame({"a": [1]}).to_parquet(modulo.SALIDAS[1])
    reutilizado = procesar()
    assert reutilizado.estado == "reutilizado" and len(reutilizado.reportes) == 2
    assert procesar(forzar=True).estado == "ejecutado"
    assert llamadas == ["main", "main"]
    # Sin crudo pero con salidas: se usan y se validan
    modulo.ARCHIVO_CRUDO.unlink()
    assert procesar().estado == "reutilizado"


def test_procesamientos_declaran_crudo_y_salidas() -> None:
    """Cada módulo de procesamiento del pipeline define lo que el pipeline revisa, y cada salida tiene contrato."""
    import importlib

    from health_data.calidad import contrato_de

    for _, nombre_modulo in pipeline.PROCESAMIENTOS:
        modulo = importlib.import_module(nombre_modulo)
        assert modulo.ARCHIVO_CRUDO and modulo.SALIDAS and callable(modulo.main), nombre_modulo
        for salida in modulo.SALIDAS:
            assert contrato_de(salida) is not None, f"{salida.name} no tiene contrato"
    assert contrato_de(pipeline.ARCHIVO_TABLA_FINAL) is not None
    from health_data import simulacion
    from health_data.processing import rutas_entrenamiento

    assert all(contrato_de(s) is not None for s in (*rutas_entrenamiento.SALIDAS, *simulacion.SALIDAS))


def test_rutas_de_entrenamiento_solo_si_el_ruteo_corrio(entorno, monkeypatch) -> None:
    llamadas = []
    monkeypatch.setattr(
        pipeline, "paso_rutas_entrenamiento",
        lambda *_: llamadas.append("rutas") or pipeline.Paso("rutas de entrenamiento", pipeline.ESTADO_EJECUTADO),
    )
    monkeypatch.setattr(pipeline, "paso_ruteo", _ruteo_falso([]))
    _guardar_final(sinteticos.final())
    pipeline.run_pipeline()
    assert llamadas == ["rutas"]

    # Si el ruteo falla, no corre
    monkeypatch.setattr(pipeline, "paso_ruteo", lambda: pipeline._ejecutar("ruteo", lambda: 1 / 0))
    manifiesto = pipeline.run_pipeline()
    assert llamadas == ["rutas"]
    assert _paso(manifiesto, "rutas de entrenamiento")["estado"] == "omitido"


def test_reprocesar_no_descarga(entorno, monkeypatch) -> None:
    """--reprocesar regenera lo procesado sin volver a descargar (forzar=False en las descargas)."""
    recibidos = {}
    monkeypatch.setattr(pipeline, "paso_descargas", lambda **k: recibidos.setdefault("descargas", k) and {})
    monkeypatch.setattr(
        pipeline,
        "paso_procesamiento",
        lambda i, m, **k: recibidos.setdefault("procesar", k["forzar"]) and pipeline.Paso(i, pipeline.ESTADO_EJECUTADO),
    )
    monkeypatch.setattr(pipeline, "PROCESAMIENTOS", (("X-001", "x"),))
    monkeypatch.setattr(pipeline, "paso_ruteo", _ruteo_falso([]))
    manifiesto = pipeline.run_pipeline(reprocesar=True)
    assert recibidos == {"descargas": {"forzar": False}, "procesar": True}
    assert manifiesto["corrida"]["argumentos"] == {"forzar": False, "reprocesar": True}


def test_cada_corrida_deja_su_reporte(entorno, monkeypatch) -> None:
    monkeypatch.setattr(pipeline, "paso_ruteo", _ruteo_falso([]))
    _guardar_final(sinteticos.final())
    manifiesto = pipeline.run_pipeline()
    reportes = entorno / "processed" / "reportes"
    assert (reportes / f"{manifiesto['id_corrida']}.md").exists()
    texto = (reportes / "ultimo.md").read_text(encoding="utf-8")
    assert "✅ OK" in texto and "| Población analizada | 350 |" in texto and "| Población con acceso comprometido | 0 |" in texto
    # Los reportes no cuentan como salidas de datos
    assert not any("/reportes/" in s["ruta"] for s in manifiesto["salidas"])
