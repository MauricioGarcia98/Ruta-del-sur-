"""Evaluación de los agentes con MLflow 3 (mlflow.genai.evaluate), contra respuestas conocidas.

  1. Knowledge Assistant de contratos: 50 preguntas → ¿cita la cláusula correcta? ¿da los valores correctos?
     (incluye las trampas de cláusulas derogadas por adendas — incidente 5)
  2. Agente de reclamos: monto propuesto vs. la VERDAD del simulador (error < 2 %) y cláusula citada correcta (≥ 90 %).
  3. Decisiones humanas (Lakebase → Unity Catalog): % aprobado, montos ajustados; vuelven como feedback del agente.

    python agentes/evaluacion/evaluar.py --target demo [--solo ka,reclamos,humanos] [--compuerta]
Resultados: experimento de MLflow + docs/evaluacion/resultados_<target>.json. Con --compuerta, sale con código 1 si
no se cumplen los umbrales (lo usa deploy.yml antes de prod).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from agentes.comun import agente_reclamos, asistente_contratos, leer_ids, sql  # noqa: E402
from agentes.evaluacion.benchmark_contratos import preguntas  # noqa: E402
from agentes.reclamos.proponer import extraer_json  # noqa: E402

UMBRALES = {"ka_clausula": 0.80, "ka_valores": 0.80, "reclamos_monto_2pct": 0.95, "reclamos_clausula": 0.90,
            "clientes_motivo": 0.75, "clientes_guia": 0.95}


def _norm(s: str) -> str:
    return re.sub(r"[.\s$]", "", s.lower()).replace(",", "")


def scorers():
    from mlflow.entities import Feedback
    from mlflow.genai.scorers import scorer

    @scorer
    def clausula_correcta(outputs, expectations) -> Feedback:
        esp = expectations.get("clausula")
        if not esp:
            return Feedback(value=True, rationale="la pregunta no exige cláusula")
        ok = re.search(rf"(?<![\d.]){re.escape(esp)}(?![\d])", str(outputs)) is not None
        return Feedback(value=ok, rationale=f"esperada {esp}")

    @scorer
    def valores_correctos(outputs, expectations) -> Feedback:
        faltan = [v for v in expectations.get("debe_contener", []) if _norm(v) not in _norm(str(outputs))]
        return Feedback(value=not faltan, rationale=f"faltan {faltan}" if faltan else "todos presentes")

    @scorer
    def monto_dentro_2pct(outputs, expectations) -> Feedback:
        try:
            m = float(extraer_json(str(outputs))["monto"])
        except Exception as e:  # noqa: BLE001
            return Feedback(value=False, rationale=f"sin JSON/monto: {e}")
        real = float(expectations["monto"])
        err = abs(m - real) / real if real else abs(m)
        return Feedback(value=err < 0.02, rationale=f"agente {m:,.2f} vs verdad {real:,.2f} (error {100 * err:.2f} %)")

    @scorer
    def cita_clausula_reclamo(outputs, expectations) -> Feedback:
        try:
            cl = str(extraer_json(str(outputs)).get("clausula", ""))
        except Exception:  # noqa: BLE001
            cl = ""
        esp = expectations["clausula"].split(" ")[0]
        return Feedback(value=cl.startswith(esp), rationale=f"citó {cl!r}, esperada {esp}")

    return clausula_correcta, valores_correctos, monto_dentro_2pct, cita_clausula_reclamo


def tasa(res, nombre: str) -> float:
    m = res.metrics
    for k in (f"{nombre}/mean", nombre):
        if k in m:
            return float(m[k])
    return float("nan")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="dev")
    ap.add_argument("--solo", default="ka,reclamos,clientes,humanos")
    ap.add_argument("--max-reclamos", type=int, default=16)
    ap.add_argument("--compuerta", action="store_true")
    a = ap.parse_args()
    import mlflow
    from databricks.sdk import WorkspaceClient

    w = WorkspaceClient()
    ids = leer_ids(a.target)
    mlflow.set_tracking_uri("databricks")
    mlflow.set_experiment(f"/Users/{w.current_user.me().user_name}/rutas-del-sur-evaluacion-{a.target}")
    clausula, valores, monto, cita = scorers()
    out = {"target": a.target, "fecha": datetime.now(UTC).isoformat(timespec="seconds"), "umbrales": UMBRALES}

    if "ka" in a.solo:
        data = [{"inputs": {"pregunta": p["pregunta"]}, "expectations": {"clausula": p["clausula"], "debe_contener": p["debe_contener"]}}
                for p in preguntas()]
        with mlflow.start_run(run_name="asistente_contratos"):
            r = mlflow.genai.evaluate(data=data, predict_fn=lambda pregunta: asistente_contratos(w, ids, pregunta),
                                      scorers=[clausula, valores])
        out["ka_clausula"], out["ka_valores"] = tasa(r, "clausula_correcta"), tasa(r, "valores_correctos")
        print(f"KA: cláusula correcta {out['ka_clausula']:.0%} · valores correctos {out['ka_valores']:.0%}")

    if "reclamos" in a.solo:
        verdad = {(p["transportista"], p["mes"]): p for p in json.loads((ROOT / "data/sim/verdad/penalidades.json").read_text())}
        casos = [v for v in verdad.values() if v["monto"] > 0]
        casos = sorted(casos, key=lambda v: (v["mes"], v["transportista"]))[-a.max_reclamos:]
        data = [{"inputs": {"pregunta": f"Prepará el borrador de reclamo de penalidad por incumplimiento de SLA para el "
                                        f"transportista {v['transportista']} en el mes {v['mes']}."},
                 "expectations": {"monto": v["monto"], "clausula": v["clausula"]}} for v in casos]
        with mlflow.start_run(run_name="agente_reclamos"):
            r = mlflow.genai.evaluate(data=data, scorers=[monto, cita],
                                      predict_fn=lambda pregunta: agente_reclamos(w, ids, pregunta))
        out["reclamos_monto_2pct"], out["reclamos_clausula"] = tasa(r, "monto_dentro_2pct"), tasa(r, "cita_clausula_reclamo")
        out["reclamos_casos"] = len(data)
        print(f"Reclamos: monto < 2 % en {out['reclamos_monto_2pct']:.0%} · cláusula correcta {out['reclamos_clausula']:.0%}")

    if "clientes" in a.solo:
        # Clasificación de reclamos de clientes (ai_classify / regex) contra las etiquetas del simulador
        import pandas as pd
        cat = f"rds_comercial_{a.target}"
        k = pd.DataFrame(sql(w, f"SELECT reclamo_id, motivo, guia_mencionada, sentimiento FROM {cat}.silver.reclamos_clasificados"),
                         columns=["reclamo_id", "motivo", "guia", "sentimiento"])
        v = pd.read_parquet(ROOT / "data/sim/verdad/reclamos_etiquetas.parquet")
        j = v.merge(k, on="reclamo_id")
        # Bug del simulador encontrado acá: marcaba "menciona la guía" en mensajes sin la guía. La etiqueta correcta sale
        # del texto (corregido en simulador/reclamos.py; se recalcula para datos generados antes del arreglo).
        txt = pd.read_parquet(ROOT / "data/sim/sistemas/reclamos/mensajes.parquet")[["reclamo_id", "texto"]]
        j = j.merge(txt, on="reclamo_id")
        j["etiqueta_guia"] = [g if isinstance(g, str) and g.lower() in t.lower() else None for g, t in zip(j.etiqueta_guia, j.texto, strict=True)]
        out["clientes_casos"] = len(j)
        out["clientes_motivo"] = float((j.motivo == j.etiqueta_motivo).mean())
        out["clientes_motivo_en_etiquetas"] = float(j.apply(lambda r: r.motivo in list(r.etiqueta_motivos), axis=1).mean())
        out["clientes_guia"] = float((j.guia.fillna("") == j.etiqueta_guia.fillna("")).mean())
        neg = j.etiqueta_sentimiento == "negativo"
        out["clientes_sentimiento_negativo"] = float(j[neg].sentimiento.isin(["negative", "negativo", "mixed"]).mean())
        out["clientes_confusion"] = pd.crosstab(j.etiqueta_motivo, j.motivo).to_dict()
        print(f"Reclamos de clientes ({len(j)}): motivo {out['clientes_motivo']:.0%} · guía {out['clientes_guia']:.0%} · "
              f"negativos detectados {out['clientes_sentimiento_negativo']:.0%}")

    if "humanos" in a.solo:
        try:
            filas = sql(w, f"SELECT decision, count(*), sum(monto_propuesto), sum(coalesce(monto_aprobado, 0)) "
                           f"FROM rds_lakebase_{a.target}.reclamos.decisiones GROUP BY decision")
            out["decisiones"] = {d: {"n": int(n), "propuesto": float(p or 0), "aprobado": float(ap_ or 0)} for d, n, p, ap_ in filas}
            print(f"Decisiones humanas: {out['decisiones']}")
        except Exception as e:  # noqa: BLE001
            out["decisiones"] = f"sin decisiones todavía ({str(e)[:80]})"

    dst = ROOT / "docs/evaluacion" / f"resultados_{a.target}.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    previo = json.loads(dst.read_text()) if dst.exists() else {}
    out = {**previo, **out}   # correr una sola sección no borra las demás
    dst.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    fallas = [k for k, u in UMBRALES.items() if k in out and not out[k] >= u]
    print("✔ umbrales cumplidos" if not fallas else f"✘ por debajo del umbral: {fallas}")
    if a.compuerta and fallas:
        sys.exit(1)


if __name__ == "__main__":
    main()
