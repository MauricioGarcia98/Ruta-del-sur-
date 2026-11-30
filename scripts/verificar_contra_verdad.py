"""Compara la capa gold (dbt) contra la VERDAD del simulador: ¿la plataforma calcula lo que realmente pasó?

  - penalidades: monto por transportista y mes (criterio de aceptación: error < 2 %)
  - conciliación: ¿se detecta la sobrefacturación sorteada y el ajuste mal aplicado?
  - SLA: % tarde según la plataforma vs. el real

    python scripts/verificar_contra_verdad.py [--duckdb data/dbt_ci/main.duckdb] [--umbral 2]
Sale con código 1 si algún criterio no se cumple (lo usa la CI).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from simulador import config as C  # noqa: E402


def cargar_gold_duckdb(path: str) -> dict[str, pd.DataFrame]:
    import duckdb
    con = duckdb.connect(path, read_only=True)
    out = {}
    for alias in ["rds_operaciones_ci", "rds_finanzas_ci"]:
        con.execute(f"ATTACH '{Path(path).parent / (alias + '.duckdb')}' AS {alias} (READ_ONLY)")
    out["pen"] = con.execute("select * from rds_finanzas_ci.gold.penalidades_mensuales").df()
    out["conc"] = con.execute("select * from rds_finanzas_ci.gold.conciliacion_facturas").df()
    out["sla"] = con.execute("select * from rds_operaciones_ci.gold.agg_sla_mensual").df()
    return out


def comparar(gold: dict[str, pd.DataFrame], sim: Path, umbral: float) -> bool:
    ok = True
    v = pd.DataFrame(json.loads((sim / "verdad/penalidades.json").read_text()))
    m = v.merge(gold["pen"], left_on=["transportista", "mes"], right_on=["transportista", "mes"], suffixes=("_real", "_plat"))
    m["monto_plat"] = m["monto_plat"].astype(float)
    m["error_pct"] = (100 * (m.monto_plat - m.monto_real).abs() / m.monto_real.where(m.monto_real > 0, 1)).round(2)
    tot_real, tot_plat = m.monto_real.sum(), m.monto_plat.sum()
    err_tot = abs(tot_plat - tot_real) / tot_real * 100
    malos = m[m.error_pct > umbral]
    print(f"PENALIDADES  {len(m)} transportista-mes · total real ${tot_real:,.0f} · plataforma ${tot_plat:,.0f} · error total {err_tot:.2f} %")
    print(f"             meses con error > {umbral} %: {len(malos)} ({100 * len(malos) / len(m):.0f} %)")
    if len(malos):
        print(malos[["transportista", "mes", "monto_real", "monto_plat", "tarde_computables_real", "tarde_computables_plat"]].head(8).to_string(index=False))
    ok &= err_tot < umbral and len(malos) / len(m) <= 0.10
    f = pd.DataFrame(json.loads((sim / "verdad/facturacion.json").read_text()))
    c = f.merge(gold["conc"], on="factura_id")
    det = c[c.reentregas_fantasma_monto > 0]
    if len(det):
        cap = det.reentregas_fantasma.astype(float).sum() / det.reentregas_fantasma_monto.sum() * 100
        print(f"SOBREFACTURACIÓN  real ${det.reentregas_fantasma_monto.sum():,.0f} · detectada ${det.reentregas_fantasma.astype(float).sum():,.0f} ({cap:.1f} %)")
        ok &= cap >= 95
    aj = c[c.ajuste_mal_aplicado]
    if len(aj):
        print(f"AJUSTE MAL APLICADO  {len(aj)} facturas · efecto tarifa detectado ${aj.efecto_tarifa.astype(float).sum():,.0f}")
        ok &= bool((aj.efecto_tarifa.astype(float) != 0).all())
    # "conciliada automáticamente" = leída del PDF y cruzada contra entregas sin intervención manual; el resultado puede
    # ser "sin diferencias" o "con diferencias explicadas". Acá se mide si el veredicto coincide con la verdad.
    real_dif = c["diferencia_x"].abs() > 0.005 * c["neto_correcto"]
    plat_dif = c["estado"] == "con_diferencias"
    print(f"CONCILIACIÓN  {len(c)} facturas cruzadas automáticamente · veredicto correcto en {100 * (real_dif == plat_dif).mean():.1f} % "
          f"(con diferencias reales: {int(real_dif.sum())}, marcadas por la plataforma: {int(plat_dif.sum())})")
    ok &= (real_dif == plat_dif).mean() >= 0.95
    e = pd.read_parquet(sim / "verdad/entregas.parquet")
    real = e.groupby(["transportista", "mes_servicio"]).tarde_sla_real.mean().mul(100).rename("real")
    plat = gold["sla"].groupby(["transportista", "mes_servicio"]).apply(lambda g: 100 * g.tarde_sla.sum() / g.entregas.sum()).rename("plat")
    j = pd.concat([real, plat], axis=1).dropna()
    print(f"SLA  diferencia media |real − plataforma| = {(j.real - j.plat).abs().mean():.2f} puntos de % tarde")
    return bool(ok)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--duckdb", default=str(ROOT / "data/dbt_ci/main.duckdb"))
    ap.add_argument("--umbral", type=float, default=2.0)
    a = ap.parse_args()
    ok = comparar(cargar_gold_duckdb(a.duckdb), C.SALIDA, a.umbral)
    print("✔ criterios cumplidos" if ok else "✘ hay criterios sin cumplir")
    sys.exit(0 if ok else 1)
