"""Los contratos de calidad aceptan datos sanos y atrapan cada tipo de defecto."""

from pathlib import Path

import pandas as pd
import pytest
import sinteticos as s

from health_data.calidad import (
    SEVERIDAD_ADVERTENCIA,
    Comprobacion,
    Contexto,
    ErrorDeCalidad,
    ReporteValidacion,
    guardar_validado,
    validar,
    validar_archivo,
)
from health_data.calidad.contratos import ARCHIVO_CLUES, ARCHIVO_CONEVAL, ARCHIVO_FINAL, ARCHIVO_ITER, CONTRATOS
from health_data.config import PROCESSED_DATA_DIR, Umbrales


@pytest.fixture
def contexto(tmp_path: Path) -> Contexto:
    return s.proyecto(tmp_path)


def errores(tabla: pd.DataFrame, archivo: str, contexto: Contexto) -> dict[str, str]:
    """Nombre y detalle de cada error de la tabla."""
    return {c.nombre: c.detalle for c in validar(tabla, archivo, contexto).errores}


@pytest.mark.parametrize(
    ("tabla", "archivo"),
    [(s.iter_, ARCHIVO_ITER), (s.clues, ARCHIVO_CLUES), (s.coneval, ARCHIVO_CONEVAL), (s.final, ARCHIVO_FINAL)],
)
def test_tablas_sanas_cumplen(contexto, tabla, archivo) -> None:
    assert errores(tabla(), archivo, contexto) == {}


# --------------------------------------------------------------------------
# Esquema: lo que pandera revisa columna por columna
# --------------------------------------------------------------------------


def test_clave_repetida(contexto) -> None:
    tabla = s.iter_()
    tabla.loc[1, ["cvegeo", "cve_mun", "cve_loc"]] = tabla.loc[0, ["cvegeo", "cve_mun", "cve_loc"]].tolist()
    assert "valores repetidos" in errores(tabla, ARCHIVO_ITER, contexto)["cvegeo"]


def test_nulo_donde_no_se_permite(contexto) -> None:
    tabla = s.iter_()
    tabla.loc[0, "poblacion_total"] = pd.NA
    assert "nulos" in errores(tabla, ARCHIVO_ITER, contexto)["poblacion_total"]


def test_valor_fuera_de_rango(contexto) -> None:
    tabla = s.final()
    tabla.loc[0, "primary_time_min"] = -5.0
    assert "> 0" in errores(tabla, ARCHIVO_FINAL, contexto)["primary_time_min"]


def test_porcentaje_imposible(contexto) -> None:
    tabla = s.iter_()
    tabla.loc[0, "pct_60_y_mas"] = 140.0
    assert "entre 0 y 100" in errores(tabla, ARCHIVO_ITER, contexto)["pct_60_y_mas"]


def test_categoria_desconocida(contexto) -> None:
    tabla = s.clues()
    tabla.loc[0, "nivel_atencion"] = "CUARTO NIVEL"
    assert "CUARTO NIVEL" in errores(tabla, ARCHIVO_CLUES, contexto)["nivel_atencion"]


def test_coordenada_fuera_de_sonora(contexto) -> None:
    tabla = s.final()
    tabla.loc[0, "latitude"] = 19.4  # Ciudad de México
    assert "latitude" in errores(tabla, ARCHIVO_FINAL, contexto)


def test_formato_de_clave(contexto) -> None:
    tabla = s.final()
    tabla["nearest_primary_clues"] = tabla["nearest_primary_clues"].replace(s.CENTRO_DE_SALUD, "SRSSA1")
    assert "clave CLUES" in errores(tabla, ARCHIVO_FINAL, contexto)["nearest_primary_clues"]


def test_tipo_de_dato_distinto(contexto) -> None:
    tabla = s.final()
    tabla["population"] = tabla["population"].astype("float64")
    assert "tipo float64" in errores(tabla, ARCHIVO_FINAL, contexto)["population"]


def test_columna_faltante_y_de_mas(contexto) -> None:
    tabla = s.coneval().drop(columns="grado_accesibilidad").assign(extra=1)
    detalle = errores(tabla, ARCHIVO_CONEVAL, contexto)["columnas"]
    assert "faltan: grado_accesibilidad" in detalle and "no están en el contrato: extra" in detalle


