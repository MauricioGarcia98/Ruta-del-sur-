"""Ingesta de los reportes de estado de los 8 transportistas: un DAG por transportista (horarios y fallas distintas).

  SFTP (TN, CL, EP)   sensor del archivo del día → descarga → contrato → landing (crudo + normalizado)
  API  (LA, RS, MY)   extracción paginada con reintentos (OAuth / 429 / 500) → contrato → landing
  Mail (FC, ED)       buzón → adjuntos Excel → contrato → landing
Cada DAG publica el Asset `rutas://landing/portales`; el orquestador corre cuando se actualiza.
Reintentos por proveedor: un transportista caído no frena a los demás (DAGs independientes).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow.sdk import DAG, Asset, Variable, get_current_context, task

from rutas_comun import clientes
from rutas_comun.landing import guardar_portal

LANDING_PORTALES = Asset("rutas://landing/portales")
DEFAULTS = {"owner": "operaciones", "retries": 3, "retry_delay": timedelta(minutes=10), "retry_exponential_backoff": True}

SFTP = {  # tid: (conexión, patrón del archivo con la fecha del día reportado, horario)
    "TN": ("sftp_tn", "TN_estados_{yyyymmdd}.csv", "10 6 * * *"),
    "CL": ("sftp_cl", "CL_{ddmmyyyy}.csv", "40 6 * * *"),
    "EP": ("sftp_ep", "EP_informe_{yyyy_mm_dd}.xlsx", "15 7 * * *"),
}
API = {"LA": "5 5 * * *", "RS": "20 5 * * *", "MY": "35 5 * * *"}
MAIL = {"FC": "0 9 * * *", "ED": "30 9 * * *"}


def fecha_reportada() -> str:
    """El archivo de cada mañana reporta el día ANTERIOR. Un backfill puede forzar la fecha con conf={"fecha": ...}."""
    ctx = get_current_context()
    conf = (ctx.get("dag_run").conf or {}) if ctx.get("dag_run") else {}
    if conf.get("fecha"):
        return conf["fecha"]
    ref = ctx.get("logical_date") or ctx["dag_run"].run_after  # en Airflow 3 un run manual puede no tener logical_date
    return (ref - timedelta(days=1)).strftime("%Y-%m-%d")


def nombre_archivo(patron: str, fecha: str) -> str:
    d = datetime.strptime(fecha, "%Y-%m-%d")
    return patron.format(yyyymmdd=d.strftime("%Y%m%d"), ddmmyyyy=d.strftime("%d%m%Y"), yyyy_mm_dd=d.strftime("%Y-%m-%d"))


def dag_sftp(tid: str, conn_id: str, patron: str, cron: str) -> DAG:
    with DAG(f"portal_{tid}", schedule=cron, start_date=datetime(2026, 1, 2), catchup=False, default_args=DEFAULTS,
             tags=["ingesta", "sftp", tid], max_active_runs=3, doc_md=__doc__) as dag:

        @task(task_id="esperar_y_descargar", retries=12, retry_delay=timedelta(minutes=20))
        def descargar() -> dict:
            """Sensor + descarga en una tarea: si el archivo no llegó, reintenta cada 20 min hasta ~4 h."""
            from airflow.providers.sftp.hooks.sftp import SFTPHook

            fecha = fecha_reportada()
            nombre = nombre_archivo(patron, fecha)
            hook = SFTPHook(ssh_conn_id=conn_id)
            remoto = f"salida/{nombre}"
            if not hook.path_exists(remoto):
                raise FileNotFoundError(f"{tid}: todavía no llegó {remoto}")
            local = f"/tmp/{tid}_{nombre}"
            hook.retrieve_file(remoto, local)
            with open(local, "rb") as f:
                data = f.read()
            os.remove(local)
            return guardar_portal(tid, fecha, nombre, data)

        @task(outlets=[LANDING_PORTALES])
        def publicar(res: dict) -> dict:
            return res

        publicar(descargar())
    return dag


def dag_api(tid: str, cron: str) -> DAG:
    with DAG(f"portal_{tid}", schedule=cron, start_date=datetime(2026, 1, 2), catchup=False, default_args=DEFAULTS,
             tags=["ingesta", "api", tid], max_active_runs=3) as dag:

        @task(outlets=[LANDING_PORTALES], execution_timeout=timedelta(minutes=30))
        def extraer() -> dict:
            fecha = fecha_reportada()
            base = Variable.get("fuentes_url")
            cred = {"LA": lambda: {"client_id": Variable.get("la_client_id"), "secret": Variable.get("la_secret")},
                    "RS": lambda: {"api_key": Variable.get("rs_api_key")},
                    "MY": lambda: {"api_key": Variable.get("my_api_key")}}[tid]()
            data = clientes.extraer(tid, fecha, base, cred)
            return guardar_portal(tid, fecha, f"{tid}_{fecha.replace('-', '')}.json", data)

        extraer()
    return dag


def dag_mail(tid: str, cron: str) -> DAG:
    with DAG(f"portal_{tid}", schedule=cron, start_date=datetime(2026, 1, 2), catchup=False, default_args=DEFAULTS,
             tags=["ingesta", "mail", tid], max_active_runs=1) as dag:

        @task(outlets=[LANDING_PORTALES])
        def buzon() -> list[dict]:
            """Lee los mails del día y procesa cada adjunto. Un adjunto ya procesado se saltea (hash)."""
            import httpx

            fecha = fecha_reportada()
            with httpx.Client(base_url=Variable.get("fuentes_url"), timeout=60) as c:
                msgs = c.get(f"/buzon/{tid}/mensajes", params={"recibidos_desde": fecha}).raise_for_status().json()["value"]
                out = []
                for m in msgs:
                    for adj in m["attachments"]:
                        data = c.get(f"/buzon/{tid}/adjuntos/{adj}").raise_for_status().content
                        dia = datetime.strptime(adj.split("_")[-1][:8], "%Y%m%d").strftime("%Y-%m-%d")
                        out.append(guardar_portal(tid, dia, adj, data))
            return out

        buzon()
    return dag


for _tid, (_conn, _patron, _cron) in SFTP.items():
    globals()[f"portal_{_tid}"] = dag_sftp(_tid, _conn, _patron, _cron)
for _tid, _cron in API.items():
    globals()[f"portal_{_tid}"] = dag_api(_tid, _cron)
for _tid, _cron in MAIL.items():
    globals()[f"portal_{_tid}"] = dag_mail(_tid, _cron)
