"""Construye los diagramas de docs/arquitectura (Excalidraw editables + SVG/PNG).

    python scripts/diagrams/build.py && node scripts/render/render_excalidraw.js
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from diagrams.kit import HAND, C, Diagram  # noqa: E402

BUILD = Path(__file__).resolve().parent / "build"
ALL: list = []


def diagram(fn):
    ALL.append(fn)
    return fn


@diagram
def general():
    d = Diagram("01-general", "Rutas del Sur · arquitectura general",
                "De los sistemas de un operador logístico a un reclamo aprobado por una persona")
    x = 42
    for s, th in [("8 transportistas tercerizados", "blue"), ("~15.000 entregas/día (demo: 450)", "yellow"),
                  ("lluvia, feriados e IPC reales", "teal"), ("8 incidentes provocados", "orange"),
                  ("3 Genie Agents + funciones de UC", "violet"), ("up / down con un botón", "green")]:
        x += d.chip(x, 112, s, th, size=16, h=34) + 14
    d.zone(40, 180, 380, 900, "Sistemas y proveedores", "yellow", "people", "simulados, con defectos reales")
    oms = d.card(60, 260, 340, 100, "OMS · Postgres", "órdenes, cambios, DELETE", "blue", "db")
    wms = d.card(60, 380, 340, 100, "WMS · SQL Server", "hora local sin zona (Mendoza = Chile)", "blue", "db")
    gps = d.card(60, 500, 340, 100, "App de choferes · GPS", "duplicados, saltos, offline", "teal", "phone")
    prov = d.card(60, 620, 340, 120, "Portales de transportistas", "SFTP (CSV, Latin-1, Excel)\nAPIs (OAuth, cursor, 429, 500)\nmail con Excel", "orange", "api")
    pdf = d.card(60, 760, 340, 100, "Facturas y contratos PDF", "algunas escaneadas, adendas", "red", "pdf")
    d.card(60, 880, 340, 100, "Reclamos de clientes", "WhatsApp, mail, audios", "pink", "headset")

    d.zone(460, 180, 300, 900, "Orquestación", "gray", "gear", "Airflow 3 en AKS")
    af = d.card(480, 600, 260, 200, "Airflow", "un DAG por transportista\ncontrato de datos\nlanding por hash\norquestador + Cosmos", "gray", "gear")
    lfc = d.card(480, 300, 260, 110, "Lakeflow Connect", "CDC por log", "red", "stream")
    eh = d.card(480, 450, 260, 100, "Event Hubs", "Kafka", "blue", "stream")

    d.zone(800, 180, 1100, 900, "Azure Databricks · Unity Catalog", "red", "databricks", "operaciones · finanzas · comercial")
    br = d.card(830, 300, 200, 110, "Bronze", "tal cual llega", "bronze")
    sv = d.card(1060, 300, 220, 110, "Silver · Lakeflow", "TZ por depósito\nGPS con watermark", "silver")
    gd = d.card(1310, 300, 220, 110, "Gold · dbt", "tests y contratos", "gold")
    mv = d.card(1560, 300, 310, 110, "Metric Views", "costo y SLA: una definición", "green", "chart")
    ia = d.card(830, 470, 450, 110, "IA de documentos", "ai_parse_document + ai_extract\nfacturas · contratos por cláusula", "violet", "sparkle")
    dash = d.card(1560, 470, 310, 100, "Dashboard AI/BI", "las 3 preguntas", "green", "chart")
    gen = d.card(1310, 640, 260, 150, "Genie Agents", "operaciones\ncontratos\nreclamos (modo agente)", "violet", "robot")
    fn = d.card(830, 640, 450, 150, "Funciones de UC", "penalidad_transportista (monto)\nclausula_vigente (cita)\nevidencia_entregas_tarde (guías)", "gray", "gear")
    app = d.card(1600, 640, 270, 150, "Databricks App", "aprobación humana\nnada sale sin una persona", "blue", "person")
    lb = d.card(1600, 840, 270, 100, "Lakebase", "decisiones (Postgres)", "blue", "db")
    ml = d.card(1310, 840, 260, 100, "MLflow 3", "evaluación + compuerta", "teal", "check")
    d.card(830, 840, 450, 100, "Gobierno", "ABAC por tags · Delta Sharing por transportista", "green", "shield")
    for a, b in [(oms, lfc), (wms, lfc), (gps, eh), (prov, af), (lfc, br), (eh, br), (af, br), (br, sv), (sv, gd), (gd, mv),
                 (pdf, ia), (ia, gd), (mv, dash), (gd, fn), (fn, gen), (gen, app), (app, lb), (lb, ml)]:
        d.arrow(start=a, end=b)
    d.footer(40, 1110)
    return d


@diagram
def agente():
    d = Diagram("02-agente-reclamos", "El ciclo del agente de reclamos",
                "datos → agente → acción con plata → aprobación humana → evaluación")
    pen = d.card(60, 200, 380, 140, "1 · penalidad_transportista()", "función de UC, determinística\nmonto + cláusula vigente\n(misma lógica que dbt y Python)", "gold", "coin")
    cl = d.card(60, 380, 380, 140, "2 · clausula_vigente()", "contratos partidos por cláusula\nla adenda vigente primero\n(incidente 5)", "violet", "doc")
    ev = d.card(60, 560, 380, 120, "3 · evidencia_entregas_tarde()", "hasta 50 guías fuera de SLA", "teal", "search")
    ag = d.card(540, 340, 380, 200, "Genie Agent de reclamos", "modo agente (varios pasos)\nredacta el borrador\ncita la cláusula\ntermina en JSON", "violet", "robot")
    gr = d.card(1020, 200, 380, 160, "Guardrail", "monto del borrador = función?\nsi no: gana la función\ny se marca para revisión\n(incidente 6)", "red", "shield")
    tb = d.card(1020, 420, 380, 120, "finanzas.agentes", "reclamos_propuestos", "gold", "table")
    ap = d.card(1020, 600, 380, 140, "Databricks App", "Compras aprueba (puede bajar\nel monto) o rechaza con motivo", "blue", "person")
    lb = d.card(1500, 600, 340, 140, "Lakebase", "reclamos.decisiones\nregistrado en Unity Catalog", "blue", "db")
    ml = d.card(1500, 300, 340, 180, "MLflow 3", "monto < 2 % vs verdad: 100 %\ncláusula correcta: 100 %\ncontratos: 98 % / 100 %\n+ decisiones humanas", "teal", "check")
    for a, b in [(pen, ag), (cl, ag), (ev, ag), (ag, gr), (gr, tb), (tb, ap), (ap, lb), (lb, ml)]:
        d.arrow(start=a, end=b)
    d.note(60, 740, 860, 130, "Knowledge Assistant y Supervisor Agent pasaron a 'legacy' durante el proyecto (ADR-014):\n"
           "agentes/desplegar.py los usa si la cuenta todavía los tiene y, si no, cae a Genie Agents + funciones.", "yellow")
    d.footer(40, 900)
    return d


@diagram
def ingesta():
    d = Diagram("03-ingesta-airflow", "Ingesta: lo que pasa fuera de Databricks", "Airflow normaliza formato, no contenido")
    srcs = [("TN · SFTP CSV", "orange"), ("CL · SFTP Latin-1", "orange"), ("EP · SFTP Excel combinado", "orange"),
            ("LA · API OAuth", "cyan"), ("RS · API cursor + 429", "cyan"), ("MY · API 500 intermitentes", "cyan"),
            ("FC / ED · mail + Excel", "pink")]
    ids = []
    for i, (s, th) in enumerate(srcs):
        ids.append(d.card(60, 190 + i * 100, 360, 80, s, "", th))
    v = d.card(520, 330, 400, 260, "guardar_portal()", "1. contrato de datos\n   (si falla → cuarentena)\n2. crudo tal cual\n3. JSONL normalizado\n4. nombre = sha256\n   (reintento = no duplica)", "gray", "shield")
    lnd = d.card(1020, 330, 360, 120, "Volume landing", "portales/ · portales_norm/\ncuarentena/", "yellow", "folder")
    orq = d.card(1020, 520, 360, 160, "orquestador (Asset)", "lakeflow_refresh\n→ ia_documentos\n→ dbt (Cosmos)\n→ calidad", "gray", "gear")
    for i in ids:
        d.arrow(start=i, end=v)
    d.arrow(start=v, end=lnd)
    d.arrow(start=lnd, end=orq)
    d.text(1020, 720, "Sin claves: workload identity → Key Vault y token de Entra ID para Databricks", 17, C["red"], HAND)
    d.footer(40, 920)
    return d


@diagram
def medallon():
    d = Diagram("04-medallon", "Bronze → silver (Lakeflow) → gold (dbt)", "Dónde se ataja cada defecto")
    filas = [("bronze", "OMS historia SCD 2 · WMS hora local · GPS crudo con duplicados · portales normalizados · reclamos"),
             ("silver", "órdenes vigentes · despachos en UTC por depósito · intentos deduplicados y mapeados ·\nGPS dedupe (watermark 6 h) + saltos por viaje · intentos validados con llegada GPS"),
             ("gold", "fct_entregas (horas hábiles, causa de la demora) · tarifa_mensual (IPC/gasoil reales) ·\nconciliacion_facturas · penalidades_mensuales (contrato vigente) · Metric Views")]
    for i, (t, s) in enumerate(filas):
        d.card(60, 190 + i * 170, 1700, 140, t.upper(), s, t)
    d.footer(40, 720)
    return d


DIAGRAMAS_EXTRA = []


def main() -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    for fn in ALL:
        p = fn().save(BUILD)
        print(p.name)


if __name__ == "__main__":
    main()
