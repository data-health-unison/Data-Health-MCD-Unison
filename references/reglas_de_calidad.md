# Reglas de calidad de datos

Archivo generado por `make docs-calidad` a partir de `src/health_data/calidad/contratos.py`. No editar a mano: si una regla cambia, se cambia el contrato y se regenera este archivo.

Cada tabla de `data/processed` tiene un contrato que el pipeline revisa antes de guardarla y en cada corrida:

- **Error:** el dato está mal. La tabla no se guarda (queda la versión anterior), los pasos que dependen de ella no corren y `make data` termina con código 1.
- **Advertencia:** conviene revisarlo, pero no invalida los datos. La tabla se guarda y la corrida termina con advertencias.

Todas las reglas de las columnas y de la tabla completa son errores. Las reglas propias dicen su severidad.

## Umbrales

Están en `config/fuentes_health.yaml` (`umbrales`).

| Umbral | Valor |
|---|---|
| `cobertura_sakbe_minima` | 0.95 |
| `cobertura_sakbe_aviso` | 0.99 |
| `tiempo_maximo_plausible_min` | 360 |

## `inegi-pop-001_localidades.parquet`

Localidades de Sonora del ITER 2020 (INEGI-POP-001).

### Columnas (26)

Solo estas columnas: una de más o una que falte es error. Qué significa cada una: [diccionario_inegi-pop-001.md](diccionario_inegi-pop-001.md).

| Columna | Qué debe cumplir |
|---|---|
| `cvegeo` | string[python], sin nulos, sin repetidos, clave de localidad de Sonora (26 y 7 dígitos) |
| `cve_ent` | string[python], sin nulos, uno de: 26 |
| `cve_mun` | string[python], sin nulos, 3 dígitos |
| `cve_loc` | string[python], sin nulos, 4 dígitos |
| `municipio` | string[python], sin nulos, no vacío |
| `localidad` | string[python], sin nulos, no vacío |
| `localidad_original` | string[python], sin nulos, no vacío |
| `latitud` | float64, sin nulos, latitud de Sonora (25.5 a 33.0) |
| `longitud` | float64, sin nulos, longitud de Sonora (−116.0 a −108.0) |
| `tamano_localidad` | Int64, sin nulos, código de tamaño de INEGI (1 a 14) |
| `disponibilidad` | string[python], sin nulos, uno de: COMPLETA \| CONFIDENCIAL \| NO DISPONIBLE |
| `vivienda_colectiva` | bool, sin nulos |
| `poblacion_total` | Int64, sin nulos, > 0 |
| `poblacion_60_y_mas` | Int64, ≥ 0 |
| `pct_60_y_mas` | float64, entre 0 y 100 |
| `poblacion_con_discapacidad` | Int64, ≥ 0 |
| `pct_con_discapacidad` | float64, entre 0 y 100 |
| `poblacion_sin_afiliacion` | Int64, ≥ 0 |
| `pct_sin_afiliacion` | float64, entre 0 y 100 |
| `poblacion_3_y_mas` | Int64, ≥ 0 |
| `poblacion_lengua_indigena` | Int64, ≥ 0 |
| `pct_lengua_indigena` | float64, entre 0 y 100 |
| `viviendas_habitadas` | Int64, sin nulos, ≥ 0 |
| `viviendas_con_caracteristicas` | Int64, ≥ 0 |
| `viviendas_sin_auto_ni_moto` | Int64, ≥ 0 |
| `pct_viviendas_sin_auto_ni_moto` | float64, entre 0 y 100 |

### Reglas entre columnas

- cvegeo es cve_ent + cve_mun + cve_loc
- poblacion_60_y_mas ≤ poblacion_total
- poblacion_con_discapacidad ≤ poblacion_total
- poblacion_sin_afiliacion ≤ poblacion_total
- poblacion_3_y_mas ≤ poblacion_total
- poblacion_lengua_indigena ≤ poblacion_3_y_mas
- viviendas_con_caracteristicas ≤ viviendas_habitadas
- viviendas_sin_auto_ni_moto ≤ viviendas_con_caracteristicas

### Reglas propias

| Regla | Severidad | Qué revisa |
|---|---|---|
| `poblacion_total_estatal` | error | La población de las localidades suma el total estatal que publica el propio ITER. |
| `nulos_solo_en_confidenciales` | error | Los conteos solo vienen vacíos en las localidades confidenciales o sin dato. |
| `filas_esperadas` | advertencia | La tabla tiene las 7,300 filas de ITER 2020. |

## `salud-001_establecimientos.parquet`

Establecimientos de salud fijos y en operación (SALUD-001).

### Columnas (30)

