# Ficha del modelo: tiempo de traslado por carretera

Archivo generado por `make entrenar`. No editar a mano.

## Qué hace

Predice cuántos minutos se tarda en automóvil, por carretera, de una localidad de Sonora a otro punto del estado,
sin consultar la API de Ruteo de INEGI (SAKBÉ). Lo usa la simulación "¿y si se abre un centro de salud aquí?"
del tablero, donde el destino es una localidad que todavía no tiene establecimiento. **No reemplaza al ruteo**: la
tabla final y sus cifras siguen saliendo de las rutas medidas por SAKBÉ.

## Resultado

**Se usa: `gradient_boosting`** (Gradient boosting (HistGradientBoostingRegressor) sobre el logaritmo del tiempo). En validación cruzada por municipio acierta el lado del
umbral en el 95.3% de las rutas, contra 92.6% de `linea_base`, con
un error medio de 9.4 min (4.5 min menos).

## Datos

- **Entrenamiento:** `data/processed/rutas_entrenamiento.parquet`, 29,921 rutas medidas por SAKBÉ entre localidades
  y sus establecimientos candidatos. Cumplen su contrato de calidad (`references/reglas_de_calidad.md`).
- **Huella de los datos:** `sha256:e8ce01f34e4e38d3a906aebfb8534db90442d5c1e49f92310c1ce38cd6005f1a`.
- **Etiqueta:** el tiempo de SAKBÉ, con el mínimo de 3 min de la tabla final.

## Variables

Solo las que también se conocen para un sitio hipotético:

- Geometría del par: distancia en línea recta, coordenadas de origen y destino y su diferencia.
- Nivel de atención del destino (centro de salud u hospital).
- Del origen y del destino: las categorías de aislamiento de CONEVAL (grado de accesibilidad, transporte público,
  tiempo al centro de servicios y distancia a carretera pavimentada) y el tamaño de la localidad (ITER).

## Cómo se evaluó

- **Validación cruzada agrupada por municipio de origen** (5 grupos): cada ruta se predice con un modelo
  que nunca vio su municipio, porque localidades vecinas comparten carreteras y casi las mismas rutas.
- **Línea base:** la fórmula calibrada del ruteo. Ojo: se calibró con estas mismas rutas, así que su evaluación
  le es favorable.
- **Métrica principal: acierto del lado del umbral** (60 min al centro de salud y 120 al hospital), que es lo
  que decide si una localidad tiene acceso comprometido. Se reporta también cerca del umbral (rutas a menos de la
  mitad del umbral de distancia de él), donde la decisión es más difícil.

### En total

| Conjunto | Modelo | Error medio (min) | Error relativo mediano | Acierto del umbral | Acierto cerca del umbral | Rutas |
|---|---|---:|---:|---:|---:|---:|
| Todas | linea_base | 13.9 | 26.0% | 92.6% | 78.4% | 29,921 |
| Todas | gradient_boosting | 9.4 | 17.9% | 95.3% | 82.8% | 29,921 |

### Por nivel de atención

| Nivel | Modelo | Error medio (min) | Error relativo mediano | Acierto del umbral | Acierto cerca del umbral | Rutas |
|---|---|---:|---:|---:|---:|---:|
| primer | linea_base | 11.5 | 31.3% | 92.5% | 76.2% | 15,329 |
| primer | gradient_boosting | 8.0 | 22.1% | 94.7% | 79.1% | 15,329 |
| segundo | linea_base | 16.4 | 21.6% | 92.8% | 80.3% | 14,592 |
| segundo | gradient_boosting | 10.9 | 14.8% | 95.8% | 85.8% | 14,592 |

### Por distancia en línea recta

| Tramo | Modelo | Error medio (min) | Error relativo mediano | Acierto del umbral | Acierto cerca del umbral | Rutas |
|---|---|---:|---:|---:|---:|---:|
| < 10 km | linea_base | 4.5 | 27.8% | 99.7% | 93.0% | 12,259 |
| < 10 km | gradient_boosting | 3.5 | 22.3% | 99.7% | 93.0% | 12,259 |
| 10–30 km | linea_base | 12.3 | 25.0% | 91.3% | 79.1% | 10,181 |
| 10–30 km | gradient_boosting | 8.6 | 16.3% | 93.5% | 79.1% | 10,181 |
| 30–60 km | linea_base | 25.9 | 24.7% | 88.1% | 79.7% | 4,564 |
| 30–60 km | gradient_boosting | 16.8 | 14.1% | 92.9% | 86.2% | 4,564 |
| > 60 km | linea_base | 40.3 | 24.5% | 74.3% | 73.6% | 2,917 |
| > 60 km | gradient_boosting | 25.6 | 14.6% | 86.2% | 82.0% | 2,917 |

## Limitaciones

- **SAKBÉ mide desde la red carretera**, no desde la localidad. El tramo entre una localidad alejada y la carretera
  no está en las etiquetas, así que el modelo tampoco lo predice.
- **Condiciones óptimas:** como SAKBÉ, sin tráfico, semáforos, clima ni paradas. El tiempo real puede ser mayor.
- **Solo Sonora**, y solo hacia puntos parecidos a los de entrenamiento (localidades con carretera cercana). Para
  un sitio muy apartado de la red, la predicción es menos confiable.
- **Red carretera de 2026** (consultas del 16 al 18 de octubre). Si la red cambia, hay que volver a rutear y entrenar.

## Monitoreo y reentrenamiento

Al entrenar se guarda `referencia.json`: la distribución de cada variable, hasta cuándo son las rutas y el
desempeño de esta tabla. En cada `make data` (o con `make monitorear`) se compara contra ella:

- **Deriva de los datos:** PSI de cada variable. 0.1 o más es advertencia; 0.2 o más, conviene reentrenar.
- **Desempeño con rutas nuevas:** solo con las rutas medidas después de entrenar. Si el acierto del umbral baja
  2 puntos o más, o el error medio sube 20 % o más, conviene reentrenar.

**Cuándo reentrenar (`make entrenar`):** cuando el monitor lo recomiende; cada vez que se vuelva a rutear; y,
como rutina, después de la actualización anual de la Red Nacional de Caminos (INEGI la publica el 15 de
diciembre).

## Versión

- Proyecto 0.2.0 · commit `e078a9b` (con cambios sin commit)
- MLflow: experimento `tiempo_traslado`, modelo `tiempo_traslado` versión 3, alias `campeon`
- Hiperparámetros: max_iter=400, learning_rate=0.05, random_state=0
- Entrenado el 2026-11-29 16:06

Créditos: las rutas de entrenamiento provienen de la API de Ruteo (SAKBÉ v3.1) del Instituto Nacional de
Estadística y Geografía (INEGI).
