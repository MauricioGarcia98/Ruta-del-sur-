"""Opera Airflow en AKS desde el workflow `up` (con kubectl exec: no expone la API ni guarda claves).

    python scripts/plataforma/airflow_api.py backfill --esperar
      → despausa los DAGs, crea un backfill de los 8 portales para los ÚLTIMOS días (el histórico ya lo cargó
        scripts/upload_landing.py con el mismo código de normalización: 330 días × 8 DAGs en un nodo serían horas),
        espera que terminen y que el orquestador (disparado por Assets) termine en verde.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time

NS = "airflow"
DAGS_PORTALES = [f"portal_{t}" for t in ["TN", "CL", "EP", "LA", "RS", "MY", "FC", "ED"]]


def airflow(*args: str) -> str:
    pod = subprocess.check_output(["kubectl", "-n", NS, "get", "pods", "-l", "component=scheduler", "-o",
                                   "jsonpath={.items[0].metadata.name}"], text=True).strip()
    return subprocess.check_output(["kubectl", "-n", NS, "exec", pod, "-c", "scheduler", "--", "airflow", *args], text=True)


def credenciales() -> None:
    subprocess.run(["az", "aks", "get-credentials", "-g", os.environ["RG"], "-n", os.environ["AKS"], "--overwrite-existing"], check=True)


def corridas(dag: str) -> list[dict]:
    return json.loads(airflow("dags", "list-runs", dag, "-o", "json") or "[]")


def backfill(esperar: bool, desde: str, hasta: str) -> None:
    for d in DAGS_PORTALES + ["reclamos_mensajeria", "datos_publicos", "orquestador"]:
        airflow("dags", "unpause", d)
    for d in DAGS_PORTALES:
        airflow("backfill", "create", "--dag-id", d, "--from-date", desde, "--to-date", hasta, "--max-active-runs", "3")
        print(f"backfill creado: {d} {desde} → {hasta}")
    airflow("dags", "trigger", "reclamos_mensajeria")
    airflow("dags", "trigger", "datos_publicos")
    if not esperar:
        return
    for _ in range(240):  # hasta 2 h
        pendientes = {d: sum(r["state"] in ("queued", "running") for r in corridas(d)) for d in DAGS_PORTALES}
        fallidas = {d: sum(r["state"] == "failed" for r in corridas(d)) for d in DAGS_PORTALES}
        print(f"pendientes {sum(pendientes.values())} · fallidas {sum(fallidas.values())}")
        if not any(pendientes.values()):
            break
        time.sleep(30)
    for _ in range(120):
        r = corridas("orquestador")
        if r and r[0]["state"] in ("success", "failed"):
            print(f"orquestador: {r[0]['state']}")
            if r[0]["state"] == "failed":
                raise SystemExit("el orquestador falló (ver diagnóstico)")
            return
        time.sleep(30)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("accion", choices=["backfill"])
    ap.add_argument("--esperar", action="store_true")
    ap.add_argument("--dias", type=int, default=7, help="días hacia atrás desde la fecha de corte")
    ap.add_argument("--hasta", default=os.getenv("SIM_HASTA", "2026-11-28"))
    a = ap.parse_args()
    from datetime import date, timedelta
    desde = (date.fromisoformat(a.hasta) - timedelta(days=a.dias)).isoformat()
    credenciales()
    backfill(a.esperar, desde, a.hasta)
