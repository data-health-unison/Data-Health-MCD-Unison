"""Contrato de cada tabla de data/processed: qué columnas tiene y qué debe cumplir.

Cada contrato tiene dos partes:

- **Esquema** (pandera): columnas, tipos, nulos, claves únicas, rangos y categorías. Todo lo que
  falle ahí es un *error*: la tabla no se guarda y el pipeline se detiene.
- **Reglas**: funciones propias, de severidad *error* o *advertencia*, incluidas las que cruzan
  tablas (por ejemplo, que la tabla final tenga todas las localidades de ITER).

Si un procesador agrega, quita o renombra una columna, su contrato se actualiza en el mismo PR. Así el
cambio queda a la vista en la revisión.
"""

from __future__ import annotations

from collections.abc import Sequence

import geopandas as gpd
import pandas as pd
import pandera.pandas as pa

from health_data.calidad.base import (
    SEVERIDAD_ADVERTENCIA,
    SEVERIDAD_ERROR,
    SEVERIDAD_SEGUN_RESULTADO,
    Comprobacion,
    Contexto,
    Contrato,
    regla,
)
from health_data.niveles import es_primer_nivel, es_segundo_nivel
from health_data.processing.coneval_acc_001 import CATEGORIAS, RENOMBRAR

Check = pa.Check
TEXTO = pd.StringDtype()
ENTERO = pd.Int64Dtype()
EPSG_MARCO_GEOESTADISTICO = 6372

# Categorías de CONEVAL, de mejor a peor acceso; las mismas en su tabla y en la tabla final
CATEGORIAS_CONEVAL = {RENOMBRAR[c]: list(etiquetas.values()) for c, etiquetas in CATEGORIAS.items()}
DISPONIBILIDAD_ITER = ["COMPLETA", "CONFIDENCIAL", "NO DISPONIBLE"]


# --------------------------------------------------------------------------
# Piezas de los esquemas
# --------------------------------------------------------------------------


def columna(tipo, *checks: pa.Check, nulos: bool = False, unica: bool = False) -> pa.Column:
    return pa.Column(tipo, checks=list(checks), nullable=nulos, unique=unica)


def formato(patron: str, descripcion: str) -> pa.Check:
    return Check.str_matches(patron, error=descripcion)


def uno_de(valores: Sequence[str]) -> pa.Check:
    return Check.isin(list(valores), error="uno de: " + " | ".join(valores))


def no_negativo() -> pa.Check:
    return Check.ge(0, error="≥ 0")


def positivo() -> pa.Check:
    return Check.gt(0, error="> 0")


def porcentaje() -> pa.Check:
    return Check.in_range(0, 100, error="entre 0 y 100")


def no_vacio() -> pa.Check:
    return Check.str_length(min_value=1, error="no vacío")


def latitud_sonora() -> pa.Check:
    return Check.in_range(25.5, 33.0, error="latitud de Sonora (25.5 a 33.0)")


def longitud_sonora() -> pa.Check:
    return Check.in_range(-116.0, -108.0, error="longitud de Sonora (−116.0 a −108.0)")


def clave_localidad() -> pa.Check:
    return formato(r"^26\d{7}$", "clave de localidad de Sonora (26 y 7 dígitos)")


def clave_clues() -> pa.Check:
    return formato(r"^[A-Z]{5}\d{6}$", "clave CLUES (5 letras y 6 dígitos)")


def claves_geograficas(tipo=TEXTO) -> dict[str, pa.Column]:
    """cve_ent, cve_mun y cve_loc de una tabla de localidades."""
    return {
        "cve_ent": columna(tipo, uno_de(["26"])),
        "cve_mun": columna(tipo, formato(r"^\d{3}$", "3 dígitos")),
        "cve_loc": columna(tipo, formato(r"^\d{4}$", "4 dígitos")),
    }


def cvegeo_compuesta() -> pa.Check:
    """cvegeo = cve_ent + cve_mun + cve_loc."""
    return Check(
        lambda t: t["cvegeo"].astype(str) == t["cve_ent"].astype(str) + t["cve_mun"].astype(str) + t["cve_loc"].astype(str),
        error="cvegeo es cve_ent + cve_mun + cve_loc",
    )


def no_mayor(parte: str, total: str) -> pa.Check:
    """parte ≤ total donde las dos tienen dato."""
    return Check(
        lambda t: t[parte].isna() | t[total].isna() | (t[parte] <= t[total]),
        error=f"{parte} ≤ {total}",
    )


# --------------------------------------------------------------------------
# Reglas reutilizables
# --------------------------------------------------------------------------


def filas_esperadas(esperadas: int, fuente: str, severidad: str = SEVERIDAD_ADVERTENCIA):
    def filas(tabla: pd.DataFrame, _: Contexto) -> Comprobacion:
        return Comprobacion(
            "filas_esperadas",
            len(tabla) == esperadas,
            f"{len(tabla):,} filas; se esperaban {esperadas:,} ({fuente}).",
            valor=len(tabla),
            esperado=esperadas,
            severidad=severidad,
        )

    filas.__doc__ = f"La tabla tiene las {esperadas:,} filas de {fuente}."
    return regla("filas_esperadas", severidad)(filas)


