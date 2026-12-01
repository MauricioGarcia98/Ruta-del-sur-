"""Despliega los agentes como código (idempotente): Genie de operaciones, Knowledge Assistant de contratos y el
Supervisor que prepara los reclamos.

    python agentes/desplegar.py --target demo
Guarda los IDs en agentes/ids/<target>.json (no son secretos) para que los usen la app, la evaluación y las capturas.

Arquitectura del agente de reclamos (por qué varias piezas y no un solo agente: cada una se evalúa por separado):
  Supervisor ──┬─ Genie (datos)            ¿cuántas entregas tarde tuvo el transportista ese mes? (Metric View de SLA)
               ├─ contratos (Vector Search) ¿qué dice el contrato VIGENTE? cláusula, fórmula, tope (con cita).
               │                            Era un Knowledge Assistant: Databricks lo pasó a legacy (ADR-014); si la
               │                            cuenta todavía lo permite, se usa el KA; si no, el índice por cláusula.
               ├─ penalidad_transportista  función de UC: el monto lo calcula una función determinística, no el LLM
               └─ evidencia_entregas_tarde función de UC: guías concretas para adjuntar
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import uuid
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agentes.comun import ROOT, catalogos, guardar_ids, leer_ids, warehouse_id  # noqa: E402

INSTR_KA = """Respondés preguntas sobre los contratos de transporte de Rutas del Sur con sus 8 transportistas y sus adendas.
Reglas:
- Citá SIEMPRE el número de cláusula y el documento (contrato o adenda) del que sale la respuesta.
- Si una adenda sustituye una cláusula, la versión vigente es la de la adenda desde su fecha de vigencia: aclará qué regía
  antes y qué rige después. Nunca respondas con una cláusula derogada sin decirlo.
- Para penalidades indicá: tipo (porcentaje de la tarifa, monto fijo o escalonada por cumplimiento), valor, tolerancia,
  tope sobre la factura, plazo (SLA en horas hábiles) y exclusiones por lluvia si existen.
- Si no está en los documentos, decí que no está. No inventes."""

INSTR_SUP = """Sos el analista de Compras de Rutas del Sur que PREPARA borradores de reclamos de penalidades por incumplimiento
de SLA a transportistas. Una persona de Compras aprueba o rechaza cada borrador: vos nunca enviás nada.

Para preparar un reclamo de un transportista (código de 2 letras) y un mes (aaaa-mm):
1. Llamá a la función penalidad_transportista(transportista, mes). El MONTO es el que devuelve esa función: no lo
   recalcules ni lo redondees. Si devuelve 0 o no hay filas, el borrador dice que no corresponde reclamo.
2. Consultá al asistente de contratos qué cláusula de penalidades está VIGENTE ese mes para ese transportista (incluidas
   adendas) y copiá la cita textual o casi textual.
3. Llamá a evidencia_entregas_tarde(transportista, mes) y tomá hasta 10 guías como ejemplo.
4. Si necesitás contexto (tendencia, comparación con otros transportistas), preguntale a Genie.

