"""Rutas del Sur — Aprobación de reclamos a transportistas (Databricks App).

El agente PROPONE reclamos de penalidades (finanzas.agentes.reclamos_propuestos); una persona de Compras los revisa con la
cláusula y la evidencia, y aprueba (pudiendo bajar el monto) o rechaza con motivo. Ningún reclamo sale sin esta decisión.
Las decisiones se guardan en Lakebase y vuelven como datos a la evaluación del agente (MLflow).
"""

from __future__ import annotations

import html
import json
import os

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

import lakebase

CAT = os.getenv("CAT_FINANZAS", "rds_finanzas_dev")
app = FastAPI(title="Rutas del Sur — reclamos")
_conn = None


def pg():
    global _conn
    if _conn is None or _conn.closed:
        _conn = lakebase.conectar()
        lakebase.preparar(_conn)
    return _conn


def propuestas() -> list[dict]:
    from databricks.sdk import WorkspaceClient
    w = WorkspaceClient()
    r = w.statement_execution.execute_statement(
        warehouse_id=os.environ["DATABRICKS_WAREHOUSE_ID"], wait_timeout="30s",
        statement=f"SELECT reclamo_id, transportista, mes, monto, clausula, documento, cita, entregas, tarde_computables, "
                  f"excedentes, tope_aplicado, guias_ejemplo, resumen, monto_funcion, validacion, propuesto_en "
                  f"FROM {CAT}.agentes.reclamos_propuestos ORDER BY mes DESC, monto DESC")
    cols = [c.name for c in r.manifest.schema.columns]
    return [dict(zip(cols, row, strict=True)) for row in (r.result.data_array or [])]


def ars(v) -> str:
    s = f"{float(v):,.2f}"
    return "$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#1d2433;--mute:#5b6577;--ok:#1f7a4d;--bad:#b42318;--line:#e3e6eb;--acc:#2f5bd3}
@media (prefers-color-scheme:dark){:root{--bg:#12151b;--card:#1b2029;--ink:#e8ebf1;--mute:#9aa4b5;--line:#2c3340;--acc:#7aa2ff}}
body{margin:0;font:15px/1.45 system-ui,sans-serif;background:var(--bg);color:var(--ink)}
header{padding:20px 24px;border-bottom:1px solid var(--line)}h1{margin:0;font-size:20px}header p{margin:4px 0 0;color:var(--mute)}
main{padding:20px 24px;display:grid;gap:14px;max-width:1100px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}
.row{display:flex;gap:16px;flex-wrap:wrap;align-items:baseline}.monto{font-size:22px;font-weight:650}
.tag{font-size:12px;padding:2px 8px;border-radius:99px;border:1px solid var(--line);color:var(--mute)}
.ok{color:var(--ok)}.bad{color:var(--bad)}blockquote{margin:8px 0;padding:8px 12px;border-left:3px solid var(--acc);color:var(--mute)}
form{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}input,button{font:inherit;padding:6px 10px;border-radius:6px;border:1px solid var(--line);background:var(--bg);color:var(--ink)}
button.ap{background:var(--ok);color:#fff;border:0}button.re{background:var(--bad);color:#fff;border:0}
.kpis{display:flex;gap:12px;flex-wrap:wrap}.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px}
.kpi b{display:block;font-size:20px}code{font-size:12px}
"""


@app.get("/", response_class=HTMLResponse)
def inicio(request: Request):
    ps = propuestas()
    dec = lakebase.decisiones(pg())
    pend = [p for p in ps if p["reclamo_id"] not in dec]
    aprob = sum(float(d["monto_aprobado"] or 0) for d in dec.values() if d["decision"] == "aprobado")
    usuario = request.headers.get("X-Forwarded-Email", "usuario local")
    cards = []
    for p in ps:
        d = dec.get(p["reclamo_id"])
        guias = ", ".join(json.loads(p["guias_ejemplo"] or "[]")[:6])
        estado = (f'<span class="tag {"ok" if d["decision"] == "aprobado" else "bad"}">{d["decision"]} por {html.escape(d["usuario"])}'
                  f'{" · " + ars(d["monto_aprobado"]) if d["monto_aprobado"] is not None else ""}</span>') if d else '<span class="tag">pendiente</span>'
        val = "" if p["validacion"] == "ok" else f'<p class="bad">⚠ {html.escape(p["validacion"] or "")}</p>'
        form = "" if d else f"""<form method="post" action="/decision">
          <input type="hidden" name="reclamo_id" value="{p['reclamo_id']}">
          <input name="monto" type="number" step="0.01" value="{p['monto']}" aria-label="Monto a aprobar">
          <input name="motivo" placeholder="Motivo / comentario" size="34" aria-label="Motivo">
          <button class="ap" name="decision" value="aprobado">Aprobar</button>
          <button class="re" name="decision" value="rechazado">Rechazar</button></form>"""
        cards.append(f"""<section class="card"><div class="row"><span class="monto">{ars(p['monto'])}</span>
          <b>{p['transportista']}</b><span>{p['mes']}</span>{estado}
          <span class="tag">cláusula {html.escape(p['clausula'] or '')}</span>{'<span class="tag">tope aplicado</span>' if p['tope_aplicado'] == 'true' else ''}</div>
          <p>{html.escape(p['resumen'] or '')}</p><blockquote>{html.escape(p['cita'] or '')}<br><small>{html.escape(p['documento'] or '')}</small></blockquote>
          <p><small>{p['tarde_computables']} entregas fuera de SLA de {p['entregas']} · excedentes {p['excedentes']} · evidencia: <code>{guias}</code></small></p>
          {val}{form}</section>""")
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
      <title>Reclamos a transportistas</title><style>{CSS}</style></head><body>
      <header><h1>Reclamos de penalidades a transportistas</h1><p>Propuestos por el agente con la cláusula del contrato como evidencia.
      Nada se envía sin tu aprobación. Sesión: {html.escape(usuario)}</p></header>
      <main><div class="kpis"><div class="kpi"><b>{len(pend)}</b>pendientes</div><div class="kpi"><b>{len(dec)}</b>decididos</div>
      <div class="kpi"><b>{ars(aprob)}</b>aprobado para reclamar</div></div>{''.join(cards) or '<p>No hay reclamos propuestos.</p>'}</main></body></html>"""


@app.post("/decision")
def decision(request: Request, reclamo_id: str = Form(...), decision: str = Form(...), monto: float = Form(None),
             motivo: str = Form("")):
    p = next(x for x in propuestas() if x["reclamo_id"] == reclamo_id)
    lakebase.decidir(pg(), p, decision, monto, motivo, request.headers.get("X-Forwarded-Email", "desconocido"))
    return RedirectResponse("/", status_code=303)
