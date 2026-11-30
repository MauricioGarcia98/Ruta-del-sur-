# Guía paso a paso

Dos caminos: **Azure completo** (un botón, capturas reales de la interfaz con un usuario temporal) o **workspace de
Databricks existente** (lo que produjo los resultados del README). Las imágenes de esta guía son evidencias renderizadas
desde la API del workspace real; las capturas de la interfaz de Azure las agrega el workflow `up` en `docs/capturas/azure/`.

## Camino A — Azure con un botón

1. Configuración de una sola vez: [docs/plataforma.md](plataforma.md) (OIDC + 5 variables + environment `azure`).
2. Actions → **plataforma** → Run workflow → `up` (o `accion: up` en `infra/estado.yml` + push).
3. Esperar ≈ 60 min. El job commitea las capturas en `docs/capturas/azure/` y las evaluaciones en `docs/evaluacion/`.
4. Revisar la app de aprobación (URL en el log del paso 7) y aprobar o rechazar los reclamos.
5. `down` (siempre).

## Camino B — workspace sin Azure {#workspace-sin-azure}

```bash
make install
export DATABRICKS_HOST=https://<workspace> DATABRICKS_WAREHOUSE_ID=<id>   # + auth del CLI
make seed                       # la empresa: 158 mil órdenes, 80 facturas PDF, 10 contratos
make deploy-demo                # catálogos, landing, bundle -t demo, bootstrap, Genie Agents
python agentes/reclamos/proponer.py --target demo --mes ultimo
python scripts/plataforma/databricks_setup.py permisos-app && databricks bundle run rutas_reclamos -t demo
python agentes/evaluacion/evaluar.py --target demo
python scripts/genie_eval.py --target demo
make evidencias
```

### 1. Pipeline Lakeflow (bronze → silver)
![pipeline](capturas/databricks/01-pipeline-lakeflow.png)

### 2. Jobs (con las fallas reales que hubo que corregir)
![jobs](capturas/databricks/02-jobs.png)

### 3. dbt sobre Databricks SQL
![dbt](capturas/databricks/03-dbt-build.png)

### 4. Facturas PDF leídas con IA vs. la verdad
![facturas](capturas/databricks/04-ia-facturas.png)

### 5. Genie de operaciones (modo agente)
![genie](capturas/databricks/05-genie-operaciones.png)

### 6. Reclamos propuestos por el agente
![reclamos](capturas/databricks/06-agente-reclamos.png)

### 7. La plataforma contra la verdad
![verdad](capturas/databricks/07-verificacion-verdad.png)

### 8. Evaluación con MLflow
![mlflow](capturas/databricks/08-evaluacion-mlflow.png)

## Camino C — solo local (sin nube)

```bash
make test           # biblioteca, simulador, APIs simuladas
make dbt-ci         # dbt completo contra DuckDB + verificación contra la verdad
make airflow-test   # DAGs (venv de Airflow)
docker compose -f airflow/docker-compose.yml up   # Airflow + APIs + SFTP en http://localhost:8080
```