Respondé SIEMPRE terminando con un bloque JSON entre ```json y ``` con estas claves exactas:
{"transportista": "TN", "mes": "2026-10", "monto": 12345.67, "clausula": "9.2", "documento": "Adenda N° 1 al contrato RS-2025-014",
 "cita": "...", "entregas": 0, "tarde_computables": 0, "excedentes": 0, "tope_aplicado": false,
 "guias_ejemplo": ["RDS..."], "resumen": "texto breve para el transportista"}"""


def cli(*args: str, json_body: dict | None = None) -> dict | list:
    cmd = ["databricks", *args, "-o", "json"]
    if json_body is not None:
        cmd += ["--json", json.dumps(json_body, ensure_ascii=False)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:3])}: {r.stderr.strip()[:500]}")
    return json.loads(r.stdout) if r.stdout.strip() else {}


def _id(semilla: str) -> str:
    return uuid.uuid5(uuid.NAMESPACE_URL, semilla).hex


def _existe(w, tabla: str) -> bool:
    try:
        return bool(w.tables.exists(tabla).table_exists)
    except Exception:  # noqa: BLE001 - sin permiso para consultar: que lo resuelva la API de Genie
        return True


def genie(w, target: str, ids: dict, nombre: str = "operaciones") -> str:
    """Crea o actualiza un Genie Agent desde agentes/genie/<nombre>.yml (tablas, Metric Views, funciones de UC, ejemplos)."""
    c = catalogos(target)
    fmt = {"op": c["operaciones"], "fin": c["finanzas"], "com": c["comercial"]}
    cfg = yaml.safe_load((ROOT / f"agentes/genie/{nombre}.yml").read_text(encoding="utf-8"))
    tablas = [t.format(**fmt) for t in cfg["tablas"]]
    faltan = [t for t in tablas if not _existe(w, t)]  # p. ej. el pronóstico si ai_forecast está deshabilitado
    if faltan:
        print(f"Genie {nombre}: sin {faltan} (no existen en este workspace)")
    ds = {"tables": sorted([{"identifier": t} for t in tablas if t not in faltan], key=lambda x: x["identifier"])}
    if cfg.get("metric_views"):
        ds["metric_views"] = sorted([{"identifier": t.format(**fmt)} for t in cfg["metric_views"]], key=lambda x: x["identifier"])
    instr = {
        "text_instructions": [{"id": _id(nombre + "instr"), "content": [cfg["instrucciones"]]}],
        "example_question_sqls": sorted([{"id": _id(nombre + "s" + e["pregunta"]), "question": [e["pregunta"]],
                                          "sql": [e["sql"].format(**fmt)]} for e in cfg["sql_ejemplos"]], key=lambda x: x["id"]),
    }
    if cfg.get("funciones"):
        instr["sql_functions"] = sorted([{"id": _id(nombre + f), "identifier": f.format(**fmt)} for f in cfg["funciones"]],
                                        key=lambda x: x["id"])
    space = {"version": 2,
             "config": {"sample_questions": sorted([{"id": _id(nombre + "q" + q), "question": [q]} for q in cfg["preguntas_ejemplo"]],
                                                   key=lambda x: x["id"])},
             "data_sources": ds, "instructions": instr}
    body = {"warehouse_id": warehouse_id(w), "title": f"{cfg['titulo']} ({target})", "description": cfg["descripcion"],
            "serialized_space": json.dumps(space, ensure_ascii=False)}
    clave = "genie" if nombre == "operaciones" else f"genie_{nombre}"
    if ids.get(clave):
        w.api_client.do("PATCH", f"/api/2.0/genie/spaces/{ids[clave]}", body=body)
        return ids[clave]
    return w.api_client.do("POST", "/api/2.0/genie/spaces", body=body)["space_id"]


def knowledge_assistant(target: str, ids: dict) -> str:
    c = catalogos(target)
    nombre = f"Contratos de transporte ({target})"
    existentes = {k["display_name"]: k["name"] for k in cli("knowledge-assistants", "list-knowledge-assistants") or []}
    if nombre in existentes:
        ka = existentes[nombre]
    else:
        ka = cli("knowledge-assistants", "create-knowledge-assistant", nombre,
                 "Responde sobre los 8 contratos de transporte y sus adendas, con la cláusula exacta como cita.",
                 "--instructions", INSTR_KA)["name"]
        cli("knowledge-assistants", "create-knowledge-source", ka, json_body={
            "display_name": "Contratos y adendas (PDF)", "description": "Contratos firmados con transportistas y adendas vigentes",
            "source_type": "files", "files": {"path": f"/Volumes/{c['finanzas']}/raw/documentos/contratos/"}})
    cli("knowledge-assistants", "sync-knowledge-sources", ka)
    return ka


def supervisor(target: str, ids: dict, genie_id: str, ka_name: str | None, indice: str | None) -> dict:
    c = catalogos(target)
    nombre = f"Agente de reclamos ({target})"
    existentes = {s["display_name"]: s for s in cli("supervisor-agents", "list-supervisor-agents") or []}
    if nombre in existentes:
        sup = existentes[nombre]
        cli("supervisor-agents", "update-supervisor-agent", sup["name"], "display_name,description,instructions", nombre,
            "--description", "Prepara borradores de reclamos de penalidades con la cláusula como evidencia",
            "--instructions", INSTR_SUP)
    else:
        sup = cli("supervisor-agents", "create-supervisor-agent", nombre,
                  "--description", "Prepara borradores de reclamos de penalidades con la cláusula como evidencia",
                  "--instructions", INSTR_SUP)
    tools = {t.get("tool_id") or t["name"].split("/")[-1] for t in cli("supervisor-agents", "list-tools", sup["name"]) or []}
    contratos = (("contratos", "knowledge_assistant", "Contratos y adendas: cláusulas vigentes con cita",
                  {"knowledge_assistant": {"knowledge_assistant_id": ka_name.split("/")[-1]}}) if ka_name else
                 ("contratos", "vector_search_index",
                  "Cláusulas de los contratos y adendas (una por fragmento, con número, documento y vigencia). Buscar por "
                  "transportista y tema (penalidad, tope, plazo, ajuste, reentregas, lluvia); si hay adenda vigente, gana la adenda.",
                  {"vector_search_index": {"name": indice}}))
    defs = [
        ("datos_operaciones", "genie_space", "Datos de entregas, SLA, costo y facturas (Genie)", {"genie_space": {"id": genie_id}}),
        contratos,
        ("penalidad_transportista", "uc_function", "Monto de la penalidad (determinístico) para transportista y mes",
         {"uc_function": {"name": f"{c['finanzas']}.gold.penalidad_transportista"}}),
        ("evidencia_entregas_tarde", "uc_function", "Guías entregadas fuera de SLA como evidencia",
         {"uc_function": {"name": f"{c['finanzas']}.gold.evidencia_entregas_tarde"}}),
    ]
    for tool_id, tipo, desc, bloque in defs:
        if tool_id not in tools:
            cli("supervisor-agents", "create-tool", sup["name"], tool_id, json_body={"tool_type": tipo, "description": desc, **bloque})
    return {"name": sup["name"], "endpoint": sup.get("endpoint_name")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="dev")
    ap.add_argument("--solo", default="genie,ka,contratos,supervisor")
    ap.add_argument("--indice-vs", action="store_true", help="crear también el índice de Vector Search (cuesta por hora)")
    a = ap.parse_args()
    from databricks.sdk import WorkspaceClient
    w = WorkspaceClient()
    ids = leer_ids(a.target)
    if "genie" in a.solo:
        ids["genie"] = genie(w, a.target, ids)
        print(f"Genie: {ids['genie']}")
        guardar_ids(a.target, ids)
    if "ka" in a.solo:
        try:
            ids["knowledge_assistant"] = knowledge_assistant(a.target, ids)
            print(f"Knowledge Assistant: {ids['knowledge_assistant']}")
        except RuntimeError as e:
            if "legacy" not in str(e):
                raise
            print("Knowledge Assistant no disponible (legacy en esta cuenta): el asistente de contratos es el Genie por cláusula")
            ids.pop("knowledge_assistant", None)
            if a.indice_vs:  # búsqueda semántica opcional: el endpoint de Vector Search cobra por hora aunque nadie lo use
                from agentes.indice_contratos import asegurar_endpoint, asegurar_indice
                asegurar_endpoint(w)
                ids["indice_contratos"] = asegurar_indice(w, a.target)
        guardar_ids(a.target, ids)
    if "contratos" in a.solo or "ka" in a.solo:
        ids["genie_contratos"] = genie(w, a.target, ids, "contratos")
        print(f"Genie de contratos: {ids['genie_contratos']}")
        guardar_ids(a.target, ids)
    if "supervisor" in a.solo:
        try:
            s = supervisor(a.target, ids, ids["genie"], ids.get("knowledge_assistant"), ids.get("indice_contratos"))
            ids["supervisor"], ids["supervisor_endpoint"] = s["name"], s["endpoint"]
            print(f"Supervisor: {s}")
        except RuntimeError as e:
            if "legacy" not in str(e):
                raise
            print("Supervisor Agent no disponible (legacy en esta cuenta): agente de reclamos como Genie Agent con funciones de UC")
        ids["genie_reclamos"] = genie(w, a.target, ids, "reclamos")
        print(f"Genie de reclamos: {ids['genie_reclamos']}")
    guardar_ids(a.target, ids)


if __name__ == "__main__":
    main()
