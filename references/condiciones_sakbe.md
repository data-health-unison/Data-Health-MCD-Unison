# Condiciones de uso de la API de Ruteo (SAKBÉ) del INEGI

Los tiempos y las distancias de traslado de este proyecto provienen de la **API de Ruteo (SAKBÉ v3.1) del Instituto
Nacional de Estadística y Geografía (INEGI)**. Su uso está sujeto a las condiciones y aclaraciones que publica el
INEGI en https://www.inegi.org.mx/servicios/Ruteo/, que se reproducen abajo tal como aparecen (consultadas el 29 de
noviembre de 2026), "y las notas vigentes que se publiquen en cada actualización".

## Condiciones de uso

1. Los sistemas o aplicaciones deben hacer referencia a la API de Ruteo y al INEGI Instituto Nacional de Estadística y
   Geografía, tanto en su nombre como sus logotipos.
2. De difundir los resultados en cualquier documento, reporte o medio de difusión, será obligación del usuario dar el
   crédito respectivo.
3. Se deben hacer las siguientes aclaraciones sobre su funcionalidad.

## Aclaraciones

a. La Red Nacional de Caminos es actualizada cada año y publicada el 15 de diciembre de ese mismo año. El grado de
   actualización estará sujeto a la disponibilidad de insumos al momento de su digitalización y a los objetivos
   considerados.

b. La base de datos de la API es actualizada con la versión más reciente de la Red Nacional de Caminos una vez que ha
   sido publicada el 15 de diciembre y en un plazo no mayor a una semana.

c. Las rutas generadas están condicionadas a las especificaciones técnicas de la Red Nacional de Caminos.

d. El tiempo estimado de traslado entre un origen y un destino, considera transitar en condiciones óptimas, de forma
   continua, sin semáforos, tráfico, inclemencias del clima, paradas por carga de combustible o cualquier factor que
   incremente el tiempo del viaje.

e. Las tarifas de peaje en casetas de autopistas, puentes o túneles, así como los precios de combustible, pueden
   diferir de los costos reales, debido al periodo que se requiere para su actualización en cada alza o cambio, aunado
   a la regionalización del costo de los combustibles.

f. Por lo general el incremento de tarifas de peaje se presenta en los primeros tres meses de cada año, pero por
   aniversario de operación de autopistas, los incrementos se presentan en el transcurso del año. Por tanto, la
   principal actualización en la RNC se realiza de enero a marzo, y se contempla sincronizarla en la API en tres
   tiempos: primera semana de abril, primera semana de julio, y primera semana de noviembre.

g. Tanto el producto espacial como el sistema son perfectibles, por lo que se contempla una actualización permanente
   orientada a la mejora continua.

h. Es responsabilidad del usuario el uso que se le pueda dar a los resultados de este simulador.

## Qué significan para este proyecto

- **Los tiempos son un piso, no el tiempo real (aclaración d).** Suponen manejar en condiciones óptimas, sin paradas
  ni tráfico. Quien viaja en transporte público, con un enfermo o por caminos de terracería tardará más. Por eso el
  proyecto habla de acceso **geográfico potencial**: si con tiempos óptimos una localidad ya queda lejos, en la
  práctica queda más lejos.
- **Las rutas tienen fecha (aclaraciones a, b y f).** Se consultaron del 16 al 18 de octubre de 2026, con la versión de
  la red que tenía la API en esos días. Cada 15 de diciembre hay una red nueva, y la API se sincroniza además en abril,
  julio y noviembre. El monitoreo del modelo de tiempo de
  traslado (`make monitorear`) y su política de reentrenamiento toman esa fecha como el momento de volver a rutear.
- **Peajes y combustible (aclaraciones e y f)** no se usan en el proyecto: solo el tiempo y la distancia.
- **Cómo cumplimos las condiciones 1 y 2:**
  - el tablero nombra a la API de Ruteo y al INEGI, con sus logotipos (`assets/`), en la barra lateral de todas sus
    vistas, y muestra estas condiciones en *Metodología y fuentes*;
  - el README, los Releases, el reporte de calidad, la ficha del modelo y el artículo del proyecto llevan el crédito.
- **El caché de respuestas de SAKBÉ** se publica en el Release de cada versión para que cualquiera pueda reproducir
  los resultados sin tokens. Las condiciones no prohíben redistribuirlo; se publica con este crédito y estas
  aclaraciones.

## Texto de crédito para copiar

**Corto** (pie de una gráfica, de un mapa o del tablero):

> Rutas y tiempos de traslado: API de Ruteo (SAKBÉ v3.1), INEGI. Tiempos en condiciones óptimas.

**Largo** (README, Releases, reportes y artículo):

> Las rutas, distancias y tiempos de traslado por carretera provienen de la API de Ruteo (SAKBÉ v3.1) del Instituto
> Nacional de Estadística y Geografía (INEGI), https://www.inegi.org.mx/servicios/Ruteo/, consultada del 16 al 18 de
> octubre de 2026. Los tiempos consideran transitar en condiciones óptimas, de forma continua, sin semáforos, tráfico,
> inclemencias del clima ni paradas; el tiempo real puede ser mayor. Las rutas están condicionadas a las
> especificaciones técnicas de la Red Nacional de Caminos, que el INEGI actualiza cada año.
