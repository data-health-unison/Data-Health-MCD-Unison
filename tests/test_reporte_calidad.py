"""Pruebas del reporte de calidad, del documento de reglas y de la huella de datos."""

import json
from pathlib import Path

import pandas as pd
import pytest
import sinteticos

from health_data import reporte_calidad
from health_data.calidad import explicar, validar
from health_data.calidad.contratos import ARCHIVO_FINAL, CONTRATOS
from health_data.calidad.documentar import ARCHIVO_DOCUMENTO, generar_documento
from health_data.trazabilidad import guardar_parquet, huella, huella_datos

GIT = {"commit": "a" * 40, "rama": "main", "cambios_sin_commit": []}


def manifiesto(id_corrida: str, *, advertencias=(), errores=(), huella_final="sha256:1", cifras=None, resultado="ok") -> dict:
    falla = lambda nombre, severidad: {"nombre": nombre, "paso": False, "severidad": severidad, "detalle": f"detalle de {nombre}"}  # noqa: E731
    tabla = {
        "tabla": ARCHIVO_FINAL,
        "paso": not errores,
        "errores": [falla(n, "error") for n in errores],
        "advertencias": [falla(n, "advertencia") for n in advertencias],
        "comprobaciones": [{}] * 43,
    }
    return {
        "id_corrida": id_corrida,
        "resultado": resultado,
        "corrida": {"version": "0.1.0", "commit": GIT["commit"], "rama": "main", "cambios_sin_commit": [], "inicio": "2026-11-29T10:00:00-07:00"},
        "entradas": {"crudos": [{"id_fuente": "INEGI-POP-001", "edicion": "2020", "ruta": "data/raw/iter.zip", "huella": "sha256:abc"}], "cache_sakbe": None},
        "pasos": [{"nombre": "ruteo", "estado": "ejecutado", "detalle": ""}],
        "salidas": [{"ruta": f"data/processed/{ARCHIVO_FINAL}", "huella": "sha256:archivo", "huella_datos": huella_final, "filas": 7297}],
        "calidad": {"paso": not errores, "errores": len(errores), "advertencias": len(advertencias), "comprobaciones": 43, "tablas": [tabla]},
        "cifras": cifras,
    }


CIFRAS = {"localidades": 7297, "poblacion_con_acceso_comprometido": 21560}


# --------------------------------------------------------------------------
# Comparación
# --------------------------------------------------------------------------


def test_comparar_detecta_fallas_nuevas_y_resueltas() -> None:
    antes = manifiesto("1", advertencias=["tiempos_plausibles"])
    ahora = manifiesto("2", advertencias=["localidades_sin_consultar"])
    cambios = reporte_calidad.comparar(ahora, antes)
    assert [n for _, n, _ in cambios["nuevas"]] == ["localidades_sin_consultar"]
    assert [n for _, n, _ in cambios["resueltas"]] == ["tiempos_plausibles"]


def test_comparar_usa_la_huella_de_los_datos() -> None:
    """La huella del archivo cambia por el sello; si los datos son los mismos, la tabla no cambió."""
    antes, ahora = manifiesto("1"), manifiesto("2")
    ahora["salidas"][0]["huella"] = "sha256:otro_archivo"
    assert reporte_calidad.comparar(ahora, antes)["tablas"] == []
    ahora["salidas"][0]["huella_datos"] = "sha256:otros_datos"
    assert reporte_calidad.comparar(ahora, antes)["tablas"][0]["cambio"] == "contenido distinto"


def test_comparar_cifras() -> None:
    cambios = reporte_calidad.comparar(
        manifiesto("2", cifras={**CIFRAS, "poblacion_con_acceso_comprometido": 21000}), manifiesto("1", cifras=CIFRAS)
    )
    assert cambios["cifras"]["poblacion_con_acceso_comprometido"] == (21560, 21000)


def test_comparar_ignora_reportes_de_manifiestos_viejos() -> None:
    antes = manifiesto("1")
    antes["salidas"].append({"ruta": "data/processed/reportes/ultimo.md", "huella": "sha256:x"})
    assert reporte_calidad.comparar(manifiesto("2"), antes)["tablas"] == []


# --------------------------------------------------------------------------
# Texto del reporte
# --------------------------------------------------------------------------


def test_reporte_explica_cada_falla() -> None:
    texto = reporte_calidad.generar(manifiesto("2", advertencias=["tiempos_plausibles"], resultado="con_advertencias"))
    assert "⚠️ Con advertencias" in texto
    assert "`tiempos_plausibles`**: detalle de tiempos_plausibles" in texto
    assert "Qué revisa: Ningún tiempo de traslado pasa de" in texto
    assert "1 advertencia**" in texto  # singular
    assert "Es la primera corrida con historial." in texto
    assert "Aún no hay una versión publicada" in texto