def geometrias(*tipos: str):
    """Geometrías presentes, de los tipos esperados y en el sistema de coordenadas del Marco."""

    def comprobar(tabla: gpd.GeoDataFrame, _: Contexto) -> Comprobacion:
        problemas = []
        epsg = tabla.crs.to_epsg() if tabla.crs is not None else None
        if epsg != EPSG_MARCO_GEOESTADISTICO:
            problemas.append(f"sistema de coordenadas {epsg}, se esperaba EPSG:{EPSG_MARCO_GEOESTADISTICO}")
        vacias = int((tabla.geometry.isna() | tabla.geometry.is_empty).sum())
        if vacias:
            problemas.append(f"{vacias:,} geometrías vacías")
        otros = sorted(set(tabla.geometry.dropna().geom_type) - set(tipos))
        if otros:
            problemas.append(f"tipos no esperados: {', '.join(otros)}")
        return Comprobacion(
            "geometrias",
            not problemas,
            "; ".join(problemas) or f"Todas presentes, de tipo {' o '.join(tipos)}, en EPSG:{EPSG_MARCO_GEOESTADISTICO}.",
        )

    comprobar.__doc__ = (
        f"Toda fila tiene geometría de tipo {' o '.join(tipos)}, en el sistema de coordenadas del Marco "
        f"Geoestadístico (EPSG:{EPSG_MARCO_GEOESTADISTICO})."
    )
    return regla("geometrias", SEVERIDAD_ERROR)(comprobar)


@regla("geometrias_validas", SEVERIDAD_ADVERTENCIA)
def geometrias_validas(tabla: gpd.GeoDataFrame, _: Contexto) -> Comprobacion:
    """Las geometrías son válidas: sin autointersecciones ni otros defectos."""
    invalidas = int((~tabla.geometry.is_valid).sum())
    return Comprobacion(
        "geometrias_validas",
        invalidas == 0,
        "Todas las geometrías son válidas." if invalidas == 0 else f"{invalidas:,} geometrías no válidas (autointersecciones u otros defectos).",
        valor=invalidas,
        severidad=SEVERIDAD_ADVERTENCIA,
    )


def _leer_si_existe(contexto: Contexto, archivo: str, columnas: list[str] | None = None) -> pd.DataFrame | None:
    ruta = contexto.procesados / archivo
    return pd.read_parquet(ruta, columns=columnas) if ruta.exists() else None


def _sin_dependencia(nombre: str, archivo: str) -> Comprobacion:
    return Comprobacion(nombre, False, f"No se pudo comprobar: falta {archivo}.", severidad=SEVERIDAD_ADVERTENCIA)


# --------------------------------------------------------------------------
# INEGI-POP-001: ITER 2020
# --------------------------------------------------------------------------

ARCHIVO_ITER = "inegi-pop-001_localidades.parquet"
CRUDO_ITER = "iter_26csv20.zip"
CONTEOS_ITER = [
    "poblacion_60_y_mas",
    "poblacion_con_discapacidad",
    "poblacion_sin_afiliacion",
    "poblacion_3_y_mas",
    "poblacion_lengua_indigena",
    "viviendas_con_caracteristicas",
    "viviendas_sin_auto_ni_moto",
]


@regla("poblacion_total_estatal", SEVERIDAD_ERROR)
def iter_cuadra_con_total_estatal(tabla: pd.DataFrame, contexto: Contexto) -> Comprobacion:
    """La población de las localidades suma el total estatal que publica el propio ITER."""
    nombre = "poblacion_total_estatal"
    ruta = contexto.crudos / CRUDO_ITER
    if not ruta.exists():
        return _sin_dependencia(nombre, f"el crudo {CRUDO_ITER}")
    crudo = pd.read_csv(ruta, dtype=str, encoding="utf-8-sig", keep_default_na=False, usecols=["MUN", "LOC", "POBTOT"])
    total = int(crudo.loc[crudo["MUN"].eq("000") & crudo["LOC"].eq("0000"), "POBTOT"].astype(int).iloc[0])
    suma = int(tabla["poblacion_total"].sum())
    return Comprobacion(
        nombre,
        suma == total,
        f"Las localidades suman {suma:,} habitantes; el total estatal de ITER es {total:,}.",
        valor=suma,
        esperado=total,
    )


@regla("nulos_solo_en_confidenciales", SEVERIDAD_ERROR)
def iter_nulos_solo_sin_dato(tabla: pd.DataFrame, _: Contexto) -> Comprobacion:
    """Los conteos solo vienen vacíos en las localidades confidenciales o sin dato."""
    completas = tabla["disponibilidad"].eq("COMPLETA")
    vacias = int(tabla.loc[completas, CONTEOS_ITER].isna().any(axis=1).sum())
    return Comprobacion(
        "nulos_solo_en_confidenciales",
        vacias == 0,
        "Los conteos solo faltan en localidades CONFIDENCIAL o NO DISPONIBLE."
        if vacias == 0
        else f"{vacias:,} localidades COMPLETA con conteos vacíos.",
        valor=vacias,
    )


