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

import json
import os
import secrets
import string
import subprocess
import sys
import time
import urllib.error
import urllib.request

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


def lakeflow_connect(w: WorkspaceClient) -> bool:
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
        print(f"Lakeflow Connect {db}: gateway {existentes[gw_name]} · ingesta {existentes[ing_name]}")
        if not esperar_gateway(w, existentes[gw_name]):
            return False
        w.pipelines.start_update(existentes[ing_name])
    return True


def esperar_gateway(w: WorkspaceClient, pid: str, minutos: int = 25) -> bool:
    """El gateway usa cómputo clásico (consume cuota de VMs de la suscripción). Si no arranca, se informa la causa."""
    fin = time.time() + minutos * 60
    while time.time() < fin:
        p = w.pipelines.get(pid)
        ult = (p.latest_updates or [None])[0]
        estado = ult.state.value if ult and ult.state else ""
        if estado == "RUNNING":
            return True
        if estado in ("FAILED", "CANCELED"):
            for e in w.pipelines.list_pipeline_events(pid, max_results=50):
                if e.level and e.level.value == "ERROR":
                    print(f"::warning::gateway sin cómputo: {e.message[:300]}")
                    break
            return False
        time.sleep(30)
    print("::warning::el gateway no llegó a RUNNING a tiempo")
    return False


def system_tables(w: WorkspaceClient) -> None:
    """Habilita los esquemas de system tables que usa el tablero de costos y auditoría (si el metastore lo permite)."""
    ms = w.metastores.current().metastore_id
    for s in ["access", "billing", "lakeflow", "query"]:
        try:
            w.api_client.do("PUT", f"/api/2.0/unity-catalog/metastores/{ms}/systemschemas/{s}")
        except Exception as e:  # noqa: BLE001
            print(f"system.{s}: {str(e)[:80]}")


CAP_NICK = "capturas-rutas"


def gh_env(clave: str, valor: str, secreto: bool = False) -> None:
    if secreto and os.getenv("GITHUB_ACTIONS"):
        print(f"::add-mask::{valor}")
    if os.getenv("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a") as f:
            f.write(f"{clave}={valor}\n")


def graph(method: str, path: str, body: dict | None = None) -> dict:
    token = subprocess.check_output(["az", "account", "get-access-token", "--resource-type", "ms-graph", "--query", "accessToken",
                                     "-o", "tsv"], text=True).strip()
    req = urllib.request.Request(f"https://graph.microsoft.com/v1.0{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}


def demo_user(w: WorkspaceClient) -> str:
    """Usuario temporal de Entra ID para las capturas de la interfaz web (la UI pide login; el service principal no puede).
    La clave nunca sale del job: va a Key Vault y a una variable enmascarada. `teardown` lo borra. (Mismo esquema que
    AndesCrédito, que ya resolvió el segundo factor con TOTP en scripts/render/databricks_ui.js.)"""
    upn = f"{CAP_NICK}@{os.environ['AZURE_DOMAIN']}"
    kv = os.environ.get("KEY_VAULT")
    password = "Aa1!" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(28))
    oid_nuevo = None
    try:
        guardada = kv and subprocess.run(["az", "keyvault", "secret", "show", "--vault-name", kv, "-n", "capturas-pass", "--query",
                                          "value", "-o", "tsv"], capture_output=True, text=True).stdout.strip()
        u = graph("GET", f"/users/{upn}")
        if guardada:
            password = guardada
        else:
            graph("DELETE", f"/users/{u['id']}")
            time.sleep(10)
            raise urllib.error.HTTPError(upn, 404, "recrear", None, None)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        nuevo = graph("POST", "/users", {"accountEnabled": True, "displayName": "Capturas Rutas del Sur (temporal)", "mailNickname": CAP_NICK,
                                 "userPrincipalName": upn, "usageLocation": "AR",
                                 "passwordProfile": {"forceChangePasswordNextSignIn": False, "password": password}})
        oid_nuevo = nuevo.get("id")
        if kv:
            for n, v in [("capturas-pass", password), ("capturas-totp", "none")]:
                subprocess.run(["az", "keyvault", "secret", "set", "--vault-name", kv, "-n", n, "--value", v, "-o", "none"], check=True)
    from databricks.sdk.service import iam
    users = list(w.users.list(filter=f'userName eq "{upn}"'))
    uid = users[0].id if users else w.users.create(user_name=upn, display_name="Capturas Rutas del Sur").id
    admins = next(iter(w.groups.list(filter='displayName eq "admins"')))
    w.groups.patch(admins.id, operations=[iam.Patch(op=iam.PatchOp.ADD, path="members", value=[{"value": uid}])],
                   schemas=[iam.PatchSchema.URN_IETF_PARAMS_SCIM_API_MESSAGES_2_0_PATCH_OP])
    for cat in ESQUEMAS:
        sql(w, f"GRANT USE CATALOG, USE SCHEMA, SELECT, EXECUTE, READ VOLUME ON CATALOG {cat} TO `{upn}`")
    if os.getenv("RG") and os.getenv("AZURE_SUBSCRIPTION_ID"):  # Reader en el resource group: capturas del portal de Azure
        oid = oid_nuevo
        for _ in range(12):  # Entra ID tarda en replicar un usuario recién creado (404 en el primer GET)
            if oid:
                break
            try:
                oid = graph("GET", f"/users/{upn}")["id"]
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                time.sleep(10)
        subprocess.run(["az", "role", "assignment", "create", "--assignee-object-id", oid, "--assignee-principal-type", "User",
                        "--role", "Reader", "--scope", f"/subscriptions/{os.environ['AZURE_SUBSCRIPTION_ID']}/resourceGroups/{os.environ['RG']}",
                        "-o", "none"], check=False)
    gh_env("CAP_USER", upn)
    gh_env("CAP_PASS", password, secreto=True)
    totp = kv and subprocess.run(["az", "keyvault", "secret", "show", "--vault-name", kv, "-n", "capturas-totp", "--query", "value",
                                  "-o", "tsv"], capture_output=True, text=True).stdout.strip()
    if totp and totp != "none":
        gh_env("CAP_TOTP", totp, secreto=True)
    return upn


def setup(w: WorkspaceClient) -> None:
    ok = False
    if os.getenv("PERFIL", "economico") == "completo":
        try:
            conexiones(w)
            ok = lakeflow_connect(w)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::Lakeflow Connect no disponible: {str(e)[:300]}")
    # Sin gateway (p. ej. cuota de VMs 0 en la suscripción): el mismo log de CDC llega como archivos y lo aplica AUTO CDC
    modo = "conectores" if ok else "archivos"
    print(f"modo de fuentes: {modo}")
    gh_env("MODO_FUENTES", modo)
    system_tables(w)
    if os.getenv("AZURE_DOMAIN"):
        try:
            print(f"usuario de capturas: {demo_user(w)}")
        except Exception as e:  # noqa: BLE001 - sin consentimiento de Graph: quedan las evidencias de la API
            print(f"::warning::sin usuario de capturas ({str(e)[:200]}): solo evidencias desde la API")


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
    if os.getenv("AZURE_DOMAIN"):
        try:
            graph("DELETE", f"/users/{CAP_NICK}@{os.environ['AZURE_DOMAIN']}")
            print("usuario de capturas borrado")
        except urllib.error.HTTPError:
            pass


if __name__ == "__main__":
    accion = sys.argv[1] if len(sys.argv) > 1 else "setup"
    {"setup": setup, "demo": demo, "teardown": teardown, "permisos-app": permisos_app}[accion](WorkspaceClient())
