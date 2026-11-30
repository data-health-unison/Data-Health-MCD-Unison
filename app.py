"""Tablero principal de Data Health MCD Unison.

Accesibilidad geográfica a servicios de salud de primer y segundo nivel en Sonora.
Los indicadores se calculan con ``health_data.analisis``.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

_RAIZ = Path(__file__).resolve().parent
# src/ va en la ruta de importación aunque no se defina PYTHONPATH (por ejemplo, en Streamlit Community Cloud)
for _ruta in (_RAIZ / "src", _RAIZ):
    if str(_ruta) not in sys.path:
        sys.path.insert(0, str(_ruta))

from health_data import __version__, analisis, config, simulacion  # noqa: E402
from health_data.processing import cartografia  # noqa: E402
from health_data.visualization import mapas  # noqa: E402

log = logging.getLogger("health_data.tablero")

NOMBRE_PROYECTO = "Accesibilidad a Servicios de Salud en Sonora"
PROGRAMA_MCD = "Maestría en Ciencia de Datos"
SITIO_MCD = "https://mcd.unison.mx/"
RUTA_LOGO_MCD = _RAIZ / "assets" / "logo_mcd.png"
# Condición de uso 1 de la API de Ruteo: el sistema hace referencia a la API y al INEGI, con su nombre y sus
# logotipos. Los logotipos oficiales van en assets/ (ver assets/LOGOS.md); si faltan, se muestra solo el nombre.
NOMBRES_LOGOS_SAKBE = ("logo_inegi", "logo_api_ruteo")
CREDITO_SAKBE = "Rutas y tiempos de traslado: API de Ruteo (SAKBÉ v3.1) del Instituto Nacional de Estadística y Geografía (INEGI)."
ACLARACION_SAKBE = (
    "Los tiempos consideran transitar en condiciones óptimas, de forma continua, sin semáforos, tráfico, "
    "inclemencias del clima ni paradas; el tiempo real puede ser mayor."
)
CONDICIONES_SAKBE = _RAIZ / "references" / "condiciones_sakbe.md"


def logos_sakbe() -> list[Path]:
    """Logotipos de INEGI y de la API de Ruteo que haya en assets/, en ese orden."""
    logos = []
    for nombre in NOMBRES_LOGOS_SAKBE:
        logo = next((p for ext in ("svg", "png") if (p := _RAIZ / "assets" / f"{nombre}.{ext}").is_file()), None)
        if logo is not None:
            logos.append(logo)
    return logos


def creditos_sakbe() -> None:
    """Crédito de la API de Ruteo y del INEGI, con sus logotipos si están en assets/."""
    logos = logos_sakbe()
    if logos:
        for columna, logo in zip(st.columns(len(logos)), logos):
            with columna:
                st.image(str(logo), width=90)
    st.caption(CREDITO_SAKBE)

PAGINAS = [
    "🗺️ Panorama",
    "📊 Municipios",
    "📍 Localidades prioritarias",
    "👥 Grupos vulnerables",
    "📋 Tabla de localidades",
    "🏥 Simulación",
    "🔍 Metodología y fuentes",
]
NIVELES = {
    "Primer nivel (centros de salud)": ("primer", "primary_time_min", "primary_method", "nearest_primary_clues"),
    "Segundo nivel (hospitales)": ("segundo", "secondary_time_min", "secondary_method", "nearest_secondary_clues"),
}

# Nombres para mostrar en las tablas
ETIQUETAS = {
    "municipio": "Municipio",
    "municipality_name": "Municipio",
    "locality_name": "Localidad",
    "locality_id": "Clave",
    "population": "Población",
    "poblacion": "Población",
    "localidades": "Localidades",
    "primary_time_min": "Min. a 1er nivel",
    "primary_method": "Origen 1er nivel",
    "secondary_time_min": "Min. a 2do nivel",
    "secondary_method": "Origen 2do nivel",
    "routing_status": "Estado de ruta",
    "pct_60_y_mas": "% 60 y más",
    "pct_con_discapacidad": "% con discapacidad",
    "pct_sin_afiliacion": "% sin afiliación",
    "pct_lengua_indigena": "% lengua indígena",
    "pct_viviendas_sin_auto_ni_moto": "% viviendas sin vehículo",
    "poblacion_comprometida": "Población con acceso comprometido",
    "pct_poblacion_comprometida": "% del municipio",
    "localidades_comprometidas": "Localidades comprometidas",
    "poblacion_primer_critico": "Población > umbral 1er nivel",
    "poblacion_segundo_critico": "Población > umbral 2do nivel",
    "tiempo_primer_ponderado": "Min. promedio a 1er nivel",
    "tiempo_segundo_ponderado": "Min. promedio a 2do nivel",
    "pct_localidades_sakbe": "% localidades medidas",
    "grupo": "Grupo",
    "total_estado": "Total en el estado",
    "con_acceso_comprometido": "Con acceso comprometido",
    "pct_comprometido": "% del grupo",
}

st.set_page_config(
    page_title=NOMBRE_PROYECTO,
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded",
)


# --------------------------------------------------------------------------
# Carga de datos en caché
# --------------------------------------------------------------------------


@st.cache_data(show_spinner=False)
def preparar_datos_publicados() -> None:
    """En la nube no está data/processed: con HEALTH_DATA_DATOS_PUBLICADOS=1 se baja el paquete de la versión."""
    from health_data import paquete_tablero

    if config.ARCHIVO_TABLA_FINAL.exists() or os.environ.get(paquete_tablero.VARIABLE_ACTIVACION) != "1":
        return
    with st.spinner("Descargando los datos publicados de la versión (unos segundos, solo la primera vez)..."):
        try:
            paquete_tablero.asegurar_datos()
        except paquete_tablero.ErrorDePaquete as exc:
            st.error(f"No se pudieron preparar los datos publicados: {exc}")


def cargar_datos_procesados() -> pd.DataFrame:
    """Carga la tabla final consolidada si existe, o el intermedio disponible."""
    # 1. Tabla final completa de ruteo
    if config.ARCHIVO_TABLA_FINAL.exists():
        return pd.read_parquet(config.ARCHIVO_TABLA_FINAL)

    # 2. Respaldo intermedio CONEVAL-ACC-001 si ya fue generado
    archivo_coneval = (
        config.PROCESSED_DATA_DIR / "coneval-acc-001_localidades.parquet"
    )
    if archivo_coneval.exists():
        df = pd.read_parquet(archivo_coneval)
        # Asegurar columnas mínimas para demostración si aún no hay ruteo
        if "municipality_name" not in df.columns and "municipio" in df.columns:
            df["municipality_name"] = df["municipio"]
        if "locality_name" not in df.columns and "localidad" in df.columns:
            df["locality_name"] = df["localidad"]
        return df

    return pd.DataFrame()


@st.cache_data(show_spinner=False)
def cargar_geojson_sonora() -> dict | None:
    """Carga la cartografía vectorial de los 72 municipios de Sonora."""
    cartografia.asegurar_cartografia()
    return cartografia.cargar_geojson(cartografia.NOMBRE_MUNICIPIOS_SONORA)


@st.cache_resource(show_spinner=False)
def cargar_modelo():
    """El modelo de tiempo de traslado exportado, o None si falta (por ejemplo, antes de `make entrenar`)."""
    from health_data.modelo.predecir import ModeloTiempo

    try:
        return ModeloTiempo.cargar(procesados=config.PROCESSED_DATA_DIR)
    except Exception as exc:  # Sin modelo o sin sus datos, la vista lo explica en vez de romperse
        log.warning("No se pudo cargar el modelo de tiempo de traslado: %s", exc)
        return None


@st.cache_data(show_spinner=False)
def cargar_ranking() -> pd.DataFrame:
    """Ranking de ubicaciones que calcula el pipeline; vacío si no existe."""
    ruta = config.PROCESSED_DATA_DIR / simulacion.ARCHIVO_SALIDA.name
    return pd.read_parquet(ruta) if ruta.exists() else pd.DataFrame()


@st.cache_data(show_spinner=False)
def cargar_manifiesto() -> dict:
    """Lee el manifiesto de ejecución y trazabilidad si existe."""
    if not config.ARCHIVO_MANIFIESTO.exists():
        return {}
    try:
        with config.ARCHIVO_MANIFIESTO.open(encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


# --------------------------------------------------------------------------
# Barra lateral
# --------------------------------------------------------------------------


def barra_lateral(
    tabla: pd.DataFrame, cfg: config.Configuracion
) -> dict[str, object]:
    """Renderiza controles y filtros globales en la barra lateral."""
    with st.sidebar:
        if RUTA_LOGO_MCD.is_file():
            try:
                st.image(str(RUTA_LOGO_MCD), width=120)
            except Exception:
                pass
        st.caption(f"**{PROGRAMA_MCD}** · [UNISON]({SITIO_MCD})")
        st.divider()

        st.title("Salud Sonora")
        st.caption(
            "Identificación de poblaciones con menor accesibilidad a salud."
        )

        pagina = st.radio("Vista", PAGINAS, index=0)

        st.divider()
        nivel = st.radio(
            "Nivel de atención (mapas y tiempos)",
            list(NIVELES),
            index=0,
            help="El primer nivel atiende medicina preventiva y consulta ambulatoria. El segundo nivel brinda hospitalización y especialidades básicas.",
        )

        st.markdown("**Umbrales de acceso comprometido**")
        umbral_primer = st.slider(
            "1er nivel (minutos)",
            min_value=15,
            max_value=120,
            value=int(cfg.umbrales.tiempo_critico_min),
            step=15,
            help="Tiempo de traslado a partir del cual el acceso a un centro de salud se considera comprometido.",
        )
        umbral_segundo = st.slider(
            "2do nivel (minutos)",
            min_value=30,
            max_value=240,
            value=int(cfg.umbrales.tiempo_critico_segundo_nivel_min),
            step=15,
            help="Tiempo de traslado a partir del cual el acceso a un hospital se considera comprometido. "
            "El proyecto usa 120 min: quien necesita un hospital suele llegar en una condición en la que cada minuto cuenta.",
        )

        municipio_filtro = "Todos"
        if not tabla.empty and "municipality_name" in tabla.columns:
            municipios = ["Todos"] + sorted(
                tabla["municipality_name"].dropna().unique().tolist()
            )
            municipio_filtro = st.selectbox("Filtrar por municipio", municipios)

        st.divider()
        creditos_sakbe()
        st.caption(
            "Proyecto académico de la Maestría en Ciencia de Datos, Universidad de Sonora."
        )
        st.caption(f"Versión {__version__}")

    return {
        "pagina": pagina,
        "nivel": nivel,
        "umbral_primer": float(umbral_primer),
        "umbral_segundo": float(umbral_segundo),
        "municipio": municipio_filtro,
    }


# --------------------------------------------------------------------------
# Componentes
# --------------------------------------------------------------------------


def tabla_legible(datos: pd.DataFrame, columnas: list[str]) -> pd.DataFrame:
    """Selecciona columnas existentes y las renombra para mostrarlas."""
    presentes = [c for c in columnas if c in datos.columns]
    salida = datos[presentes].rename(columns=ETIQUETAS)
    for col in salida.columns:
        if col.startswith("Origen"):
            salida[col] = salida[col].map({"sakbe": "SAKBÉ", "coneval": "CONEVAL", "estimado": "Estimado"}).fillna(salida[col])
    return salida


def aviso_cobertura(resumen: dict[str, float]) -> None:
    """Explica qué parte de los tiempos se midió con SAKBÉ."""
    if resumen["pct_localidades_sakbe"] >= 99.9:
        return
    st.info(
        f"Tiempos medidos con SAKBÉ en **{resumen['pct_localidades_sakbe']:.1f} %** de las localidades, "
        f"donde vive el **{resumen['pct_poblacion_sakbe']:.1f} %** de la población. "
        "El resto usa el respaldo con CONEVAL (o, si faltan datos, una estimación por línea recta "
        "calibrada); las cifras de esas localidades pueden cambiar al completar las rutas."
    )


def pie_de_fuentes(tabla: pd.DataFrame) -> None:
    """Cita de fuentes exigida por las condiciones de uso de la API de Ruteo de INEGI."""
    periodo = ""
    if "routing_consulted_at" in tabla.columns:
        fechas = pd.to_datetime(tabla["routing_consulted_at"], errors="coerce").dropna()
        if not fechas.empty:
            inicio, fin = fechas.min().date(), fechas.max().date()
            periodo = f" (consultas del {inicio} al {fin})" if inicio != fin else f" (consulta del {inicio})"
    st.divider()
    st.caption(
        f"Fuentes: INEGI, API de Ruteo SAKBÉ v3.1{periodo}; INEGI, Censo de Población y Vivienda 2020 (ITER) "
        "y Marco Geoestadístico; Secretaría de Salud, CLUES; CONEVAL, Grado de accesibilidad a carretera "
        "pavimentada 2020. Elaboración propia. Tiempos para automóvil en condiciones óptimas."
    )


# --------------------------------------------------------------------------
# Vistas
# --------------------------------------------------------------------------


def vista_panorama(tabla: pd.DataFrame, c: dict, umbrales: dict, nivel: tuple) -> None:
    clave_nivel, col_tiempo, col_metodo, _ = nivel
    resumen = analisis.resumen_estatal(tabla, **umbrales)

    st.title(NOMBRE_PROYECTO)
    st.markdown(
        "¿Dónde se concentran las poblaciones de Sonora con menor accesibilidad geográfica a servicios de salud? "
        f"Una localidad tiene **acceso comprometido** si está a más de **{c['umbral_primer']:.0f} min** "
        f"de un centro de salud o a más de **{c['umbral_segundo']:.0f} min** de un hospital."
    )
    if c["municipio"] != "Todos":
        st.caption(f"Municipio: **{c['municipio']}**")

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Población con acceso comprometido", f"{resumen['poblacion_comprometida']:,}")
    k2.metric("% de la población", f"{resumen['pct_poblacion_comprometida']:.2f} %")
    k3.metric("Localidades con acceso comprometido", f"{resumen['localidades_comprometidas']:,} de {resumen['localidades']:,}")
    tiempo = resumen["tiempo_primer_ponderado" if clave_nivel == "primer" else "tiempo_segundo_ponderado"]
    k4.metric(
        f"Tiempo promedio al {clave_nivel} nivel",
        f"{tiempo:.0f} min",
        help="Promedio ponderado por población: el tiempo que enfrenta una persona típica, no una localidad típica.",
    )
    aviso_cobertura(resumen)

    solo_comprometidas = st.toggle("Mostrar solo localidades con acceso comprometido", value=False)
    datos_mapa = tabla[analisis.acceso_comprometido(tabla, **umbrales)] if solo_comprometidas else tabla
    st.plotly_chart(
        mapas.mapa_localidades(
            datos_mapa,
            columna=col_tiempo,
            columna_metodo=col_metodo,
            max_puntos=max(len(datos_mapa), 1),
            titulo=f"Tiempo de traslado al establecimiento de {clave_nivel} nivel más cercano",
        ),
        use_container_width=True,
    )

    st.plotly_chart(
        mapas.barras_poblacion_por_rango(
            {
                "1er nivel": analisis.poblacion_por_rango(tabla, "primer", umbrales["umbrales"]),
                "2do nivel": analisis.poblacion_por_rango(tabla, "segundo", umbrales["umbrales"]),
            }
        ),
        use_container_width=True,
    )
    st.caption(
        "Escala logarítmica: casi toda la población vive cerca de un establecimiento, "
        "y los rangos altos tienen pocas personas."
    )


def vista_municipios(tabla: pd.DataFrame, c: dict, umbrales: dict, nivel: tuple, geojson: dict | None) -> None:
    clave_nivel = nivel[0]
    st.title("Accesibilidad por municipio")
    st.markdown(
        "Los tiempos promedio se **ponderan por población**. La mayoría de las localidades tiene menos de "
        "10 habitantes, así que un promedio simple por localidad exageraría el peso de las más pequeñas."
    )
    resumen = analisis.resumen_municipal(tabla, **umbrales)
    if resumen.empty:
        st.info("Sin datos para los filtros seleccionados.")
        return

    indicador = st.radio(
        "Indicador del mapa",
        ["% de la población con acceso comprometido", f"Tiempo promedio al {clave_nivel} nivel"],
        horizontal=True,
    )
    columna = (
        "pct_poblacion_comprometida"
        if indicador.startswith("%")
        else ("tiempo_primer_ponderado" if clave_nivel == "primer" else "tiempo_segundo_ponderado")
    )
    col_izq, col_der = st.columns([1.2, 1])
    with col_izq:
        st.plotly_chart(
            mapas.mapa_municipios(
                resumen,
                geojson,
                columna=columna,
                columna_nombre="municipio",
                titulo=indicador,
                unidad="%" if columna.startswith("pct") else "minutos",
            ),
            use_container_width=True,
        )
    with col_der:
        st.plotly_chart(mapas.barras_municipios_comprometidos(resumen), use_container_width=True)

    st.subheader("Indicadores por municipio")
    st.dataframe(
        tabla_legible(
            resumen,
            [
                "municipio",
                "poblacion",
                "poblacion_comprometida",
                "pct_poblacion_comprometida",
                "localidades_comprometidas",
                "poblacion_primer_critico",
                "poblacion_segundo_critico",
                "tiempo_primer_ponderado",
                "tiempo_segundo_ponderado",
                "pct_localidades_sakbe",
            ],
        ).round(1),
        use_container_width=True,
        hide_index=True,
    )


def vista_prioritarias(tabla: pd.DataFrame, umbrales: dict) -> None:
    st.title("Localidades prioritarias")
    prioritarias = analisis.localidades_prioritarias(tabla, n=None, **umbrales)
    st.markdown(
        f"**{len(prioritarias):,} localidades** con acceso comprometido, donde viven "
        f"**{int(prioritarias['population'].sum()):,} personas**, ordenadas de mayor a menor población. "
        "La columna *Origen* indica si el tiempo se midió con SAKBÉ o se estimó."
    )
    if prioritarias.empty:
        st.success("Ninguna localidad supera los umbrales seleccionados.")
        return
    columnas = [
        "locality_name",
        "municipality_name",
        "population",
        "primary_time_min",
        "primary_method",
        "secondary_time_min",
        "secondary_method",
        "pct_60_y_mas",
        "pct_con_discapacidad",
        "pct_sin_afiliacion",
        "pct_lengua_indigena",
        "pct_viviendas_sin_auto_ni_moto",
    ]
    st.dataframe(tabla_legible(prioritarias, columnas).round(1), use_container_width=True, hide_index=True)
    st.caption("Los porcentajes de vulnerabilidad vienen vacíos en las localidades que ITER publica como confidenciales.")
    st.download_button(
        "Descargar localidades prioritarias en CSV",
        data=prioritarias.to_csv(index=False).encode("utf-8-sig"),
        file_name="localidades_prioritarias_salud_sonora.csv",
        mime="text/csv",
    )


def vista_grupos(tabla: pd.DataFrame, umbrales: dict) -> None:
    st.title("Grupos vulnerables con acceso comprometido")
    grupos = analisis.grupos_vulnerables(tabla, **umbrales)
    resumen = analisis.resumen_estatal(tabla, **umbrales)
    st.markdown(
        "Personas de cada grupo que viven en localidades con acceso comprometido. "
        "Si la barra de un grupo es más larga que la de la **población total**, ese grupo está "
        "sobrerrepresentado entre quienes tienen acceso comprometido."
    )
    st.plotly_chart(mapas.barras_grupos_vulnerables(grupos), use_container_width=True)
    st.dataframe(tabla_legible(grupos, list(grupos.columns)).round(2), use_container_width=True, hide_index=True)
    st.caption(
        f"ITER no publica estas variables en localidades confidenciales; los grupos cubren al "
        f"{resumen['pct_poblacion_con_datos_vulnerabilidad']:.1f} % de la población. La población sin automóvil "
        "ni motocicleta se estima como población × porcentaje de viviendas sin vehículo."
    )


def vista_tabla(tabla: pd.DataFrame) -> None:
    st.title("Catálogo de localidades y accesibilidad")
    st.dataframe(tabla, use_container_width=True, hide_index=True)
    st.download_button(
        "Descargar datos en CSV",
        data=tabla.to_csv(index=False).encode("utf-8-sig"),
        file_name="accesibilidad_salud_sonora.csv",
        mime="text/csv",
    )


def vista_simulacion(tabla: pd.DataFrame, umbrales: dict) -> None:
    st.title("¿Y si se abre un centro de salud aquí?")
    st.markdown(
        "Elige qué abrir y dónde. El **modelo de tiempo de traslado** estima cuánto tardaría cada localidad cercana en "
        "llegar al sitio nuevo; cada una se queda con el menor entre su tiempo actual y el estimado, y se recalcula el "
        "acceso comprometido con los umbrales de la barra lateral. Se considera una ubicación a la vez."
    )
    modelo = cargar_modelo()
    if modelo is None:
        st.info("Falta el modelo de tiempo de traslado. Se genera con `make entrenar` (ver README).")
        return

    etiquetas = {"Hospital (2do nivel)": "segundo", "Centro de salud (1er nivel)": "primer"}
    nivel = etiquetas[st.radio("Qué abrir", list(etiquetas), horizontal=True)]
    nombre_nivel = simulacion.NIVELES_SIMULACION[nivel][1]
    ranking = cargar_ranking()
    top = ranking[ranking["nivel"] == nivel].head(10) if not ranking.empty else pd.DataFrame()

    opciones = tabla.sort_values(["locality_name", "municipality_name"])
    ids = opciones["locality_id"].tolist()
    etiqueta = dict(zip(ids, opciones["locality_name"] + " (" + opciones["municipality_name"] + ") · "
                        + opciones["population"].map("{:,}".format) + " hab."))
    inicial = ids.index(top.iloc[0]["cvegeo"]) if not top.empty and top.iloc[0]["cvegeo"] in ids else 0
    sitio = st.selectbox(f"Dónde abrir el {nombre_nivel}", ids, index=inicial, format_func=etiqueta.get)

    resultado = simulacion.simular(
        tabla, modelo, sitio, nivel, umbral_primer=umbrales["umbral_primer"], umbral_segundo=umbrales["umbral_segundo"],
        umbrales=umbrales["umbrales"],
    )
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Personas que dejarían de tener acceso comprometido", f"{resultado.personas_beneficiadas:,}")
    k2.metric("Localidades", f"{resultado.antes['localidades'] - resultado.despues['localidades']:,}")
    k3.metric(
        "Con acceso comprometido en Sonora", f"{resultado.despues['personas']:,}",
        delta=f"{-resultado.personas_beneficiadas:,}" if resultado.personas_beneficiadas else None, delta_color="inverse",
    )
    k4.metric("Localidades que llegarían más rápido", f"{len(resultado.mas_rapidas):,}")
    st.caption(
        f"Estimado con el modelo de tiempo de traslado, que se equivoca en promedio ± {modelo.error_tipico_min:.0f} min "
        "(ver `models/tiempo_traslado/FICHA.md`). Solo se consideran localidades a menos de "
        f"{simulacion.RADIO_MAX_KM:.0f} km en línea recta. {ACLARACION_SAKBE}"
    )

    t = analisis.preparar_tabla(tabla)
    antes = analisis.acceso_comprometido(t, **umbrales)
    siguen = t[antes & ~t["locality_id"].isin(resultado.beneficiadas["locality_id"])]
    st.plotly_chart(
        mapas.mapa_simulacion(siguen, resultado.beneficiadas, resultado.sitio,
                              titulo=f"Abrir un {nombre_nivel} en {resultado.sitio['locality_name']}"),
        use_container_width=True,
    )
    if resultado.personas_beneficiadas:
        grupos = pd.DataFrame(
            {"Grupo": [analisis.GRUPOS_VULNERABLES[g] for g in resultado.grupos], "Personas": list(resultado.grupos.values())}
        )
        c1, c2 = st.columns([1, 2])
        with c1:
            st.markdown("**De las personas beneficiadas**")
            st.dataframe(grupos, hide_index=True, use_container_width=True)
        with c2:
            st.markdown("**Localidades que dejarían de tener acceso comprometido**")
            st.dataframe(
                resultado.beneficiadas.rename(columns={
                    "locality_name": "Localidad", "municipality_name": "Municipio", "population": "Población",
                    "tiempo_actual_min": "Minutos hoy", "tiempo_simulado_min": "Minutos con el sitio nuevo",
                })[["Localidad", "Municipio", "Población", "Minutos hoy", "Minutos con el sitio nuevo"]].round(0),
                hide_index=True, use_container_width=True,
            )
    else:
        st.info(f"Con estos umbrales, un {nombre_nivel} aquí no sacaría a nadie del acceso comprometido.")

    st.subheader(f"Las 10 ubicaciones donde un {nombre_nivel} beneficiaría a más personas")
    if top.empty:
        st.info("El ranking se calcula con `make data` cuando ya está el modelo exportado.")
        return
    st.caption(
        "Calculado con los umbrales del proyecto (60 min al centro de salud y 120 al hospital) entre las localidades de "
        "100 habitantes o más. Cada ubicación se evalúa sola: los beneficios de dos no se suman."
    )
    st.plotly_chart(mapas.mapa_ranking(top, t[analisis.acceso_comprometido(t, umbrales=umbrales["umbrales"])],
                                       titulo=f"Mejores ubicaciones para un {nombre_nivel}"), use_container_width=True)
    st.dataframe(
        top.rename(columns={"rango": "Lugar", "localidad": "Localidad", "municipio": "Municipio", "poblacion": "Población",
                            "personas_beneficiadas": "Personas beneficiadas", "localidades_beneficiadas": "Localidades beneficiadas"})
        [["Lugar", "Localidad", "Municipio", "Población", "Personas beneficiadas", "Localidades beneficiadas"]],
        hide_index=True, use_container_width=True,
    )


def vista_metodologia(tabla: pd.DataFrame, cfg: config.Configuracion, manifiesto: dict) -> None:
    st.title("Metodología, fuentes y calidad")
    u = cfg.umbrales
    st.markdown(
        f"""
    ### Cómo se calcula el tiempo de traslado
    1. Para cada localidad se eligen los **2 establecimientos operativos más cercanos en línea recta** por nivel de atención. Si SAKBÉ no ubica a uno en su red o no da ruta hacia él, se usa el siguiente más cercano.
    2. Con la **API de Ruteo SAKBÉ de INEGI** se mide la ruta por carretera hacia cada uno y se conserva la de menor tiempo.
    3. Si la clínica queda sobre el mismo tramo carretero que la localidad, el traslado se considera local (mínimo 3 min).
    4. **Sin ruta SAKBÉ** (sin carretera cercana, o localidad aún no consultada): se asigna el tiempo típico medido con SAKBÉ en las localidades del **mismo municipio y con el mismo grado de aislamiento de CONEVAL** (tiempo al centro de servicios). Si hay menos de 5 localidades así en el municipio, se usa la de todo el estado. Comparado con las rutas reales, acierta si la localidad supera el umbral en ~90 % (hospital) y ~83 % (centro de salud) de los casos en zonas alejadas.
    5. Si tampoco hay suficientes rutas medidas para el respaldo, se usa una **estimación**: distancia en línea recta × un factor de rodeo (1.57 al centro de salud, 1.40 al hospital) a velocidades medidas en Sonora (de 37 a 62 km/h según el tramo). Es solo provisional.

    Las rutas se consultan de la localidad más poblada a la menos poblada, por lo que la población cubierta avanza más rápido que el número de localidades.

    | Estado de ruta | Significado |
    |---|---|
    | `ok` | Ambos niveles medidos con SAKBÉ |
    | `parcial` | Solo un nivel medido con SAKBÉ |
    | `sin_ruta` | SAKBÉ no encontró carretera cercana; tiempo asignado con CONEVAL (paso 4) |
    | `estimado` | Aún no consultada; tiempo asignado con CONEVAL (o la estimación, si faltan datos) |

    La columna *Origen* de las tablas indica, por nivel, si el tiempo viene de **SAKBÉ**, de **CONEVAL** o de la **estimación**.

    ### Umbrales del proyecto
    - **1er nivel:** más de {u.tiempo_critico_min} min a un centro de salud. Una hora es el corte más usado en la literatura de accesibilidad ([Weiss et al., 2020](https://doi.org/10.1038/s41591-020-1059-1)); no hay una norma oficial mexicana que fije un tiempo máximo al primer nivel, así que es una convención.
    - **2do nivel:** más de {u.tiempo_critico_segundo_nivel_min} min a un hospital. Coincide con el estándar de 2 horas de la [Lancet Commission on Global Surgery](https://doi.org/10.1016/S0140-6736(15)60160-X) (2015), que ya se calculó para México ([Pérez-Soto et al., 2023](https://doi.org/10.9745/GHSP-D-21-00745)); ese estándar cuenta solo hospitales que hacen cesárea, laparotomía y tratamiento de fractura expuesta, y aquí cuenta cualquiera de segundo nivel. Se eligió un umbral estricto porque quien necesita un hospital suele llegar en una condición en la que cada minuto cuenta.

    ### Fuentes de información
    - **ITER 2020 (INEGI):** población y características de las localidades (edad, discapacidad, afiliación, lengua indígena, viviendas sin vehículo).
    - **Directorio de Establecimientos de Salud (CLUES, Secretaría de Salud):** establecimientos operativos y fijos de 1er y 2do nivel.
    - **Marco Geoestadístico (INEGI):** límites municipales de Sonora y validación de coordenadas.
    - **API de Ruteo SAKBÉ v3.1 (INEGI):** tiempos y distancias por la red carretera para automóvil en condiciones óptimas.
    - **Grado de Accesibilidad a Carretera Pavimentada 2020 (CONEVAL):** movilidad y aislamiento de las localidades.

    ### Sobre la API de Ruteo del INEGI
    {CREDITO_SAKBE} {ACLARACION_SAKBE} La Red Nacional de Caminos se actualiza cada año (se publica el 15 de
    diciembre); las rutas de este proyecto se consultaron del 16 al 18 de octubre de 2026. Las condiciones de uso
    y todas las aclaraciones del INEGI están abajo y en `references/condiciones_sakbe.md`.

    ### Alcance y limitaciones
    Este proyecto mide **accesibilidad geográfica potencial en automóvil**. No evalúa:
    - El tiempo dentro del establecimiento (espera y atención), que se analizará en una etapa posterior.
    - Capacidad o saturación de camas hospitalarias, ni disponibilidad de medicamentos o insumos.
    - Horarios ni frecuencias del transporte público; para quien no tiene vehículo el tiempo real es mayor.
    - Las variables de vulnerabilidad de las localidades confidenciales de ITER.

    Se excluyen 3 localidades de la **Isla del Tiburón** (16 habitantes en total): no tienen acceso por carretera
    y, por su tamaño, parecen campamentos de pesca más que localidades permanentes. La lista y el motivo están en
    `config/fuentes_health.yaml` (`localidades_excluidas`).
    """
    )

    if CONDICIONES_SAKBE.exists():
        with st.expander("Condiciones de uso y aclaraciones de la API de Ruteo (INEGI)"):
            st.markdown(CONDICIONES_SAKBE.read_text(encoding="utf-8"))

    if manifiesto:
        corrida = manifiesto.get("corrida") or {}
        if corrida:
            st.subheader("Corrida que generó estos datos")
            commit = (corrida.get("commit") or "sin registrar")[:7]
            sin_commit = " · con cambios sin commit" if corrida.get("cambios_sin_commit") else ""
            st.caption(
                f"Versión {corrida.get('version')} · commit `{commit}`{sin_commit} · "
                f"{str(corrida.get('inicio', ''))[:16].replace('T', ' ')}"
            )
        for aviso in manifiesto.get("advertencias", []):
            st.warning(aviso)

        calidad = manifiesto.get("calidad")
        if calidad:
            st.subheader("Calidad de los datos")
            tablas = calidad.get("tablas", [])
            resumen = (
                f"{len(tablas)} tablas y {calidad.get('comprobaciones', 0)} comprobaciones: "
                f"{calidad.get('errores', 0)} errores y {calidad.get('advertencias', 0)} advertencias."
            )
            if calidad.get("errores"):
                st.error(resumen + " Los datos de esta corrida no cumplen su contrato.")
            else:
                st.success(resumen)
            # Las advertencias y los errores de cada tabla ya están arriba, en las advertencias de la corrida
            st.dataframe(
                pd.DataFrame(
                    {
                        "Tabla": t["tabla"],
                        "Cumple": "sí" if t["paso"] else "no",
                        "Errores": len(t["errores"]),
                        "Advertencias": len(t["advertencias"]),
                        "Comprobaciones": len(t["comprobaciones"]),
                    }
                    for t in tablas
                ),
                hide_index=True,
                use_container_width=True,
            )
        reporte = config.ARCHIVO_MANIFIESTO.parent / "reportes" / "ultimo.md"
        if reporte.exists():
            with st.expander("Reporte de calidad completo"):
                st.markdown(reporte.read_text(encoding="utf-8"))
        st.subheader("Manifiesto de ejecución")
        st.json(manifiesto, expanded=False)


# --------------------------------------------------------------------------
# Flujo Principal
# --------------------------------------------------------------------------


def main() -> None:
    cfg = config.cargar_configuracion()
    preparar_datos_publicados()
    tabla = cargar_datos_procesados()
    geojson = cargar_geojson_sonora()
    manifiesto = cargar_manifiesto()

    controles = barra_lateral(tabla, cfg)

    # Si aún no hay datos generados en data/processed, mostrar pantalla de bienvenida defensiva
    if tabla.empty:
        st.title(NOMBRE_PROYECTO)
        st.info(
            "💡 **Entorno configurado correctamente.** "
            "Para generar el dataset final y habilitar los mapas interactivos, "
            "ejecute el pipeline de datos:"
        )
        st.code(
            "docker compose run --rm app python -m health_data.pipeline",
            language="powershell",
        )

        st.subheader("Estado de las fuentes de datos")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("ITER 2020 (Población)", "Aprobada")
        col2.metric("CLUES (Establecimientos)", "Aprobada")
        col3.metric("Marco Geoestadístico", "Integrado")
        col4.metric("SAKBÉ (Ruteo)", "Integrada")

        st.markdown(
            """
        ### Objetivo del proyecto
        Para cada localidad de Sonora se identificará:
        - Establecimiento operativo de **primer nivel** más cercano y tiempo de traslado.
        - Establecimiento operativo de **segundo nivel** más cercano y tiempo de traslado.
        - Relación con factores sociodemográficos (edad, discapacidad, disponibilidad de vehículo privado).
        """
        )
        return

    # La simulación usa todo el estado: un hospital beneficia también a los municipios vecinos
    tabla_estatal = tabla
    # Si hay filtro de municipio aplicado
    if controles["municipio"] != "Todos":
        tabla = tabla[tabla["municipality_name"] == controles["municipio"]].copy()

    nivel = NIVELES[str(controles["nivel"])]
    umbrales = {
        "umbral_primer": controles["umbral_primer"],
        "umbral_segundo": controles["umbral_segundo"],
        "umbrales": cfg.umbrales,
    }
    pagina = controles["pagina"]

    # Si la tabla actual es solo el intermedio de CONEVAL (sin ruteo aún)
    tiene_ruteo = {"primary_time_min", "secondary_time_min"}.issubset(tabla.columns)
    if not tiene_ruteo and pagina not in ("📋 Tabla de localidades", "🔍 Metodología y fuentes"):
        st.title(NOMBRE_PROYECTO)
        st.warning(
            "Mostrando datos intermedios de CONEVAL-ACC-001. Los indicadores de accesibilidad "
            "se habilitarán al ejecutar el pipeline (`make data`)."
        )
        if {"latitude", "longitude"}.issubset(tabla.columns):
            st.plotly_chart(
                mapas.mapa_localidades(
                    tabla,
                    columna="grado_accesibilidad" if "grado_accesibilidad" in tabla.columns else "latitude",
                    titulo="Localidades de Sonora y grado de accesibilidad",
                ),
                use_container_width=True,
            )
        return

    if pagina == "🗺️ Panorama":
        vista_panorama(tabla, controles, umbrales, nivel)
    elif pagina == "📊 Municipios":
        vista_municipios(tabla, controles, umbrales, nivel, geojson)
    elif pagina == "📍 Localidades prioritarias":
        vista_prioritarias(tabla, umbrales)
    elif pagina == "👥 Grupos vulnerables":
        vista_grupos(tabla, umbrales)
    elif pagina == "📋 Tabla de localidades":
        vista_tabla(tabla)
    elif pagina == "🏥 Simulación":
        vista_simulacion(tabla_estatal, umbrales)
    elif pagina == "🔍 Metodología y fuentes":
        vista_metodologia(tabla, cfg, manifiesto)

    pie_de_fuentes(tabla)


if __name__ == "__main__":
    main()