ESQUEMA_ITER = pa.DataFrameSchema(
    {
        "cvegeo": columna(TEXTO, clave_localidad(), unica=True),
        **claves_geograficas(),
        "municipio": columna(TEXTO, no_vacio()),
        "localidad": columna(TEXTO, no_vacio()),
        "localidad_original": columna(TEXTO, no_vacio()),
        "latitud": columna("float64", latitud_sonora()),
        "longitud": columna("float64", longitud_sonora()),
        "tamano_localidad": columna(ENTERO, Check.in_range(1, 14, error="código de tamaño de INEGI (1 a 14)")),
        "disponibilidad": columna(TEXTO, uno_de(DISPONIBILIDAD_ITER)),
        "vivienda_colectiva": columna("bool"),
        "poblacion_total": columna(ENTERO, positivo()),
        "poblacion_60_y_mas": columna(ENTERO, no_negativo(), nulos=True),
        "pct_60_y_mas": columna("float64", porcentaje(), nulos=True),
        "poblacion_con_discapacidad": columna(ENTERO, no_negativo(), nulos=True),
        "pct_con_discapacidad": columna("float64", porcentaje(), nulos=True),
        "poblacion_sin_afiliacion": columna(ENTERO, no_negativo(), nulos=True),
        "pct_sin_afiliacion": columna("float64", porcentaje(), nulos=True),
        "poblacion_3_y_mas": columna(ENTERO, no_negativo(), nulos=True),
        "poblacion_lengua_indigena": columna(ENTERO, no_negativo(), nulos=True),
        "pct_lengua_indigena": columna("float64", porcentaje(), nulos=True),
        "viviendas_habitadas": columna(ENTERO, no_negativo()),
        "viviendas_con_caracteristicas": columna(ENTERO, no_negativo(), nulos=True),
        "viviendas_sin_auto_ni_moto": columna(ENTERO, no_negativo(), nulos=True),
        "pct_viviendas_sin_auto_ni_moto": columna("float64", porcentaje(), nulos=True),
    },
    checks=[
        cvegeo_compuesta(),
        no_mayor("poblacion_60_y_mas", "poblacion_total"),
        no_mayor("poblacion_con_discapacidad", "poblacion_total"),
        no_mayor("poblacion_sin_afiliacion", "poblacion_total"),
        no_mayor("poblacion_3_y_mas", "poblacion_total"),
        no_mayor("poblacion_lengua_indigena", "poblacion_3_y_mas"),
        no_mayor("viviendas_con_caracteristicas", "viviendas_habitadas"),
        no_mayor("viviendas_sin_auto_ni_moto", "viviendas_con_caracteristicas"),
    ],
    strict=True,
)


# --------------------------------------------------------------------------
# SALUD-001: CLUES
# --------------------------------------------------------------------------

ARCHIVO_CLUES = "salud-001_establecimientos.parquet"
NIVELES_CLUES = ["PRIMER NIVEL", "SEGUNDO NIVEL", "TERCER NIVEL", "NO APLICA"]


@regla("destinos_de_ambos_niveles", SEVERIDAD_ERROR)
def clues_hay_ambos_niveles(tabla: pd.DataFrame, _: Contexto) -> Comprobacion:
    """Hay centros de salud y hospitales: sin alguno, el ruteo no tendría destinos."""
    primer, segundo = int(es_primer_nivel(tabla).sum()), int(es_segundo_nivel(tabla).sum())
    return Comprobacion(
        "destinos_de_ambos_niveles",
        primer > 0 and segundo > 0,
        f"{primer:,} establecimientos cuentan como centro de salud y {segundo:,} como hospital.",
    )


@regla("coordenadas_invalidas", SEVERIDAD_ADVERTENCIA)
def clues_coordenadas_invalidas(tabla: pd.DataFrame, _: Contexto) -> Comprobacion:
    """Los establecimientos sin coordenada válida no entran al ruteo."""
    sin = int((tabla["latitud"].isna() | tabla["longitud"].isna()).sum())
    return Comprobacion(
        "coordenadas_invalidas",
        sin == 0,
        "Todos tienen coordenadas válidas."
        if sin == 0
        else f"{sin:,} establecimientos sin coordenada válida: no entran al ruteo. Revisarlos y "
        "agregarlos a references/salud-001_coordenadas_verificadas.csv.",
        valor=sin,
        severidad=SEVERIDAD_ADVERTENCIA,
    )


ESQUEMA_CLUES = pa.DataFrameSchema(
    {
        "clues": columna(TEXTO, clave_clues(), unica=True),
        "nombre_unidad": columna(TEXTO, no_vacio()),
        "nombre_comercial": columna(TEXTO),
        "clave_institucion": columna(TEXTO, formato(r"^[A-Z]{3}$", "3 letras")),
        "institucion": columna("object"),
        "sector": columna(TEXTO, uno_de(["PUBLICO", "PRIVADO"])),
        "institucion_administradora": columna("object"),
        "tipo_establecimiento": columna("object"),
        "tipologia": columna("object"),
        "nivel_atencion": columna("object", uno_de(NIVELES_CLUES)),
        "estrato": columna("object", uno_de(["URBANO", "RURAL"])),
        "jurisdiccion": columna("object"),
        "cvegeo": columna("object", clave_localidad()),
        **claves_geograficas("object"),
        "municipio": columna(TEXTO),
        "localidad": columna(TEXTO),
        "vialidad": columna(TEXTO, nulos=True),
        "numero_exterior": columna(TEXTO, nulos=True),
        "asentamiento": columna(TEXTO, nulos=True),
        "codigo_postal": columna(TEXTO, formato(r"^\d{5}$", "5 dígitos"), nulos=True),
        "fecha_inicio_operacion": columna("datetime64[ns]", nulos=True),
        "latitud": columna("float64", latitud_sonora(), nulos=True),
        "longitud": columna("float64", longitud_sonora(), nulos=True),
        "fuente_coordenada": columna(TEXTO, uno_de(["CLUES", "VERIFICADA", "INVALIDA"])),
        "latitud_original": columna("float64", nulos=True),
        "longitud_original": columna("float64", nulos=True),
        "observaciones": columna(TEXTO, nulos=True),
        "comentarios_validacion": columna(TEXTO, nulos=True),
    },
    checks=[cvegeo_compuesta()],
    strict=True,
)


