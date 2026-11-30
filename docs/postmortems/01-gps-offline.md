# Postmortem 01 — Un celular sin señal manda 3 horas de eventos juntos

**Severidad:** media (SLA y validación de visitas) · **Estado:** resuelto · **Runbook:** [gps-latencia](../runbooks/gps-latencia.md)

## Cómo se provoca
`python -m simulador.caos 1`: 60 eventos con `ts_dispositivo` de hace 3 h y `ts_recibido` = ahora.

## Causa raíz
Con un watermark sobre la hora de **recepción**, los eventos quedan en la ventana equivocada; con un watermark corto sobre la hora del dispositivo, se descartan como tardíos. En ambos casos las llegadas al domicilio no aparecen y un intento real se ve como "ausente sin visita".

## Solución
Watermark de **6 h sobre `ts_dispositivo`** (`gps_watermark` en el pipeline), mayor que el peor lote offline observado (3,5 h); dedupe con `dropDuplicatesWithinWatermark(event_id)`; expectativa `demora_recepcion_menor_12h` (warn) y SLO de latencia p95 en `ops.controles`.

## Detección
Métrica `gps_latencia_p95_s` en el job de calidad; expectativa en `silver.gps_eventos_unicos`.

## Evidencia
```sql
SELECT max(demora_recepcion_s)/3600 horas, count(*) FROM <cat>.silver.gps_eventos_unicos WHERE demora_recepcion_s > 3600;
```

## Qué aprendimos
- Los datos de proveedores fallan de formas previsibles: hay que decidir **antes** dónde se ataja cada una (borde, silver, gold o persona).
- Cada defensa tiene un test que la mantiene viva.
