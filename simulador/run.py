"""CLI del simulador.

    python -m simulador.run seed [--escala 0.03] [--escenario auto|historia|ciego|revelado] [--sin-pdfs]
    python -m simulador.run resumen          # números clave de la verdad (para calibrar; NO mirar en modo ciego)
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from collections import defaultdict
from datetime import date

from simulador import config as C
from simulador import escenario as E
from simulador.empresa import simular
from simulador.salida import escribir


def seed(a) -> None:
    esc = E.cargar(a.escenario)
    t0 = time.time()
    out = C.SALIDA
    if out.exists() and a.reset:
        shutil.rmtree(out)
    ds = simular(esc, escala=a.escala, hasta=date.fromisoformat(a.hasta) if a.hasta else C.HASTA)
    print(f"simulación: {len(ds.ordenes):,} órdenes · {len(ds.entregas):,} entregas · {len(ds.gps):,} eventos GPS · "
          f"{len(ds.facturas)} facturas · {len(ds.reclamos):,} reclamos ({time.time() - t0:.0f}s) — escenario {esc.modo}")
    escribir(ds, out, con_pdfs=not a.sin_pdfs)
    (out / "manifiesto.json").write_text(json.dumps({
        "escala": a.escala, "escenario_modo": esc.modo, "sello": esc.sello(), "desde": str(C.DESDE),
        "hasta": a.hasta or str(C.HASTA), "ordenes": len(ds.ordenes), "entregas": len(ds.entregas)}, indent=1))
    print(f"→ {out} ({time.time() - t0:.0f}s)")


def resumen(_a) -> None:
    import pandas as pd
    e = pd.read_parquet(C.SALIDA / "verdad/entregas.parquet")
    print(e.groupby("mes_servicio")[["tarde_cliente", "tarde_sla_real"]].mean().round(3))
    pen = json.loads((C.SALIDA / "verdad/penalidades.json").read_text())
    tot = defaultdict(float)
    for p in pen:
        tot[p["transportista"]] += p["monto"]
    print({k: round(v) for k, v in tot.items()})


def main() -> None:
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("seed")
    s.add_argument("--escala", type=float, default=C.ESCALA)
    s.add_argument("--escenario", default="auto")
    s.add_argument("--hasta", default=None)
    s.add_argument("--sin-pdfs", action="store_true")
    s.add_argument("--reset", action="store_true")
    s.set_defaults(f=seed)
    sp.add_parser("resumen").set_defaults(f=resumen)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
