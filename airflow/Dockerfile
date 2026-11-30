# Imagen de Airflow de Rutas del Sur: Airflow 3.1 + providers + Cosmos + dbt-databricks + DAGs + proyecto dbt.
FROM apache/airflow:3.1.3-python3.12
USER root
COPY src /opt/rutas/src
COPY pyproject.toml README.md /opt/rutas/
COPY contratos /opt/rutas/contratos
USER airflow
COPY airflow/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
      --constraint https://raw.githubusercontent.com/apache/airflow/constraints-3.1.3/constraints-3.12.txt \
 && pip install --no-cache-dir --no-deps /opt/rutas
COPY airflow/dags /opt/airflow/dags
COPY dbt /opt/airflow/dbt
ENV RUTAS_DBT_DIR=/opt/airflow/dbt RUTAS_CONTRATO_DATOS=/opt/rutas/contratos/datos/transportistas.yml
# manifest.json para que Cosmos renderice el grafo de dbt sin ejecutar `dbt ls` en cada parseo de DAGs
RUN cd /opt/airflow/dbt && DBT_DATABRICKS_HOST=x DBT_DATABRICKS_HTTP_PATH=x DBT_DATABRICKS_TOKEN=x \
    dbt deps --profiles-dir . && dbt parse --profiles-dir . --target databricks
