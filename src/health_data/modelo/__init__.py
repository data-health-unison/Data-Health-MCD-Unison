"""Modelo de tiempo de traslado por carretera.

Predice cuántos minutos se tarda en automóvil de una localidad a otro punto de Sonora, sin consultar la API
de Ruteo de INEGI. Se entrena con las rutas que SAKBÉ ya midió (``data/processed/rutas_entrenamiento.parquet``)
y lo usa la simulación "¿y si se abre un centro de salud aquí?". No reemplaza al ruteo en la tabla final.

- ``variables``: arma las variables de cada par origen–destino (las mismas para entrenar y para simular).
- ``entrenar``: validación cruzada por municipio contra la fórmula calibrada, registro en MLflow y
  exportación del ganador a ``models/tiempo_traslado/`` con su ficha (``make entrenar``).
- ``predecir``: carga el modelo exportado y predice.
"""
