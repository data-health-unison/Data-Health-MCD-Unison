# Diccionario: ranking de ubicaciones de la simulación

- Archivo: `data/processed/simulacion_ubicaciones.parquet`.
- Lo genera: `src/health_data/simulacion.py`, como paso del pipeline, con el modelo de `models/tiempo_traslado/`.
- Para qué: responde "¿dónde convendría abrir un centro de salud o un hospital?". Para cada localidad candidata dice
  cuántas personas dejarían de tener acceso comprometido si ahí se abriera uno. El tablero lo muestra en la vista
  *Simulación*.
- Reglas de calidad: [reglas_de_calidad.md](reglas_de_calidad.md#simulacion_ubicacionesparquet).

## Cómo se calcula

1. **Candidatas:** las localidades de la tabla final con al menos `poblacion_min_localidad` habitantes (100, en
   `config/fuentes_health.yaml`). Un establecimiento se abre donde vive gente.
2. Para cada candidata y cada nivel, el modelo de tiempo de traslado predice cuánto tardaría en llegar ahí cada
   localidad con acceso comprometido que está a menos de 150 km en línea recta (la distancia hasta donde el modelo
   tiene ejemplos de entrenamiento).
3. Una localidad **deja de tener acceso comprometido** si con el sitio nuevo su tiempo a ese nivel queda dentro del
   umbral (60 min al centro de salud, 120 al hospital) y su tiempo al otro nivel ya lo estaba. Por eso un centro de
   salud no ayuda a quien lo que le falta es el hospital.
4. Las candidatas se ordenan por personas beneficiadas. Solo quedan las que benefician a alguien.

Con la v0.2.0: 464 ubicaciones con beneficio para un hospital (la mejor, Ónavas: 7,509 personas en 92 localidades) y
152 para un centro de salud (la mejor beneficia a 326 personas). El problema de acceso en Sonora está en el
hospital, no en el centro de salud.

## Columnas

| Columna | Tipo | Descripción | Valores posibles | Origen |
|---|---|---|---|---|
| nivel | texto | Qué se abriría | `primer` (centro de salud), `segundo` (hospital) | Simulación |
| cvegeo | texto | Clave de la localidad candidata | 26 y 7 dígitos | Tabla final |
| localidad | texto | Nombre de la localidad candidata | | Tabla final |
| municipio | texto | Municipio de la localidad candidata | | Tabla final |
| poblacion | entero | Habitantes de la localidad candidata | ≥ 100 | Tabla final (ITER) |
| latitud | decimal | Latitud de la localidad candidata | Grados decimales, en Sonora | Tabla final |
| longitud | decimal | Longitud de la localidad candidata | Grados decimales, en Sonora | Tabla final |
| personas_beneficiadas | entero | Personas que dejarían de tener acceso comprometido | > 0 | Simulación |
| localidades_beneficiadas | entero | Localidades que dejarían de tener acceso comprometido | > 0 | Simulación |
| poblacion_60_y_mas_beneficiada | entero | De las personas beneficiadas, las de 60 años y más | ≥ 0 | Simulación (ITER) |
| poblacion_con_discapacidad_beneficiada | entero | De las personas beneficiadas, las que tienen discapacidad | ≥ 0 | Simulación (ITER) |
| poblacion_sin_afiliacion_beneficiada | entero | De las personas beneficiadas, las que no tienen afiliación a servicios de salud | ≥ 0 | Simulación (ITER) |
| poblacion_lengua_indigena_beneficiada | entero | De las personas beneficiadas, las hablantes de lengua indígena | ≥ 0 | Simulación (ITER) |
| poblacion_sin_auto_estimada_beneficiada | entero | De las personas beneficiadas, las que viven sin automóvil ni motocicleta (estimado) | ≥ 0 | Simulación (ITER) |
| rango | entero | Lugar de la candidata en su nivel | 1 (la que más beneficia) en adelante | Simulación |

## Cuidados al usarla

- **Una ubicación a la vez.** Los beneficios de dos ubicaciones no se suman: pueden beneficiar a las mismas
  localidades. Por ejemplo, varias candidatas vecinas de Hermosillo benefician casi a las mismas 320 personas.
- **Es una estimación del modelo**, que se equivoca en promedio unos 9 min (ver `models/tiempo_traslado/FICHA.md`).
  En las localidades cerca del umbral, el resultado podría ser otro.
- **Tiempos en condiciones óptimas**, como los de SAKBÉ: sin tráfico, semáforos, clima ni paradas.
- **No considera** costo, demanda, personal ni capacidad: dice dónde se acortaría más la distancia, no dónde
  conviene construir.
- Los grupos vulnerables solo se cuentan en las localidades con datos de ITER; en las confidenciales vienen vacíos y
  cuentan como 0.
