"""Opera Airflow 3 (Container Apps) desde el workflow `up` con su API REST.

    python scripts/plataforma/airflow_api.py backfill --esperar --dias 7
      → espera que Airflow responda, despausa los DAGs, crea un backfill de los 8 portales para los ÚLTIMOS días (el
        histórico lo carga scripts/upload_landing.py con el mismo código de normalización), dispara reclamos y datos
        públicos, y espera que terminen los portales y el orquestador (disparado por Assets).

Autenticación: usuario `admin` del simple auth manager; la clave está en Key Vault (airflow-admin-pass) o en
AIRFLOW_ADMIN_PASS. URL: AIRFLOW_URL (salida de Terraform).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import time
from datetime import date, timedelta

import httpx

DAGS_PORTALES = [f"portal_{t}" for t in ["TN", "CL", "EP", "LA", "RS", "MY", "FC", "ED"]]
OTROS = ["reclamos_mensajeria", "datos_publicos", "orquestador"]


class Airflow:
    def __init__(self, base: str, password: str):
        self.base = base.rstrip("/")
        self.c = httpx.Client(timeout=60)
        self.password = password
        self.token = ""

    def login(self) -> None:
        r = self.c.post(f"{self.base}/auth/token", json={"username": "admin", "password": self.password})
        r.raise_for_status()
        self.token = r.json()["access_token"]

    def req(self, method: str, path: str, **kw) -> httpx.Response:
        for intento in range(2):
            r = self.c.request(method, f"{self.base}/api/v2{path}", headers={"Authorization": f"Bearer {self.token}"}, **kw)
            if r.status_code == 401 and intento == 0:
                self.login()
                continue
            return r
        return r

    def esperar_listo(self, dags: list[str], minutos: int = 20) -> None:
        fin = time.time() + minutos * 60
        while time.time() < fin:
            try:
                if self.c.get(f"{self.base}/api/v2/monitor/health").status_code == 200:
                    self.login()
                    faltan = [d for d in dags if self.req("GET", f"/dags/{d}").status_code != 200]
                    if not faltan:
                        return
                    print(f"esperando que se parseen: {faltan}")
            except httpx.HTTPError as e:
                print(f"Airflow todavía no responde ({type(e).__name__})")
            time.sleep(20)
        raise SystemExit("Airflow no quedó listo a tiempo")

    def despausar(self, dag: str) -> None:
        self.req("PATCH", f"/dags/{dag}", json={"is_paused": False}).raise_for_status()

    def backfill(self, dag: str, desde: str, hasta: str) -> None:
        """POST /backfills; si la API falla (500 con SQLite ocupado en el standalone), corridas día por día con logical_date."""
        for intento in range(3):
            r = self.req("POST", "/backfills", json={"dag_id": dag, "from_date": f"{desde}T00:00:00Z", "to_date": f"{hasta}T23:59:59Z",
                                                     "run_backwards": False, "dag_run_conf": {}, "reprocess_behavior": "none",
                                                     "max_active_runs": 2})
            if r.status_code < 400 or r.status_code == 409:
                return
            print(f"backfill {dag}: {r.status_code} {r.text[:300]} (intento {intento + 1})")
            time.sleep(15 * (intento + 1))
        d = date.fromisoformat(desde)
        while d <= date.fromisoformat(hasta):
            r = self.req("POST", f"/dags/{dag}/dagRuns", json={"logical_date": f"{d.isoformat()}T06:00:00Z",
                                                                "dag_run_id": f"manual_{d.isoformat()}"})
            if r.status_code >= 400 and r.status_code != 409:
                raise SystemExit(f"corrida {dag} {d}: {r.status_code} {r.text[:300]}")
            d += timedelta(days=1)
            time.sleep(2)

    def disparar(self, dag: str) -> None:
        r = self.req("POST", f"/dags/{dag}/dagRuns", json={"logical_date": None})
        if r.status_code >= 400:
            raise SystemExit(f"trigger {dag}: {r.status_code} {r.text[:300]}")

    def corridas(self, dag: str) -> list[dict]:
        r = self.req("GET", f"/dags/{dag}/dagRuns", params={"order_by": "-run_after", "limit": 100})
        r.raise_for_status()
        return r.json().get("dag_runs", [])


def diagnostico(af: Airflow, dags: list[str]) -> None:
    """Imprime el error real de las tareas que no terminan (para el log del workflow): estado y última línea de error."""
    for dag in dags:
        runs = af.corridas(dag)
        if not runs:
            continue
        run = runs[0]["dag_run_id"]
        r = af.req("GET", f"/dags/{dag}/dagRuns/{run}/taskInstances")
        for ti in (r.json().get("task_instances", []) if r.status_code == 200 else []):
            if ti["state"] in ("success", "skipped", None):
                continue
            intento = max(1, (ti.get("try_number") or 1) - (0 if ti["state"] == "failed" else 1))
            lg = af.req("GET", f"/dags/{dag}/dagRuns/{run}/taskInstances/{ti['task_id']}/logs/{intento}", params={"full_content": "true"})
            texto = lg.text if lg.status_code == 200 else f"(sin log: {lg.status_code})"
            errores = re.findall(r'"exc_type":"([^"]+)","exc_value":"([^"]{0,300})', texto) or re.findall(r"(\w+(?:Error|Exception)): ([^\n\\]{0,300})", texto)
            print(f"DIAGNÓSTICO {dag}.{ti['task_id']} [{ti['state']}, intento {intento}]: {errores[-1] if errores else texto[-300:]}")


def clave() -> str:
    if os.getenv("AIRFLOW_ADMIN_PASS"):
        return os.environ["AIRFLOW_ADMIN_PASS"]
    v = subprocess.check_output(["az", "keyvault", "secret", "show", "--vault-name", os.environ["KEY_VAULT"], "-n", "airflow-admin-pass",
                                 "--query", "value", "-o", "tsv"], text=True).strip()
    if os.getenv("GITHUB_ACTIONS"):
        print(f"::add-mask::{v}")
    return v


def backfill(af: Airflow, desde: str, hasta: str, esperar: bool, portales: list[str]) -> None:
    af.esperar_listo(portales + OTROS)
    for d in portales + OTROS:
        af.despausar(d)
    for d in portales:
        af.backfill(d, desde, hasta)
        print(f"backfill creado: {d} {desde} → {hasta}")
    for d in ["reclamos_mensajeria", "datos_publicos"]:
        af.disparar(d)
    if not esperar:
        return
    inicio, diagnosticado = time.time(), False
    fin = time.time() + int(os.getenv("AIRFLOW_ESPERA_MIN", "40")) * 60  # standalone con SQLite: una tarea a la vez
    while time.time() < fin:
        estados = {d: [r["state"] for r in af.corridas(d)] for d in portales}
        pend = sum(s in ("queued", "running") for v in estados.values() for s in v)
        fall = sum(s == "failed" for v in estados.values() for s in v)
        ok = sum(s == "success" for v in estados.values() for s in v)
        print(f"portales: {ok} ok · {pend} pendientes · {fall} fallidas")
        if pend == 0 and ok + fall > 0:
            break
        if ok == 0 and time.time() - inicio > 8 * 60 and not diagnosticado:  # 8 min sin un solo portal OK: mostrar por qué
            diagnostico(af, portales)
            diagnosticado = True
            if os.getenv("AIRFLOW_CORTAR_SIN_AVANCE", "1") == "1":
                raise SystemExit("ningún portal terminó en 8 minutos (ver DIAGNÓSTICO arriba)")
        time.sleep(30)
    while time.time() < fin:
        r = af.corridas("orquestador")
        if r and r[0]["state"] in ("success", "failed"):
            print(f"orquestador: {r[0]['state']}")
            if r[0]["state"] == "failed":
                raise SystemExit("el orquestador falló (ver la UI de Airflow / diagnóstico)")
            return
        time.sleep(30)
    raise SystemExit("timeout esperando a Airflow")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("accion", choices=["backfill"])
    ap.add_argument("--esperar", action="store_true")
    ap.add_argument("--dias", type=int, default=7)
    ap.add_argument("--hasta", default=os.getenv("SIM_HASTA", "2026-11-28"))
    ap.add_argument("--portales", default=",".join(DAGS_PORTALES))
    a = ap.parse_args()
    desde = (date.fromisoformat(a.hasta) - timedelta(days=a.dias)).isoformat()
    backfill(Airflow(os.environ["AIRFLOW_URL"], clave()), desde, a.hasta, a.esperar, a.portales.split(","))