def test_reporte_con_errores() -> None:
    texto = reporte_calidad.generar(manifiesto("2", errores=["destinos_validos"], resultado="error"))
    assert "❌ Error" in texto and "## Errores" in texto
    assert "Cada destino existe en CLUES" in texto


def test_reporte_compara_contra_anterior_y_version() -> None:
    texto = reporte_calidad.generar(
        manifiesto("3", cifras=CIFRAS, huella_final="sha256:nuevo"),
        anterior=manifiesto("2", cifras=CIFRAS),
        version=("v0.2.0", manifiesto("1", cifras={**CIFRAS, "localidades": 7300})),
    )
    assert "### Contra la última versión publicada (v0.2.0)" in texto
    assert "| Localidades analizadas | 7,300 | 7,297 | -3 |" in texto
    assert "contenido distinto" in texto


def test_escribir_busca_anterior_y_ultima_version(tmp_path: Path) -> None:
    historial, versiones, reportes = tmp_path / "manifiestos", tmp_path / "versiones", tmp_path / "reportes"
    historial.mkdir()
    versiones.mkdir()
    (historial / "1.json").write_text(json.dumps(manifiesto("1", advertencias=["x"])), encoding="utf-8")
    for v in ("v0.2.0", "v0.10.0", "v0.9.1"):
        (versiones / f"{v}.json").write_text(json.dumps(manifiesto(v)), encoding="utf-8")
    actual = manifiesto("2")
    (historial / "2.json").write_text(json.dumps(actual), encoding="utf-8")

    ruta = reporte_calidad.escribir(actual, reportes, historial, versiones)

    texto = ruta.read_text(encoding="utf-8")
    assert ruta.name == "2.md" and (reportes / "ultimo.md").read_text(encoding="utf-8") == texto
    assert "(v0.10.0)" in texto  # Por número de versión, no por orden alfabético
    assert "Fallas resueltas" in texto


def test_cli_sin_manifiesto(tmp_path, capsys) -> None:
    assert reporte_calidad.main(["--manifiesto", str(tmp_path / "no.json")]) == 1
    assert "make data" in capsys.readouterr().err


# --------------------------------------------------------------------------
# Documento de reglas y explicaciones
# --------------------------------------------------------------------------


def test_documento_de_reglas_al_dia() -> None:
    """Si esta prueba falla, corra `make docs-calidad`: un contrato cambió y el documento no."""
    assert ARCHIVO_DOCUMENTO.read_text(encoding="utf-8") == generar_documento()


def test_documento_cubre_todas_las_tablas_y_reglas() -> None:
    texto = generar_documento()
    for contrato in CONTRATOS.values():
        assert f"## `{contrato.archivo}`" in texto
        for regla in contrato.reglas:
            assert f"`{regla.nombre_regla}`" in texto


def test_cada_regla_se_llama_como_su_comprobacion(tmp_path) -> None:
    """El nombre declarado con @regla es el de la Comprobacion que devuelve: así el reporte encuentra su explicación."""
    contexto = sinteticos.proyecto(tmp_path)
    tablas = {
        "inegi-pop-001_localidades.parquet": sinteticos.iter_(),
        "salud-001_establecimientos.parquet": sinteticos.clues(),
        "coneval-acc-001_localidades.parquet": sinteticos.coneval(),
        ARCHIVO_FINAL: sinteticos.final(),
        "rutas_entrenamiento.parquet": sinteticos.rutas(),
    }
    for archivo, tabla in tablas.items():
        nombres = {c.nombre for c in validar(tabla, archivo, contexto).comprobaciones}
        for regla in CONTRATOS[archivo].reglas:
            assert regla.nombre_regla in nombres, (archivo, regla.nombre_regla)


@pytest.mark.parametrize(
    ("nombre", "esperado"),
    [("columnas", "Están todas las columnas"), ("population", "Columna `population`: int64"), ("destinos_validos", "Cada destino")],
)
def test_explicar(nombre, esperado) -> None:
    assert explicar(ARCHIVO_FINAL, nombre).startswith(esperado)


# --------------------------------------------------------------------------
# Huella de los datos
# --------------------------------------------------------------------------


def test_huella_datos_ignora_el_sello(tmp_path: Path) -> None:
    a, b = tmp_path / "a.parquet", tmp_path / "b.parquet"
    tabla = pd.DataFrame({"x": [1, 2], "y": ["a", "b"]})
    guardar_parquet(tabla, a, git=GIT)
    guardar_parquet(tabla, b, git={**GIT, "commit": "b" * 40})
    assert huella(a) != huella(b)
    assert huella_datos(a) == huella_datos(b)
    guardar_parquet(tabla.assign(x=[1, 3]), b, git=GIT)
    assert huella_datos(a) != huella_datos(b)
