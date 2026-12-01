"""OMS en Postgres (Azure Flexible Server): carga inicial + cambios en vivo, para que Lakeflow Connect los capture por CDC.

Requisitos para CDC por replicación lógica (los deja Terraform): wal_level=logical, usuario con REPLICATION.
Las tablas tienen REPLICA IDENTITY FULL para que los UPDATE y DELETE viajen con la fila completa.

    python -m simulador.sinks.postgres carga      # DDL + snapshot completo (COPY)
    python -m simulador.sinks.postgres vivo --n 200   # simula "hoy": órdenes nuevas, cambios de dirección, cancelaciones, DELETE
"""

from __future__ import annotations

import argparse
import os
import random
from datetime import UTC, datetime, timedelta

import pandas as pd

from simulador import config as C

DDL = """
ALTER ROLE CURRENT_USER WITH REPLICATION;   -- Lakeflow Connect lee el WAL con un slot de replicación lógica
CREATE SCHEMA IF NOT EXISTS oms;
CREATE TABLE IF NOT EXISTS oms.ordenes (
  orden_id text PRIMARY KEY, cliente_id text NOT NULL, creada_utc timestamptz NOT NULL, ciudad text NOT NULL,
  zona_id text NOT NULL, lat double precision, lon double precision, peso_kg numeric(8,2), promesa_h int,
  guia text UNIQUE, canal_venta text, estado text NOT NULL, actualizada_utc timestamptz NOT NULL DEFAULT now());
ALTER TABLE oms.ordenes REPLICA IDENTITY FULL;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_publication WHERE pubname = 'rutas_oms') THEN
    CREATE PUBLICATION rutas_oms FOR TABLE oms.ordenes;
  END IF;
END $$;
"""
COLS = ["orden_id", "cliente_id", "creada_utc", "ciudad", "zona_id", "lat", "lon", "peso_kg", "promesa_h", "guia",
        "canal_venta", "estado"]


def _conn():
    import psycopg
    return psycopg.connect(os.environ["OMS_PG_DSN"], autocommit=True)


def carga() -> None:
    df = pd.read_parquet(C.SALIDA / "sistemas/oms/ordenes_snapshot.parquet")[COLS]
    with _conn() as c:
        c.execute(DDL)
        c.execute("TRUNCATE oms.ordenes")
        with c.cursor().copy(f"COPY oms.ordenes ({','.join(COLS)}) FROM STDIN") as cp:
            for row in df.itertuples(index=False):
                cp.write_row(row)
    print(f"OMS: {len(df):,} órdenes cargadas")


def vivo(n: int, semilla: int | None = None) -> None:
    r = random.Random(semilla)
    now = datetime.now(UTC)
    with _conn() as c:
        ids = [x[0] for x in c.execute("SELECT orden_id FROM oms.ordenes WHERE estado='creada' ORDER BY random() LIMIT %s",
                                       (max(5, n // 5),))]
        for i in range(n):
            z = r.choice(C.ZONAS)
            c.execute("INSERT INTO oms.ordenes VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'creada',now())",
                      (f"OR-VIVO-{now:%y%m%d%H%M}-{i:04d}", f"CL-{r.randint(1, 10**6):07d}", now - timedelta(minutes=r.randint(0, 59)),
                       z.ciudad, z.id, z.lat, z.lon, round(r.lognormvariate(1, 0.9), 2), C.CIUDADES[z.ciudad]["promesa_h"],
                       f"RDSV{now:%m%d%H%M}{i:04d}", "tienda_propia"))
        for oid in ids:
            x = r.random()
            if x < 0.5:
                c.execute("UPDATE oms.ordenes SET lat=lat+0.004, lon=lon-0.003, actualizada_utc=now() WHERE orden_id=%s", (oid,))
            elif x < 0.8:
                c.execute("UPDATE oms.ordenes SET estado='cancelada', actualizada_utc=now() WHERE orden_id=%s", (oid,))
            else:
                c.execute("DELETE FROM oms.ordenes WHERE orden_id=%s", (oid,))
    print(f"OMS en vivo: {n} órdenes nuevas, {len(ids)} cambios (UPDATE/DELETE)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("accion", choices=["carga", "vivo"])
    ap.add_argument("--n", type=int, default=200)
    a = ap.parse_args()
    carga() if a.accion == "carga" else vivo(a.n)
