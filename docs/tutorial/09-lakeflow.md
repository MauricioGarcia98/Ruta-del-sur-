# 09 — Lakeflow Declarative Pipelines: bronze y silver

`src/pipelines/` en dos modos (`modo_fuentes`):

- **conectores** (Azure): Lakeflow Connect escribe `bronze.oms_ordenes` y `bronze.wms_despachos` con CDC por log; el GPS
  entra por Event Hubs (Kafka).
- **archivos** (workspace sin Azure): el mismo log de cambios como Parquet; el pipeline aplica `create_auto_cdc_flow`
  con historia SCD 2 y `apply_as_deletes`.

Silver: órdenes vigentes y cambios de dirección desde la historia; despachos en UTC **por zona horaria del servidor de
cada depósito**; intentos con el texto de cada transportista mapeado a un resultado canónico; GPS deduplicado con
**watermark de 6 h sobre la hora del dispositivo**; intentos validados con la llegada GPS.

## Errores reales en el workspace

| Error | Causa | Arreglo |
|---|---|---|
| Spark no lee el Parquet | pandas escribe timestamps en nanosegundos | `coerce_timestamps="us"` |
| `DELTA_FEATURES_REQUIRE_MANUAL_ENABLEMENT: timestampNtz` | el Parquet trae `TIMESTAMP_NTZ` | cast a `TIMESTAMP` sin mover el reloj (sesión en UTC) |
| "An active update already exists" | el update fallido se reintentaba solo | `pipelines stop` y esperar `IDLE` |
| 0 saltos de GPS detectados | con pings cada 1-2 h, 50 km son 30 km/h | pico de ida y vuelta por **distancia** (> 30 km), no solo velocidad |
| "Ausentes sin visita" falsos | la velocidad se calculaba por dispositivo, mezclando guías | ventana por viaje (dispositivo + guía) |
