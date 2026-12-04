PYTHON ?= $(shell which python3.12 2>/dev/null || which python3)
VENV   := .venv
PY     := $(VENV)/bin/python

.PHONY: help install install-datos venv reproducir entrenar monitorear mlflow-ui paquete-tablero data reprocesar validar reporte docs-calidad rutas download respaldo-sakbe restaurar-sakbe configurar-almacen versionar-crudos subir-crudos bajar-crudos app test lint fmt clean clean-data \
        docker-build docker-reproducir docker-entrenar docker-app docker-data docker-reprocesar docker-validar docker-rutas docker-download docker-respaldo-sakbe \
        docker-restaurar-sakbe docker-test docker-lint \
        docker-shell docker-down

help:
	@echo "Comandos locales:"
	@echo "  make install       Crea el entorno e instala dependencias"
	@echo "  make install-datos Instala DVC para versionar los datos crudos (solo el equipo)"
	@echo "  make reproducir    Reproduce todo desde cero: baja el caché de SAKBÉ publicado y corre el pipeline"
	@echo "  make data          Ejecuta el pipeline"
	@echo "  make entrenar      Entrena y evalúa el modelo de tiempo de traslado, lo registra en MLflow y lo exporta"
	@echo "  make monitorear    Revisa si el modelo sigue vigente: deriva de sus datos y desempeño con rutas nuevas"
	@echo "  make mlflow-ui     Abre la interfaz de MLflow (requiere instalar mlflow completo, ver README)"
	@echo "  make paquete-tablero Empaca los datos que lee el tablero, para adjuntarlos al Release"
	@echo "  make reprocesar    Ejecuta el pipeline regenerando lo procesado (sin descargar)"
	@echo "  make validar       Valida las tablas de data/processed contra sus contratos"
	@echo "  make reporte       Regenera el reporte de calidad de la última corrida"
	@echo "  make docs-calidad  Regenera references/reglas_de_calidad.md desde los contratos"
	@echo "  make rutas         Consulta SAKBÉ (gasta cuota; reanudable)"
	@echo "  make download      Descarga una fuente (FUENTE=SALUD-001)"
	@echo "  make respaldo-sakbe  Respalda el caché de SAKBÉ en data/respaldos/"
	@echo "  make restaurar-sakbe Restaura el último respaldo publicado (o ARCHIVO=ruta/al/respaldo.sqlite.gz)"
	@echo "  make configurar-almacen RUTA=...  Apunta DVC al almacén de los crudos en esta máquina (equipo)"
	@echo "  make versionar-crudos  Actualiza los punteros de DVC tras descargar crudos nuevos"
	@echo "  make subir-crudos      Sube los crudos al almacén"
	@echo "  make bajar-crudos      Baja los crudos exactos de este commit y verifica sus huellas"
	@echo "  make app           Levanta el tablero Streamlit"
	@echo "  make test          Ejecuta las pruebas"
	@echo "  make lint          Revisa el código con Ruff"
	@echo "  make fmt           Corrige el código con Ruff"
	@echo ""
	@echo "Comandos Docker:"
	@echo "  make docker-build  Construye la imagen"
	@echo "  make docker-reproducir Reproduce todo desde cero dentro de Docker"
	@echo "  make docker-entrenar Entrena el modelo dentro de Docker"
	@echo "  make docker-app    Levanta Streamlit"
	@echo "  make docker-data   Ejecuta el pipeline"
	@echo "  make docker-reprocesar Ejecuta el pipeline regenerando lo procesado"
	@echo "  make docker-validar Valida las tablas contra sus contratos"
	@echo "  make docker-rutas  Consulta SAKBÉ"
	@echo "  make docker-download Descarga una fuente (FUENTE=SALUD-001)"
	@echo "  make docker-respaldo-sakbe  Respalda el caché de SAKBÉ"
	@echo "  make docker-restaurar-sakbe Restaura el último respaldo publicado (o ARCHIVO=...)"
	@echo "  make docker-test   Ejecuta las pruebas"
	@echo "  make docker-lint   Revisa el código"
	@echo "  make docker-shell  Abre una terminal"
	@echo "  make docker-down   Detiene el contenedor"

venv:
	@if [ ! -x "$(PY)" ]; then \
		echo "Creando entorno virtual con $(PYTHON)"; \
		$(PYTHON) -m venv $(VENV); \
	fi

install: venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements.txt
	PYTHONPATH=src $(PY) -m health_data.visualization.exportar

install-datos: install
	$(PY) -m pip install -r requirements-datos.txt

reproducir: install
	PYTHONPATH=src $(PY) -m health_data.reproducir

