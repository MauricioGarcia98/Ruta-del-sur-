"""Benchmark del Genie de operaciones: preguntas del directorio con la respuesta correcta calculada por SQL.

El criterio del plan: "costo por entrega y % tarde dan IGUAL en el dashboard, en la Metric View y en Genie". Acá se
pregunta a Genie (modo agente) y se verifica que el número de su respuesta coincida con el de la Metric View.

    python scripts/genie_eval.py --target demo [--compuerta]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agentes.comun import leer_ids, preguntar_genie, sql  # noqa: E402


def casos(t: str) -> list[dict]:
    op, fin = f"rds_operaciones_{t}", f"rds_finanzas_{t}"
    return [
        {"pregunta": "¿Cuál fue el porcentaje de entregas tarde en octubre de 2026?",
         "sql": f"SELECT round(100 * MEASURE(`Porcentaje tarde`), 2) FROM {op}.gold.mv_sla WHERE `Mes` = '2026-10'", "tolerancia": 0.05},
        {"pregunta": "¿Cuál fue el costo por entrega en octubre de 2026?",
         "sql": f"SELECT round(MEASURE(`Costo por entrega`), 0) FROM {fin}.gold.mv_costo WHERE `Mes` = '2026-10'", "tolerancia": 0.005},
        {"pregunta": "¿Cuántas entregas hubo en septiembre de 2026?",
         "sql": f"SELECT MEASURE(`Entregas`) FROM {op}.gold.mv_sla WHERE `Mes` = '2026-09'", "tolerancia": 0.0},
        {"pregunta": "¿Cuánto corresponde reclamarle en total a Rápido Sur por penalidades de octubre de 2026?",
         "sql": f"SELECT round(sum(monto), 0) FROM {fin}.gold.penalidades_mensuales WHERE transportista = 'RS' AND mes = '2026-10'", "tolerancia": 0.005},
    ]


def numeros(texto: str) -> list[float]:
    out = []
    for m in re.findall(r"\d[\d.,]*", texto.replace(" ", " ")):
        s = m.rstrip(".,")
        if "," in s and "." in s:
            s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
        elif "," in s:
            s = s.replace(",", ".") if len(s.split(",")[-1]) != 3 else s.replace(",", "")
        elif s.count(".") > 1 or (s.count(".") == 1 and len(s.split(".")[-1]) == 3):
            s = s.replace(".", "")
        try:
            out.append(float(s))
        except ValueError:
            pass
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="dev")
    ap.add_argument("--compuerta", action="store_true")
    a = ap.parse_args()
    from databricks.sdk import WorkspaceClient
    w = WorkspaceClient()
    sid = leer_ids(a.target)["genie"]
    res = []
    for c in casos(a.target):
        esperado = float(sql(w, c["sql"])[0][0])
        resp = preguntar_genie(w, sid, c["pregunta"])
        ok = any(abs(n - esperado) <= max(c["tolerancia"] * abs(esperado), 0.01) for n in numeros(resp))
        res.append({"pregunta": c["pregunta"], "esperado": esperado, "ok": ok, "respuesta": resp[:600]})
        print(f"{'✔' if ok else '✘'} {c['pregunta']} → esperado {esperado:,}")
    dst = ROOT / "docs/evaluacion" / f"genie_{a.target}.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(res, indent=1, ensure_ascii=False))
    if a.compuerta and not all(r["ok"] for r in res):
        sys.exit(1)


if __name__ == "__main__":
    main()
