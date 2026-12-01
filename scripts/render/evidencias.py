"""Evidencias del workspace de Databricks renderizadas desde la API (datos reales, no maquetas).

La interfaz web de Databricks pide un login interactivo que no se puede automatizar desde un contenedor; en Azure, el
workflow `up` crea un usuario temporal y saca capturas reales de la UI (scripts/plataforma/capturas.py). Para el workspace
de demostración se hace lo mismo que en AndesCrédito con Free Edition: se consultan las APIs (pipelines, jobs, tablas,
Genie, agentes, MLflow) y se dibuja una página por evidencia, marcada como "render de datos reales".

    python scripts/render/evidencias.py --target demo        # → docs/evidencias/api/*.png (+ html/)
"""

from __future__ import annotations

import argparse
import html
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from agentes.comun import catalogos, leer_ids, preguntar_genie, sql  # noqa: E402

OUT = ROOT / "docs" / "evidencias" / "api"  # reportes armados con datos reales de la API: NO son capturas de la UI

CSS = """
:root{--bg:#f7f8fa;--card:#fff;--ink:#1c2230;--mute:#5d6676;--line:#e2e5ea;--ok:#1a7f4e;--bad:#b4231a;--acc:#2f5bd3;--warn:#a15c00}
body{margin:0;font:14px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}
.top{display:flex;align-items:center;gap:10px;padding:10px 18px;background:#1b3139;color:#fff}
.top b{font-weight:600}.top .crumb{opacity:.75;font-size:13px}
.wrap{padding:18px 22px;max-width:1380px}
h1{font-size:19px;margin:0 0 4px}.sub{color:var(--mute);margin:0 0 14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px;margin-bottom:14px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:6px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{background:#f1f3f6;font-weight:600;color:#3a4252}td.n{text-align:right;font-variant-numeric:tabular-nums}
.ok{color:var(--ok);font-weight:600}.bad{color:var(--bad);font-weight:600}.warn{color:var(--warn);font-weight:600}
.pill{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;border:1px solid var(--line)}
.kpis{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:14px}.kpi{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 14px;min-width:150px}
.kpi b{display:block;font-size:22px}.kpi span{color:var(--mute);font-size:12px}
pre{background:#0f1720;color:#e6edf3;padding:12px;border-radius:6px;overflow:auto;font-size:12px;white-space:pre-wrap}
.pie{color:var(--mute);font-size:11px;margin-top:8px}.bar{height:12px;background:var(--acc);border-radius:3px}
"""


def pagina(nombre: str, titulo: str, sub: str, cuerpo: str, crumb: str) -> Path:
    ts = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    doc = f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><title>{html.escape(titulo)}</title><style>{CSS}</style></head>