Solo estas columnas: una de más o una que falte es error. Qué significa cada una: [diccionario_salud-001.md](diccionario_salud-001.md).

| Columna | Qué debe cumplir |
|---|---|
| `clues` | string[python], sin nulos, sin repetidos, clave CLUES (5 letras y 6 dígitos) |
| `nombre_unidad` | string[python], sin nulos, no vacío |
| `nombre_comercial` | string[python], sin nulos |
| `clave_institucion` | string[python], sin nulos, 3 letras |
| `institucion` | object, sin nulos |
| `sector` | string[python], sin nulos, uno de: PUBLICO \| PRIVADO |
| `institucion_administradora` | object, sin nulos |
| `tipo_establecimiento` | object, sin nulos |
| `tipologia` | object, sin nulos |
| `nivel_atencion` | object, sin nulos, uno de: PRIMER NIVEL \| SEGUNDO NIVEL \| TERCER NIVEL \| NO APLICA |
| `estrato` | object, sin nulos, uno de: URBANO \| RURAL |
| `jurisdiccion` | object, sin nulos |
| `cvegeo` | object, sin nulos, clave de localidad de Sonora (26 y 7 dígitos) |
| `cve_ent` | object, sin nulos, uno de: 26 |
| `cve_mun` | object, sin nulos, 3 dígitos |
| `cve_loc` | object, sin nulos, 4 dígitos |
| `municipio` | string[python], sin nulos |
| `localidad` | string[python], sin nulos |
| `vialidad` | string[python] |
| `numero_exterior` | string[python] |
| `asentamiento` | string[python] |
| `codigo_postal` | string[python], 5 dígitos |
| `fecha_inicio_operacion` | datetime64[ns] |
| `latitud` | float64, latitud de Sonora (25.5 a 33.0) |
| `longitud` | float64, longitud de Sonora (−116.0 a −108.0) |
| `fuente_coordenada` | string[python], sin nulos, uno de: CLUES \| VERIFICADA \| INVALIDA |
| `latitud_original` | float64 |
| `longitud_original` | float64 |
| `observaciones` | string[python] |
| `comentarios_validacion` | string[python] |

### Reglas entre columnas

- cvegeo es cve_ent + cve_mun + cve_loc

### Reglas propias

| Regla | Severidad | Qué revisa |
|---|---|---|
| `destinos_de_ambos_niveles` | error | Hay centros de salud y hospitales: sin alguno, el ruteo no tendría destinos. |
| `coordenadas_invalidas` | advertencia | Los establecimientos sin coordenada válida no entran al ruteo. |

## `coneval-acc-001_localidades.parquet`

Grado de accesibilidad a carretera pavimentada 2020 (CONEVAL-ACC-001).

### Columnas (10)

Solo estas columnas: una de más o una que falte es error. Qué significa cada una: [diccionario_coneval-acc-001.md](diccionario_coneval-acc-001.md).

| Columna | Qué debe cumplir |
|---|---|
| `cvegeo` | string[python], sin nulos, sin repetidos, clave de localidad de Sonora (26 y 7 dígitos) |
| `cve_ent` | string[python], sin nulos, uno de: 26 |
| `cve_mun` | string[python], sin nulos, 3 dígitos |
| `cve_loc` | string[python], sin nulos, 4 dígitos |
| `municipio` | string[python], sin nulos, no vacío |
| `localidad` | string[python], sin nulos, no vacío |
| `grado_accesibilidad` | category, sin nulos, uno de: MUY ALTO \| ALTO \| MEDIO \| BAJO \| MUY BAJO |
| `transporte_publico` | category, sin nulos, uno de: 2,500 HAB. O MAS, CABECERA O MENOS DE 20 MIN \| 20 MIN A 1 H \| MAS DE 1 H A 1.5 H \| MAS DE 1.5 H A 2 H, O NO ESPECIFICADA \| SIN TRANSPORTE PUBLICO O MAS DE 2 H |
| `tiempo_centro_servicios` | category, sin nulos, uno de: MENOS DE 1 HR. \| 1 A 2 HRS. \| 2 A 3 HRS. \| 3 A 4 HRS. \| MAS DE 4 HRS. |
| `distancia_carretera` | category, sin nulos, uno de: <= 1,000 \| > 1,000 Y < 2,000 \| >= 2,000 |

### Reglas entre columnas

- cvegeo es cve_ent + cve_mun + cve_loc

### Reglas propias

| Regla | Severidad | Qué revisa |
|---|---|---|
| `filas_esperadas` | advertencia | La tabla tiene las 7,300 filas de CONEVAL 2020. |

## `inegi-geo-001_municipios.parquet`

