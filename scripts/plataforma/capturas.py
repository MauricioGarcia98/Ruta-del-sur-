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
    t = [{"name": "30-ui-jobs", "path": "/jobs", "wait": 8000}]
    for j in w.jobs.list(name="rutas_bootstrap"):
        run = next(iter(w.jobs.list_runs(job_id=j.job_id, completed_only=True)), None)
        if run:
            t.append({"name": "31-ui-bootstrap", "path": f"/jobs/{j.job_id}/runs/{run.run_id}", "wait": 10000})
    pid = next((p.pipeline_id for p in w.pipelines.list_pipelines() if (p.name or "").startswith("rutas_lakeflow")), None)
    if pid:
        t.append({"name": "32-ui-pipeline", "path": f"/pipelines/{pid}", "wait": 15000})
    dash = next((d for d in w.lakeview.list() if (d.display_name or "").startswith("Rutas del Sur")), None)
    if dash:
        w.lakeview.publish(dash.dashboard_id, warehouse_id=os.environ["DATABRICKS_WAREHOUSE_ID"], embed_credentials=True)
        t.append({"name": "33-ui-dashboard", "path": f"/dashboardsv3/{dash.dashboard_id}/published", "wait": 25000})
    t.append({"name": "34-ui-catalogo", "path": f"/explore/data/rds_finanzas_{TARGET}/gold", "wait": 10000})
    t.append({"name": "35-ui-linaje", "path": f"/explore/data/rds_finanzas_{TARGET}/gold/penalidades_mensuales?activeTab=lineage", "wait": 15000})
    ids = leer_ids(TARGET)
    for n, (clave, q) in enumerate(PREGUNTAS.items(), start=40):
        if ids.get(clave):
            t.append({"name": f"{n}-ui-{clave}", "path": f"/genie/rooms/{ids[clave]}", "wait": 8000, "genie": q, "genieWait": 150000})
    t.append({"name": "45-ui-mlflow", "path": "/ml/experiments", "wait": 10000})
    app = next((a for a in w.apps.list() if a.name == f"rutas-reclamos-{TARGET}"), None)
    if app and app.url:
        t.append({"name": "46-ui-app-reclamos", "url": app.url, "wait": 15000})
    portal = f"https://portal.azure.com/#@{os.environ.get('AZURE_DOMAIN', '')}/resource/subscriptions/{os.environ.get('AZURE_SUBSCRIPTION_ID', '')}/resourceGroups/{os.environ.get('RG', '')}"
    rec = {"ehns": os.environ.get("EVENTHUBS_NAMESPACE"), "st": os.environ.get("STORAGE_ACCOUNT")}
    t.append({"name": "20-portal-resource-group", "url": f"{portal}/overview", "wait": 20000})
    t.append({"name": "21-portal-container-apps", "url": f"{portal}/providers/Microsoft.App/containerApps/ca-rutasdelsu-airflow/overview", "wait": 20000})
    if rec["ehns"]:
        t.append({"name": "22-portal-event-hubs", "url": f"{portal}/providers/Microsoft.EventHub/namespaces/{rec['ehns']}/overview", "wait": 20000})
    if rec["st"]:
        t.append({"name": "23-portal-storage-sftp", "url": f"{portal}/providers/Microsoft.Storage/storageAccounts/{rec['st']}/sftp", "wait": 20000})
    t.append({"name": "24-portal-databricks", "url": f"{portal}/providers/Microsoft.Databricks/workspaces/dbw-rutasdelsur/overview", "wait": 20000})
    return t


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
    airflow()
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
    main()
