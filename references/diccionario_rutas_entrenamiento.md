# Diccionario: rutas de entrenamiento

- Archivo: `data/processed/rutas_entrenamiento.parquet`.
- Lo genera: `src/health_data/processing/rutas_entrenamiento.py`, como paso del pipeline después del ruteo.
- Para qué: es la tabla de ejemplos etiquetados del modelo de tiempo de traslado. Cada fila es una ruta por
  carretera medida con la API de Ruteo de INEGI (SAKBÉ) entre una localidad y uno de sus establecimientos de
  salud candidatos, con su tiempo real.
- Reglas de calidad: [reglas_de_calidad.md](reglas_de_calidad.md#rutas_entrenamientoparquet).

## De dónde sale

El ruteo mide, por localidad y nivel de atención, la ruta hacia sus establecimientos candidatos: los 2 más cercanos
en línea recta y, si SAKBÉ no ubica a alguno o no da ruta hacia él, hasta 3 de respaldo. Para la tabla final se queda
con la más rápida. Esta tabla recorre los mismos candidatos **solo con el caché de SAKBÉ** (no gasta cuota) y guarda
**todas** las rutas medidas.

Quedan fuera:

- Los candidatos que el ruteo no llegó a consultar (ya tenía sus 2 rutas) y los que SAKBÉ no pudo ubicar en su red.
- Los **trayectos locales**: cuando la localidad y el establecimiento quedan sobre el mismo tramo carretero, SAKBÉ
  no calcula la ruta y el ruteo usa una fórmula (línea recta a 35 km/h). No es una medición, así que no sirve para
  entrenar.

Con el caché del 16 al 18 de octubre de 2026: 29,921 rutas (15,329 a centros de salud y 14,592 a hospitales) de
7,241 localidades.

## Columnas

| Columna | Tipo | Descripción | Valores posibles | Origen |
|---|---|---|---|---|
| cvegeo | texto | Clave geoestadística de la localidad de origen | 26 y 7 dígitos | ITER (`inegi-pop-001_localidades`) |
| cve_mun | texto | Clave del municipio de la localidad de origen; sirve para agrupar la validación cruzada | 3 dígitos | ITER |
| nivel | texto | Nivel de atención del destino, según `src/health_data/niveles.py` | `primer` (centro de salud), `segundo` (hospital) | Ruteo |
| clues | texto | Clave del establecimiento de destino | 5 letras y 6 dígitos | CLUES (`salud-001_establecimientos`) |
| rango_candidato | entero | Lugar del destino entre los más cercanos en línea recta a la localidad, en su nivel | 1 (el más cercano) a 5 | Ruteo |
| latitud_origen | decimal | Latitud de la localidad | Grados decimales, en Sonora | ITER |
| longitud_origen | decimal | Longitud de la localidad | Grados decimales, en Sonora | ITER |
| latitud_destino | decimal | Latitud del establecimiento | Grados decimales, en Sonora | CLUES (o la verificada a mano) |
| longitud_destino | decimal | Longitud del establecimiento | Grados decimales, en Sonora | CLUES (o la verificada a mano) |
| distancia_recta_km | decimal | Distancia en línea recta entre la localidad y el establecimiento | km, ≥ 0 | Calculada (haversine) |
| distancia_km | decimal | Distancia por carretera de la ruta | km, ≥ 0 | SAKBÉ |
| tiempo_min | decimal | Tiempo de traslado de la ruta: **la etiqueta del modelo** | min, > 0 | SAKBÉ |
| consultado_en | texto | Fecha y hora en que se consultó la ruta | ISO 8601 | Caché de SAKBÉ |

## Cuidados al usarla

- **SAKBÉ mide desde la red carretera, no desde la localidad.** Origen y destino se ubican primero en el punto de
  la red más cercano. En localidades lejos de una carretera, el tramo entre la localidad y la red no está en el
  tiempo. Por eso unas pocas rutas son más cortas por carretera que en línea recta (regla
  `carretera_no_mas_corta_que_recta`).
- **Tiempos en condiciones óptimas**, como todos los de SAKBÉ: sin tráfico, semáforos, clima ni paradas (ver
  `references/condiciones_sakbe.md`).
- **Localidades cercanas comparten rutas.** Las que caen sobre el mismo tramo carretero usan la misma respuesta de
  SAKBÉ. Por eso la validación cruzada del modelo agrupa por municipio: así no se califica con vecinas casi iguales
  a las que vio.
- **Un mismo par puede aparecer en los dos niveles** cuando el establecimiento cuenta como centro de salud y como
  hospital (por ejemplo, la consulta externa de un hospital). Ocurre en 143 pares.