# --------------------------------------------------------------------------
# CONEVAL-ACC-001: grado de accesibilidad a carretera pavimentada
# --------------------------------------------------------------------------

ARCHIVO_CONEVAL = "coneval-acc-001_localidades.parquet"

ESQUEMA_CONEVAL = pa.DataFrameSchema(
    {
        "cvegeo": columna(TEXTO, clave_localidad(), unica=True),
        **claves_geograficas(),
        "municipio": columna(TEXTO, no_vacio()),
        "localidad": columna(TEXTO, no_vacio()),
        **{nombre: columna("category", uno_de(valores)) for nombre, valores in CATEGORIAS_CONEVAL.items()},
    },
    checks=[cvegeo_compuesta()],
    strict=True,
)


# --------------------------------------------------------------------------
# INEGI-GEO-001: Marco Geoestadístico 2025
# --------------------------------------------------------------------------

ESQUEMA_MUNICIPIOS = pa.DataFrameSchema(
    {
        "cvegeo": columna(TEXTO, formato(r"^26\d{3}$", "clave de municipio de Sonora (26 y 3 dígitos)"), unica=True),
        "cve_ent": columna(TEXTO, uno_de(["26"])),
        "cve_mun": columna(TEXTO, formato(r"^\d{3}$", "3 dígitos"), unica=True),
        "municipio": columna(TEXTO, no_vacio()),
        "area_km2": columna("float64", positivo()),
        "geometry": columna(None),
    },
    strict=True,
)

ESQUEMA_AMANZANADAS = pa.DataFrameSchema(
    {
        "cvegeo": columna(TEXTO, clave_localidad(), unica=True),
        **claves_geograficas(),
        "municipio": columna(TEXTO, no_vacio()),
        "localidad": columna(TEXTO, no_vacio()),
        "ambito": columna(TEXTO, uno_de(["URBANA", "RURAL"])),
        "area_km2": columna("float64", positivo()),
        "geometry": columna(None),
    },
    checks=[cvegeo_compuesta()],
    strict=True,
)

ESQUEMA_PUNTUALES = pa.DataFrameSchema(
    {
        "cvegeo": columna(TEXTO, clave_localidad(), unica=True),
        **claves_geograficas(),
        "cve_ageb": columna(TEXTO, formato(r"^[0-9A-Z]{4}$", "4 caracteres")),
        "municipio": columna(TEXTO, no_vacio()),
        "localidad": columna(TEXTO, no_vacio()),
        "plano": columna(TEXTO, uno_de(["SI", "NO", "CROQUIS"])),
        "en_amanzanadas": columna("bool"),
        "geometry": columna(None),
    },
    checks=[cvegeo_compuesta()],
    strict=True,
)


# --------------------------------------------------------------------------
# Tabla final: accesibilidad por localidad
# --------------------------------------------------------------------------

ARCHIVO_FINAL = "accesibilidad_localidades.parquet"
METODOS = ["sakbe", "coneval", "estimado"]
ESTADOS_RUTEO = ["ok", "parcial", "sin_ruta", "estimado"]


@regla("localidades_completas", SEVERIDAD_ERROR)
def final_tiene_todas_las_localidades(tabla: pd.DataFrame, contexto: Contexto) -> Comprobacion:
    """Las localidades de la tabla final son las de ITER menos las excluidas, ni una más ni una menos."""
    nombre = "localidades_completas"
    iter_ = _leer_si_existe(contexto, ARCHIVO_ITER, ["cvegeo"])
    if iter_ is None:
        return _sin_dependencia(nombre, ARCHIVO_ITER)
    esperadas = set(iter_["cvegeo"]) - contexto.excluidas
    presentes = set(tabla["locality_id"])
    faltan, sobran = sorted(esperadas - presentes), sorted(presentes - esperadas)
    excluidas_presentes = sorted(presentes & contexto.excluidas)
    problemas = [
        faltan and f"faltan {len(faltan):,} localidades de ITER (por ejemplo {', '.join(faltan[:3])})",
        sobran and f"sobran {len(sobran):,} que no están en ITER o están excluidas (por ejemplo {', '.join(sobran[:3])})",
        excluidas_presentes and f"incluye {len(excluidas_presentes)} localidades excluidas en la configuración",
    ]
    problemas = [p for p in problemas if p]
    return Comprobacion(
        nombre,
        not problemas,
        "; ".join(problemas)
        or f"Las {len(presentes):,} localidades de ITER, sin las {len(contexto.excluidas)} excluidas.",
        valor=len(presentes),
        esperado=len(esperadas),
    )


@regla("poblacion_igual_a_iter", SEVERIDAD_ERROR)
def final_poblacion_igual_a_iter(tabla: pd.DataFrame, contexto: Contexto) -> Comprobacion:
    """La población de cada localidad es la de ITER."""
    nombre = "poblacion_igual_a_iter"
    iter_ = _leer_si_existe(contexto, ARCHIVO_ITER, ["cvegeo", "poblacion_total"])
    if iter_ is None:
        return _sin_dependencia(nombre, ARCHIVO_ITER)
    de_iter = tabla["locality_id"].map(iter_.set_index("cvegeo")["poblacion_total"])
    distintas = int((de_iter.isna() | (tabla["population"] != de_iter)).sum())
    return Comprobacion(
        nombre,
        distintas == 0,
        f"Coincide en las {len(tabla):,} localidades ({int(tabla['population'].sum()):,} habitantes)."
        if distintas == 0
        else f"{distintas:,} localidades con población distinta de ITER.",
        valor=distintas,
    )


