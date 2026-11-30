"""Configuración de Databricks que no va en Terraform ni en el bundle.

    python scripts/plataforma/databricks_setup.py setup        # Azure: Lakeflow Connect (OMS/WMS), system tables, usuario de capturas
    python scripts/plataforma/databricks_setup.py demo         # workspace sin Azure: catálogos, esquemas y volúmenes por SQL
    python scripts/plataforma/databricks_setup.py teardown     # borra lo que creó `setup`

Lakeflow Connect para bases de datos son DOS pipelines: un gateway (cómputo clásico, lee el WAL de Postgres o las
tablas de CDC de SQL Server y deja los cambios en un Volume) y un pipeline de ingesta (serverless, aplica los cambios
en Delta con historia SCD 2). Las conexiones de Unity Catalog guardan las credenciales (que vienen de Key Vault): por eso
se crean acá y no en el bundle, que no debe tener secretos.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

from databricks.sdk import WorkspaceClient

ENTORNO = os.getenv("ENTORNO", "dev")
CAT_OP = os.getenv("CAT_OPERACIONES", f"rds_operaciones_{ENTORNO}")
CAT_FIN = os.getenv("CAT_FINANZAS", f"rds_finanzas_{ENTORNO}")
CAT_COM = os.getenv("CAT_COMERCIAL", f"rds_comercial_{ENTORNO}")
ESQUEMAS = {CAT_OP: ["raw", "bronze", "silver", "gold", "ops", "ingesta_staging"], CAT_FIN: ["raw", "silver", "gold", "agentes"],
            CAT_COM: ["silver", "gold"]}
GRUPOS = ["data_engineers", "finanzas_analistas", "comercial_analistas", "operaciones_analistas", "compras_aprobadores",
          "pii_readers", "directorio"]  # en Azure los crea Terraform


def warehouse(w: WorkspaceClient) -> str:
    if os.getenv("DATABRICKS_WAREHOUSE_ID"):
        return os.environ["DATABRICKS_WAREHOUSE_ID"]
    return next(x.id for x in w.warehouses.list() if x.enable_serverless_compute)


def sql(w: WorkspaceClient, stmt: str, wh: str | None = None) -> list:
    r = w.statement_execution.execute_statement(statement=stmt, warehouse_id=wh or warehouse(w), wait_timeout="50s")
    while r.status.state.value in ("PENDING", "RUNNING"):
        time.sleep(3)
        r = w.statement_execution.get_statement(r.statement_id)
    if r.status.state.value != "SUCCEEDED":
        raise RuntimeError(f"{stmt[:80]}… → {r.status.error.message if r.status.error else r.status.state}")
    return r.result.data_array if r.result and r.result.data_array else []


def kv(nombre: str) -> str:
    return subprocess.check_output(["az", "keyvault", "secret", "show", "--vault-name", os.environ["KEY_VAULT"], "-n", nombre,
                                    "--query", "value", "-o", "tsv"], text=True).strip()


# ----------------------------------------------------------------------------------------------- demo (sin Azure)
def demo(w: WorkspaceClient) -> None:
    """Catálogos con el storage por defecto del metastore (Default Storage), esquemas y volúmenes."""
    wh = warehouse(w)
    for cat, esquemas in ESQUEMAS.items():
        sql(w, f"CREATE CATALOG IF NOT EXISTS {cat} COMMENT 'Rutas del Sur ({ENTORNO})'", wh)
        for s in esquemas:
            sql(w, f"CREATE SCHEMA IF NOT EXISTS {cat}.{s}", wh)
    sql(w, f"CREATE VOLUME IF NOT EXISTS {CAT_OP}.raw.landing COMMENT 'Lo que traen Airflow y los incidentes'", wh)
    sql(w, f"CREATE VOLUME IF NOT EXISTS {CAT_FIN}.raw.documentos COMMENT 'Contratos, adendas y facturas PDF'", wh)
    existentes = {g.display_name for g in w.groups.list(attributes="displayName")}
    for g in GRUPOS:
        if g not in existentes:
            w.groups.create(display_name=g)
    print(f"catálogos {CAT_OP}, {CAT_FIN}, {CAT_COM} y {len(GRUPOS)} grupos listos (warehouse {wh})")


# ----------------------------------------------------------------------------------------------- Azure
def conexiones(w: WorkspaceClient) -> None:
    from databricks.sdk.service.catalog import ConnectionType
    dsn = kv("oms-pg-dsn")  # postgresql://user:pass@host:5432/oms?sslmode=require
    user, rest = dsn.split("://", 1)[1].split(":", 1)
    password, hostpart = rest.rsplit("@", 1)
    host = hostpart.split(":")[0]
    defs = {
        "rds_oms_postgres": (ConnectionType.POSTGRESQL, {"host": host, "port": "5432", "user": user, "password": password}),
        "rds_wms_sqlserver": (ConnectionType.SQLSERVER, {"host": os.environ["WMS_SQL_SERVER"], "port": "1433", "user": "rdsadmin",
                                                         "password": kv("wms-sql-password"), "trustServerCertificate": "false"}),
    }
    existentes = {c.name for c in w.connections.list()}
    for nombre, (tipo, opts) in defs.items():
        if nombre in existentes:
            w.connections.update(nombre, options=opts)
        else:
            w.connections.create(name=nombre, connection_type=tipo, options=opts, comment="Rutas del Sur: fuente para Lakeflow Connect")
        print(f"conexión {nombre} ({tipo.value})")


def lakeflow_connect(w: WorkspaceClient) -> None:
    from databricks.sdk.service import pipelines as P
    existentes = {p.name: p.pipeline_id for p in w.pipelines.list_pipelines()}
    fuentes = [  # (conexión, base, esquema, tabla origen, tabla destino)
        ("rds_oms_postgres", "oms", "oms", "ordenes", "oms_ordenes"),
        ("rds_wms_sqlserver", "wms", "wms", "despachos", "wms_despachos"),
    ]
    for conn, db, esquema, tabla, destino in fuentes:
        gw_name, ing_name = f"rds_gateway_{db}_{ENTORNO}", f"rds_ingesta_{db}_{ENTORNO}"
        if gw_name not in existentes:
            gw = w.pipelines.create(name=gw_name, catalog=CAT_OP, gateway_definition=P.IngestionGatewayPipelineDefinition(
                connection_name=conn, gateway_storage_catalog=CAT_OP, gateway_storage_schema="ingesta_staging",
                gateway_storage_name=f"gw_{db}"), continuous=True)
            existentes[gw_name] = gw.pipeline_id
        if ing_name not in existentes:
            ing = w.pipelines.create(name=ing_name, catalog=CAT_OP, schema="bronze", serverless=True, continuous=False,
                                     ingestion_definition=P.IngestionPipelineDefinition(
                ingestion_gateway_id=existentes[gw_name],
                objects=[P.IngestionConfig(table=P.TableSpec(
                    source_catalog=db, source_schema=esquema, source_table=tabla, destination_catalog=CAT_OP,
                    destination_schema="bronze", destination_table=destino,
                    table_configuration=P.TableSpecificConfig(scd_type=P.TableSpecificConfigScdType.SCD_TYPE_2)))]))
            existentes[ing_name] = ing.pipeline_id
        w.pipelines.start_update(existentes[ing_name])
        print(f"Lakeflow Connect {db}: gateway {existentes[gw_name]} · ingesta {existentes[ing_name]}")


def system_tables(w: WorkspaceClient) -> None:
    """Habilita los esquemas de system tables que usa el tablero de costos y auditoría (si el metastore lo permite)."""
    ms = w.metastores.current().metastore_id
    for s in ["access", "billing", "lakeflow", "query"]:
        try:
            w.api_client.do("PUT", f"/api/2.0/unity-catalog/metastores/{ms}/systemschemas/{s}")
        except Exception as e:  # noqa: BLE001
            print(f"system.{s}: {str(e)[:80]}")


def setup(w: WorkspaceClient) -> None:
    conexiones(w)
    lakeflow_connect(w)
    system_tables(w)


def permisos_app(w: WorkspaceClient) -> None:
    """El service principal de la app lee las propuestas del agente (Lakebase lo da el recurso `database` del bundle).
    Correr después de agentes/reclamos/proponer.py (que crea la tabla)."""
    sp = w.apps.get(f"rutas-reclamos-{ENTORNO}").service_principal_client_id
    for s in [f"GRANT USE CATALOG ON CATALOG {CAT_FIN} TO `{sp}`", f"GRANT USE SCHEMA ON SCHEMA {CAT_FIN}.agentes TO `{sp}`",
              f"GRANT SELECT ON TABLE {CAT_FIN}.agentes.reclamos_propuestos TO `{sp}`"]:
        sql(w, s)
    print(f"permisos de la app ({sp}) listos")


def teardown(w: WorkspaceClient) -> None:
    for p in w.pipelines.list_pipelines():
        if p.name.startswith(("rds_gateway_", "rds_ingesta_")):
            w.pipelines.delete(p.pipeline_id)
            print(f"pipeline borrado: {p.name}")
    for c in w.connections.list():
        if c.name.startswith("rds_"):
            w.connections.delete(c.name)
    for app in w.apps.list():
        if app.name.startswith("rutas-"):
            w.apps.delete(app.name)


if __name__ == "__main__":
    accion = sys.argv[1] if len(sys.argv) > 1 else "setup"
    {"setup": setup, "demo": demo, "teardown": teardown, "permisos-app": permisos_app}[accion](WorkspaceClient())