data: install
	PYTHONPATH=src $(PY) -m health_data.pipeline

entrenar: install
	PYTHONPATH=src $(PY) -m health_data.modelo.entrenar

monitorear: install
	PYTHONPATH=src $(PY) -m health_data.modelo.monitoreo

paquete-tablero: install
	PYTHONPATH=src $(PY) -m health_data.paquete_tablero crear

# La interfaz no viene en mlflow-skinny: se instala aparte, solo en local (pip install mlflow).
# Puerto 5050 porque en macOS el 5000 lo ocupa AirPlay.
mlflow-ui:
	$(VENV)/bin/mlflow ui --backend-store-uri sqlite:///models/mlflow/mlflow.db --port 5050

reprocesar: install
	PYTHONPATH=src $(PY) -m health_data.pipeline --reprocesar

validar: install
	PYTHONPATH=src $(PY) -m health_data.validacion

reporte: install
	PYTHONPATH=src $(PY) -m health_data.reporte_calidad

docs-calidad: install
	PYTHONPATH=src $(PY) -m health_data.calidad.documentar

rutas: install
	PYTHONPATH=src $(PY) -m health_data.processing.ruteo --sakbe

download: install
	PYTHONPATH=src $(PY) -m health_data.ingestion.descarga $(FUENTE)

respaldo-sakbe: install
	PYTHONPATH=src $(PY) -m health_data.ingestion.respaldo_sakbe respaldar

restaurar-sakbe: install
	PYTHONPATH=src $(PY) -m health_data.ingestion.respaldo_sakbe restaurar $(if $(ARCHIVO),"$(ARCHIVO)") $(if $(FORZAR),--forzar)

# Versionado de los crudos con DVC (solo el equipo; requiere make install-datos)
configurar-almacen:
	@test -n "$(RUTA)" || { echo 'Falta la ruta: make configurar-almacen RUTA="/ruta/a/la/carpeta/del/equipo/dvc"'; exit 1; }
	PYTHONPATH=src $(PY) -m health_data.ingestion.versionado almacen "$(RUTA)"

versionar-crudos:
	PYTHONPATH=src $(PY) -m health_data.ingestion.versionado versionar

subir-crudos:
	PYTHONPATH=src $(PY) -m health_data.ingestion.versionado subir

bajar-crudos:
	PYTHONPATH=src $(PY) -m health_data.ingestion.versionado bajar

app: install
	PYTHONPATH=src $(VENV)/bin/streamlit run app.py

test: install
	PYTHONPATH=src $(PY) -m pytest tests/ -v

lint: install
	$(VENV)/bin/ruff check src/ tests/ app.py

fmt: install
	$(VENV)/bin/ruff check --fix src/ tests/ app.py
	$(VENV)/bin/ruff format src/ tests/ app.py

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache .ruff_cache
	find . -type d -name .ipynb_checkpoints -prune -exec rm -rf {} + 2>/dev/null || true

# Conserva el caché de SAKBÉ (días de cuota) y los respaldos; esos se borran a mano si de verdad se quiere
clean-data:
	rm -rf data/raw/*
	find data/interim -mindepth 1 ! -name .gitkeep ! -name 'sakbe_cache*.sqlite' -exec rm -rf {} +
	rm -rf data/processed/*
	@echo "Se conservaron el caché de SAKBÉ (data/interim/sakbe_cache.sqlite) y data/respaldos/."

docker-build:
	docker compose build

docker-reproducir:
	docker compose run --rm app python -m health_data.reproducir

docker-entrenar:
	docker compose run --rm app python -m health_data.modelo.entrenar

docker-rutas:
	docker compose run --rm app python -m health_data.processing.ruteo --sakbe

docker-app:
	docker compose up --build app

docker-data:
	docker compose run --rm app python -m health_data.pipeline

docker-reprocesar:
	docker compose run --rm app python -m health_data.pipeline --reprocesar

docker-validar:
	docker compose run --rm app python -m health_data.validacion

docker-download:
	docker compose run --rm app python -m health_data.ingestion.descarga $(FUENTE)

docker-respaldo-sakbe:
	docker compose run --rm app python -m health_data.ingestion.respaldo_sakbe respaldar

docker-restaurar-sakbe:
	docker compose run --rm app python -m health_data.ingestion.respaldo_sakbe restaurar $(if $(ARCHIVO),"$(ARCHIVO)") $(if $(FORZAR),--forzar)

docker-test:
	docker compose run --rm app python -m pytest tests/ -v

docker-lint:
	docker compose run --rm app ruff check src/ tests/ app.py

docker-shell:
	docker compose run --rm app bash

docker-down:
	docker compose down