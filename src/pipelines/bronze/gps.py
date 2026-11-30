# GPS de la app de choferes: miles de eventos por minuto, desordenados, duplicados, con lotes offline.
# Bronze guarda TODO tal cual (incluidos duplicados): sirve para medir la calidad de la app.
from pyspark import pipelines as dp
from pyspark.sql import functions as F

GPS_SCHEMA = ("event_id STRING, device_id STRING, chofer_id STRING, transportista STRING, guia STRING, tipo STRING, "
              "ts_dispositivo TIMESTAMP, ts_recibido TIMESTAMP, lat DOUBLE, lon DOUBLE, precision_m DOUBLE, bateria_pct INT")
CAT = spark.conf.get("cat_operaciones")
LANDING = spark.conf.get("landing")

dp.create_streaming_table(name=f"{CAT}.bronze.gps_eventos", comment="Eventos GPS crudos (Event Hubs + archivos históricos)",
                          cluster_by=["transportista"])

if spark.conf.get("gps_eventhubs", "false") == "true":
    NS = spark.conf.get("eventhubs_namespace")

    @dp.append_flow(target=f"{CAT}.bronze.gps_eventos", name="gps_desde_event_hubs")
    def gps_event_hubs():
        cs = dbutils.secrets.get("rutas-del-sur", "eventhub-gps-listen")  # noqa: F821
        raw = (spark.readStream.format("kafka")
               .option("kafka.bootstrap.servers", f"{NS}.servicebus.windows.net:9093")
               .option("subscribe", "gps").option("startingOffsets", "earliest")
               .option("kafka.security.protocol", "SASL_SSL").option("kafka.sasl.mechanism", "PLAIN")
               .option("kafka.sasl.jaas.config",
                       f'kafkashaded.org.apache.kafka.common.security.plain.PlainLoginModule required username="$ConnectionString" password="{cs}";')
               .option("maxOffsetsPerTrigger", 200000).load())
        return (raw.select(F.from_json(F.col("value").cast("string"), GPS_SCHEMA).alias("e"),
                           F.col("timestamp").alias("_kafka_ts"), F.col("partition").alias("_particion"),
                           F.col("offset").alias("_offset"))
                .select("e.*", "_kafka_ts", "_particion", "_offset", F.lit("event_hubs").alias("_origen"),
                        F.current_timestamp().alias("_ingestado")))


@dp.append_flow(target=f"{CAT}.bronze.gps_eventos", name="gps_desde_archivos")
def gps_archivos():
    """Historia (y el incidente 1: lote offline) como JSONL en la landing."""
    return (spark.readStream.format("cloudFiles").option("cloudFiles.format", "json").schema(GPS_SCHEMA)
            .load(f"{LANDING}/sistemas/gps/")
            .select("*", F.lit(None).cast("timestamp").alias("_kafka_ts"), F.lit(None).cast("int").alias("_particion"),
                    F.lit(None).cast("long").alias("_offset"), F.lit("archivos").alias("_origen"),
                    F.current_timestamp().alias("_ingestado")))
