# Ciclo de vida de MLOps

Este documento reúne las evidencias de cada etapa del ciclo de vida de MLOps en el proyecto. Cada afirmación remite
a código, configuración, resultados versionados, corridas del CI, el tablero en línea o pull requests ya fusionados
en `main`.

En este proyecto, MLOps se aplica sobre todo al ciclo de los datos: descargas registradas con su huella, contratos
de calidad por tabla, un pipeline que deja constancia de cada corrida y una imagen de Docker que reproduce las
cifras sin tokens de INEGI. El modelo de tiempo de traslado es una pieza acotada: lo usa la simulación del tablero
y no reemplaza al ruteo con SAKBÉ.

La reproducibilidad, la calidad y la trazabilidad importan porque las cifras se publican. Cada versión debe poder
regenerarse y decir con qué código, con qué datos y con qué calidad se obtuvo.

Alcance de esta revisión:

- Estado de `main` en el commit `55a90c2` (merge del PR #64, versión 1.1.0, 4 de diciembre de 2026). La primera
  revisión se hizo sobre la 0.3.0 (`cbc523d`) y la segunda sobre la 1.0.1 (`e2234a5`); esta la actualiza a la 1.1.0,
  que agrega el versionado de los crudos con DVC.
- Solo cuenta como evidencia lo fusionado en `main`.
- Los PR se identificaron por sus commits de merge en el historial de `main`.

## Resumen del estado de implementación

| Etapa | Estado | Evidencia principal |
|---|---|---|
| 1. Definición del problema | Implementada | [README.md](../README.md#objetivo): objetivo, pregunta principal, alcance y limitaciones |
| 2. Obtención y versionado de datos | Implementada | `make download` y [catalog/ingestions.csv](../catalog/ingestions.csv) con huellas SHA-256, y versionado de los crudos con DVC ([versionado.py](../src/health_data/ingestion/versionado.py)): un puntero por crudo en git y los archivos en el almacén del equipo |
| 3. Validación y calidad de datos | Implementada | 9 contratos con pandera en [contratos.py](../src/health_data/calidad/contratos.py) y reporte de calidad por corrida ([v1.1.0](../reports/calidad/v1.1.0.md)) |
| 4. Procesamiento y pipeline reproducible | Implementada | [pipeline.py](../src/health_data/pipeline.py), manifiesto por corrida y [v1.1.0.json](../reports/manifiestos/v1.1.0.json) |
| 5. Versionado de código y del proyecto | Implementada | [CONTRIBUTING.md](../CONTRIBUTING.md), [CHANGELOG.md](../CHANGELOG.md) y tags de `v0.1.0` a `v1.1.0` |
| 6. Automatización e integración continua | Implementada | [ci.yml](../.github/workflows/ci.yml) y [corrida en verde del merge del PR #64](https://github.com/data-health-unison/Data-Health-MCD-Unison/actions/runs/47472144539) |
| 7. Contenerización | Implementada | [Dockerfile](../Dockerfile), [docker-compose.yml](../docker-compose.yml), trabajo "Imagen de Docker" en verde y reproducción probada en Windows 11 ([issue #46](https://github.com/data-health-unison/Data-Health-MCD-Unison/issues/46)) |
| 8. Entrenamiento, evaluación y registro del modelo | Implementada | [entrenar.py](../src/health_data/modelo/entrenar.py) y [models/tiempo_traslado/](../models/tiempo_traslado/), entrenado desde el commit limpio `b46c3a6` |
| 9. Despliegue | Implementada | [Tablero en línea](https://acceso-salud-sonora-unison-7ssp7xwuer3c8kitpxuacf.streamlit.app) en Streamlit Community Cloud, con [paquete_tablero.py](../src/health_data/paquete_tablero.py) y el paquete de cada versión, hasta la 1.1.0, en [paquetes_tablero.csv](../catalog/paquetes_tablero.csv) |
| 10. Monitoreo | Parcial | Contratos y reporte de calidad por corrida, y [monitoreo.py](../src/health_data/modelo/monitoreo.py) para el modelo, con pruebas que comprueban que detecta la deriva; sin ejecución programada |

## 1. Definición del problema

**Estado:** Implementada

**Qué hicimos:** El README define qué se calcula para cada localidad de Sonora (el establecimiento de primer y de
segundo nivel más cercano, con su distancia y tiempo por carretera), la pregunta principal, las fuentes y lo que
el proyecto no mide. El acceso comprometido tiene umbrales explícitos y citados: más de 60 min a un centro de salud
(el corte más usado en la literatura) o más de 120 min a un hospital (el estándar de 2 horas de la Comisión Lancet
de Cirugía Global).

**Evidencias:**
- [README: objetivo](../README.md#objetivo) y [pregunta principal](../README.md#pregunta-principal): qué se mide por
  localidad y qué pregunta responde el proyecto.
- [README: alcance y limitaciones](../README.md#alcance-y-limitaciones): mide accesibilidad geográfica potencial en
  automóvil; no mide costos, capacidad, transporte público ni el tiempo dentro del establecimiento.
- [config/fuentes_health.yaml](../config/fuentes_health.yaml): umbrales de 60 y 120 min que definen el acceso
  comprometido, en configuración y no en el código.
- [README: por qué esos umbrales](../README.md#resultados): las fuentes de cada umbral.
- [PR #57](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/57): fuentes de los umbrales en el README, el tablero y la configuración.
- [docs/ficha-tecnica/](ficha-tecnica/): fichas de elección e ingesta de fuentes y de exploración de los datos.

## 2. Obtención y versionado de datos

**Estado:** Implementada

**Qué hicimos:** Cada fuente aprobada se descarga con `make download FUENTE=<id>` desde el enlace de
`config/fuentes_health.yaml`. La descarga se valida y queda en `catalog/ingestions.csv` con fecha, URL y huella
SHA-256; si un crudo ya existe y su huella no coincide con la registrada, la descarga se detiene. El caché de SAKBÉ
(37,555 respuestas) se respalda con su huella y su URL de descarga queda en el registro.

Los crudos se versionan con DVC. Git guarda un puntero por crudo (`data/raw/<archivo>.dvc`, con su huella MD5 y su
tamaño), así que cada commit y cada tag fijan los crudos exactos con que se obtuvieron las cifras. Los archivos viven
en un almacén que cada integrante configura en su máquina (`make configurar-almacen`, fuera de git); la copia del
equipo está en una carpeta compartida de Google Drive. `make versionar-crudos` solo actualiza un puntero si el crudo tiene la huella
SHA-256 registrada, y `make bajar-crudos` comprueba lo que baja contra el catálogo del mismo commit. El público no
necesita el almacén: `make download` y `make reproducir` siguen bajando de los sitios oficiales.

**Evidencias:**
- [src/health_data/ingestion/descarga.py](../src/health_data/ingestion/descarga.py): descarga con reintentos,
  validación del archivo (ZIP o XLSX, no una página HTML), registro y comparación de huellas
  (`_revisar_existente`).
- [catalog/ingestions.csv](../catalog/ingestions.csv): 4 descargas registradas (INEGI-POP-001, SALUD-001,
  INEGI-GEO-001 y CONEVAL-ACC-001), cada una con fecha, URL de la edición y huella `sha256:`.
- [catalog/datasets.csv](../catalog/datasets.csv) y [catalog/README.md](../catalog/README.md): 8 fuentes evaluadas
  (5 aprobadas y 3 diferidas), con responsable y decisión; solo se descargan las aprobadas, y las pruebas fallan si
  el catálogo y el YAML no cuadran.
- [references/fuentes_descargadas.md](../references/fuentes_descargadas.md): descripción de cada fuente, fecha de
  descarga y huella, generada desde el registro.
- [catalog/respaldos.csv](../catalog/respaldos.csv) y
  [respaldo_sakbe.py](../src/health_data/ingestion/respaldo_sakbe.py): respaldo del caché con la huella del archivo
  y la de su contenido, y restauración que comprueba que el archivo esté registrado e intacto. La URL apunta a un
  archivo del Release `v0.2.0`.
- [PR #15](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/15): descarga con validación y registro
  de cada crudo con su huella SHA-256.
- [PR #30](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/30): el catálogo pasa a ser la fuente
  única de qué fuentes existen y cuáles se descargan.
- [PR #42](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/42): restauración del caché de SAKBÉ
  publicado, para reproducir sin tokens.
- [PR #56](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/56): volver a descargar con `--forzar` ya no pierde el crudo bueno si la descarga falla.
- [data/raw/](../data/raw/): los 4 punteros de DVC (`*.dvc`), fijados desde la 1.1.0. Sus crudos son los mismos de
  la 1.0.1: las huellas del catálogo coinciden con las entradas de los manifiestos de la
  [1.0.1](../reports/manifiestos/v1.0.1.json) y la [1.1.0](../reports/manifiestos/v1.1.0.json).
- [src/health_data/ingestion/versionado.py](../src/health_data/ingestion/versionado.py) y el
  [Makefile](../Makefile): `install-datos`, `configurar-almacen`, `versionar-crudos`, `subir-crudos` y
  `bajar-crudos`. DVC es una dependencia aparte ([requirements-datos.txt](../requirements-datos.txt)), fuera de la
  imagen de Docker.
- [tests/test_versionado.py](../tests/test_versionado.py): en el CI, cada crudo vigente del catálogo tiene su
  puntero y no sobra ninguno; en las computadoras del equipo, los crudos locales son los de los punteros. También
  prueban que no se versiona un crudo con una huella distinta a la registrada.
- [PR #63](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/63): versionado de los crudos con DVC, comandos del almacén y sus pruebas.

**Alcance:** El almacén es privado del equipo. Quien no pertenece al equipo ve en los punteros qué crudos usó cada
versión, pero los obtiene de los sitios oficiales, así que recuperar una edición anterior depende de que la fuente
la siga publicando. Los punteros empiezan en la 1.1.0; las versiones anteriores quedan descritas por sus manifiestos.

## 3. Validación y calidad de datos

**Estado:** Implementada

**Qué hicimos:** Cada una de las 9 tablas de `data/processed` tiene un contrato con pandera: columnas, tipos, nulos,
claves únicas, rangos, categorías y reglas propias, también entre tablas. Un error impide guardar la tabla, frena
los pasos que dependen de ella y hace que `make data` termine con código 1; una advertencia se reporta sin
bloquear. Las reglas se documentan desde los mismos contratos.

**Evidencias:**
- [src/health_data/calidad/contratos.py](../src/health_data/calidad/contratos.py): registro `CONTRATOS` con los 9
  contratos y reglas entre tablas como `final_tiene_todas_las_localidades` o `iter_cuadra_con_total_estatal`.
- [src/health_data/calidad/\_\_init\_\_.py](../src/health_data/calidad/__init__.py): `guardar_validado` comprueba la
  tabla antes de guardarla y, si tiene errores, no toca el archivo anterior.
- [references/reglas_de_calidad.md](../references/reglas_de_calidad.md): todas las reglas por tabla, generadas con
  `make docs-calidad`; una prueba falla si el documento no está al día.
- [reports/calidad/v1.1.0.md](../reports/calidad/v1.1.0.md): reporte de la versión 1.1.0 con 9 tablas,
  210 comprobaciones, 0 errores y 3 advertencias, las mismas de la 1.0.1: 8 localidades a más de 360 min de algún
  nivel, 5 rutas con velocidad fuera de rango y 3 rutas más cortas por carretera que en línea recta.
- [tests/test_calidad.py](../tests/test_calidad.py) y [tests/test_diccionarios.py](../tests/test_diccionarios.py):
  pruebas de los contratos con datos sintéticos y de que cada diccionario de `references/` liste exactamente las
  columnas de su contrato.
- [PR #33](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/33): contratos de calidad por tabla; el
  pipeline se detiene ante errores.
- [PR #34](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/34): reporte de calidad por corrida y
  reglas documentadas desde los contratos.
- [PR #36](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/36): prueba que liga cada diccionario
  con su contrato.
- [PR #51](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/51): revisión de las 8 localidades a
  más de 6 horas, explicada en el diccionario de la tabla final; la advertencia del reporte remite a esa explicación.

## 4. Procesamiento y pipeline reproducible

**Estado:** Implementada

**Qué hicimos:** `make data` corre en orden la descarga, el procesamiento de cada fuente, el ruteo con el caché de
SAKBÉ, la tabla de entrenamiento del modelo, el monitoreo del modelo y el ranking de la simulación. Cada corrida
deja un manifiesto con versión, commit, cambios sin commit, huellas de entradas y salidas, estado de cada paso y
resultado de calidad. `make reproducir` regenera la tabla final desde cero, sin tokens.

**Evidencias:**
- [src/health_data/pipeline.py](../src/health_data/pipeline.py): `run_pipeline` orquesta los pasos y omite los que
  dependen de una tabla inválida; `construir_manifiesto` arma el manifiesto y `main` devuelve código 1 si algo
  invalida los datos.
- [src/health_data/trazabilidad.py](../src/health_data/trazabilidad.py): huella SHA-256, estado de git y sello con
  versión y commit dentro de los metadatos de cada parquet.
- [src/health_data/reproducir.py](../src/health_data/reproducir.py): restaura el caché de SAKBÉ publicado si falta y
  corre el pipeline completo.
- [reports/manifiestos/v1.1.0.json](../reports/manifiestos/v1.1.0.json): manifiesto de la versión 1.1.0, generado
  desde el commit `c72b493` sin cambios pendientes. Sus 9 pasos se ejecutaron, incluidos la tabla de entrenamiento,
  el monitoreo del modelo y el ranking. Resultado `con_advertencias`, con las mismas entradas, las mismas cifras
  clave y la misma huella de datos en sus 11 salidas que la 1.0.1 (7,297 localidades y 21,560 personas con acceso
  comprometido). La huella del archivo de cada parquet cambia solo por el sello de versión y commit.
- [Makefile](../Makefile): `make data`, `make reprocesar` (regenera sin descargar), `make validar` y
  `make reproducir`.
- [tests/test_pipeline.py](../tests/test_pipeline.py): pruebas como `test_fuente_invalida_detiene_el_ruteo` y
  `test_codigo_de_salida`.
- [PR #32](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/32): manifiesto por corrida, sello en
  los parquet y respaldo del caché de SAKBÉ.
- [PR #42](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/42): reproducción desde cero con el
  caché publicado.
- [PR #59](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/59): el ruteo y las rutas de entrenamiento informan su avance también cuando leen solo
  del caché, y cada advertencia de calidad se muestra una vez por corrida.

## 5. Versionado de código y del proyecto

**Estado:** Implementada

**Qué hicimos:** Las convenciones de ramas, commits y pull requests están escritas, y todo cambio entra a `main` por
PR. La versión sigue el versionado semántico adaptado a un proyecto de datos y vive en un solo lugar. Cada versión
publicada tiene su tag, su sección en el CHANGELOG, su manifiesto y su reporte de calidad.

**Evidencias:**
- [CONTRIBUTING.md](../CONTRIBUTING.md#versiones): ramas `tipo/descripcion`, commits `tipo: descripción`, revisión
  por otro integrante, cuándo sube cada número de versión y cómo se publica una.
- [CHANGELOG.md](../CHANGELOG.md): versiones 0.1.0 (24/11/2026), 0.2.0 y 0.3.0 (29/11/2026), 1.0.0 y 1.0.1
  (30/11/2026), 1.1.0 (4/12/2026), y la sección Sin publicar.
- [Tag v0.1.0](https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v0.1.0),
  [tag v0.2.0](https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v0.2.0),
  [tag v0.3.0](https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v0.3.0),
  [tag v1.0.0](https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v1.0.0), [tag v1.0.1](https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v1.0.1) y
  [tag v1.1.0](https://github.com/data-health-unison/Data-Health-MCD-Unison/releases/tag/v1.1.0): tags anotados en el remoto, sobre los merges de los PR #28, #43, #53, #58,
  #60 y #64.
- [src/health_data/\_\_init\_\_.py](../src/health_data/__init__.py) y
  [tests/test_version.py](../tests/test_version.py): la versión en un solo lugar; la prueba falla si el CHANGELOG no
  tiene su sección.
- Historial de `main`: desde el PR #28, todos los commits de primer padre son merges de pull requests.
- [PR #28](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/28): convenciones de ramas, commits y
  pull requests.
- [PR #31](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/31): versión del proyecto, CHANGELOG y
  reglas de versionado.
- [PR #43](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/43): publicación de la 0.2.0 con su
  manifiesto y su reporte de calidad.
- [PR #53](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/53): publicación de la 0.3.0 con el
  modelo reentrenado, su manifiesto, su reporte de calidad y el paquete del tablero.
- [PR #58](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/58): publicación de la 1.0.0, la entrega final.
- [PR #60](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/60): publicación de la 1.0.1, con las correcciones de la prueba en Windows; mismas cifras y
  huellas que la 1.0.0.
- [PR #64](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/64): publicación de la 1.1.0, con el versionado de los crudos; mismas cifras y huellas de datos
  que la 1.0.1.

## 6. Automatización e integración continua

**Estado:** Implementada

**Qué hicimos:** GitHub Actions corre en cada PR a `main` y en cada push a `main`. El trabajo "Pruebas y lint" corre
Ruff y pytest en Python 3.12. El trabajo "Imagen de Docker" construye la imagen, corre las pruebas dentro de ella,
comprueba que el tablero responde y que `docker compose` puede escribir en `data/`. El CI corre en verde desde su
primera corrida en `main` hasta el merge del PR #64.

**Evidencias:**
- [.github/workflows/ci.yml](../.github/workflows/ci.yml): disparadores, permisos de solo lectura, cancelación de
  corridas viejas del mismo PR y los dos trabajos.
- [Corrida del merge del PR #64](https://github.com/data-health-unison/Data-Health-MCD-Unison/actions/runs/47472144539): CI en verde sobre la versión 1.1.0, con las
  pruebas de los punteros de DVC también dentro de la imagen.
- [Corrida del merge del PR #60](https://github.com/data-health-unison/Data-Health-MCD-Unison/actions/runs/46594464967): CI en verde sobre la versión 1.0.1.
- [Corrida del merge del PR #50](https://github.com/data-health-unison/Data-Health-MCD-Unison/actions/runs/46332700767):
  CI en verde con el despliegue y el monitoreo del modelo.
- [Corrida del merge del PR #43](https://github.com/data-health-unison/Data-Health-MCD-Unison/actions/runs/46313576175):
  CI en verde sobre la versión 0.2.0.
- [Corrida del merge del PR #35](https://github.com/data-health-unison/Data-Health-MCD-Unison/actions/runs/46302145580):
  primera corrida del CI en `main`, en verde.
- [tests/](../tests/) y [tests/sinteticos.py](../tests/sinteticos.py): 27 archivos de prueba; las tablas sintéticas
  permiten probar el código sin los datos, que no están en git. Las pruebas que leen datos reales se saltan en el
  CI.
- [PR #35](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/35): agrega el workflow con pruebas,
  lint e imagen de Docker.
- [PR #42](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/42): agrega al CI la prueba de escritura
  con `docker compose`.

## 7. Contenerización

**Estado:** Implementada

**Qué hicimos:** La imagen parte de `python:3.12-slim-bookworm`, instala las versiones exactas de
`requirements.txt` y corre con un usuario sin privilegios. `docker-compose.yml` monta el proyecto y corre con el UID
de quien lo usa, para poder escribir en `data/`. Con Docker se ejecuta todo el flujo: reproducir, pipeline,
entrenamiento, pruebas y tablero en local.

**Evidencias:**
- [Dockerfile](../Dockerfile): imagen base, dependencias, git para registrar el commit de cada corrida, usuario
  `data-user` y tablero en el puerto 8501.
- [docker-compose.yml](../docker-compose.yml): volumen del proyecto, usuario configurable (`HOST_UID`, `HOST_GID`) y
  tokens solo desde variables de entorno.
- [requirements.txt](../requirements.txt): todas las dependencias con versión fija (`==`).
- [README: ruta corta](../README.md#ruta-corta-reproducirlo-desde-cero): reproducir el proyecto con Docker y sin
  tokens, con el resultado esperado.
- [Makefile](../Makefile): objetivos `docker-*` equivalentes a los comandos locales.
- [Trabajo "Imagen de Docker"](https://github.com/data-health-unison/Data-Health-MCD-Unison/actions/runs/46332397290/job/141564969448)
  de la corrida del PR #50, con el mismo código que quedó en `main` con su merge: en verde. La imagen se construye, pasa las
  pruebas, levanta el tablero y escribe en `data/` con `docker compose`.
- [Issue #46](https://github.com/data-health-unison/Data-Health-MCD-Unison/issues/46): reproducción desde cero en Windows 11 con Docker, por otro integrante y en una
  carpeta nueva, sobre la v1.0.0: mismas cifras (7,297 localidades y 21,560 personas), en unos 10 minutos.
- [.gitattributes](../.gitattributes) y [PR #59](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/59): correcciones de esa prueba. Un clon de Windows
  ya no aparece con cambios sin commit (antes, 114 archivos por los saltos de línea CRLF), y el README dice cuánto
  tarda en Mac y en Windows.

## 8. Entrenamiento, evaluación y registro del modelo

**Estado:** Implementada

**Qué hicimos:** `make entrenar` entrena un modelo que predice los minutos de traslado por carretera con las 29,921
rutas medidas por SAKBÉ, después de comprobar su contrato. Lo evalúa con validación cruzada agrupada por municipio
(5 grupos) contra la fórmula calibrada del ruteo, lo registra en MLflow y exporta el ganador a
`models/tiempo_traslado/`, junto con la referencia para su monitoreo. El gradient boosting acierta el lado del
umbral en el 95.3 % de las rutas (la fórmula, 92.6 %), con un error medio de 9.4 min (13.9). Para la versión 0.3.0
se reentrenó desde el commit `b46c3a6`, sin cambios pendientes, y dio las mismas métricas con los mismos datos e
hiperparámetros. Las versiones 1.0.0, 1.0.1 y 1.1.0 usan ese mismo modelo.

**Evidencias:**
- [src/health_data/modelo/entrenar.py](../src/health_data/modelo/entrenar.py): `cargar_datos` valida el contrato,
  `evaluar` usa `GroupKFold` por municipio, `elegir` decide por acierto del umbral, `registrar_en_mlflow` guarda
  parámetros, métricas, el modelo registrado y el alias `campeon`, y `exportar` deja la versión en git.
- [rutas_entrenamiento.py](../src/health_data/processing/rutas_entrenamiento.py) y
  [su diccionario](../references/diccionario_rutas_entrenamiento.md): la tabla de entrenamiento sale del caché de
  SAKBÉ dentro del pipeline, con contrato propio.
- [models/tiempo_traslado/FICHA.md](../models/tiempo_traslado/FICHA.md): qué hace el modelo, cómo se evaluó,
  resultados por nivel y por distancia, limitaciones, monitoreo y cuándo reentrenar.
- [metricas.json](../models/tiempo_traslado/metricas.json) y
  [metadatos.json](../models/tiempo_traslado/metadatos.json): métricas de la validación cruzada, huella de los datos
  de entrenamiento, hiperparámetros, versión del proyecto (0.3.0), commit `b46c3a6` con
  `"cambios_sin_commit": false`, `run_id` y versión en el registro (4). El código de entrenamiento no cambió después
  de ese commit.
- [src/health_data/modelo/predecir.py](../src/health_data/modelo/predecir.py): carga el modelo exportado en formato
  skops, sin MLflow.
- [src/health_data/simulacion.py](../src/health_data/simulacion.py): usa el modelo en la simulación del tablero y en
  el ranking de ubicaciones, que tiene contrato y diccionario.
- [tests/test_modelo.py](../tests/test_modelo.py): entrena con datos sintéticos y comprueba el registro en MLflow, la
  exportación, la predicción y que no entrene con rutas que no cumplen su contrato.
- [PR #44](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/44): tabla de entrenamiento con las
  rutas medidas por SAKBÉ.
- [PR #45](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/45): modelo evaluado contra la fórmula
  y registrado en MLflow.
- [PR #47](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/47): simulación que usa el modelo.
- [PR #50](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/50): reentrenamiento que guarda la
  referencia del monitoreo y agrega la política de reentrenamiento a la ficha.
- [PR #53](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/53): reentrenamiento desde un commit
  limpio para la versión 0.3.0.

**Notas:**
- El registro de MLflow (`models/mlflow/`) es una base SQLite local de quien entrena, fuera de git, y no se revisó
  para este documento. Según la ficha, el modelo exportado es la versión 4 de `tiempo_traslado`, con el alias
  `campeon`. El tablero y la simulación no dependen de ese registro: usan la exportación en git.
- El entrenamiento es manual (`make entrenar`). La ficha dice cuándo reentrenar, y el monitor lo recomienda cuando
  hace falta (etapa 10).

## 9. Despliegue

**Estado:** Implementada

**Qué hicimos:** El tablero está desplegado en Streamlit Community Cloud. En la nube no hay `data/processed/`, así
que, con `HEALTH_DATA_DATOS_PUBLICADOS=1`, el tablero baja el paquete de datos de la versión publicado en el
Release, verifica su huella y lo extrae solo dentro de `data/processed/`. `make paquete-tablero` crea ese paquete y
lo registra con su huella en `catalog/paquetes_tablero.csv`. Hay paquetes registrados de la 0.3.0, la 1.0.0, la
1.0.1 y la 1.1.0, cada uno con la URL de su archivo en el Release; el tablero en línea muestra la 1.1.0.

**Evidencias:**
- [Tablero en línea](https://acceso-salud-sonora-unison-7ssp7xwuer3c8kitpxuacf.streamlit.app): la app publicada en
  Streamlit Community Cloud.
- [src/health_data/paquete_tablero.py](../src/health_data/paquete_tablero.py): `empaquetar` crea el paquete con lo
  que lee el tablero y lo registra; `asegurar_datos` lo baja, rechaza una descarga cuya huella no coincide y lo
  extrae con el filtro `data` de `tarfile`, que evita rutas peligrosas.
- [app.py](../app.py): `preparar_datos_publicados` baja el paquete al arrancar en la nube, y `src/` se agrega a la
  ruta de importación porque Streamlit Cloud no define `PYTHONPATH`.
- [README: tablero en línea](../README.md#tablero-en-línea): configuración de la app (repositorio, rama `main`,
  `app.py`, Python 3.12 y el secret que activa la descarga).
- [CONTRIBUTING.md](../CONTRIBUTING.md#cómo-se-publica): al publicar una versión, el paquete se adjunta al Release y
  su URL se anota en el registro; al fusionarse, el tablero en línea se redespliega.
- [catalog/paquetes_tablero.csv](../catalog/paquetes_tablero.csv): paquetes `TABLERO_v0.3.0`, `TABLERO_v1.0.0`,
  `TABLERO_v1.0.1` y `TABLERO_v1.1.0`, cada uno con 8 archivos, su huella `sha256:` y la URL de su archivo en el Release de su versión.
- [Makefile](../Makefile): `make paquete-tablero`.
- [tests/test_paquete_tablero.py](../tests/test_paquete_tablero.py): pruebas como `test_rechaza_descarga_alterada`,
  `test_rechaza_rutas_fuera_de_data_processed` y `test_sin_activar_no_toca_la_red`.
- [PR #49](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/49): despliegue del tablero con el
  paquete de datos de la versión.
- [PR #53](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/53),
  [PR #58](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/58), [PR #60](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/60) y [PR #64](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/64): paquetes del tablero de las
  versiones 0.3.0, 1.0.0, 1.0.1 y 1.1.0.

## 10. Monitoreo

**Estado:** Parcial

**Qué hicimos:** Los datos y el modelo se revisan en cada corrida de `make data`. Para los datos, se validan todas
las tablas contra sus contratos y el reporte de calidad compara contra la corrida anterior y contra la última
versión publicada. Para el modelo, `make monitorear` (también un paso del pipeline) compara contra la referencia
guardada al entrenar: la deriva de cada variable (PSI) y el desempeño con las rutas medidas después de entrenar.
Los avisos llegan al manifiesto y al reporte con una recomendación.

**Evidencias:**
- [src/health_data/reporte_calidad.py](../src/health_data/reporte_calidad.py): `comparar` detecta fallas nuevas o
  resueltas, tablas con otro contenido y cambios en las cifras contra la corrida anterior y la última versión
  publicada; `_seccion_monitoreo` agrega el estado del modelo al reporte.
- [src/health_data/pipeline.py](../src/health_data/pipeline.py): `_advertencias` avisa de pasos fallidos, crudos que
  no se pudieron verificar, archivos generados con otro commit y avisos del monitor; `paso_monitoreo` corre el
  monitor después de la tabla de entrenamiento, y un aviso del modelo deja la corrida "con advertencias".
- [src/health_data/validacion.py](../src/health_data/validacion.py): `make validar` revisa las tablas contra sus
  contratos sin correr el pipeline.
- [reports/calidad/v1.1.0.md](../reports/calidad/v1.1.0.md) y
  [reports/manifiestos/v1.1.0.json](../reports/manifiestos/v1.1.0.json): la última versión publicada, contra la que
  se compara cada corrida nueva. El monitor del modelo corre desde la 0.3.0; en la 1.1.0 la deriva sigue estable
  (PSI máximo 0.000, cero por construcción porque no hay rutas nuevas) y no hay rutas nuevas para medir el
  desempeño.
- [src/health_data/modelo/monitoreo.py](../src/health_data/modelo/monitoreo.py): `deriva` calcula el PSI de cada
  variable del modelo y `desempeno` mide el acierto del umbral y el error solo con rutas posteriores al
  entrenamiento.
- [models/tiempo_traslado/referencia.json](../models/tiempo_traslado/referencia.json): distribución de las 18
  variables y desempeño al entrenar, con 29,921 rutas consultadas hasta el 18 de octubre de 2026.
- [config/fuentes_health.yaml](../config/fuentes_health.yaml): umbrales del monitor (PSI de 0.1 para avisar y 0.2
  para reentrenar; caída de 2 puntos en el acierto o aumento de 20 % en el error; mínimo de 200 rutas nuevas).
- [tests/test_monitoreo.py](../tests/test_monitoreo.py): como en las corridas reales todavía no hay datos nuevos,
  estas pruebas son la evidencia de que el monitor detecta los cambios: `test_detecta_distancias_mas_largas` y
  `test_detecta_otra_mezcla_de_niveles` (deriva), `test_rutas_nuevas_y_el_modelo_empeora` (desempeño) y
  `test_el_aviso_llega_al_manifiesto_y_al_reporte`.
- [app.py](../app.py): la vista *Metodología y fuentes* (`vista_metodologia`) muestra la última corrida, sus
  advertencias y el reporte de calidad.
- [PR #50](https://github.com/data-health-unison/Data-Health-MCD-Unison/pull/50): monitoreo del modelo con deriva de
  los datos y desempeño con rutas nuevas.

**Pendiente de completar:**
- El monitoreo corre solo cuando alguien ejecuta `make data` o `make monitorear`; no hay una ejecución programada ni
  una revisión automática de ediciones nuevas de las fuentes.
- El desempeño con rutas nuevas todavía no se ha medido: el reporte de la v1.1.0 registra 0 rutas posteriores al
  entrenamiento (se necesitan 200). Se medirá al volver a rutear, después de la actualización de la red del 15 de
  diciembre.
- El tablero desplegado no tiene monitoreo de disponibilidad, errores o uso.
