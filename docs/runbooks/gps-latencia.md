# Runbook — Un celular sin señal manda 3 horas de eventos juntos

**Postmortem:** [01](../postmortems/01-gps-offline.md)

## Síntomas
Métrica `gps_latencia_p95_s` en el job de calidad; expectativa en `silver.gps_eventos_unicos`.

## Diagnóstico
```sql
SELECT max(demora_recepcion_s)/3600 horas, count(*) FROM <cat>.silver.gps_eventos_unicos WHERE demora_recepcion_s > 3600;
```

## Acción
1. Confirmar el alcance con la consulta de diagnóstico (qué transportista, qué fechas).
2. Aplicar la corrección descripta en el postmortem: watermark de **6 h sobre `ts_dispositivo`** (`gps_watermark` en el pipeline), mayor que el peor lote offline observado (3,5 h); dedupe con `dropduplicateswithinwatermark(event_id)`; expectativa `demora_recepcion_menor_12h` (warn) y slo de latencia p95 en `ops.
3. Reprocesar lo afectado: `databricks bundle run rutas_lakeflow_refresh -t <target>` y luego `rutas_dbt`.
4. Verificar: `python scripts/verificar_contra_verdad.py --databricks <target>` (en demo) o los controles de `ops.controles`.
5. Si involucra un proveedor, avisarle con la evidencia (archivo en cuarentena, guías, factura).

## Escalamiento
Operaciones (datos de transportistas) · Finanzas/Compras (facturas y reclamos) · Data engineering (pipeline).
