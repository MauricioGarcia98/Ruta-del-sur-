"""Pide al Supervisor un borrador de reclamo por cada transportista-mes con penalidad y lo deja para aprobación humana.

    python agentes/reclamos/proponer.py --target demo --mes ultimo     # último mes facturado
    python agentes/reclamos/proponer.py --target demo --mes 2026-08
    python agentes/reclamos/proponer.py --target demo --mes todos

Guardrail (incidente 6): el monto del borrador se compara con la función determinística de UC. Si el agente devuelve
otro número (unidades, redondeo, alucinación) se usa el de la función y el reclamo queda marcado para revisión.
Ningún reclamo sale de acá: va a finanzas.agentes.reclamos_propuestos y la app pide la decisión de una persona.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from agentes.comun import catalogos, leer_ids, preguntar_endpoint, sql  # noqa: E402

DDL = """CREATE TABLE IF NOT EXISTS {fin}.agentes.reclamos_propuestos (
  reclamo_id STRING, transportista STRING, mes STRING, monto DECIMAL(18,2), monto_agente DECIMAL(18,2),
  monto_funcion DECIMAL(18,2), clausula STRING, documento STRING, cita STRING, entregas BIGINT, tarde_computables BIGINT,
  excedentes BIGINT, tope_aplicado BOOLEAN, guias_ejemplo STRING, resumen STRING, validacion STRING, respuesta_agente STRING,
  propuesto_en TIMESTAMP) COMMENT 'Borradores de reclamos preparados por el agente; la decisión humana está en Lakebase'"""


def extraer_json(texto: str) -> dict:
    m = re.search(r"```json\s*(\{.*?\})\s*```", texto, re.S) or re.search(r"(\{[^{}]*\"monto\"[^{}]*\})", texto, re.S)
    if not m:
        raise ValueError("el agente no devolvió el bloque JSON")
    return json.loads(m.group(1))


def validar(prop: dict, fn: dict) -> tuple[float, str]:
    """Devuelve (monto final, validación). La función manda; el agente explica."""
    try:
        m_ag = float(prop.get("monto"))
    except (TypeError, ValueError):
        return fn["monto"], "el agente no informó un monto numérico: se usa el de la función"
    if fn["monto"] == 0:
        return 0.0, "ok" if m_ag == 0 else f"el agente propuso {m_ag:,.2f} pero no corresponde penalidad"
    if abs(m_ag - fn["monto"]) / fn["monto"] > 0.005:
        return fn["monto"], (f"monto del agente {m_ag:,.2f} ≠ función {fn['monto']:,.2f} "
                             f"(x{m_ag / fn['monto']:.1f}): se usa el de la función")
    return fn["monto"], "ok"


def proponer(w, target: str, mes: str) -> list[dict]:
    c = catalogos(target)
    ids = leer_ids(target)
    sql(w, DDL.format(fin=c["finanzas"]))
    filtro = {"todos": "true", "ultimo": f"mes = (SELECT max(mes) FROM {c['finanzas']}.gold.penalidades_mensuales)"}.get(mes, f"mes = '{mes}'")
    casos = sql(w, f"SELECT transportista, mes, cast(monto AS DOUBLE), clausula, documento, entregas, tarde_computables, excedentes, "
                   f"tope_aplicado FROM {c['finanzas']}.gold.penalidades_mensuales WHERE {filtro} AND monto > 0 ORDER BY mes, transportista")
    out = []
    for t, m, monto, cl, doc, ent, tarde, exc, tope in casos:
        fn = {"monto": round(float(monto), 2)}
        pregunta = f"Prepará el borrador de reclamo de penalidad por incumplimiento de SLA para el transportista {t} en el mes {m}."
        try:
            resp = preguntar_endpoint(w, ids["supervisor_endpoint"], pregunta)
            prop = extraer_json(resp)
        except Exception as e:  # noqa: BLE001
            resp, prop = f"ERROR: {e}", {}
        final, val = validar(prop, fn)
        fila = {"reclamo_id": f"{t}-{m}", "transportista": t, "mes": m, "monto": final, "monto_agente": prop.get("monto"),
                "monto_funcion": fn["monto"], "clausula": prop.get("clausula") or cl, "documento": prop.get("documento") or doc,
                "cita": prop.get("cita", ""), "entregas": ent, "tarde_computables": tarde, "excedentes": exc,
                "tope_aplicado": tope == "true", "guias_ejemplo": json.dumps(prop.get("guias_ejemplo", [])[:10]),
                "resumen": prop.get("resumen", ""), "validacion": val, "respuesta_agente": resp[:8000]}
        out.append(fila)
        print(f"{t} {m}: función {fn['monto']:>12,.2f} · agente {prop.get('monto')} · cláusula {fila['clausula']} · {val}")
    if out:
        def lit(v):
            if v is None:
                return "NULL"
            if isinstance(v, bool):
                return "true" if v else "false"
            if isinstance(v, int | float):
                return str(v)
            return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"
        cols = list(out[0])
        valores = ",\n".join("(" + ", ".join(lit(f[k]) for k in cols) + ", current_timestamp())" for f in out)
        sql(w, f"""MERGE INTO {c['finanzas']}.agentes.reclamos_propuestos t
                   USING (SELECT * FROM VALUES {valores} AS v({', '.join(cols)}, propuesto_en)) s ON t.reclamo_id = s.reclamo_id
                   WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *""")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="dev")
    ap.add_argument("--mes", default="ultimo")
    a = ap.parse_args()
    from databricks.sdk import WorkspaceClient
    proponer(WorkspaceClient(), a.target, a.mes)


if __name__ == "__main__":
    main()
