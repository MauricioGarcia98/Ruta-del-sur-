"""Capturas de la plataforma desplegada en Azure → docs/capturas/azure/ (las corre el workflow `up`).

1. Interfaz web de Azure Databricks con Playwright, logueado con el usuario temporal (scripts/render/databricks_ui.js):
   jobs, corrida del bootstrap, grafo del pipeline, dashboard publicado, catálogo y linaje, los tres Genie respondiendo,
   el experimento de MLflow y la app de aprobación.
2. Interfaz de Airflow (LoadBalancer del api-server; usuario admin del chart): DAGs, grafo del orquestador con Cosmos.
3. Portal de Azure (mismo usuario temporal, rol Reader en el resource group): resource group, Container Apps, Event Hubs,
   storage con SFTP, workspace de Databricks.
Los reportes armados con datos de la API (scripts/render/evidencias.py) van a docs/evidencias/api: no son capturas.
"""

from __future__ import annotations

import html
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from databricks.sdk import WorkspaceClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from agentes.comun import leer_ids  # noqa: E402

OUT = ROOT / "docs" / "capturas" / "azure"
TARGET = os.getenv("ENTORNO", "dev")
PREGUNTAS = {"genie": "¿Cómo evolucionó el costo por entrega mes a mes y por qué?",
             "genie_contratos": "¿Qué penalidad tiene Transportes Norte por entrega tarde en agosto de 2026?",
             "genie_reclamos": "Prepará el borrador de reclamo para TN en 2026-10"}


def targets(w: WorkspaceClient) -> list[dict]:
    """Pantallas reales de la interfaz: portal de Azure y workspace de Azure Databricks (orden = orden del recorrido)."""
    op, fin, com = (f"rds_{c}_{TARGET}" for c in ("operaciones", "finanzas", "comercial"))
    e = os.environ.get
    portal = f"https://portal.azure.com/#@{e('AZURE_DOMAIN', '')}/resource/subscriptions/{e('AZURE_SUBSCRIPTION_ID', '')}/resourceGroups/{e('RG', '')}"
    portal_t = [{"name": "10-portal-resource-group", "url": f"{portal}/overview", "wait": 20000}]
    for n, (prov, nombre, hoja) in enumerate([
            ("Microsoft.Databricks/workspaces", "dbw-rutasdelsur", "overview"),
            ("Microsoft.App/containerApps", "ca-rutasdelsu-airflow", "overview"),
            ("Microsoft.App/containerApps", "ca-rutasdelsu-fuentes", "overview"),
            ("Microsoft.EventHub/namespaces", e("EVENTHUBS_NAMESPACE"), "overview"),
            ("Microsoft.Storage/storageAccounts", e("STORAGE_ACCOUNT"), "sftp"),
            ("Microsoft.Storage/storageAccounts", e("STORAGE_ACCOUNT"), "containersList"),
            ("Microsoft.KeyVault/vaults", e("KEY_VAULT"), "secrets"),
            ("Microsoft.ContainerRegistry/registries", e("ACR"), "repositories")], start=11):
        if nombre:
            portal_t.append({"name": f"{n}-portal-{prov.split('/')[-1].lower()}-{hoja.lower()}", "url": f"{portal}/providers/{prov}/{nombre}/{hoja}",
                      "wait": 20000})
    t = [{"name": "30-ui-catalogo", "path": "/explore/data", "wait": 10000},
          {"name": "31-ui-volumen-landing", "path": f"/explore/data/volumes/{op}/raw/landing", "wait": 10000},
          {"name": "32-ui-volumen-documentos", "path": f"/explore/data/volumes/{fin}/raw/documentos", "wait": 10000}]
    pid = next((p.pipeline_id for p in w.pipelines.list_pipelines() if (p.name or "").startswith("rutas_lakeflow")), None)
    if pid:
        t.append({"name": "33-ui-pipeline-lakeflow", "path": f"/pipelines/{pid}", "wait": 15000})
    t.append({"name": "34-ui-jobs", "path": "/jobs", "wait": 8000})
    for n, nombre in enumerate(["rutas_bootstrap", "rutas_dbt", "rutas_ia_documentos", "rutas_calidad"], start=35):
        for j in w.jobs.list(name=nombre):
            run = next(iter(w.jobs.list_runs(job_id=j.job_id, completed_only=True)), None)
            if run:
                t.append({"name": f"{n}-ui-corrida-{nombre}", "path": f"/jobs/{j.job_id}/runs/{run.run_id}", "wait": 10000})
    t += [{"name": "40-ui-gold-finanzas", "path": f"/explore/data/{fin}/gold", "wait": 10000},
          {"name": "41-ui-linaje-penalidades", "path": f"/explore/data/{fin}/gold/penalidades_mensuales?activeTab=lineage", "wait": 15000},
          {"name": "42-ui-metric-view-costo", "path": f"/explore/data/{fin}/gold/mv_costo", "wait": 12000},
          {"name": "43-ui-metric-view-sla", "path": f"/explore/data/{op}/gold/mv_sla", "wait": 12000},
          {"name": "44-ui-reclamos-clientes", "path": f"/explore/data/{com}/gold", "wait": 10000},
          {"name": "45-ui-funciones-uc", "path": f"/explore/data/{fin}/gold?activeTab=functions", "wait": 10000}]
    dash = next((d for d in w.lakeview.list() if (d.display_name or "").startswith("Rutas del Sur")), None)
    if dash:
        w.lakeview.publish(dash.dashboard_id, warehouse_id=os.environ["DATABRICKS_WAREHOUSE_ID"], embed_credentials=True)
        t.append({"name": "46-ui-dashboard", "path": f"/dashboardsv3/{dash.dashboard_id}/published", "wait": 25000})
    ids = leer_ids(TARGET)
    for n, (clave, q) in enumerate(PREGUNTAS.items(), start=47):
        if ids.get(clave):
            t.append({"name": f"{n}-ui-{clave}", "path": f"/genie/rooms/{ids[clave]}", "wait": 8000, "genie": q, "genieWait": 150000})
    t += [{"name": "55-ui-mlflow", "path": "/ml/experiments", "wait": 10000},
          {"name": "56-ui-delta-sharing", "path": "/explore/sharing", "wait": 10000},
          {"name": "57-ui-sql-warehouse", "path": "/sql/warehouses", "wait": 8000},
          {"name": "58-ui-historial-consultas", "path": "/sql/history", "wait": 10000},
          {"name": "59-ui-apps", "path": "/apps", "wait": 8000},
          {"name": "60-ui-lakebase", "path": "/compute/database-instances", "wait": 10000}]
    app = next((a for a in w.apps.list() if a.name == f"rutas-reclamos-{TARGET}"), None)
    if app and app.url:
        t.append({"name": "61-ui-app-reclamos", "url": app.url, "wait": 15000})
    return t + portal_t  # el portal de Azure al final: su login puede pedir pasos extra y no debe comerse el tope


