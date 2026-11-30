"""WMS en Azure SQL Database con CDC nativo de SQL Server (lo lee Lakeflow Connect).

La columna `fecha_hora_despacho` es datetime2 SIN zona horaria: hora local del servidor del depósito (Mendoza = Chile).

    python -m simulador.sinks.sqlserver carga
"""

from __future__ import annotations

import os

import pandas as pd

from simulador import config as C

DDL = [
    "IF SCHEMA_ID('wms') IS NULL EXEC('CREATE SCHEMA wms')",
    """IF OBJECT_ID('wms.despachos') IS NULL CREATE TABLE wms.despachos (
         despacho_id varchar(20) NOT NULL PRIMARY KEY, orden_id varchar(30) NOT NULL, deposito varchar(10) NOT NULL,
         ola tinyint NOT NULL, fecha_hora_despacho datetime2(0) NOT NULL, turno varchar(10) NOT NULL)""",
    "IF (SELECT is_cdc_enabled FROM sys.databases WHERE name = DB_NAME()) = 0 EXEC sys.sp_cdc_enable_db",
    """IF NOT EXISTS (SELECT 1 FROM cdc.change_tables WHERE source_object_id = OBJECT_ID('wms.despachos'))
         EXEC sys.sp_cdc_enable_table @source_schema='wms', @source_name='despachos', @role_name=NULL, @supports_net_changes=1""",
]


def carga() -> None:
    import pymssql

    df = pd.read_parquet(C.SALIDA / "sistemas/wms/despachos.parquet")
    with pymssql.connect(server=os.environ["WMS_SQL_SERVER"], user=os.environ["WMS_SQL_USER"],
                         password=os.environ["WMS_SQL_PASSWORD"], database=os.getenv("WMS_SQL_DB", "wms"), autocommit=True) as c:
        cur = c.cursor()
        for s in DDL:
            cur.execute(s)
        cur.execute("TRUNCATE TABLE wms.despachos")
        rows = [tuple(x) for x in df[["despacho_id", "orden_id", "deposito", "ola", "fecha_hora_despacho", "turno"]]
                .astype({"ola": int}).itertuples(index=False)]
        for i in range(0, len(rows), 1000):
            cur.executemany("INSERT INTO wms.despachos VALUES (%s,%s,%s,%d,%s,%s)", rows[i:i + 1000])
    print(f"WMS: {len(df):,} despachos cargados")


if __name__ == "__main__":
    carga()