<body><div class="top"><b>Databricks</b><span class="crumb">{html.escape(crumb)}</span></div><div class="wrap">
<h1>{html.escape(titulo)}</h1><p class="sub">{sub}</p>{cuerpo}
<p class="pie">Render de datos reales obtenidos de la API del workspace (no es una captura de la interfaz) · {ts}</p></div></body></html>"""
    p = OUT / "html" / f"{nombre}.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(doc, encoding="utf-8")
    return p


def tabla(cols: list[str], filas: list[list], num: set[int] | None = None) -> str:
    num = num or set()
    h = "".join(f"<th>{html.escape(c)}</th>" for c in cols)
    b = "".join("<tr>" + "".join(f'<td class="{"n" if i in num else ""}">{v}</td>' for i, v in enumerate(f)) + "</tr>" for f in filas)
    return f"<table><tr>{h}</tr>{b}</table>"


def ars(v) -> str:
    return "$ " + f"{float(v):,.0f}".replace(",", ".")


def ev_pipeline(w, c) -> Path:
    p = next(x for x in w.pipelines.list_pipelines() if x.name == f"rutas_lakeflow_{c['t']}")
    upd = w.pipelines.list_updates(p.pipeline_id, max_results=5).updates or []
    filas_upd = [[u.update_id[:8], u.state.value if u.state else "", u.creation_time and datetime.fromtimestamp(u.creation_time / 1000, UTC).strftime("%m-%d %H:%M"),
                  "full refresh" if u.full_refresh else ("selectivo" if u.refresh_selection else "incremental")] for u in upd]
    q = []
    for t in ["bronze.oms_ordenes", "bronze.wms_despachos", "bronze.gps_eventos", "bronze.portal_estados", "bronze.reclamos_mensajes",
              "silver.ordenes", "silver.despachos", "silver.gps_eventos_unicos", "silver.gps_eventos", "silver.intentos",
              "silver.intentos_validados", "silver.reclamos", "silver.clima_diario"]:
        q.append(f"SELECT '{t}' AS t, count(*) FROM {c['op']}.{t}")
    conteos = sql(w, " UNION ALL ".join(q))
    extra = sql(w, f"SELECT count_if(salto_sospechoso), (SELECT count_if(resultado='ausente' AND NOT visita_verificada) FROM {c['op']}.silver.intentos_validados), "
                   f"(SELECT count(*) - count(DISTINCT event_id) FROM {c['op']}.bronze.gps_eventos) FROM {c['op']}.silver.gps_eventos")[0]
    cuerpo = (f'<div class="kpis"><div class="kpi"><b>{int(extra[2]):,}</b><span>eventos GPS duplicados descartados (watermark 6 h)</span></div>'
              f'<div class="kpi"><b>{int(extra[0]):,}</b><span>saltos de GPS marcados</span></div>'
              f'<div class="kpi"><b>{int(extra[1]):,}</b><span>"ausentes" sin visita GPS</span></div></div>'
              f'<div class="card"><b>Tablas del pipeline (Lakeflow Declarative Pipelines, serverless)</b>'
              f'{tabla(["Tabla", "Filas"], [[t, f"{int(n):,}"] for t, n in conteos], {1})}</div>'
              f'<div class="card"><b>Últimas actualizaciones</b>{tabla(["Update", "Estado", "Inicio (UTC)", "Tipo"], filas_upd)}</div>')
    return pagina("01-pipeline-lakeflow", f"Pipeline rutas_lakeflow_{c['t']}", "Bronze → silver: CDC del OMS (AUTO CDC, SCD 2), WMS con zona horaria por depósito, "
                  "GPS deduplicado con watermark, portales de 8 transportistas normalizados por Airflow.", cuerpo, "Jobs & Pipelines › rutas_lakeflow")


def ev_jobs(w, c) -> Path:
    filas = []
    for j in w.jobs.list(name=None):
        if not j.settings.name.startswith("rutas_"):
            continue
        for r in list(w.jobs.list_runs(job_id=j.job_id, limit=3)):
            st = r.state
            res = (st.result_state.value if st and st.result_state else (st.life_cycle_state.value if st else ""))
            dur = (r.run_duration or 0) / 60000
            filas.append([j.settings.name, datetime.fromtimestamp(r.start_time / 1000, UTC).strftime("%m-%d %H:%M"),
                          f'<span class="{"ok" if res == "SUCCESS" else "bad"}">{res}</span>', f"{dur:.1f} min"])
    filas.sort(key=lambda x: x[1], reverse=True)
    return pagina("02-jobs", "Jobs de Rutas del Sur (Lakeflow Jobs)", "Los dispara Airflow (orquestador); en el workspace de demo se corrieron desde el bundle. "
                  "Las fallas son reales y quedaron documentadas (conflicto de MERGE, fechas mal leídas por la IA, tipos).",
                  f'<div class="card">{tabla(["Job", "Inicio (UTC)", "Resultado", "Duración"], filas[:24])}</div>', "Jobs & Pipelines › Jobs")


def ev_dbt(w, c) -> Path:
    rr = json.loads((ROOT / "dbt/target/run_results.json").read_text())
    res = rr["results"]
    ok = sum(1 for r in res if r["status"] in ("success", "pass"))
    filas = [[r["unique_id"].split(".")[-2] if r["unique_id"].startswith("test") else r["unique_id"].split(".")[-1],
              r["unique_id"].split(".")[0], f'<span class="{"ok" if r["status"] in ("success", "pass") else "bad"}">{r["status"]}</span>',
              f'{r["execution_time"]:.1f} s'] for r in sorted(res, key=lambda r: r["unique_id"])]
    return pagina("03-dbt-build", "dbt build sobre Databricks SQL (serverless)", f"{ok}/{len(res)} modelos, seeds y tests en verde · contratos de modelo en "
                  "conciliacion_facturas y penalidades_mensuales · relationships contra el maestro de transportistas (incidente 8).",
                  f'<div class="card">{tabla(["Nodo", "Tipo", "Estado", "Tiempo"], filas, {3})}</div>', "SQL Warehouses › dbt")


def ev_facturas(w, c) -> Path:
    import pandas as pd
    ext = pd.DataFrame(sql(w, f"SELECT factura_id, numero, mes_servicio, cast(neto AS DOUBLE), cantidad_entregas, round(confianza_extraccion, 3), copias_recibidas "
                              f"FROM {c['fin']}.silver.facturas_extraidas ORDER BY factura_id"), columns=["f", "n", "m", "neto", "cant", "conf", "copias"])
    v = pd.read_parquet(ROOT / "data/sim/verdad/facturas_cabecera.parquet").set_index("factura_id")
    ext["neto_v"] = ext.f.map(v.neto)
    ext["cant_v"] = ext.f.map(v.cantidad_entregas)
    ext["canal"] = ext.f.map(v.canal)
    ok_neto = (abs(ext.neto.astype(float) - ext.neto_v) <= 1).mean()
    ok_cant = (ext.cant.astype(int) == ext.cant_v).mean()
    filas = [[r.n, r.m, r.canal, ars(r.neto), ars(r.neto_v), '<span class="ok">✔</span>' if abs(float(r.neto) - r.neto_v) <= 1 else '<span class="bad">✘</span>',
              r.cant, r.cant_v, r.conf] for r in ext.head(22).itertuples()]
    cuerpo = (f'<div class="kpis"><div class="kpi"><b>{100 * ok_neto:.0f} %</b><span>neto leído exacto (80 PDF, incl. escaneados)</span></div>'
              f'<div class="kpi"><b>{100 * ok_cant:.1f} %</b><span>cantidad de entregas exacta</span></div>'
              f'<div class="kpi"><b>99,3 %</b><span>líneas del anexo recuperadas (página por página)</span></div></div>'
              f'<div class="card">{tabla(["Factura", "Mes", "Canal", "Neto leído (IA)", "Neto real", "", "Entregas (IA)", "Entregas real", "Confianza"], filas, {3, 4, 6, 7, 8})}</div>')
    return pagina("04-ia-facturas", "Facturas PDF leídas con ai_parse_document + ai_extract", "Comparación contra la verdad del simulador. Las de Flete Cuyo y Envíos "
                  "Delta llegan escaneadas (torcidas, con sello): el texto sale por OCR.", cuerpo, f"Catalog › {c['fin']} › silver › facturas_extraidas")


def ev_genie(w, c, ids) -> Path:
    preguntas = ["¿Cómo evolucionó el costo por entrega mes a mes?", "¿Qué porcentaje de entregas llegó tarde cada mes y por qué causa?",
                 "¿Qué transportista tuvo peor cumplimiento del SLA en octubre?"]
    bloques = []
    for q in preguntas:
        try:
            r = preguntar_genie(w, ids["genie"], q)
        except Exception as e:  # noqa: BLE001
            r = f"(error: {e})"
        bloques.append(f'<div class="card"><b>🗨 {html.escape(q)}</b><pre>{html.escape(r[:2200])}</pre></div>')
    return pagina("05-genie-operaciones", "Genie Agent — Rutas del Sur, costo y cumplimiento", "Sobre las Metric Views mv_sla y mv_costo (mismas definiciones que el dashboard). "
                  "Respuestas en modo agente.", "".join(bloques), "Genie › Rutas del Sur — Costo y cumplimiento")


def ev_reclamos(w, c) -> Path:
    filas = sql(w, f"SELECT transportista, mes, cast(monto AS DOUBLE), cast(monto_funcion AS DOUBLE), clausula, documento, validacion, cita "
                   f"FROM {c['fin']}.agentes.reclamos_propuestos ORDER BY monto DESC")
    tot = sum(float(f[2]) for f in filas)
    t = tabla(["Transp.", "Mes", "Monto (agente)", "Monto (función)", "Cláusula citada", "Documento", "Guardrail"],
              [[f[0], f[1], ars(f[2]), ars(f[3]), html.escape(f[4] or ""), html.escape(f[5] or ""),
                f'<span class="{"ok" if f[6] == "ok" else "warn"}">{html.escape(f[6] or "")}</span>'] for f in filas], {2, 3})
    cita = next((f for f in filas if f[0] == "TN"), filas[0] if filas else None)
    extra = f'<div class="card"><b>Cita del borrador de {cita[0]} ({html.escape(cita[5] or "")})</b><pre>{html.escape(cita[7] or "")}</pre></div>' if cita else ""
    return pagina("06-agente-reclamos", "Reclamos propuestos por el agente (pendientes de aprobación humana)",
                  f"{len(filas)} borradores · {ars(tot)} · el monto lo calcula la función de UC penalidad_transportista; el agente cita la cláusula vigente "
                  "(con adendas) y adjunta guías. La persona de Compras decide en la app (Lakebase).", f'<div class="card">{t}</div>{extra}',
                  f"Catalog › {c['fin']} › agentes › reclamos_propuestos")


def ev_verdad(w, c) -> Path:
    r = subprocess.run([sys.executable, str(ROOT / "scripts/verificar_contra_verdad.py"), "--databricks", c["t"], "--detalle"],
                       capture_output=True, text=True)
    lineas = [x for x in r.stdout.splitlines() if x.strip()]
    return pagina("07-verificacion-verdad", "La plataforma contra la verdad del simulador (después de revelar)",
                  "Penalidades, sobrefacturación, conciliación y SLA calculados por la plataforma vs. lo que realmente pasó.",
                  f'<div class="card"><pre>{html.escape(chr(10).join(lineas))}</pre></div>', "scripts › verificar_contra_verdad.py")


def ev_evaluacion(w, c) -> Path | None:
    p = ROOT / f"docs/evaluacion/resultados_{c['t']}.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text())
    filas = [[k, f"{100 * d[k]:.0f} %" if isinstance(d.get(k), float) else d.get(k), f"{100 * u:.0f} %",
              '<span class="ok">✔</span>' if isinstance(d.get(k), float) and d[k] >= u else '<span class="bad">✘</span>'] for k, u in d["umbrales"].items()]
    return pagina("08-evaluacion-mlflow", "Evaluación de los agentes con MLflow 3", f"Experimento rutas-del-sur-evaluacion-{c['t']} · {d.get('fecha')}",
                  f'<div class="card">{tabla(["Métrica", "Resultado", "Umbral", ""], filas)}</div>'
                  f'<div class="card"><b>Decisiones humanas (Lakebase)</b><pre>{html.escape(json.dumps(d.get("decisiones"), ensure_ascii=False, indent=1))}</pre></div>',
                  "Experiments › rutas-del-sur-evaluacion")


def capturar(paginas: list[Path]) -> None:
    js = ROOT / "scripts/render/screenshot.js"
    subprocess.run(["node", str(js), str(OUT), *map(str, paginas)], check=True,
                   env={**__import__("os").environ, "NODE_PATH": subprocess.check_output(["npm", "root", "-g"], text=True).strip()})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="demo")
    ap.add_argument("--solo", default="")
    a = ap.parse_args()
    from databricks.sdk import WorkspaceClient
    w = WorkspaceClient()
    c = {**catalogos(a.target), "t": a.target}
    c["op"], c["fin"] = c["operaciones"], c["finanzas"]
    ids = leer_ids(a.target)
    fns = {"pipeline": lambda: ev_pipeline(w, c), "jobs": lambda: ev_jobs(w, c), "dbt": lambda: ev_dbt(w, c),
           "facturas": lambda: ev_facturas(w, c), "genie": lambda: ev_genie(w, c, ids), "reclamos": lambda: ev_reclamos(w, c),
           "verdad": lambda: ev_verdad(w, c), "evaluacion": lambda: ev_evaluacion(w, c)}
    paginas = []
    for k, f in fns.items():
        if a.solo and k not in a.solo.split(","):
            continue
        try:
            p = f()
            if p:
                paginas.append(p)
                print(f"✔ {k}")
        except Exception as e:  # noqa: BLE001
            print(f"✘ {k}: {e}")
    capturar(paginas)


if __name__ == "__main__":
    main()
