# Accesibilidad a Servicios de Salud en Sonora

[![CI](https://github.com/data-health-unison/Data-Health-MCD-Unison/actions/workflows/ci.yml/badge.svg)](https://github.com/data-health-unison/Data-Health-MCD-Unison/actions/workflows/ci.yml)

Proyecto de ciencia de datos para identificar localidades de Sonora con mayores tiempos de traslado por carretera hacia establecimientos de salud de primer y segundo nivel.

**Tablero en línea:** <https://acceso-salud-sonora-unison-7ssp7xwuer3c8kitpxuacf.streamlit.app> (datos de la última versión publicada).

**Artículo en Medium (en inglés):** [Who lives far from a hospital in Sonora? An MLOps project](https://medium.com/@victorhugomorenocoronado/who-lives-far-from-a-hospital-in-sonora-an-mlops-project-dbe90fe2caa8). Cuenta el
proyecto completo: el problema, los datos, el modelo y cada etapa de MLOps.

## Ruta corta: reproducirlo desde cero

Solo se necesita [Docker](https://docs.docker.com/get-docker/) (con Docker Compose) y conexión a internet. No hace
falta Python ni tokens de INEGI.

```bash
git clone https://github.com/data-health-unison/Data-Health-MCD-Unison.git
cd Data-Health-MCD-Unison
docker compose build
docker compose run --rm app python -m health_data.reproducir
docker compose up app
```

Después se abre http://localhost:8501 para ver el tablero.

En Linux, si su usuario no tiene UID 1000 (`id -u` lo dice), antes de los comandos de Docker:
`export HOST_UID=$(id -u) HOST_GID=$(id -g)`. Así el contenedor puede escribir en `data/`. En Mac y Windows no hace falta.

Qué hace cada paso:

1. `docker compose build` construye la imagen con Python 3.12 y las dependencias exactas de `requirements.txt`.
2. `health_data.reproducir`:
   - baja el caché de rutas de SAKBÉ publicado en el Release de la versión (unos 5 MB) y verifica su huella;
   - descarga las fuentes públicas (INEGI, Secretaría de Salud y CONEVAL; unos 110 MB) y verifica las suyas;
   - corre el pipeline, que procesa, valida cada tabla contra su contrato de calidad y deja la tabla final, el
     manifiesto y el reporte de calidad en `data/processed/`.

   Termina con "Resultado: OK, con advertencias" y código 0; si algo no cumple su contrato, termina con código 1 y
   dice qué. En las pruebas tardó unos 3 minutos en una Mac y unos 10 en Windows 11, sin contar la primera
   construcción de la imagen (unos 9 minutos en la Mac). En Windows lo más lento son el ruteo y las rutas de
   entrenamiento, que leen el caché de SAKBÉ a través de la carpeta compartida entre Windows y Docker; cada paso
   informa su avance.
3. `docker compose up app` levanta el tablero. `docker compose down` lo detiene.

El resultado esperado: 7,297 localidades y 21,560 personas con acceso comprometido (las cifras de la sección
[Resultados](#resultados)). Sin Docker, los mismos pasos son `make install` y `make reproducir`.

Las rutas y los tiempos vienen de la **API de Ruteo (SAKBÉ v3.1) del Instituto Nacional de Estadística y
Geografía (INEGI)**. Son en condiciones óptimas: sin semáforos, tráfico, clima ni paradas, así que el tiempo real
puede ser mayor. Las condiciones de uso y las aclaraciones del INEGI están en
[references/condiciones_sakbe.md](references/condiciones_sakbe.md).

## Tablero en línea

El tablero está desplegado en Streamlit Community Cloud:
**<https://acceso-salud-sonora-unison-7ssp7xwuer3c8kitpxuacf.streamlit.app>**. Se redespliega solo con cada cambio
a `main`, y muestra los datos de la última versión publicada: al arrancar baja el paquete de datos del Release
(`catalog/paquetes_tablero.csv`) y verifica su huella antes de usarlo.

Cómo está configurado, por si hay que volver a crearlo:

- **Repositorio:** `data-health-unison/Data-Health-MCD-Unison`, rama `main`, archivo `app.py`.
- **Python:** 3.12 (en *Advanced settings*), como la imagen de Docker.
- **Secrets:** `HEALTH_DATA_DATOS_PUBLICADOS = "1"`, que activa la descarga del paquete de datos. Sin ella, el
  tablero no baja nada y espera los datos de `make data`, como en local.

## Objetivo

Para cada localidad de Sonora se busca obtener:

- Establecimiento operativo de primer nivel más cercano.
- Distancia y tiempo de traslado al primer nivel.
- Establecimiento operativo de segundo nivel más cercano.
- Distancia y tiempo de traslado al segundo nivel.

Los resultados se relacionarán con población, edad, discapacidad, movilidad y disponibilidad de vehículo.

## Pregunta principal

> ¿Dónde se concentran las poblaciones de Sonora con menor accesibilidad geográfica a servicios de salud?

## Fuentes de datos

- **ITER 2020, INEGI:** población y características de las localidades.
- **CLUES, Secretaría de Salud:** ubicación, nivel y estado de los establecimientos.
- **Marco Geoestadístico, INEGI:** límites territoriales y validación de coordenadas.
- **SAKBÉ, INEGI:** distancias y tiempos de traslado por carretera.
- **GACP 2020, CONEVAL:** grado de aislamiento de las localidades; respaldo cuando SAKBÉ no encuentra ruta.

Cada fuente tiene su diccionario en `references/`. Las descargas quedan registradas, con su huella SHA-256, en
`catalog/ingestions.csv`, y descritas en `references/fuentes_descargadas.md`. Además, cada crudo tiene un puntero de
DVC que fija su versión exacta en cada commit (ver [Versionado de los crudos](#versionado-de-los-crudos-equipo)).

## Flujo de datos

![Flujo del proyecto: de las fuentes públicas al tablero en línea](docs/figuras/flujo.png)

Cada paso valida lo que produce y queda registrado; `make data` lo corre todo. Las etiquetas E2…E10 son las etapas
de MLOps que documenta [docs/mlops.md](docs/mlops.md). La figura se edita en `docs/figuras/flujo.html` y se exporta
a PNG con un navegador.

## Estructura

```text
Data-Health-MCD-Unison/
├── catalog/                 # Catálogo de fuentes
├── data/
│   ├── raw/                 # Datos originales
│   ├── interim/             # Datos limpios
│   └── processed/           # Datos finales
├── docs/                    # Documentación
├── notebooks/               # Exploración y análisis
├── reports/figures/         # Gráficas y mapas
├── src/health_data/
│   ├── ingestion/           # Descarga y lectura
│   ├── processing/          # Limpieza, validación y routing
│   └── visualization/       # Mapas y gráficas
├── tests/                   # Pruebas
├── app.py                   # Tablero Streamlit
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── requirements-datos.txt   # DVC, para versionar los crudos (equipo)
└── README.md
```

## Tecnologías

- Python 3.12
- pandas y NumPy
- PyArrow y Parquet
- GeoPandas
- Plotly y Streamlit
- pytest y Ruff
- Docker y Docker Compose

No se utiliza Django ni PostgreSQL.

## Uso con Docker

### Construir la imagen

```powershell
docker compose build
```

### Ejecutar el pipeline

```powershell
docker compose run --rm app python -m health_data.pipeline
```

Cada corrida deja un manifiesto en `data/processed/manifiesto.json` (el último, que muestra el tablero en
*Metodología y fuentes*) y una copia en `data/processed/manifiestos/`. Registra:

- con qué código se corrió: versión, commit y archivos con cambios sin commit;
- las entradas: la huella de cada crudo y del caché de SAKBÉ, y si ese caché tiene respaldo;
- qué pasó en cada paso: ejecutado, reutilizado, omitido o fallido;
- cada archivo de `data/processed` con su huella, filas y columnas, y el commit con que se generó (cada parquet
  lo lleva guardado en sus metadatos);
- el resultado de los contratos de calidad de cada tabla (ver abajo);
- el resultado de la corrida: `ok`, `con_advertencias` o `error`.

Al final, la terminal lista lo que conviene revisar. Por ejemplo, un archivo reutilizado que se generó con otro
commit: si su código cambió, `make reprocesar` regenera todo lo procesado con los crudos que ya están. No hay
que usar `--forzar` para eso, porque además vuelve a descargar las fuentes y puede traer una edición nueva.

### Contratos de calidad

Cada tabla de `data/processed` tiene un contrato en `src/health_data/calidad/contratos.py`. Está escrito con
[pandera](https://pandera.readthedocs.io/) y declara las columnas y tipos, los nulos permitidos, las claves únicas,
los rangos y las categorías. Además tiene reglas propias, también entre tablas: por ejemplo, que la tabla final
tenga todas las localidades de ITER o que la población de ITER sume el total estatal del Censo.

- **Error:** la tabla no se guarda (queda la versión anterior), los pasos que dependen de ella no corren y
  `make data` termina con código 1.
- **Advertencia:** la tabla se guarda, pero la corrida termina "con advertencias" y lista qué revisar.

Las salidas reutilizadas también se validan, porque pueden venir de otro código o de otra rama. `make validar`
revisa todas las tablas sin correr el pipeline. Si un cambio agrega, quita o renombra una columna, su contrato
se actualiza en el mismo PR. Todas las reglas, generadas desde los contratos, están en
[references/reglas_de_calidad.md](references/reglas_de_calidad.md).

### Reporte de calidad

Cada corrida deja un reporte legible en `data/processed/reportes/ultimo.md` (y una copia con la fecha). Incluye
el resultado y un semáforo por tabla, las cifras clave, cada error y advertencia con lo que revisa su regla, y
**qué cambió** contra la corrida anterior y contra la última versión publicada (tablas con otro contenido,
fallas nuevas o resueltas y cifras). El tablero lo muestra en *Metodología y fuentes*. El de cada versión
publicada queda en `reports/calidad/`.

### Modelo de tiempo de traslado

Predice cuántos minutos se tarda por carretera de una localidad a otro punto de Sonora, sin consultar SAKBÉ. Lo usa
la simulación "¿y si se abre un centro de salud aquí?". **No reemplaza al ruteo**: la tabla final sigue saliendo de
las rutas medidas.

```bash
make entrenar                          # o: docker compose run --rm app python -m health_data.modelo.entrenar
```

- **Datos:** las 29,921 rutas que SAKBÉ midió (`data/processed/rutas_entrenamiento.parquet`), que deben cumplir su
  contrato de calidad antes de entrenar.
- **Evaluación:** validación cruzada agrupada por municipio, contra la fórmula calibrada del ruteo como línea base.
  Se elige el que más acierta el lado del umbral (60 min al centro de salud y 120 al hospital).
- **Resultado:** gana el gradient boosting. Acierta el umbral en el 95.3 % de las rutas (la fórmula, 92.6 %), con
  un error medio de 9.4 min (la fórmula, 13.9). En rutas de más de 60 km, el acierto sube de 74 % a 86 %.
- **Registro:** cada entrenamiento queda en MLflow (experimento y Registro de Modelos `tiempo_traslado`, en
  `models/mlflow/`, fuera de git). Para ver la interfaz, se instala aparte el MLflow completo (`pip install mlflow`)
  y se corre `make mlflow-ui`, que la abre en http://localhost:5050.
- **Exportación:** el ganador queda en [models/tiempo_traslado/](models/tiempo_traslado/), en git, con sus métricas
  y su [ficha](models/tiempo_traslado/FICHA.md): qué hace, cómo se evaluó, sus resultados por nivel y por
  distancia, y sus limitaciones. El tablero lo carga de ahí, sin MLflow.
- **Monitoreo:** en cada `make data` (o con `make monitorear`) se revisa si el modelo sigue vigente, contra la
  referencia que se guarda al entrenar (`models/tiempo_traslado/referencia.json`):
  - **deriva de los datos:** el PSI de cada variable; 0.1 avisa y 0.2 recomienda reentrenar;
  - **desempeño con rutas nuevas:** solo con las rutas que SAKBÉ midió después de entrenar; si el acierto del umbral
    baja 2 puntos o el error sube 20 %, recomienda reentrenar.

  El resultado queda en `data/processed/monitoreo/ultimo.json` y en la sección "Monitoreo del modelo" del reporte de
  calidad. Hoy está estable y sin rutas nuevas, así que el desempeño se medirá al volver a rutear. **Política de
  reentrenamiento:** cuando el monitor lo pida, cada vez que se vuelva a rutear y después de cada actualización anual
  de la Red Nacional de Caminos (15 de diciembre).

### Simulación: ¿y si se abre un centro de salud aquí?

En el tablero, la vista **🏥 Simulación** responde qué pasaría si se abriera un hospital o un centro de salud en una
localidad existente. Con el modelo de tiempo de traslado se estima cuánto tardaría cada localidad cercana (hasta
150 km en línea recta) en llegar al sitio nuevo; cada una se queda con el menor entre su tiempo actual y el estimado,
y se recalcula el acceso comprometido.

- Muestra cuántas personas y localidades dejarían de tener acceso comprometido, cuántas de grupos vulnerables, un
  mapa del efecto y la lista de localidades beneficiadas, siempre con el margen de error del modelo.
- **Ranking de las 10 mejores ubicaciones** por nivel, entre las localidades de 100 habitantes o más. Lo calcula
  `make data` en `data/processed/simulacion_ubicaciones.parquet`, con su contrato de calidad y su
  [diccionario](references/diccionario_simulacion_ubicaciones.md).
- **Hallazgo:** un hospital en **Ónavas** sacaría del acceso comprometido a **7,509 personas en 92 localidades**, el
  35 % de las 21,560 de Sonora. Para un centro de salud, la mejor ubicación beneficia a 326. El problema de acceso
  en Sonora es el hospital.
- Una ubicación a la vez: los beneficios de dos no se suman. No considera costo, demanda ni capacidad.

### Descargar una sola fuente

```powershell
make download FUENTE=SALUD-001          # local
make docker-download FUENTE=SALUD-001   # con Docker
```

La descarga se valida y queda registrada en `catalog/ingestions.csv`. Si el archivo ya existe, no se vuelve a
descargar; si su huella no coincide con la registrada, se detiene.

### Versionado de los crudos (equipo)

Los crudos no están en git, pero su versión sí: cada uno tiene un puntero de [DVC](https://dvc.org) en
`data/raw/<archivo>.dvc` con su huella y su tamaño. Así cada commit y cada tag fijan con qué crudos exactos se
obtuvieron las cifras. Los archivos viven en un almacén de DVC: una carpeta local que cada quien configura en su
máquina. La copia del equipo es la carpeta `dvc` en la carpeta compartida de Google Drive, que se sube y se baja a mano
desde el navegador.

Para reproducir el proyecto no hace falta: sin almacén, `make download` y `make reproducir` bajan los crudos de los
sitios oficiales y los verifican con su huella SHA-256.

```bash
make install-datos                                         # instala DVC (una vez)
make configurar-almacen RUTA="$HOME/almacen-crudos/dvc"    # una vez por máquina
make bajar-crudos       # baja los crudos exactos del commit en el que estás y verifica sus huellas
make subir-crudos       # sube al almacén los crudos de los punteros actuales
make versionar-crudos   # tras descargar una edición nueva, actualiza los punteros
```

- La ruta del almacén queda en `.dvc/config.local`, fuera de git. También sirve cualquier otro almacén de DVC
  (`s3://`, `gs://`, `azure://`), instalando su complemento, por ejemplo `pip install "dvc[s3]"`.
- Para obtener los crudos del equipo: en Drive se descarga la carpeta `dvc` (sale como zip), se descomprime en
  `~/almacen-crudos/`, y `make configurar-almacen` y `make bajar-crudos`.
- La carpeta `dvc` de Drive es la copia de referencia; DVC guarda cada archivo por su huella, así que no se renombra
  ni se reorganiza. Al cambiar de edición una fuente:
  1. Bajar la carpeta `dvc` de Drive, para tener también las versiones anteriores.
  2. Descargar la edición nueva y correr `make versionar-crudos`, que revisa que el crudo tenga la huella
     registrada y actualiza su puntero.
  3. Commit de `data/raw/*.dvc` y `catalog/ingestions.csv`, y `make subir-crudos`.
  4. En Drive, reemplazar la carpeta `dvc` por la local (Nuevo → Subir carpeta).

  Las pruebas fallan si un crudo del catálogo no tiene su puntero al día.
- Para volver a los crudos de una versión anterior: `git switch --detach vX.Y.Z` y `make bajar-crudos`. Los
  punteros existen desde la 1.1.0; los crudos que tienen son los mismos de la 1.0.1 (mismas huellas que su
  manifiesto).

### Ejecutar las pruebas

```powershell
docker compose run --rm app python -m pytest tests -v
```

### Levantar el tablero

```powershell
docker compose up app
```

Abrir:

```text
http://localhost:8501
```

### Detener el proyecto

```powershell
docker compose down
```

## Resultados

Con el ruteo completo (18 de octubre de 2026). Una localidad tiene **acceso comprometido** si está a más de
60 min de un centro de salud o a más de 120 min de un hospital; los umbrales están en
`config/fuentes_health.yaml`.

**Por qué esos umbrales.**

- **120 min al hospital.** Coincide con el estándar de 2 horas de la
  [Lancet Commission on Global Surgery](https://doi.org/10.1016/S0140-6736(15)60160-X) (Meara et al., 2015): la
  proporción de la población que llega en 2 horas a un hospital que hace cesárea, laparotomía y tratamiento de
  fractura expuesta. Ese indicador ya se calculó para México
  ([Pérez-Soto et al., 2023](https://doi.org/10.9745/GHSP-D-21-00745)). Aquí cuenta cualquier establecimiento
  operativo de segundo nivel, sin revisar qué procedimientos hace, así que el umbral coincide con el estándar pero
  no es el mismo indicador. Se prefirió un umbral estricto porque quien necesita un hospital suele llegar en una
  condición en la que cada minuto cuenta: una hemorragia posparto puede matar en menos de 2 horas
  ([UNFPA](https://www.unfpa.org/resources/setting-standards-emergency-obstetric-and-newborn-care)).
- **60 min al centro de salud.** Es el corte más usado en la literatura de accesibilidad; por ejemplo,
  [Weiss et al. (2020)](https://doi.org/10.1038/s41591-020-1059-1) mide quién llega en una hora a un
  establecimiento de salud con transporte motorizado. No encontramos una norma oficial mexicana que fije un tiempo
  máximo al primer nivel, así que este umbral es una convención. En México se ha usado un corte más estricto, de
  30 min a la unidad médica ([Salgado-Salgado et al., 2026](https://doi.org/10.21149/17133)); el nuestro señala
  solo los casos de mayor aislamiento.

En el tablero los dos umbrales se pueden mover, y el último punto de abajo muestra cuánto cambia el resultado.

- **21,560 personas (0.73 % del estado) en 882 localidades tienen acceso comprometido**, en 53 de los 72
  municipios.
- **La brecha está en el hospital.** El 99.46 % de la población vive a 30 min o menos de un centro de salud,
  pero 20,520 personas viven a más de 2 horas de un hospital y 9,822 a más de 3. El 85 % de las personas con
  acceso comprometido tiene un centro de salud cerca y el hospital lejos.
- **Se concentra en la sierra y en el desierto.** Yécora (4,793), Pitiquito (3,371), Sáric (2,042), Álamos
  (1,211) y Suaqui Grande (1,114) reúnen el 58 %. En Yécora, Suaqui Grande, Onavas y San Javier afecta a toda la
  población del municipio.
- **No son solo ranchos aislados.** 40 localidades de 100 habitantes o más tienen acceso comprometido, como
  Puerto Libertad (2,750 habitantes, 172 min al hospital), Yécora (2,453; 182 min) y Sásabe (977; 199 min).
- **Los grupos vulnerables están sobrerrepresentados.** Frente al 0.73 % de la población general, tiene acceso
  comprometido el 1.48 % de los hablantes de lengua indígena (el doble), el 1.09 % de quienes no tienen
  afiliación a servicios de salud, el 0.98 % de las personas de 60 años y más y el 0.91 % de las personas con
  discapacidad.
- **El resultado depende del umbral.** Con 90 min al hospital serían 39,835 personas; con 60 min, 99,333.

Dónde verlo:

- **Tablero:** `make app` (o `docker compose up app`) y abrir http://localhost:8501.
- **Análisis completo:** `notebooks/2.0-dd-analisis-accesibilidad.ipynb`.
- **Figuras para presentaciones:** `reports/figures/*.png`, que genera el notebook al ejecutarse. Los `.html`
  interactivos no se versionan, porque el mapa puede llevar la llave de CARTO.
- **Tabla final:** `data/processed/accesibilidad_localidades.parquet`, una fila por localidad (7,297) con el
  establecimiento de 1er y 2do nivel más cercano, la distancia y el tiempo a cada uno, el origen del tiempo y
  las variables de vulnerabilidad. Sus 34 columnas están descritas en
  `references/diccionario_accesibilidad_localidades.md`.

Fuente de los tiempos: INEGI, API de Ruteo SAKBÉ v3.1 (consultas del 16 al 18 de octubre de 2026). Son para
automóvil en condiciones óptimas.

## Estado

- [x] Problema y alcance definidos.
- [x] Estructura Cookiecutter Data Science.
- [x] Configuración de Docker y tablero Streamlit.
- [x] Catálogo de fuentes e ingesta configurable.
- [x] Limpieza y validación de ITER, CONEVAL y CLUES.
- [x] Dataset consolidado por localidad.
- [x] Cliente de la API SAKBÉ (token, caché, cuota y reintentos).
- [x] Integración de SAKBÉ en el cálculo de ruteo (completo: 7,239 de 7,297 localidades con ambos niveles medidos, el 99.99 % de la población).
- [x] Indicadores de accesibilidad y vulnerabilidad (`src/health_data/analisis.py` y `notebooks/2.0-dd-analisis-accesibilidad.ipynb`).
- [x] Revisión manual de coordenadas de CLUES (58 verificadas, 12 fuera de operación).
- [x] Registro de descargas con huella SHA-256 (`catalog/ingestions.csv`).
- [x] Versionado de los crudos con DVC y almacén del equipo (`data/raw/*.dvc`).
- [x] Validación de la estimación por línea recta y del respaldo CONEVAL contra las rutas reales.
- [x] Diccionario de la tabla final (`references/diccionario_accesibilidad_localidades.md`).
- [x] Estimación por línea recta recalibrada con las rutas de Sonora (solo es el último recurso).
- [ ] Tiempo dentro del establecimiento (espera y atención).

### API SAKBÉ

El cliente está en `src/health_data/ingestion/sakbe.py`. Requiere un token de
INEGI ([solicitarlo aquí](https://gaia.inegi.org.mx/sakbe_v3.1/genera_token.jsp)):

```bash
cp .env.example .env   #colocar SAKBE_TOKENS=<token1>,<token2>
docker compose run --rm app python -m health_data.ingestion.sakbe           #estado de cuota y caché
docker compose run --rm app python -m health_data.ingestion.sakbe --probar  #ruta de prueba
```

- Las respuestas se guardan en `data/interim/sakbe_cache.sqlite`; una consulta
  repetida (incluso si no hubo ruta) no vuelve a gastar cuota.
- Cada petición real se contabiliza por día y por token. Al llegar a
  `limite_diario` (`config/fuentes_health.yaml`, 10,000 por token), o si el
  servidor rechaza un token, el cliente pasa al siguiente. Cuando todos se
  agotan se detiene con `SakbeCuotaAgotada`.
- Cada ruta guarda su fecha de consulta (`consultado_en`), ya que la red se
  actualiza cada año.

### Respaldo del caché de SAKBÉ

El caché tiene las 37,555 respuestas del ruteo. Regenerarlo cuesta días de cuota, y sin él nadie más puede
reproducir la tabla final. No contiene los tokens, solo una huella corta de cada uno.

```bash
make respaldo-sakbe                                        # crea data/respaldos/sakbe_cache_<fecha>.sqlite.gz
make restaurar-sakbe                                       # baja el último respaldo publicado
make restaurar-sakbe ARCHIVO=~/Downloads/sakbe_cache_<fecha>.sqlite.gz
```

- `respaldo-sakbe` registra el respaldo en `catalog/respaldos.csv` (huella del archivo y de su contenido). El
  archivo se publica como archivo del Release de la versión en GitHub, su URL se anota en la columna `url` del
  registro y el registro se sube a git.
- `restaurar-sakbe` sin `ARCHIVO` baja el último respaldo publicado; con `ARCHIVO=...` usa uno ya descargado. En
  los dos casos revisa que sea un respaldo registrado e intacto antes de colocarlo en `data/interim/`. Si ya hay un
  caché distinto, no lo reemplaza; con `FORZAR=1` lo reemplaza y guarda una copia del anterior.
- `make reproducir` (o `health_data.reproducir`) lo hace solo si el caché falta, antes de correr el pipeline.
- `make clean-data` no borra el caché ni los respaldos.

### Estado actual del ruteo

Para cada localidad se eligen los **2 establecimientos más cercanos en línea
recta** por nivel de atención y se mide con SAKBÉ la ruta real por carretera a
cada uno; se conserva el de menor tiempo. Si SAKBÉ no ubica a un establecimiento en
su red o no da ruta hacia él, se usa el siguiente más cercano (hasta 3 de respaldo). Las localidades se procesan de mayor a
menor población.

```bash
make rutas         # consulta SAKBÉ hasta agotar la cuota del día; reanudable
make data          # reconstruye la tabla usando solo rutas en caché (sin gastar cuota)
```

El ruteo está completo (18 de octubre de 2026): 7,239 localidades tienen ambos
niveles medidos con SAKBÉ, 2 solo uno y 56 ninguno porque no tienen carretera
cercana. A esas 58 localidades (241 habitantes) se les asigna con CONEVAL el
nivel que falta (ver abajo). Las localidades aún no consultadas también usan ese
respaldo; la estimación por línea recta queda solo como último recurso. La
columna `routing_status` indica el origen de cada fila:

| Valor | Significado |
|---|---|
| `ok` | Ambos niveles medidos con SAKBÉ |
| `parcial` | Solo un nivel medido con SAKBÉ (SAKBÉ no ubica en su red a los candidatos del otro); el otro, con CONEVAL |
| `sin_ruta` | SAKBÉ no encontró carretera cercana; tiempo asignado con CONEVAL |
| `estimado` | Aún no consultada; tiempo asignado con CONEVAL (o la estimación, si faltan datos) |

**Localidades excluidas.** Las 3 localidades de la Isla del Tiburón (16 habitantes) se excluyen del ruteo y
del análisis: no tienen acceso por carretera y parecen campamentos de pesca, no localidades permanentes. La
lista y el motivo están en `config/fuentes_health.yaml` (`localidades_excluidas`).

**Respaldo con CONEVAL.** A los niveles sin ruta SAKBÉ (localidades `sin_ruta`, `parcial` o `estimado`) se les
asigna la mediana del tiempo y la distancia medidos con SAKBÉ en las localidades del mismo municipio y con la
misma categoría de tiempo al centro de servicios de CONEVAL (si son menos de 5, la mediana estatal de esa
categoría, también con al menos 5). Con validación cruzada contra las rutas reales, en localidades a 2 km o más
de carretera pavimentada acierta el lado del umbral en ~90 % (hospital, 120 min) y ~83 % (centro de salud,
60 min).

**Estimación por línea recta (último recurso).** Si tampoco hay rutas suficientes para el respaldo, se usa la
distancia en línea recta × un factor de rodeo, a velocidades por tramo. Se calibró con las 7,213 rutas SAKBÉ
de Sonora (antes: factor 1.28 y 35, 50, 70 y 85 km/h, que subestimaba ~40 min al hospital en zonas alejadas):

| Nivel | Factor de rodeo | Velocidad por tramo (≤ 5, 5–25, 25–60, > 60 km) |
|---|---|---|
| Centro de salud | 1.57 | 37, 49, 48 y 47 km/h |
| Hospital | 1.40 | 39, 51, 59 y 62 km/h |

En localidades alejadas acierta el umbral en ~80–82 %, contra ~72 % de la anterior y ~83–90 % del respaldo con
CONEVAL. Ni SAKBÉ ni la estimación miden cómo maneja la gente en cada lugar: SAKBÉ asigna a cada tramo una
velocidad según el tipo de vía, igual en todo el estado.

`primary_method` y `secondary_method` indican `sakbe`, `coneval` o `estimado` por nivel, y
`routing_consulted_at` la fecha de consulta. El contrato de la tabla final exige al menos 95 % de localidades en
`ok` y avisa debajo de 99 %.

## Alcance y limitaciones

El proyecto mide accesibilidad geográfica potencial: el tiempo de traslado en automóvil en condiciones óptimas
al establecimiento más cercano. No mide costos, calidad, capacidad hospitalaria, disponibilidad de medicamentos,
transporte público ni el tiempo dentro del establecimiento (espera y atención), que se analizará después. Para
quien no tiene vehículo, el tiempo real es mayor.

Estar cerca tampoco garantiza atención. Los 917 establecimientos incluyen públicos (576) y privados (341), y el
análisis no distingue a cuáles puede acudir cada persona. Para 2,419 localidades, con 1.05 millones de habitantes,
el hospital más cercano es privado; entre las que tienen acceso comprometido son 389, con 11,330 personas, más de
la mitad. Si solo se contaran los hospitales públicos, no habría menos personas con acceso comprometido, y
probablemente habría más.

Las 58 localidades sin ruta SAKBÉ en algún nivel (241 habitantes) usan un respaldo con CONEVAL, que es una
aproximación, y se excluyen 3 localidades de la Isla del Tiburón sin acceso por carretera. Los resultados
difundidos deben citar a INEGI y a la API de Ruteo, como piden sus condiciones de uso.

## Cómo contribuir

Las convenciones de ramas, commits, pull requests y versiones están en [CONTRIBUTING.md](CONTRIBUTING.md).
Los cambios de cada versión están en [CHANGELOG.md](CHANGELOG.md).

### Integración continua

En cada pull request y en cada cambio a `main`, GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml))
corre dos trabajos:

- **Pruebas y lint:** Ruff y pytest en Python 3.12.
- **Imagen de Docker:** construye la imagen como lo haría un tercero, corre las pruebas dentro de ella y levanta el
  tablero para comprobar que responde.

Un PR no se puede fusionar si alguno falla. El CI no tiene los datos (`data/` no está en git), así que las pruebas
que leen datos reales se saltan ahí y corren en las computadoras del equipo; la calidad de los datos reales la
revisan los contratos en cada `make data`.

## Equipo

Proyecto académico de la Maestría en Ciencia de Datos de la Universidad de Sonora.

Parte del código y de la documentación se desarrolló con apoyo de [Claude Code](https://www.anthropic.com/claude-code)
(Anthropic). Las decisiones del proyecto fueron del equipo, que revisó y verificó cada resultado.
