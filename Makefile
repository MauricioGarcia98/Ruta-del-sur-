# Atajos. Databricks: exportar DATABRICKS_HOST (+ auth) y DATABRICKS_WAREHOUSE_ID.
PY ?= .venv/bin/python
export PYTHONPATH := src:.

.PHONY: install test lint seed seed-ci dbt-ci airflow-test fuentes deploy-demo evidencias

install:            ## entorno local
	uv venv -p 3.12 && uv pip install -e '.[dev,simulador,fuentes,agentes]'

lint:
	$(PY) -m ruff check .

test:               ## biblioteca, simulador, fuentes, run_sql
	$(PY) -m pytest -q

seed:               ## la empresa completa a escala de demo (escenario revelado si existe)
	$(PY) -m simulador.run seed --escala 0.03 --reset

seed-ci:            ## empresa chica (escenario historia) en data/sim_ci: no pisa la demo
	RUTAS_SALIDA=data/sim_ci $(PY) -m simulador.run seed --escala 0.004 --escenario historia --sin-pdfs --reset

dbt-ci: seed-ci     ## dbt build contra DuckDB + verificación contra la verdad
	RUTAS_SALIDA=data/sim_ci $(PY) scripts/local_silver.py
	cd dbt && ../.venv/bin/dbt build --target ci --profiles-dir .
	RUTAS_SALIDA=data/sim_ci $(PY) scripts/verificar_contra_verdad.py --detalle

airflow-test:       ## DAGs (requiere .venv-airflow con airflow/requirements.txt)
	.venv-airflow/bin/pytest -q airflow/tests

fuentes:            ## APIs simuladas en http://localhost:8000
	$(PY) -m uvicorn fuentes.app.main:app --reload --port 8000

deploy-demo:        ## workspace sin Azure
	ENTORNO=demo $(PY) scripts/plataforma/databricks_setup.py demo
	$(PY) scripts/upload_landing.py --cat-operaciones rds_operaciones_demo --cat-finanzas rds_finanzas_demo
	databricks bundle deploy -t demo --var warehouse_id=$(DATABRICKS_WAREHOUSE_ID)
	databricks bundle run rutas_bootstrap -t demo --var warehouse_id=$(DATABRICKS_WAREHOUSE_ID)
	$(PY) agentes/desplegar.py --target demo
	cd app && databricks bundle deploy -t demo --var warehouse_id=$(DATABRICKS_WAREHOUSE_ID)

evidencias:
	$(PY) scripts/render/evidencias.py --target demo
