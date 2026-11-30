"""Silver "de laboratorio" en DuckDB, para correr dbt completo en la CI sin Databricks.

Replica, con el mismo código de normalización y las mismas reglas, lo que hacen los pipelines Lakeflow
(src/pipelines/) y el job de IA de documentos. Las facturas "extraídas" salen de la verdad del simulador (= una
extracción perfecta): en Databricks las produce ai_extract y se miden contra esta misma verdad.

    python scripts/local_silver.py      # → data/dbt_ci/*.duckdb
"""

from __future__ import annotations

import json
import math
import sys
from datetime import timedelta
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "scripts")]

from publicos_a_landing import filas  # noqa: E402

from rutas_del_sur import portales as P  # noqa: E402
from rutas_del_sur.tiempo import TZ_SERVIDOR_WMS, local_naive_a_utc  # noqa: E402
from simulador import config as C  # noqa: E402

OUT = ROOT / "data" / "dbt_ci"
MAPEO = {  # = silver.mapeo_estados
    ("TN", "ENTREGADO"): "entregado", ("TN", "AUSENTE"): "ausente", ("TN", "RECHAZADO"): "rechazado", ("TN", "DIR_INCORRECTA"): "direccion_erronea",
    ("CL", "Entregado"): "entregado", ("CL", "No se encontró destinatario"): "ausente", ("CL", "Rechazado"): "rechazado", ("CL", "Domicilio inexistente"): "direccion_erronea",
    ("EP", "OK"): "entregado", ("EP", "AUS"): "ausente", ("EP", "RECH"): "rechazado", ("EP", "DIR"): "direccion_erronea",
    ("LA", "delivered"): "entregado", ("LA", "recipient_absent"): "ausente", ("LA", "refused"): "rechazado", ("LA", "bad_address"): "direccion_erronea",
    ("RS", "DELIVERED"): "entregado", ("RS", "NOT_HOME"): "ausente", ("RS", "REJECTED"): "rechazado", ("RS", "WRONG_ADDRESS"): "direccion_erronea",
    ("MY", "entregado"): "entregado", ("MY", "ausente"): "ausente", ("MY", "rechazado"): "rechazado", ("MY", "direccion"): "direccion_erronea",
    ("FC", "Entregado"): "entregado", ("FC", "Ausente"): "ausente", ("FC", "Rechazado"): "rechazado", ("FC", "Dirección errónea"): "direccion_erronea",
    ("ED", "ENTREGADA"): "entregado", ("ED", "AUSENTE"): "ausente", ("ED", "RECHAZADA"): "rechazado", ("ED", "DIRECCION ERRONEA"): "direccion_erronea",
}


def intentos(sim: Path) -> pd.DataFrame:
    rows = []
    fuentes = [(t, f) for t in ["TN", "CL", "EP", "LA", "RS", "MY"] for f in sorted((sim / "portales" / t).iterdir())]
    fuentes += [(t, f) for t in ["FC", "ED"] for f in sorted((sim / "buzon" / t).glob("*.xlsx"))]
    for tid, f in fuentes:
        if f.suffix in (".csv", ".xlsx", ".json") and "_v2" not in f.name and "retry" not in f.name:
            rows += P.normalizar(tid, f.read_bytes(), f.name).filas
    df = pd.DataFrame(rows)
    ts = pd.to_datetime(df["ts_texto"].str.replace("T", " ").str.replace("Z", ""), format="mixed")
    df["ts_utc"] = ts.where(df["tz"] == "UTC", ts + pd.Timedelta(hours=3))  # Argentina = UTC-3 fijo
    df["resultado"] = [MAPEO.get((t, e)) for t, e in zip(df["transportista"], df["estado_original"], strict=True)]
    df["veces_recibido"] = df.groupby(["transportista", "guia", "intento"])["guia"].transform("size")
    return df.drop_duplicates(["transportista", "guia", "intento"])


def gps_llegadas(sim: Path) -> pd.DataFrame:
    evs = []
    for f in sorted((sim / "sistemas/gps").rglob("*.jsonl")):
        evs += [json.loads(x) for x in f.read_text().splitlines()]
    g = pd.DataFrame(evs).drop_duplicates("event_id")
    g["ts_dispositivo"] = pd.to_datetime(g["ts_dispositivo"], format="ISO8601")
    g = g.sort_values(["device_id", "guia", "ts_dispositivo"])
    lat0, lon0 = g.groupby(["device_id", "guia"])["lat"].shift(), g.groupby(["device_id", "guia"])["lon"].shift()
    dt = (g["ts_dispositivo"] - g.groupby(["device_id", "guia"])["ts_dispositivo"].shift()).dt.total_seconds() / 3600
    km = 6371 * 2 * ((((g["lat"] - lat0).map(math.radians) / 2).map(math.sin) ** 2 +
                      lat0.map(lambda x: math.cos(math.radians(x)) if x == x else float("nan")) * g["lat"].map(lambda x: math.cos(math.radians(x))) *
                      (((g["lon"] - lon0).map(math.radians) / 2).map(math.sin) ** 2)) ** 0.5).map(lambda x: math.asin(min(1, x)) if x == x else float("nan"))
    g["kmh"] = km / dt.clip(lower=1 / 3600)
    g["km"] = km
    sig = g.groupby(["device_id", "guia"])
    g["salto"] = ((g["kmh"] > 150) & (sig["kmh"].shift(-1) > 150)) | ((g["km"] > 30) & (sig["km"].shift(-1) > 30))
    return g[(g["tipo"] == "llegada") & ~g["salto"]][["guia", "ts_dispositivo"]]