Municipios de Sonora del Marco Geoestadístico (INEGI-GEO-001).

### Columnas (6)

Solo estas columnas: una de más o una que falte es error. Qué significa cada una: [diccionario_inegi-geo-001.md](diccionario_inegi-geo-001.md).

| Columna | Qué debe cumplir |
|---|---|
| `cvegeo` | string[python], sin nulos, sin repetidos, clave de municipio de Sonora (26 y 3 dígitos) |
| `cve_ent` | string[python], sin nulos, uno de: 26 |
| `cve_mun` | string[python], sin nulos, sin repetidos, 3 dígitos |
| `municipio` | string[python], sin nulos, no vacío |
| `area_km2` | float64, sin nulos, > 0 |
| `geometry` | cualquier tipo, sin nulos |

### Reglas propias

| Regla | Severidad | Qué revisa |
|---|---|---|
| `filas_esperadas` | error | La tabla tiene las 72 filas de los 72 municipios de Sonora. |
| `geometrias` | error | Toda fila tiene geometría de tipo Polygon o MultiPolygon, en el sistema de coordenadas del Marco Geoestadístico (EPSG:6372). |
| `geometrias_validas` | advertencia | Las geometrías son válidas: sin autointersecciones ni otros defectos. |

## `inegi-geo-001_localidades_amanzanadas.parquet`

Localidades amanzanadas (polígonos) del Marco Geoestadístico.

### Columnas (9)

Solo estas columnas: una de más o una que falte es error. Qué significa cada una: [diccionario_inegi-geo-001.md](diccionario_inegi-geo-001.md).

| Columna | Qué debe cumplir |
|---|---|
| `cvegeo` | string[python], sin nulos, sin repetidos, clave de localidad de Sonora (26 y 7 dígitos) |
| `cve_ent` | string[python], sin nulos, uno de: 26 |
| `cve_mun` | string[python], sin nulos, 3 dígitos |
| `cve_loc` | string[python], sin nulos, 4 dígitos |
| `municipio` | string[python], sin nulos, no vacío |
| `localidad` | string[python], sin nulos, no vacío |
| `ambito` | string[python], sin nulos, uno de: URBANA \| RURAL |
| `area_km2` | float64, sin nulos, > 0 |
| `geometry` | cualquier tipo, sin nulos |

### Reglas entre columnas

- cvegeo es cve_ent + cve_mun + cve_loc

### Reglas propias

| Regla | Severidad | Qué revisa |
|---|---|---|
| `geometrias` | error | Toda fila tiene geometría de tipo Polygon o MultiPolygon, en el sistema de coordenadas del Marco Geoestadístico (EPSG:6372). |
| `geometrias_validas` | advertencia | Las geometrías son válidas: sin autointersecciones ni otros defectos. |

## `inegi-geo-001_localidades_puntuales.parquet`

Localidades rurales (puntos) del Marco Geoestadístico.

### Columnas (10)

Solo estas columnas: una de más o una que falte es error. Qué significa cada una: [diccionario_inegi-geo-001.md](diccionario_inegi-geo-001.md).

| Columna | Qué debe cumplir |
|---|---|
| `cvegeo` | string[python], sin nulos, sin repetidos, clave de localidad de Sonora (26 y 7 dígitos) |
| `cve_ent` | string[python], sin nulos, uno de: 26 |
| `cve_mun` | string[python], sin nulos, 3 dígitos |
| `cve_loc` | string[python], sin nulos, 4 dígitos |
| `cve_ageb` | string[python], sin nulos, 4 caracteres |
| `municipio` | string[python], sin nulos, no vacío |
| `localidad` | string[python], sin nulos, no vacío |
| `plano` | string[python], sin nulos, uno de: SI \| NO \| CROQUIS |
| `en_amanzanadas` | bool, sin nulos |
| `geometry` | cualquier tipo, sin nulos |

### Reglas entre columnas

- cvegeo es cve_ent + cve_mun + cve_loc

### Reglas propias

| Regla | Severidad | Qué revisa |
|---|---|---|
| `geometrias` | error | Toda fila tiene geometría de tipo Point, en el sistema de coordenadas del Marco Geoestadístico (EPSG:6372). |

## `accesibilidad_localidades.parquet`

Accesibilidad a servicios de salud por localidad (tabla final).

### Columnas (34)

Solo estas columnas: una de más o una que falte es error. Qué significa cada una: [diccionario_accesibilidad_localidades.md](diccionario_accesibilidad_localidades.md).