@regla("destinos_validos", SEVERIDAD_ERROR)
def final_destinos_validos(tabla: pd.DataFrame, contexto: Contexto) -> Comprobacion:
    """Cada destino existe en CLUES y es del nivel que le toca (según niveles.py)."""
    nombre = "destinos_validos"
    clues = _leer_si_existe(contexto, ARCHIVO_CLUES, ["clues", "nivel_atencion", "tipo_establecimiento"])
    if clues is None:
        return _sin_dependencia(nombre, ARCHIVO_CLUES)
    primer = set(clues.loc[es_primer_nivel(clues), "clues"])
    segundo = set(clues.loc[es_segundo_nivel(clues), "clues"])
    mal_1 = int((~tabla["nearest_primary_clues"].isin(primer)).sum())
    mal_2 = int((~tabla["nearest_secondary_clues"].isin(segundo)).sum())
    return Comprobacion(
        nombre,
        mal_1 == 0 and mal_2 == 0,
        "Todos los destinos existen en CLUES y son del nivel que les toca."
        if mal_1 == mal_2 == 0
        else f"{mal_1:,} centros de salud y {mal_2:,} hospitales de destino que no están en CLUES o no son de ese nivel.",
        valor=mal_1 + mal_2,
    )


@regla("cobertura_ruteo_sakbe", SEVERIDAD_SEGUN_RESULTADO)
def final_cobertura_sakbe(tabla: pd.DataFrame, contexto: Contexto) -> Comprobacion:
    """Casi todas las localidades tienen los dos niveles medidos con SAKBÉ: advertencia debajo de `cobertura_sakbe_aviso` y error debajo de `cobertura_sakbe_minima`."""
    minima, aviso = contexto.umbrales.cobertura_sakbe_minima, contexto.umbrales.cobertura_sakbe_aviso
    cobertura = float(tabla["routing_status"].eq("ok").mean())
    severidad = SEVERIDAD_ERROR if cobertura < minima else SEVERIDAD_ADVERTENCIA
    return Comprobacion(
        "cobertura_ruteo_sakbe",
        cobertura >= aviso,
        f"Ruta SAKBÉ en ambos niveles en {int(tabla['routing_status'].eq('ok').sum()):,} de {len(tabla):,} "
        f"localidades ({cobertura:.1%}). Error debajo de {minima:.0%}, advertencia debajo de {aviso:.0%}.",
        valor=round(cobertura, 4),
        esperado=aviso,
        severidad=severidad,
    )


@regla("tiempos_plausibles", SEVERIDAD_ADVERTENCIA)
def final_tiempos_plausibles(tabla: pd.DataFrame, contexto: Contexto) -> Comprobacion:
    """Ningún tiempo de traslado pasa de `tiempo_maximo_plausible_min`; si pasa, conviene revisar que sea real."""
    maximo = contexto.umbrales.tiempo_maximo_plausible_min
    largos = tabla[(tabla["primary_time_min"] > maximo) | (tabla["secondary_time_min"] > maximo)]
    return Comprobacion(
        "tiempos_plausibles",
        largos.empty,
        f"Ningún tiempo pasa de {maximo} min."
        if largos.empty
        else f"{len(largos):,} localidades a más de {maximo} min de algún nivel (por ejemplo "
        f"{', '.join(largos['locality_name'].head(3))}); revisar que sean reales. Las 8 de la versión 0.2.0 ya "
        "se revisaron: ver «¿Por qué hay localidades a más de 6 horas?» en el diccionario de la tabla final.",
        valor=len(largos),
        severidad=SEVERIDAD_ADVERTENCIA,
    )


@regla("hospital_mas_cerca_que_centro_de_salud", SEVERIDAD_ADVERTENCIA)
def final_hospital_mas_cerca(tabla: pd.DataFrame, _: Contexto) -> Comprobacion:
    """El hospital más cercano no queda más cerca que el centro de salud más cercano (el cálculo lo evita)."""
    casos = int((tabla["secondary_time_min"] < tabla["primary_time_min"] - 1).sum())
    return Comprobacion(
        "hospital_mas_cerca_que_centro_de_salud",
        casos == 0,
        "En ninguna localidad el hospital queda más cerca que el centro de salud."
        if casos == 0
        else f"En {casos:,} localidades el hospital queda más de 1 min más cerca que el centro de salud; "
        "como la consulta externa cuenta como centro de salud, revisar.",
        valor=casos,
        severidad=SEVERIDAD_ADVERTENCIA,
    )


@regla("localidades_sin_consultar", SEVERIDAD_ADVERTENCIA)
def final_sin_estimadas(tabla: pd.DataFrame, _: Contexto) -> Comprobacion:
    """Todas las localidades se consultaron en SAKBÉ (ninguna queda como `estimado`)."""
    n = int(tabla["routing_status"].eq("estimado").sum())
    return Comprobacion(
        "localidades_sin_consultar",
        n == 0,
        "Todas las localidades se consultaron en SAKBÉ."
        if n == 0
        else f"{n:,} localidades aún sin consultar en SAKBÉ (tiempo de respaldo); `make rutas` las completa.",
        valor=n,
        severidad=SEVERIDAD_ADVERTENCIA,
    )


