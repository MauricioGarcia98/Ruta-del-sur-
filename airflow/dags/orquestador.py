"""Orquestador de Rutas del Sur: cuando llegan datos nuevos a la landing, dispara Databricks y dbt en orden.

  [Asset portales | reclamos | publicos]
      → lakeflow_refresh   (job de Databricks: pipelines bronze/silver; el CDC de OMS/WMS y el GPS corren solos)
      → ia_documentos      (job: ai_parse_document + ai_extract de facturas nuevas, clasificación de reclamos)
      → dbt (Cosmos: un task por modelo/test, con el linaje de dbt visible en Airflow) → gold (conciliación, penalidades)
      → calidad            (job: controles, frescura, SLOs)
Por qué Airflow y no Lakeflow Jobs: la mitad del trabajo está fuera de Databricks (SFTP, APIs, mails) y cada fuente
tiene sus horarios y reintentos; Databricks queda como motor (ADR-002).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path

from airflow.providers.databricks.operators.databricks import DatabricksRunNowOperator
from airflow.sdk import DAG, Asset, AssetAny

DBT_DIR = Path(os.getenv("RUTAS_DBT_DIR", Path(__file__).resolve().parents[2] / "dbt"))
DBT_BIN = os.getenv("RUTAS_DBT_BIN", "dbt")  # venv propio de dbt (sus dependencias chocan con las de Airflow)
WAREHOUSE = os.getenv("RUTAS_WAREHOUSE_ID", "")


def _token_dbt(context) -> None:
    """dbt-databricks se autentica con un token de Entra ID fresco (identidad del pod): sin PAT guardados.
    El subproceso de dbt hereda el entorno (append_env=True)."""
    if not os.environ.get("DBT_DATABRICKS_TOKEN"):
        from rutas_comun.landing import token_databricks
        os.environ["DBT_DATABRICKS_TOKEN"] = os.environ.get("DATABRICKS_TOKEN") or token_databricks()


def dbt_group(dag):
    from cosmos import DbtTaskGroup, ExecutionConfig, ProfileConfig, ProjectConfig, RenderConfig
    from cosmos.constants import InvocationMode, LoadMode, TestBehavior

    return DbtTaskGroup(
        group_id="dbt_gold",
        project_config=ProjectConfig(DBT_DIR, manifest_path=DBT_DIR / "target" / "manifest.json"),
        profile_config=ProfileConfig(profile_name="rutas_del_sur", target_name="databricks",
                                     profiles_yml_filepath=DBT_DIR / "profiles.yml"),
        execution_config=ExecutionConfig(dbt_executable_path=DBT_BIN, invocation_mode=InvocationMode.SUBPROCESS),
        render_config=RenderConfig(load_method=LoadMode.DBT_MANIFEST, test_behavior=TestBehavior.AFTER_EACH),
        operator_args={"append_env": True, "pre_execute": _token_dbt, "install_deps": True},
        dag=dag,
    )


with DAG("orquestador", schedule=AssetAny(Asset("rutas://landing/portales"), Asset("rutas://landing/reclamos")),
         start_date=datetime(2026, 1, 1), catchup=False, max_active_runs=1, tags=["orquestacion", "databricks", "dbt"],
         default_args={"owner": "data_engineers", "retries": 2, "retry_delay": timedelta(minutes=5),
                       "databricks_conn_id": "databricks_default"}, doc_md=__doc__) as dag:
    lakeflow = DatabricksRunNowOperator(task_id="lakeflow_refresh", job_name="rutas_lakeflow_refresh")
    ia = DatabricksRunNowOperator(task_id="ia_documentos", job_name="rutas_ia_documentos")
    calidad = DatabricksRunNowOperator(task_id="calidad", job_name="rutas_calidad", trigger_rule="all_done")
    if (DBT_DIR / "target" / "manifest.json").exists():
        lakeflow >> ia >> dbt_group(dag) >> calidad
    else:  # sin manifest (p.ej. entorno sin dbt): dbt corre como job de Databricks
        dbt_job = DatabricksRunNowOperator(task_id="dbt_gold", job_name="rutas_dbt")
        lakeflow >> ia >> dbt_job >> calidad
