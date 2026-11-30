# 07 — Airflow 3: un DAG por transportista

`airflow/dags/portales.py` genera 8 DAGs con funciones fábrica (`dag_sftp`, `dag_api`, `dag_mail`). Cada uno:

1. Calcula la fecha reportada (el archivo de cada mañana es del día anterior; un backfill la fuerza con `conf`).
2. Trae el archivo (SFTP con reintentos cada 20 min; API recorriendo el paginado; buzón con adjuntos).
3. `guardar_portal`: valida el contrato de datos, guarda crudo + normalizado con **nombre por hash** (idempotencia).
4. Publica el Asset `rutas://landing/portales`, que dispara el orquestador.

## Errores reales al construirlo

- `conn` es una clave reservada del contexto de Airflow: no se puede usar como parámetro con default en una tarea.
- En Airflow 3 un run manual puede no tener `logical_date`: se usa `dag_run.run_after`.
- Las Variables con guion (`fuentes-url`) no funcionan como `AIRFLOW_VAR_*`. El backend de Key Vault convierte `_` en
  `-`, así que la convención es `fuentes_url` en el código y `airflow-variables-fuentes-url` en Key Vault.
- `dag.test()` parecía colgado: la tarea fallaba y quedaba esperando el reintento de 10 minutos.

```bash
.venv-airflow/bin/pytest -q airflow/tests     # DagBag, clientes contra las APIs simuladas, dag.test de punta a punta
```