def airflow() -> None:
    """Capturas de la UI de Airflow 3 (Container Apps; usuario admin con la clave de Key Vault, solo durante `up`)."""
    url = os.getenv("AIRFLOW_URL")
    if not url:
        print("::warning::sin AIRFLOW_URL: sin capturas de Airflow")
        return
    sys.path.insert(0, str(ROOT / "scripts/plataforma"))
    from airflow_api import clave
    subprocess.run(["node", str(ROOT / "scripts/render/airflow_ui.js"), url, str(OUT)], check=False,
                   env={**os.environ, "AIRFLOW_PASS": clave()})


def recursos_azure() -> Path:
    rg = os.environ["RG"]
    rows = json.loads(subprocess.run(["az", "resource", "list", "-g", rg, "-o", "json"], check=True, capture_output=True, text=True).stdout)
    cuerpo = "".join(f"<tr><td><b>{html.escape(r['name'])}</b></td><td>{html.escape(r['type'])}</td><td>{html.escape(r.get('location', ''))}</td>"
                     f"<td>{html.escape((r.get('sku') or {}).get('name', '') or '')}</td></tr>" for r in sorted(rows, key=lambda r: r["type"]))
    p = ROOT / "docs" / "evidencias" / "api" / "html" / "39-azure-recursos.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"""<!doctype html><html><head><meta charset='utf-8'><style>body{{margin:0;background:#eef1f5;font-family:Segoe UI,sans-serif;padding:28px}}
.win{{max-width:1180px;margin:auto;border-radius:12px;overflow:hidden;box-shadow:0 18px 50px rgba(0,0,0,.18);background:#fff}}
.top{{background:#0f6cbd;color:#fff;padding:14px 22px;font-size:17px;font-weight:600}}table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{text-align:left;padding:6px 10px;border-bottom:1px solid #e3e7ec}}</style></head><body><div class='win'>
<div class='top'>Azure · resource group {html.escape(rg)} ({len(rows)} recursos) — leído de ARM, <code>down</code> lo borra entero</div>
<table><tr><th>Recurso</th><th>Tipo</th><th>Región</th><th>SKU</th></tr>{cuerpo}</table></div></body></html>""", encoding="utf-8")
    return p


def main() -> None:
    w = WorkspaceClient()
    OUT.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "scripts/render/evidencias.py", "--target", TARGET], cwd=ROOT, check=False)
    subprocess.run(["node", "scripts/render/screenshot.js", str(ROOT / "docs/evidencias/api"), str(recursos_azure())], cwd=ROOT, check=False)
    if not os.getenv("CAPTURAS_AIRFLOW_HECHAS"):  # el paso 7 las saca apenas termina de orquestar (SQLite efímero)
        airflow()
    repo = f"https://github.com/{os.getenv('GITHUB_REPOSITORY', 'MauricioGarcia98/Ruta-del-sur-')}"
    publicas = [f"01-github-repo={repo}"]
    if os.getenv("GITHUB_RUN_ID"):
        publicas.append(f"02-github-actions-up={repo}/actions/runs/{os.environ['GITHUB_RUN_ID']}")
    subprocess.run(["node", "scripts/render/web_publico.js", str(OUT), *publicas], cwd=ROOT, check=False)
    if os.getenv("CAP_USER") and os.getenv("CAP_PASS"):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(targets(w), f, ensure_ascii=False)
        totp_out = Path(tempfile.gettempdir()) / "capturas-totp"
        r = subprocess.run(["node", "scripts/render/databricks_ui.js", f.name, str(OUT)], cwd=ROOT,
                           env={**os.environ, "DBX_HOST": os.environ["DATABRICKS_HOST"], "TOTP_OUT": str(totp_out)})
        if totp_out.exists() and os.getenv("KEY_VAULT"):
            subprocess.run(["az", "keyvault", "secret", "set", "--vault-name", os.environ["KEY_VAULT"], "-n", "capturas-totp",
                            "--file", str(totp_out), "-o", "none"], check=False)
            totp_out.unlink()
        if r.returncode:
            print("::warning::las capturas de la interfaz web fallaron (ver log); quedan las evidencias de la API")
    else:
        print("::warning::sin usuario de capturas: solo evidencias desde la API")


if __name__ == "__main__":
    if sys.argv[1:] == ["airflow"]:
        OUT.mkdir(parents=True, exist_ok=True)
        airflow()
    else:
        main()
