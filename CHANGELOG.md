# Cambios

Cambios de cada versión del proyecto. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/)
y la numeración, el [versionado semántico](https://semver.org/lang/es/) adaptado a un proyecto de datos: qué
significa cada número y cómo se publica una versión está en [CONTRIBUTING.md](CONTRIBUTING.md#versiones).

Cada pull request agrega su línea en **Sin publicar**, en el apartado que le toca: *Agregado*, *Cambiado*,
*Corregido* o *Eliminado*. Si el cambio mueve las cifras, la línea dice cuánto.

## [Sin publicar]

### Cambiado

- `docs/mlops.md` describe el estado de la versión 1.1.0: manifiesto y reporte de calidad de la 1.1.0, tags,
  PRs y paquetes del tablero hasta el #64, y el PR #63 como evidencia del versionado de los crudos. No cambia
  código, datos ni cifras.

## [1.1.0] - 2026-12-04

Implementa la etapa 2 de MLOps (obtención y versionado de datos): los cuatro crudos quedan versionados con DVC,
con su puntero en git y los archivos en el almacén del equipo. Los punteros fijan los mismos crudos de la 1.0.1,
así que no cambian datos ni cifras. El manifiesto de esta versión está en `reports/manifiestos/v1.1.0.json` y su
reporte de calidad en `reports/calidad/v1.1.0.md`.

### Agregado

- Versionado de los crudos con DVC (etapa 2 de MLOps, que pasa a *Implementada*). Cada crudo tiene un puntero en
  git (`data/raw/*.dvc`) con su huella, y los archivos viven en el almacén del equipo, que cada quien configura en
  su máquina. Comandos nuevos: `make install-datos`, `configurar-almacen`, `versionar-crudos`, `subir-crudos` y
  `bajar-crudos`. DVC va aparte, en `requirements-datos.txt`: la imagen de Docker y la reproducción desde cero no
  cambian. Los punteros fijan los mismos crudos de la 1.0.1; no cambian datos ni cifras.
- Pruebas del versionado: cada crudo vigente del catálogo tiene su puntero, los crudos locales son los de los
  punteros y no se versiona un crudo cuya huella no sea la registrada.

### Cambiado

- `docs/mlops.md` describe el estado de la versión 1.0.1: manifiesto y reporte de calidad de la 1.0.1, tags y PRs
  hasta el #60, la prueba de reproducción en Windows (issue #46) y las pruebas que muestran que el monitor detecta
  la deriva. No cambia código, datos ni cifras.
- La sección "Flujo de datos" del README es ahora un diagrama del flujo completo, de las fuentes al tablero, con
  la etapa de MLOps de cada paso (`docs/figuras/flujo.png`, editable en `flujo.html`).
- El README reconoce el apoyo de Claude Code (Anthropic) en el código y la documentación.

## [1.0.1] - 2026-11-30

Corrige los hallazgos de la prueba de reproducción en Windows 11 (issue #46), que se hizo sobre la 1.0.0 y dio
las mismas cifras. Ninguna corrección cambia datos ni cifras. El manifiesto de esta versión está en
`reports/manifiestos/v1.0.1.json` y su reporte de calidad en `reports/calidad/v1.0.1.md`.

### Corregido

- Un clon en Windows ya no aparece con cambios sin commit. Git para Windows convertía los saltos de línea a CRLF,
  el git del contenedor veía 114 archivos modificados y el manifiesto avisaba que el resultado no se podía
  reproducir solo con el commit. El nuevo `.gitattributes` fija LF en todas las plataformas.
- El ruteo y las rutas de entrenamiento informan su avance también cuando leen solo del caché. En Windows con
  Docker esos pasos tardan minutos y parecían congelados.
- El README dice cuánto tarda la ruta corta: unos 3 minutos en una Mac y unos 10 en Windows 11, más la primera
  construcción de la imagen.
- Cada advertencia de calidad se muestra una vez durante la corrida, más el resumen final. Antes salía hasta tres
  veces, porque una tabla se valida al guardarse, al revisar las salidas del paso y cuando otro paso la lee.

## [1.0.0] - 2026-11-30

Entrega final del proyecto. La metodología queda cerrada: a partir de aquí, un cambio que haga las cifras no
comparables sube el primer número. Esta versión documenta el ciclo de vida de MLOps, publica el tablero en línea,
cita las fuentes de los umbrales y corrige la descarga con `--forzar`. Las cifras de la tabla final no cambian
respecto de la 0.3.0. El manifiesto de esta versión está en `reports/manifiestos/v1.0.0.json` y su reporte de
calidad en `reports/calidad/v1.0.0.md`.

### Agregado

- Dirección del tablero en línea en el README:
  <https://acceso-salud-sonora-unison-7ssp7xwuer3c8kitpxuacf.streamlit.app>. Muestra los datos de la última versión
  publicada, bajados del Release.
- Documento del ciclo de vida de MLOps (`docs/mlops.md`): el estado de cada etapa con sus evidencias en código,
  resultados versionados, corridas del CI y PRs. No cambia código, datos ni cifras.
- Fuentes de los umbrales de acceso comprometido, en el README ("Por qué esos umbrales"), en la metodología del
  tablero y en `config/fuentes_health.yaml`. Los 120 min al hospital coinciden con el estándar de 2 horas de la
  Lancet Commission on Global Surgery, y los 60 min al centro de salud son el corte más usado en la literatura,
  sin norma oficial mexicana. Los umbrales no cambian ni las cifras tampoco.
- En el README, dos precisiones: en México se ha usado un corte más estricto, de 30 min al primer nivel
  (Salgado-Salgado et al., 2026), y en "Alcance y limitaciones", cuántas localidades tienen como hospital más
  cercano uno privado: 2,419 (1.05 millones de habitantes), y entre las de acceso comprometido, 389 con 11,330
  personas. No cambia código, datos ni cifras.

### Corregido

- Volver a descargar una fuente con `--forzar` (`python -m health_data.ingestion.descarga` o
  `python -m health_data.pipeline`) ya no pierde el crudo bueno: lo descargado se valida antes de sustituirlo, y si
  la red falla o el servidor entrega una página de error, el crudo anterior se conserva. Antes se borraba.

## [0.3.0] - 2026-11-29

El proyecto agrega su modelo de machine learning y lo lleva a producción. El modelo estima el tiempo de traslado
por carretera, se registra en MLflow y tiene monitoreo con su política de reentrenamiento. Con él, el tablero
simula dónde convendría abrir un centro de salud o un hospital. El tablero, a su vez, queda listo para Streamlit
Community Cloud con los datos publicados en el Release. Las cifras de la tabla final no cambian respecto de la
0.2.0. El manifiesto de esta versión está en `reports/manifiestos/v0.3.0.json` y su reporte de calidad en
`reports/calidad/v0.3.0.md`.

### Agregado

- Monitoreo del modelo de tiempo de traslado (`src/health_data/modelo/monitoreo.py`, `make monitorear` y paso del
  pipeline). Compara contra la referencia que se guarda al entrenar: la deriva de cada variable (PSI) y el desempeño
  con las rutas medidas después de entrenar. Sus avisos llegan al manifiesto y al reporte de calidad, con la
  recomendación de reentrenar cuando hace falta. La ficha del modelo incluye la política de reentrenamiento.
- Despliegue del tablero en Streamlit Community Cloud. `make paquete-tablero` empaca los datos que lee el tablero
  (2 MB) para adjuntarlos al Release; en la nube, con `HEALTH_DATA_DATOS_PUBLICADOS=1`, el tablero baja el paquete de
  la versión, verifica su huella y lo extrae sin rutas peligrosas. Se registra en `catalog/paquetes_tablero.csv`.
- Logotipos oficiales de INEGI y de la API de Ruteo en el tablero (`assets/`, con su origen en `assets/LOGOS.md`) y
  `references/condiciones_sakbe.md` con las condiciones de uso y las aclaraciones del INEGI, qué significan para el
  proyecto y el texto de crédito, como piden esas condiciones.
- Simulación "¿y si se abre un centro de salud aquí?" (`src/health_data/simulacion.py` y la vista 🏥 Simulación del
  tablero). Con el modelo de tiempo de traslado estima quién dejaría de tener acceso comprometido si se abriera un
  centro de salud o un hospital en una localidad, e incluye el ranking de las 10 mejores ubicaciones por nivel
  (`data/processed/simulacion_ubicaciones.parquet`, con contrato y diccionario). La mejor para un hospital, Ónavas,
  beneficia a 7,509 personas. No cambia la tabla final.
- Modelo de tiempo de traslado por carretera (`src/health_data/modelo/`, `make entrenar`). Es un gradient boosting
  evaluado con validación cruzada por municipio contra la fórmula calibrada: acierta el lado del umbral en el 95.3 %
  de las rutas (la fórmula, 92.6 %) con 9.4 min de error medio (13.9). Cada entrenamiento se registra en MLflow, y
  el ganador se exporta a `models/tiempo_traslado/` con su ficha. No cambia la tabla final.
- Tabla de entrenamiento del modelo de tiempo de traslado (`data/processed/rutas_entrenamiento.parquet`): las
  29,921 rutas que SAKBÉ midió entre localidades y sus establecimientos candidatos, reconstruidas solo con el caché.
  Tiene su contrato de calidad, su diccionario y su paso en el pipeline, después del ruteo.

### Cambiado

- El diccionario de la tabla final explica las 8 localidades a más de 6 horas: las 5 de la sierra de Sahuaripa son
  reales y las 3 de Pitiquito, probablemente un error de la ruta de SAKBÉ que se deja sin corregir. La advertencia
  `tiempos_plausibles` del reporte de calidad remite a esa explicación. Las cifras no cambian.

### Corregido

- `app.py` agrega `src/` a la ruta de importación: sin `PYTHONPATH` (como en Streamlit Cloud), `import health_data`
  fallaba al arrancar.

## [0.2.0] - 2026-11-29

El proyecto se vuelve reproducible y verificable por terceros: cualquiera puede clonarlo, construir la imagen y
obtener las mismas cifras sin tokens, y cada corrida deja constancia de con qué código, qué datos y con qué calidad
se generó. Las cifras no cambian respecto de la 0.1.0: con los contratos activos, las tablas regeneradas son
idénticas. El manifiesto de esta versión está en `reports/manifiestos/v0.2.0.json` y su reporte de calidad en
`reports/calidad/v0.2.0.md`.

### Agregado

- Ruta corta para reproducir el proyecto desde cero con Docker y sin tokens (README):
  `docker compose run --rm app python -m health_data.reproducir` baja el caché de SAKBÉ publicado, verifica su
  huella, descarga las fuentes públicas y corre el pipeline. También `make reproducir`.
- `make restaurar-sakbe` sin `ARCHIVO` baja el último respaldo publicado; `catalog/respaldos.csv` tiene la columna
  `url`.
- Créditos de la API de Ruteo y del INEGI en el tablero (barra lateral y Metodología), con sus logotipos cuando estén
  en `assets/` y la aclaración de que los tiempos son en condiciones óptimas, como piden sus condiciones de uso.
- Prueba que compara cada diccionario de `references/` con el contrato de su tabla: si una columna se agrega, se
  quita o se renombra en uno y no en el otro, `make test` falla y dice cuál. Cada contrato indica su diccionario.
- Integración continua con GitHub Actions en cada PR y en cada cambio a `main`: lint, pruebas, construcción de la
  imagen de Docker, pruebas dentro de ella y arranque del tablero.
- Contratos de calidad con pandera para las 7 tablas de `data/processed` (`src/health_data/calidad/`): columnas,
  tipos, nulos, claves únicas, rangos y categorías, más reglas entre tablas. Entre ellas: la tabla final tiene
  todas las localidades de ITER menos las excluidas, con su misma población; cada destino existe en CLUES y es
  del nivel que le toca; y la población de ITER suma el total estatal. Cada regla es error o advertencia.
- Cada procesador valida su tabla antes de guardarla y no sobrescribe la anterior si no cumple. El pipeline
  valida también las salidas reutilizadas, no corre los pasos que dependen de una tabla con errores y termina
  con código 1 si algo invalida los datos. El manifiesto registra el resultado de la corrida (`ok`,
  `con_advertencias` o `error`) y los reportes de calidad de cada tabla.
- `make validar`: revisa las tablas de `data/processed` contra sus contratos sin correr el pipeline.
- Reporte de calidad legible de cada corrida (`data/processed/reportes/ultimo.md`), con resultado, semáforo por
  tabla, cifras clave, errores y advertencias con lo que revisa cada regla, y qué cambió contra la corrida anterior
  y contra la última versión publicada. El tablero lo muestra y el de cada versión se guarda en `reports/calidad/`.
  `make reporte` lo regenera.
- `references/reglas_de_calidad.md`, generado desde los contratos (`make docs-calidad`); una prueba falla si no está
  al día.
- El manifiesto registra las cifras clave de la tabla final y la huella de los datos de cada parquet (no cambia por
  los metadatos del sello, como la huella del archivo).
- Manifiesto por corrida: versión, commit y cambios sin commit; huella de cada crudo y del caché de SAKBÉ;
  estado de cada paso (ejecutado, reutilizado, omitido o fallido); huella, filas y columnas de cada archivo de
  `data/processed`, y todas las comprobaciones de la validación. Se guarda un historial en
  `data/processed/manifiestos/` y el tablero muestra la corrida y sus advertencias.
- Cada parquet guarda en sus metadatos con qué versión y commit se generó; el manifiesto avisa si un archivo
  reutilizado viene de otro commit.
- Respaldo y restauración del caché de SAKBÉ (`make respaldo-sakbe`, `make restaurar-sakbe`), registrados en
  `catalog/respaldos.csv`.
- El Marco Geoestadístico (INEGI-GEO-001) se procesa dentro del pipeline; antes se corría a mano.
- `make reprocesar` (`--reprocesar`): regenera lo procesado con los crudos que ya están, sin descargar.
- Fichas técnicas de elección e ingesta y de exploración de los datos (`docs/ficha-tecnica/`).
- Versión del proyecto en un solo lugar (`src/health_data/__init__.py`), este CHANGELOG, las reglas de versión
  en `CONTRIBUTING.md` y la versión en el pie de la barra lateral del tablero.

### Cambiado

- `docker compose` corre con el usuario de quien lo usa (`HOST_UID` y `HOST_GID`; por omisión 1000), para que en
  Linux pueda escribir en `data/` de la carpeta montada. El CI lo prueba.
- Cobertura de SAKBÉ en la tabla final: error debajo de 95 % y advertencia debajo de 99 % (antes, error debajo de
  70 %). Los umbrales están en `config/fuentes_health.yaml`.
- La comprobación "hospital más cerca que el centro de salud" pasó a ser una advertencia real (antes siempre
  pasaba). Las cifras no cambian: con los contratos, las 9 tablas regeneradas son idénticas.
- La definición de qué cuenta como primer y segundo nivel vive en `src/health_data/niveles.py` y la comparten el
  ruteo y los contratos.
- Si la descarga de una fuente falla (por ejemplo, porque su crudo cambió después de descargarse), esa fuente no
  se procesa.
- `pyproject.toml` toma las dependencias de `requirements.txt`; antes declaraba solo `pandas` y `requests`.
- `make clean-data` ya no borra el caché de SAKBÉ.
- El manifiesto usa rutas relativas al proyecto (antes, absolutas de la computadora que corría el pipeline).
- La imagen de Docker incluye git, para registrar el commit de las corridas.
- Catálogo de fuentes como fuente única: `catalog/datasets.csv` dice qué es cada fuente, su estado y su
  responsable, y `config/fuentes_health.yaml` solo cómo descargarla. Columnas de `datasets.csv` e
  `ingestions.csv`, y estados de las fuentes, en español.

## [0.1.0] - 2026-11-24

Línea base: el estado del proyecto cuando empezó a versionarse. Las cifras de esta versión son la referencia
para comparar las siguientes.

### Agregado

- **Fuentes:** ITER 2020 (INEGI-POP-001), establecimientos de salud CLUES (SALUD-001), Marco Geoestadístico 2025
  (INEGI-GEO-001), API de Ruteo SAKBÉ v3.1 (INEGI-ROUTE-001) y grado de accesibilidad a carretera pavimentada
  2020 de CONEVAL (CONEVAL-ACC-001), con su diccionario en `references/`.
- **Ingesta:** descarga con validación de los archivos y registro de cada descarga en `catalog/ingestions.csv`,
  con su huella SHA-256 (`make download FUENTE=...`).
- **Procesamiento:** limpieza de cada fuente, con revisión manual de coordenadas de CLUES (58 verificadas y 12
  fuera de operación) y exclusión de 3 localidades de la Isla del Tiburón sin acceso por carretera.
- **Ruteo:** cliente de SAKBÉ con rotación de tokens, caché y límite de 10,000 consultas por token. Respaldo con
  CONEVAL y estimación por línea recta recalibrada para las localidades sin ruta, y candidatos de respaldo
  cuando SAKBÉ no ubica a un establecimiento.
- **Análisis:** indicadores de acceso comprometido (más de 60 min a un centro de salud o más de 120 min a un
  hospital) y de grupos vulnerables, por municipio y por localidad
  (`notebooks/2.0-dd-analisis-accesibilidad.ipynb`).
- **Tablero** en Streamlit con seis vistas, y figuras PNG para presentaciones en `reports/figures/`.
- **Validación** de la tabla final (7 comprobaciones) y manifiesto de cada corrida del pipeline.
- **Convenciones** de ramas, commits y pull requests en `CONTRIBUTING.md`.

### Cifras de la línea base

Ruteo completo del 16 al 18 de octubre de 2026; tabla final con 7,297 localidades.

- 21,560 personas (0.73 % del estado) en 882 localidades, de 53 municipios, tienen acceso comprometido.
- 20,520 personas viven a más de 2 horas de un hospital y 9,822 a más de 3.
- Con un umbral de 90 min al hospital serían 39,835 personas; con 60 min, 99,333.

[Sin publicar]: https://github.com/data-health-unison/Data-Health-MCD-Unison/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v1.1.0
[1.0.1]: https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v1.0.1
[1.0.0]: https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v1.0.0
[0.3.0]: https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v0.3.0
[0.2.0]: https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v0.2.0
[0.1.0]: https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v0.1.0