def test_reglas_entre_columnas(contexto) -> None:
    """Una parte no puede ser mayor que su total, y cvegeo debe coincidir con sus partes."""
    tabla = s.iter_()
    tabla.loc[0, "poblacion_60_y_mas"] = 500
    tabla.loc[1, "cve_loc"] = "0099"
    fallas = errores(tabla, ARCHIVO_ITER, contexto)
    assert "poblacion_60_y_mas ≤ poblacion_total" in fallas
    assert "cvegeo es cve_ent + cve_mun + cve_loc" in fallas


def test_tabla_vacia(contexto) -> None:
    assert "filas" in errores(s.iter_().iloc[0:0], ARCHIVO_ITER, contexto)


# --------------------------------------------------------------------------
# Reglas propias, también entre tablas
# --------------------------------------------------------------------------


def test_iter_no_cuadra_con_total_estatal(tmp_path) -> None:
    contexto = s.proyecto(tmp_path)
    s.escribir_crudo_iter(contexto.crudos, total=999)
    assert "999" in errores(s.iter_(), ARCHIVO_ITER, contexto)["poblacion_total_estatal"]


def test_iter_conteos_vacios_en_localidad_completa(contexto) -> None:
    tabla = s.iter_()
    tabla.loc[0, "poblacion_60_y_mas"] = pd.NA
    assert "nulos_solo_en_confidenciales" in errores(tabla, ARCHIVO_ITER, contexto)
    tabla.loc[0, "disponibilidad"] = "CONFIDENCIAL"
    assert "nulos_solo_en_confidenciales" not in errores(tabla, ARCHIVO_ITER, contexto)


def test_final_le_falta_una_localidad(contexto) -> None:
    detalle = errores(s.final().iloc[:2], ARCHIVO_FINAL, contexto)["localidades_completas"]
    assert "faltan 1" in detalle and s.IDS[2] in detalle


def test_final_incluye_una_excluida(tmp_path) -> None:
    base = s.proyecto(tmp_path)
    contexto = Contexto(base.procesados, base.crudos, excluidas=frozenset({s.IDS[2]}))
    assert "excluidas" in errores(s.final(), ARCHIVO_FINAL, contexto)["localidades_completas"]


def test_final_poblacion_distinta_de_iter(contexto) -> None:
    tabla = s.final()
    tabla.loc[0, "population"] = 101
    assert "1 localidades con población distinta" in errores(tabla, ARCHIVO_FINAL, contexto)["poblacion_igual_a_iter"]


def test_final_destino_que_no_es_del_nivel(contexto) -> None:
    """Un hospital como centro de salud de destino se atrapa (no es de primer nivel ni de consulta externa)."""
    tabla = s.final()
    tabla.loc[0, "nearest_primary_clues"] = s.HOSPITAL
    assert "1 centros de salud" in errores(tabla, ARCHIVO_FINAL, contexto)["destinos_validos"]


def test_consulta_externa_de_hospital_cuenta_como_centro_de_salud(tmp_path) -> None:
    """Igual que en el ruteo: la consulta externa de un hospital cuenta como centro de salud."""
    contexto = s.proyecto(tmp_path)
    clues = s.clues()
    clues.loc[1, "tipo_establecimiento"] = "DE CONSULTA EXTERNA"
    clues.to_parquet(contexto.procesados / ARCHIVO_CLUES, index=False)
    tabla = s.final()
    tabla.loc[0, "nearest_primary_clues"] = s.HOSPITAL
    assert "destinos_validos" not in errores(tabla, ARCHIVO_FINAL, contexto)


@pytest.mark.parametrize(
    ("ok", "total", "resultado"),
    [(100, 100, None), (97, 100, SEVERIDAD_ADVERTENCIA), (90, 100, "error")],
)
def test_cobertura_sakbe(tmp_path, ok, total, resultado) -> None:
    """Error debajo de 95 %, advertencia debajo de 99 %."""
    tabla = s.final(["ok"] * ok + ["sin_ruta"] * (total - ok))
    comprobacion = next(
        c for c in validar(tabla, ARCHIVO_FINAL, Contexto(tmp_path, tmp_path)).comprobaciones if c.nombre == "cobertura_ruteo_sakbe"
    )
    assert (None if comprobacion.paso else comprobacion.severidad) == resultado