def _nivel(prefijo: str) -> dict[str, pa.Column]:
    return {
        f"nearest_{prefijo}_clues": columna("object", clave_clues()),
        f"{prefijo}_distance_km": columna("float64", no_negativo()),
        f"{prefijo}_time_min": columna("float64", positivo()),
        f"{prefijo}_method": columna("object", uno_de(METODOS)),
    }


ESQUEMA_FINAL = pa.DataFrameSchema(
    {
        "locality_id": columna(TEXTO, clave_localidad(), unica=True),
        "locality_name": columna(TEXTO, no_vacio()),
        "municipality_name": columna(TEXTO, no_vacio()),
        "population": columna("int64", positivo()),
        "latitude": columna("float64", latitud_sonora()),
        "longitude": columna("float64", longitud_sonora()),
        **_nivel("primary"),
        **_nivel("secondary"),
        "routing_status": columna("object", uno_de(ESTADOS_RUTEO)),
        "routing_consulted_at": columna("object"),
        "disponibilidad": columna("object", uno_de(DISPONIBILIDAD_ITER)),
        "poblacion_60_y_mas": columna("float64", no_negativo(), nulos=True),
        "pct_60_y_mas": columna("float64", porcentaje(), nulos=True),
        "poblacion_con_discapacidad": columna("float64", no_negativo(), nulos=True),
        "pct_con_discapacidad": columna("float64", porcentaje(), nulos=True),
        "poblacion_sin_afiliacion": columna("float64", no_negativo(), nulos=True),
        "pct_sin_afiliacion": columna("float64", porcentaje(), nulos=True),
        "poblacion_lengua_indigena": columna("float64", no_negativo(), nulos=True),
        "pct_lengua_indigena": columna("float64", porcentaje(), nulos=True),
        "viviendas_habitadas": columna("int64", no_negativo()),
        "viviendas_sin_auto_ni_moto": columna("float64", no_negativo(), nulos=True),
        "pct_viviendas_sin_auto_ni_moto": columna("float64", porcentaje(), nulos=True),
        **{nombre: columna("category", uno_de(valores), nulos=True) for nombre, valores in CATEGORIAS_CONEVAL.items()},
        # Nombres anteriores, conservados por compatibilidad
        "pct_sin_auto": columna("float64", porcentaje(), nulos=True),
        "poblacion_discapacidad": columna("float64", no_negativo(), nulos=True),
    },
    checks=[no_mayor("poblacion_60_y_mas", "population")],
    strict=True,
)


# --------------------------------------------------------------------------
# Rutas de entrenamiento del modelo de tiempo de traslado
# --------------------------------------------------------------------------

ARCHIVO_RUTAS = "rutas_entrenamiento.parquet"
# Mismos candidatos que prueba el ruteo: los 2 más cercanos y 3 de respaldo
CANDIDATOS_RUTEO = 5
VELOCIDAD_PLAUSIBLE_KMH = (15.0, 110.0)


@regla("origenes_en_iter", SEVERIDAD_ERROR)
def rutas_origenes_en_iter(tabla: pd.DataFrame, contexto: Contexto) -> Comprobacion:
    """Cada ruta sale de una localidad de ITER que no está excluida."""
    nombre = "origenes_en_iter"
    iter_ = _leer_si_existe(contexto, ARCHIVO_ITER, ["cvegeo"])
    if iter_ is None:
        return _sin_dependencia(nombre, ARCHIVO_ITER)
    validas = set(iter_["cvegeo"]) - contexto.excluidas
    malas = sorted(set(tabla["cvegeo"]) - validas)
    return Comprobacion(
        nombre,
        not malas,
        f"Las {tabla['cvegeo'].nunique():,} localidades de origen están en ITER y no están excluidas."
        if not malas
        else f"{len(malas):,} localidades de origen que no están en ITER o están excluidas (por ejemplo {', '.join(malas[:3])}).",
        valor=len(malas),
    )


@regla("destinos_del_nivel", SEVERIDAD_ERROR)
def rutas_destinos_del_nivel(tabla: pd.DataFrame, contexto: Contexto) -> Comprobacion:
    """Cada destino existe en CLUES y cuenta como establecimiento de su nivel (según niveles.py)."""
    nombre = "destinos_del_nivel"
    clues = _leer_si_existe(contexto, ARCHIVO_CLUES, ["clues", "nivel_atencion", "tipo_establecimiento"])
    if clues is None:
        return _sin_dependencia(nombre, ARCHIVO_CLUES)
    del_nivel = {"primer": set(clues.loc[es_primer_nivel(clues), "clues"]), "segundo": set(clues.loc[es_segundo_nivel(clues), "clues"])}
    malas = int(sum((~tabla.loc[tabla["nivel"] == n, "clues"].isin(c)).sum() for n, c in del_nivel.items()))
    return Comprobacion(
        nombre,
        malas == 0,
        "Todos los destinos existen en CLUES y son de su nivel." if malas == 0 else f"{malas:,} rutas con destino que no está en CLUES o no es de su nivel.",
        valor=malas,
    )