| Columna | Qué debe cumplir |
|---|---|
| `locality_id` | string[python], sin nulos, sin repetidos, clave de localidad de Sonora (26 y 7 dígitos) |
| `locality_name` | string[python], sin nulos, no vacío |
| `municipality_name` | string[python], sin nulos, no vacío |
| `population` | int64, sin nulos, > 0 |
| `latitude` | float64, sin nulos, latitud de Sonora (25.5 a 33.0) |
| `longitude` | float64, sin nulos, longitud de Sonora (−116.0 a −108.0) |
| `nearest_primary_clues` | object, sin nulos, clave CLUES (5 letras y 6 dígitos) |
| `primary_distance_km` | float64, sin nulos, ≥ 0 |
| `primary_time_min` | float64, sin nulos, > 0 |
| `primary_method` | object, sin nulos, uno de: sakbe \| coneval \| estimado |
| `nearest_secondary_clues` | object, sin nulos, clave CLUES (5 letras y 6 dígitos) |
| `secondary_distance_km` | float64, sin nulos, ≥ 0 |
| `secondary_time_min` | float64, sin nulos, > 0 |
| `secondary_method` | object, sin nulos, uno de: sakbe \| coneval \| estimado |
| `routing_status` | object, sin nulos, uno de: ok \| parcial \| sin_ruta \| estimado |
| `routing_consulted_at` | object, sin nulos |
| `disponibilidad` | object, sin nulos, uno de: COMPLETA \| CONFIDENCIAL \| NO DISPONIBLE |
| `poblacion_60_y_mas` | float64, ≥ 0 |
| `pct_60_y_mas` | float64, entre 0 y 100 |
| `poblacion_con_discapacidad` | float64, ≥ 0 |
| `pct_con_discapacidad` | float64, entre 0 y 100 |
| `poblacion_sin_afiliacion` | float64, ≥ 0 |
| `pct_sin_afiliacion` | float64, entre 0 y 100 |
| `poblacion_lengua_indigena` | float64, ≥ 0 |
| `pct_lengua_indigena` | float64, entre 0 y 100 |
| `viviendas_habitadas` | int64, sin nulos, ≥ 0 |
| `viviendas_sin_auto_ni_moto` | float64, ≥ 0 |
| `pct_viviendas_sin_auto_ni_moto` | float64, entre 0 y 100 |
| `grado_accesibilidad` | category, uno de: MUY ALTO \| ALTO \| MEDIO \| BAJO \| MUY BAJO |
| `transporte_publico` | category, uno de: 2,500 HAB. O MAS, CABECERA O MENOS DE 20 MIN \| 20 MIN A 1 H \| MAS DE 1 H A 1.5 H \| MAS DE 1.5 H A 2 H, O NO ESPECIFICADA \| SIN TRANSPORTE PUBLICO O MAS DE 2 H |
| `tiempo_centro_servicios` | category, uno de: MENOS DE 1 HR. \| 1 A 2 HRS. \| 2 A 3 HRS. \| 3 A 4 HRS. \| MAS DE 4 HRS. |
| `distancia_carretera` | category, uno de: <= 1,000 \| > 1,000 Y < 2,000 \| >= 2,000 |
| `pct_sin_auto` | float64, entre 0 y 100 |
| `poblacion_discapacidad` | float64, ≥ 0 |

### Reglas entre columnas

- poblacion_60_y_mas ≤ population

### Reglas propias

| Regla | Severidad | Qué revisa |
|---|---|---|
| `localidades_completas` | error | Las localidades de la tabla final son las de ITER menos las excluidas, ni una más ni una menos. |
| `poblacion_igual_a_iter` | error | La población de cada localidad es la de ITER. |
| `destinos_validos` | error | Cada destino existe en CLUES y es del nivel que le toca (según niveles.py). |
| `cobertura_ruteo_sakbe` | error o advertencia | Casi todas las localidades tienen los dos niveles medidos con SAKBÉ: advertencia debajo de `cobertura_sakbe_aviso` y error debajo de `cobertura_sakbe_minima`. |
| `tiempos_plausibles` | advertencia | Ningún tiempo de traslado pasa de `tiempo_maximo_plausible_min`; si pasa, conviene revisar que sea real. |
| `hospital_mas_cerca_que_centro_de_salud` | advertencia | El hospital más cercano no queda más cerca que el centro de salud más cercano (el cálculo lo evita). |
| `localidades_sin_consultar` | advertencia | Todas las localidades se consultaron en SAKBÉ (ninguna queda como `estimado`). |

## `rutas_entrenamiento.parquet`

Rutas SAKBÉ medidas entre localidades y establecimientos, para entrenar el modelo de tiempo de traslado.

### Columnas (13)