def test_umbrales_de_cobertura_salen_de_la_configuracion(tmp_path) -> None:
    tabla = s.final(["ok"] * 90 + ["sin_ruta"] * 10)
    laxo = Contexto(tmp_path, tmp_path, umbrales=Umbrales(cobertura_sakbe_minima=0.8, cobertura_sakbe_aviso=0.85))
    assert next(c for c in validar(tabla, ARCHIVO_FINAL, laxo).comprobaciones if c.nombre == "cobertura_ruteo_sakbe").paso


def test_advertencias_no_impiden_guardar(contexto, tmp_path) -> None:
    """Un tiempo de más de 6 h es advertencia: la tabla se guarda igual."""
    tabla = s.final()
    tabla.loc[0, "secondary_time_min"] = 420.0
    reporte = guardar_validado(tabla, tmp_path / ARCHIVO_FINAL, contexto=contexto)
    assert reporte.paso and [c.nombre for c in reporte.advertencias] == ["tiempos_plausibles"]
    assert (tmp_path / ARCHIVO_FINAL).exists()


def test_dependencia_faltante_es_advertencia(tmp_path) -> None:
    """Sin ITER no se puede comprobar la completitud; se avisa en vez de inventar un error."""
    reporte = validar(s.final(), ARCHIVO_FINAL, Contexto(tmp_path / "vacio", tmp_path / "vacio"))
    assert reporte.paso
    assert "localidades_completas" in [c.nombre for c in reporte.advertencias]


# --------------------------------------------------------------------------
# Guardar solo lo que cumple
# --------------------------------------------------------------------------


def test_no_sobrescribe_el_archivo_bueno(contexto) -> None:
    ruta = contexto.procesados / ARCHIVO_ITER
    antes = ruta.read_bytes()
    mala = s.iter_()
    mala.loc[0, "latitud"] = 99.0
    with pytest.raises(ErrorDeCalidad, match="no cumple su contrato"):
        guardar_validado(mala, ruta, contexto=contexto)
    assert ruta.read_bytes() == antes


def test_validar_archivo_ilegible(tmp_path) -> None:
    ruta = tmp_path / ARCHIVO_ITER
    ruta.write_bytes(b"no es parquet")
    assert [c.nombre for c in validar_archivo(ruta).errores] == ["lectura"]


def test_archivo_sin_contrato_solo_avisa(tmp_path) -> None:
    reporte = validar(pd.DataFrame({"a": [1]}), "otra_tabla.parquet", Contexto(tmp_path, tmp_path))
    assert reporte.paso and reporte.advertencias[0].nombre == "contrato"


# --------------------------------------------------------------------------
# Los datos reales del proyecto
# --------------------------------------------------------------------------


@pytest.mark.parametrize("archivo", sorted(CONTRATOS))
def test_datos_reales_cumplen_su_contrato(archivo) -> None:
    ruta = PROCESSED_DATA_DIR / archivo
    if not ruta.exists():
        pytest.skip(f"Falta {archivo}; se genera con `make data`.")
    reporte = validar_archivo(ruta)
    assert reporte.paso, [f"{c.nombre}: {c.detalle}" for c in reporte.errores]


def test_una_advertencia_repetida_se_muestra_una_sola_vez(caplog) -> None:
    """La misma tabla se valida varias veces por corrida; cada advertencia se muestra la primera vez."""
    aviso = Comprobacion("regla_de_prueba", False, "3 filas raras.", severidad=SEVERIDAD_ADVERTENCIA)
    otro = Comprobacion("regla_de_prueba", False, "5 filas raras.", severidad=SEVERIDAD_ADVERTENCIA)
    with caplog.at_level("WARNING", logger="health_data.calidad"):
        for _ in range(3):
            ReporteValidacion(nombre_dataset="tabla_de_prueba_avisos.parquet").agregar(aviso)
        ReporteValidacion(nombre_dataset="tabla_de_prueba_avisos.parquet").agregar(otro)
    avisos = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(avisos) == 2
    assert "3 filas raras." in avisos[0] and "5 filas raras." in avisos[1]