@regla("velocidad_plausible", SEVERIDAD_ADVERTENCIA)
def rutas_velocidad_plausible(tabla: pd.DataFrame, _: Contexto) -> Comprobacion:
    """La velocidad implícita de cada ruta (distancia entre tiempo) está entre 15 y 110 km/h."""
    minima, maxima = VELOCIDAD_PLAUSIBLE_KMH
    velocidad = tabla["distancia_km"] / (tabla["tiempo_min"] / 60)
    fuera = int(((velocidad < minima) | (velocidad > maxima)).sum())
    return Comprobacion(
        "velocidad_plausible",
        fuera == 0,
        f"Todas entre {minima:.0f} y {maxima:.0f} km/h (mediana {velocidad.median():.1f})."
        if fuera == 0
        else f"{fuera:,} rutas con velocidad implícita fuera de {minima:.0f} a {maxima:.0f} km/h; revisar antes de entrenar.",
        valor=fuera,
        severidad=SEVERIDAD_ADVERTENCIA,
    )


@regla("carretera_no_mas_corta_que_recta", SEVERIDAD_ADVERTENCIA)
def rutas_carretera_no_mas_corta(tabla: pd.DataFrame, _: Contexto) -> Comprobacion:
    """La distancia por carretera no es mucho menor que la distancia en línea recta (más de 10 % y 1 km)."""
    cortas = int((tabla["distancia_km"] < tabla["distancia_recta_km"] * 0.9 - 1).sum())
    return Comprobacion(
        "carretera_no_mas_corta_que_recta",
        cortas == 0,
        "Ninguna ruta es mucho más corta que la línea recta."
        if cortas == 0
        else f"{cortas:,} rutas más cortas por carretera que en línea recta: SAKBÉ mide desde el punto de la red más "
        "cercano a la localidad, que puede quedar lejos de ella.",
        valor=cortas,
        severidad=SEVERIDAD_ADVERTENCIA,
    )


ESQUEMA_RUTAS = pa.DataFrameSchema(
    {
        "cvegeo": columna(TEXTO, clave_localidad()),
        "cve_mun": columna(TEXTO, formato(r"^\d{3}$", "3 dígitos")),
        "nivel": columna(TEXTO, uno_de(["primer", "segundo"])),
        "clues": columna(TEXTO, clave_clues()),
        "rango_candidato": columna("int64", Check.in_range(1, CANDIDATOS_RUTEO, error=f"entre 1 y {CANDIDATOS_RUTEO}")),
        "latitud_origen": columna("float64", latitud_sonora()),
        "longitud_origen": columna("float64", longitud_sonora()),
        "latitud_destino": columna("float64", latitud_sonora()),
        "longitud_destino": columna("float64", longitud_sonora()),
        "distancia_recta_km": columna("float64", no_negativo()),
        "distancia_km": columna("float64", no_negativo()),
        "tiempo_min": columna("float64", positivo()),
        "consultado_en": columna(TEXTO, no_vacio()),
    },
    checks=[
        Check(lambda t: t["cvegeo"].str[2:5] == t["cve_mun"], error="cve_mun es la del cvegeo"),
        Check(lambda t: ~t.duplicated(["cvegeo", "nivel", "clues"], keep=False), error="una sola ruta por localidad, nivel y destino"),
    ],
    strict=True,
)


# --------------------------------------------------------------------------
# Ranking de ubicaciones de la simulación "¿y si se abre un centro aquí?"
# --------------------------------------------------------------------------

ARCHIVO_SIMULACION = "simulacion_ubicaciones.parquet"
GRUPOS_BENEFICIADOS = [
    "poblacion_60_y_mas_beneficiada",
    "poblacion_con_discapacidad_beneficiada",
    "poblacion_sin_afiliacion_beneficiada",
    "poblacion_lengua_indigena_beneficiada",
    "poblacion_sin_auto_estimada_beneficiada",
]


@regla("ubicaciones_en_la_tabla_final", SEVERIDAD_ERROR)
def simulacion_ubicaciones_en_final(tabla: pd.DataFrame, contexto: Contexto) -> Comprobacion:
    """Cada ubicación candidata es una localidad de la tabla final, con su misma población."""
    nombre = "ubicaciones_en_la_tabla_final"
    final = _leer_si_existe(contexto, ARCHIVO_FINAL, ["locality_id", "population"])
    if final is None:
        return _sin_dependencia(nombre, ARCHIVO_FINAL)
    poblacion = tabla["cvegeo"].map(final.set_index("locality_id")["population"])
    malas = int((poblacion.isna() | (poblacion != tabla["poblacion"])).sum())
    return Comprobacion(
        nombre,
        malas == 0,
        "Todas las ubicaciones son localidades de la tabla final, con su población."
        if malas == 0
        else f"{malas:,} ubicaciones que no están en la tabla final o con otra población.",
        valor=malas,
    )


@regla("beneficio_posible", SEVERIDAD_ERROR)
def simulacion_beneficio_posible(tabla: pd.DataFrame, contexto: Contexto) -> Comprobacion:
    """Ninguna ubicación beneficia a más personas de las que hoy tienen acceso comprometido."""
    nombre = "beneficio_posible"
    final = _leer_si_existe(contexto, ARCHIVO_FINAL, ["population", "primary_time_min", "secondary_time_min"])
    if final is None:
        return _sin_dependencia(nombre, ARCHIVO_FINAL)
    u = contexto.umbrales
    comprometidas = (final["primary_time_min"] > u.tiempo_critico_min) | (final["secondary_time_min"] > u.tiempo_critico_segundo_nivel_min)
    total = int(final.loc[comprometidas, "population"].sum())
    excesos = int((tabla["personas_beneficiadas"] > total).sum())
    return Comprobacion(
        nombre,
        excesos == 0,
        f"Ninguna pasa de las {total:,} personas con acceso comprometido." if excesos == 0 else f"{excesos:,} ubicaciones pasan de las {total:,} personas con acceso comprometido.",
        valor=excesos,
    )