def main() -> None:
    sim = C.SALIDA
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*.duckdb"):
        f.unlink()
    con = duckdb.connect(str(OUT / "main.duckdb"))
    for c in ["rds_operaciones_ci", "rds_finanzas_ci", "rds_comercial_ci"]:
        con.execute(f"ATTACH '{OUT / (c + '.duckdb')}' AS {c}")
    for s in ["rds_operaciones_ci.silver", "rds_operaciones_ci.bronze", "rds_finanzas_ci.silver", "rds_comercial_ci.silver"]:
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {s}")

    def tabla(nombre: str, df: pd.DataFrame) -> None:
        con.register("_df", df)
        con.execute(f"CREATE OR REPLACE TABLE {nombre} AS SELECT * FROM _df")
        con.unregister("_df")
        print(f"{nombre}: {len(df):,}")

    o = pd.read_parquet(sim / "sistemas/oms/ordenes_snapshot.parquet")
    tabla("rds_operaciones_ci.silver.ordenes", o)
    ev = pd.read_parquet(sim / "sistemas/oms/ordenes_eventos.parquet")
    cam = ev[ev.tipo == "cambio_direccion"].groupby("orden_id").agg(cambios_direccion=("tipo", "size"),
                                                                    ultimo_cambio_direccion=("ts_utc", "max")).reset_index()
    can = ev[ev.tipo == "cancelacion"].groupby("orden_id").agg(cancelada_en=("ts_utc", "max")).reset_index()
    tabla("rds_operaciones_ci.silver.ordenes_cambios", cam.merge(can, on="orden_id", how="outer"))
    d = pd.read_parquet(sim / "sistemas/wms/despachos.parquet")
    d["despachada_utc"] = [local_naive_a_utc(t.to_pydatetime(), TZ_SERVIDOR_WMS[dep]) for t, dep in zip(d.fecha_hora_despacho, d.deposito, strict=True)]
    tabla("rds_operaciones_ci.silver.despachos", d)
    it = intentos(sim)
    lleg = gps_llegadas(sim)
    m = it[["guia", "intento", "ts_utc"]].merge(lleg, on="guia")
    ok = m[(m.ts_dispositivo >= m.ts_utc - timedelta(hours=2)) & (m.ts_dispositivo <= m.ts_utc + timedelta(minutes=10))]
    it["visita_verificada"] = it.set_index(["guia", "intento"]).index.isin(ok.set_index(["guia", "intento"]).index)
    tabla("rds_operaciones_ci.silver.intentos_validados", it)
    rec = pd.read_parquet(sim / "sistemas/reclamos/mensajes.parquet").assign(veces_recibido=1)
    tabla("rds_operaciones_ci.silver.reclamos", rec)
    pub = filas()
    tabla("rds_operaciones_ci.silver.clima_diario", pd.DataFrame(pub["clima"]).assign(fecha=lambda x: pd.to_datetime(x.fecha).dt.date))
    tabla("rds_operaciones_ci.bronze.feriados", pd.DataFrame(pub["feriados"]).assign(fecha=lambda x: pd.to_datetime(x.fecha).dt.date))
    tabla("rds_operaciones_ci.bronze.indices", pd.DataFrame(pub["indices"]))
    cab = pd.read_parquet(sim / "verdad/facturas_cabecera.parquet").assign(confianza_extraccion=1.0)
    tabla("rds_finanzas_ci.silver.facturas_extraidas", cab)
    lin = pd.read_parquet(sim / "verdad/facturas_lineas_con_verdad.parquet").drop(columns=["fantasma", "por_ausente_falso"])
    tabla("rds_finanzas_ci.silver.facturas_lineas_extraidas", lin)
    tabla("rds_comercial_ci.silver.reclamos_clasificados", pd.DataFrame({
        "reclamo_id": pd.Series(dtype=str), "motivo": pd.Series(dtype=str), "guia_mencionada": pd.Series(dtype=str),
        "sentimiento": pd.Series(dtype=str), "sarcasmo": pd.Series(dtype=bool)}))
    con.close()


if __name__ == "__main__":
    main()