Solo estas columnas: una de más o una que falte es error. Qué significa cada una: [diccionario_rutas_entrenamiento.md](diccionario_rutas_entrenamiento.md).

| Columna | Qué debe cumplir |
|---|---|
| `cvegeo` | string[python], sin nulos, clave de localidad de Sonora (26 y 7 dígitos) |
| `cve_mun` | string[python], sin nulos, 3 dígitos |
| `nivel` | string[python], sin nulos, uno de: primer \| segundo |
| `clues` | string[python], sin nulos, clave CLUES (5 letras y 6 dígitos) |
| `rango_candidato` | int64, sin nulos, entre 1 y 5 |
| `latitud_origen` | float64, sin nulos, latitud de Sonora (25.5 a 33.0) |
| `longitud_origen` | float64, sin nulos, longitud de Sonora (−116.0 a −108.0) |
| `latitud_destino` | float64, sin nulos, latitud de Sonora (25.5 a 33.0) |
| `longitud_destino` | float64, sin nulos, longitud de Sonora (−116.0 a −108.0) |
| `distancia_recta_km` | float64, sin nulos, ≥ 0 |
| `distancia_km` | float64, sin nulos, ≥ 0 |
| `tiempo_min` | float64, sin nulos, > 0 |
| `consultado_en` | string[python], sin nulos, no vacío |

### Reglas entre columnas

- cve_mun es la del cvegeo
- una sola ruta por localidad, nivel y destino

### Reglas propias

| Regla | Severidad | Qué revisa |
|---|---|---|
| `origenes_en_iter` | error | Cada ruta sale de una localidad de ITER que no está excluida. |
| `destinos_del_nivel` | error | Cada destino existe en CLUES y cuenta como establecimiento de su nivel (según niveles.py). |
| `velocidad_plausible` | advertencia | La velocidad implícita de cada ruta (distancia entre tiempo) está entre 15 y 110 km/h. |
| `carretera_no_mas_corta_que_recta` | advertencia | La distancia por carretera no es mucho menor que la distancia en línea recta (más de 10 % y 1 km). |

## `simulacion_ubicaciones.parquet`

Ranking de ubicaciones para abrir un centro de salud o un hospital (simulación con el modelo de tiempo de traslado).

### Columnas (15)

Solo estas columnas: una de más o una que falte es error. Qué significa cada una: [diccionario_simulacion_ubicaciones.md](diccionario_simulacion_ubicaciones.md).

| Columna | Qué debe cumplir |
|---|---|
| `nivel` | string[python], sin nulos, uno de: primer \| segundo |
| `cvegeo` | string[python], sin nulos, clave de localidad de Sonora (26 y 7 dígitos) |
| `localidad` | string[python], sin nulos, no vacío |
| `municipio` | string[python], sin nulos, no vacío |
| `poblacion` | int64, sin nulos, > 0 |
| `latitud` | float64, sin nulos, latitud de Sonora (25.5 a 33.0) |
| `longitud` | float64, sin nulos, longitud de Sonora (−116.0 a −108.0) |
| `personas_beneficiadas` | int64, sin nulos, > 0 |
| `localidades_beneficiadas` | int64, sin nulos, > 0 |
| `poblacion_60_y_mas_beneficiada` | int64, sin nulos, ≥ 0 |
| `poblacion_con_discapacidad_beneficiada` | int64, sin nulos, ≥ 0 |
| `poblacion_sin_afiliacion_beneficiada` | int64, sin nulos, ≥ 0 |
| `poblacion_lengua_indigena_beneficiada` | int64, sin nulos, ≥ 0 |
| `poblacion_sin_auto_estimada_beneficiada` | int64, sin nulos, ≥ 0 |
| `rango` | int64, sin nulos, > 0 |

### Reglas entre columnas

- una sola fila por nivel y localidad
- el rango va de 1 en 1 dentro de cada nivel
- a mejor rango, más personas beneficiadas
- poblacion_60_y_mas_beneficiada ≤ personas_beneficiadas
- poblacion_con_discapacidad_beneficiada ≤ personas_beneficiadas
- poblacion_sin_afiliacion_beneficiada ≤ personas_beneficiadas
- poblacion_lengua_indigena_beneficiada ≤ personas_beneficiadas
- poblacion_sin_auto_estimada_beneficiada ≤ personas_beneficiadas

### Reglas propias

| Regla | Severidad | Qué revisa |
|---|---|---|
| `ubicaciones_en_la_tabla_final` | error | Cada ubicación candidata es una localidad de la tabla final, con su misma población. |
| `beneficio_posible` | error | Ninguna ubicación beneficia a más personas de las que hoy tienen acceso comprometido. |
