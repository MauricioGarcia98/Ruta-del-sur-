# Silver del GPS: deduplicado por event_id con watermark sobre la hora del DISPOSITIVO (no la de recepción), para
# que un celular que estuvo 3 h sin señal (incidente 1) no se pierda ni se duplique; saltos de GPS marcados.
from pyspark import pipelines as dp
from pyspark.sql import Window
from pyspark.sql import functions as F

CAT = spark.conf.get("cat_operaciones")
WATERMARK = spark.conf.get("gps_watermark", "6 hours")  # más que el peor lote offline observado (≈3,5 h)


@dp.temporary_view(name="gps_dedup")
def gps_dedup():
    return (spark.readStream.table(f"{CAT}.bronze.gps_eventos")
            .withWatermark("ts_dispositivo", WATERMARK)
            .dropDuplicatesWithinWatermark(["event_id"]))


@dp.table(name=f"{CAT}.silver.gps_eventos_unicos", comment="Eventos GPS únicos (dedupe con watermark de 6 h)",
          cluster_by=["transportista"])
@dp.expect_or_drop("coordenadas_en_argentina", "lat BETWEEN -56 AND -21 AND lon BETWEEN -74 AND -53")
@dp.expect("demora_recepcion_menor_12h", "ts_recibido - ts_dispositivo < INTERVAL 12 HOURS")
def gps_eventos_unicos():
    return spark.readStream.table("gps_dedup").withColumn("demora_recepcion_s",
                                                          F.col("ts_recibido").cast("long") - F.col("ts_dispositivo").cast("long"))


@dp.materialized_view(name=f"{CAT}.silver.gps_eventos",
                      comment="GPS listo para análisis: velocidad implícita entre eventos y saltos sospechosos (>150 km/h)",
                      cluster_by=["transportista"])
def gps_eventos():
    w = Window.partitionBy("device_id", "guia").orderBy("ts_dispositivo")  # por viaje: cada evento viene etiquetado con la guía activa
    g = spark.read.table(f"{CAT}.silver.gps_eventos_unicos")
    lat0, lon0 = F.lag("lat").over(w), F.lag("lon").over(w)
    dt_h = (F.col("ts_dispositivo").cast("long") - F.lag("ts_dispositivo").over(w).cast("long")) / 3600
    km = 6371 * 2 * F.asin(F.sqrt(F.pow(F.sin(F.radians(F.col("lat") - lat0) / 2), 2) + F.cos(F.radians(lat0)) *
                                  F.cos(F.radians(F.col("lat"))) * F.pow(F.sin(F.radians(F.col("lon") - lon0) / 2), 2)))
    # un salto es un pico de ida y vuelta: se "vuela" (> 150 km/h) o se aleja > 30 km Y vuelve en el evento siguiente.
    # Con pings espaciados la velocidad no alcanza para verlo; la distancia de ida y vuelta sí.
    g = (g.withColumn("km_desde_anterior", km).withColumn("kmh", km / F.greatest(dt_h, F.lit(1 / 3600))))
    g = g.withColumn("km_siguiente", F.lead("km_desde_anterior").over(w)).withColumn("kmh_siguiente", F.lead("kmh").over(w))
    return g.withColumn("salto_sospechoso", F.coalesce(
        ((F.col("kmh") > 150) & (F.col("kmh_siguiente") > 150)) |
        ((F.col("km_desde_anterior") > 30) & (F.col("km_siguiente") > 30)), F.lit(False)))