ESQUEMA_SIMULACION = pa.DataFrameSchema(
    {
        "nivel": columna(TEXTO, uno_de(["primer", "segundo"])),
        "cvegeo": columna(TEXTO, clave_localidad()),
        "localidad": columna(TEXTO, no_vacio()),
        "municipio": columna(TEXTO, no_vacio()),
        "poblacion": columna("int64", positivo()),
        "latitud": columna("float64", latitud_sonora()),
        "longitud": columna("float64", longitud_sonora()),
        "personas_beneficiadas": columna("int64", positivo()),
        "localidades_beneficiadas": columna("int64", positivo()),
        **{g: columna("int64", no_negativo()) for g in GRUPOS_BENEFICIADOS},
        "rango": columna("int64", positivo()),
    },
    checks=[
        Check(lambda t: ~t.duplicated(["nivel", "cvegeo"], keep=False), error="una sola fila por nivel y localidad"),
        Check(
            lambda t: t.groupby("nivel")["rango"].transform(lambda r: sorted(r) == list(range(1, len(r) + 1))),
            error="el rango va de 1 en 1 dentro de cada nivel",
        ),
        Check(
            lambda t: t.sort_values(["nivel", "rango"]).groupby("nivel")["personas_beneficiadas"].transform(lambda p: p.is_monotonic_decreasing).reindex(t.index),
            error="a mejor rango, más personas beneficiadas",
        ),
        *[no_mayor(g, "personas_beneficiadas") for g in GRUPOS_BENEFICIADOS],
    ],
    strict=True,
)


# --------------------------------------------------------------------------
# Registro: un contrato por archivo de data/processed
# --------------------------------------------------------------------------

CONTRATOS: dict[str, Contrato] = {
    c.archivo: c
    for c in [
        Contrato(
            ARCHIVO_ITER,
            "Localidades de Sonora del ITER 2020 (INEGI-POP-001)",
            ESQUEMA_ITER,
            reglas=(iter_cuadra_con_total_estatal, iter_nulos_solo_sin_dato, filas_esperadas(7_300, "ITER 2020")),
            diccionario="diccionario_inegi-pop-001.md",
        ),
        Contrato(
            ARCHIVO_CLUES,
            "Establecimientos de salud fijos y en operación (SALUD-001)",
            ESQUEMA_CLUES,
            reglas=(clues_hay_ambos_niveles, clues_coordenadas_invalidas),
            diccionario="diccionario_salud-001.md",
        ),
        Contrato(
            ARCHIVO_CONEVAL,
            "Grado de accesibilidad a carretera pavimentada 2020 (CONEVAL-ACC-001)",
            ESQUEMA_CONEVAL,
            reglas=(filas_esperadas(7_300, "CONEVAL 2020"),),
            diccionario="diccionario_coneval-acc-001.md",
        ),
        Contrato(
            "inegi-geo-001_municipios.parquet",
            "Municipios de Sonora del Marco Geoestadístico (INEGI-GEO-001)",
            ESQUEMA_MUNICIPIOS,
            reglas=(filas_esperadas(72, "los 72 municipios de Sonora", SEVERIDAD_ERROR), geometrias("Polygon", "MultiPolygon"), geometrias_validas),
            geografica=True,
            diccionario="diccionario_inegi-geo-001.md",
        ),
        Contrato(
            "inegi-geo-001_localidades_amanzanadas.parquet",
            "Localidades amanzanadas (polígonos) del Marco Geoestadístico",
            ESQUEMA_AMANZANADAS,
            reglas=(geometrias("Polygon", "MultiPolygon"), geometrias_validas),
            geografica=True,
            diccionario="diccionario_inegi-geo-001.md",
        ),
        Contrato(
            "inegi-geo-001_localidades_puntuales.parquet",
            "Localidades rurales (puntos) del Marco Geoestadístico",
            ESQUEMA_PUNTUALES,
            reglas=(geometrias("Point"),),
            geografica=True,
            diccionario="diccionario_inegi-geo-001.md",
        ),
        Contrato(
            ARCHIVO_FINAL,
            "Accesibilidad a servicios de salud por localidad (tabla final)",
            ESQUEMA_FINAL,
            reglas=(
                final_tiene_todas_las_localidades,
                final_poblacion_igual_a_iter,
                final_destinos_validos,
                final_cobertura_sakbe,
                final_tiempos_plausibles,
                final_hospital_mas_cerca,
                final_sin_estimadas,
            ),
            diccionario="diccionario_accesibilidad_localidades.md",
        ),
        Contrato(
            ARCHIVO_RUTAS,
            "Rutas SAKBÉ medidas entre localidades y establecimientos, para entrenar el modelo de tiempo de traslado",
            ESQUEMA_RUTAS,
            reglas=(rutas_origenes_en_iter, rutas_destinos_del_nivel, rutas_velocidad_plausible, rutas_carretera_no_mas_corta),
            diccionario="diccionario_rutas_entrenamiento.md",
        ),
        Contrato(
            ARCHIVO_SIMULACION,
            "Ranking de ubicaciones para abrir un centro de salud o un hospital (simulación con el modelo de tiempo de traslado)",
            ESQUEMA_SIMULACION,
            reglas=(simulacion_ubicaciones_en_final, simulacion_beneficio_posible),
            diccionario="diccionario_simulacion_ubicaciones.md",
        ),
    ]
}
