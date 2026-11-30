# Bronze de OMS (Postgres) y WMS (SQL Server).
#
# modo_fuentes = "conectores" (Azure): Lakeflow Connect ya escribe bronze.oms_ordenes y bronze.wms_despachos con CDC
#   real por log (incluye DELETE). Este archivo no define nada.
# modo_fuentes = "archivos" (workspace sin Azure / desarrollo): el mismo log de cambios llega como Parquet a la landing
#   (_op INSERT/UPDATE/DELETE, _commit_ts) y acá se aplica con AUTO CDC, guardando historia (SCD 2) igual que el conector.
from pyspark import pipelines as dp
from pyspark.sql import functions as F

MODO = spark.conf.get("modo_fuentes", "archivos")
LANDING = spark.conf.get("landing")


def sin_ntz(df):
    """Los Parquet traen TIMESTAMP_NTZ (sin zona). Se pasan a TIMESTAMP SIN mover el reloj (la sesión está en UTC):
    el OMS ya está en UTC y el WMS queda con su hora local tal cual; silver la convierte por depósito."""
    from pyspark.sql.types import TimestampNTZType
    return df.select([F.col(f.name).cast("timestamp").alias(f.name) if isinstance(f.dataType, TimestampNTZType)
                      else F.col(f.name) for f in df.schema.fields])
CAT = spark.conf.get("cat_operaciones")

if MODO == "archivos":

    @dp.table(name=f"{CAT}.bronze.oms_ordenes_cambios", comment="Log de cambios del OMS (formato CDC) tal cual llega")
    def oms_ordenes_cambios():
        return (sin_ntz(spark.readStream.format("cloudFiles").option("cloudFiles.format", "parquet")
                        .load(f"{LANDING}/sistemas/oms/cdc/"))
                .withColumn("_archivo", F.col("_metadata.file_path"))
                .withColumn("_ingestado", F.current_timestamp()))

    dp.create_streaming_table(name=f"{CAT}.bronze.oms_ordenes",
                              comment="OMS: órdenes con historia completa (SCD 2), DELETE físicos aplicados")
    dp.create_auto_cdc_flow(
        target=f"{CAT}.bronze.oms_ordenes", source=f"{CAT}.bronze.oms_ordenes_cambios", keys=["orden_id"],
        sequence_by=F.col("_commit_ts"), apply_as_deletes=F.expr("_op = 'DELETE'"),
        except_column_list=["_op", "_commit_ts", "_archivo", "_ingestado", "_rescued_data"], stored_as_scd_type=2)

    @dp.table(name=f"{CAT}.bronze.wms_despachos", comment="WMS: despachos (fecha_hora_despacho en hora LOCAL del servidor)")
    def wms_despachos():
        return (sin_ntz(spark.readStream.format("cloudFiles").option("cloudFiles.format", "parquet")
                        .load(f"{LANDING}/sistemas/wms/")).withColumn("_ingestado", F.current_timestamp()))
