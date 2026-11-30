"""Utilidades compartidas por los scripts de agentes (despliegue, reclamos, evaluación)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IDS = ROOT / "agentes" / "ids"


def catalogos(target: str) -> dict[str, str]:
    return {k: f"rds_{k}_{target}" for k in ("operaciones", "finanzas", "comercial")}


def warehouse_id(w) -> str:
    if os.getenv("DATABRICKS_WAREHOUSE_ID"):
        return os.environ["DATABRICKS_WAREHOUSE_ID"]
    return next(x.id for x in w.warehouses.list() if x.enable_serverless_compute)


def leer_ids(target: str) -> dict:
    p = IDS / f"{target}.json"
    return json.loads(p.read_text()) if p.exists() else {}


def guardar_ids(target: str, ids: dict) -> None:
    IDS.mkdir(parents=True, exist_ok=True)
    (IDS / f"{target}.json").write_text(json.dumps(ids, indent=1, ensure_ascii=False))


def sql(w, stmt: str, wh: str | None = None) -> list[list]:
    r = w.statement_execution.execute_statement(statement=stmt, warehouse_id=wh or warehouse_id(w), wait_timeout="50s")
    while r.status.state.value in ("PENDING", "RUNNING"):
        time.sleep(2)
        r = w.statement_execution.get_statement(r.statement_id)
    if r.status.state.value != "SUCCEEDED":
        raise RuntimeError(f"{stmt[:100]}… → {r.status.error.message if r.status.error else r.status.state}")
    return r.result.data_array if r.result and r.result.data_array else []


def preguntar_endpoint(w, endpoint: str, pregunta: str, timeout: int = 300) -> str:
    """Consulta un agente servido (Supervisor / KA) con el formato Responses y devuelve el texto final."""
    r = w.api_client.do("POST", f"/serving-endpoints/{endpoint}/invocations",
                        body={"input": [{"role": "user", "content": pregunta}]})
    textos = []
    for item in r.get("output", []):
        for c in item.get("content", []) or []:
            if c.get("type") in ("output_text", "text") and c.get("text"):
                textos.append(c["text"])
    return textos[-1] if textos else json.dumps(r)[:2000]


def preguntar_genie(w, space_id: str, pregunta: str, timeout: int = 600) -> str:
    """Genie Agent en modo agente (varios pasos: consulta, funciones, síntesis). Devuelve el texto final.

    El endpoint responde Server-Sent Events; se lee el evento `response.completed`."""
    import httpx

    host = w.config.host.rstrip("/")
    headers = w.config.authenticate()
    body = {"model": "genie-agent", "stream": True,
            "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": pregunta}]}]}
    final, error = None, None
    with httpx.Client(timeout=timeout, headers=headers) as c, \
            c.stream("POST", f"{host}/api/2.0/genie/agents/{space_id}/responses", json=body) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            try:
                ev = json.loads(line[5:])
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "response.completed":
                for it in ev["response"].get("output", []):
                    if it.get("type") == "message":
                        final = "".join(x.get("text", "") for x in it.get("content", []))
            elif ev.get("type") == "response.failed":
                error = json.dumps(ev.get("response", {}).get("error"))
    if final is None:
        raise RuntimeError(f"Genie no respondió: {error}")
    return final


def agente_reclamos(w, ids: dict, pregunta: str) -> str:
    """Supervisor Agent si la cuenta lo tiene; si no (legacy), el Genie Agent de reclamos con funciones de UC."""
    if ids.get("supervisor_endpoint"):
        return preguntar_endpoint(w, ids["supervisor_endpoint"], pregunta)
    return preguntar_genie(w, ids["genie_reclamos"], pregunta)


def asistente_contratos(w, ids: dict, pregunta: str) -> str:
    """Knowledge Assistant si la cuenta lo tiene; si no (legacy), el Genie Agent de contratos por cláusula."""
    if ids.get("knowledge_assistant"):
        ep = w.api_client.do("GET", f"/api/2.1/{ids['knowledge_assistant']}").get("endpoint_name")
        return preguntar_endpoint(w, ep, pregunta)
    return preguntar_genie(w, ids["genie_contratos"], pregunta)
