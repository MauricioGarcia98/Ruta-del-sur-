# Runbook — El servidor del WMS de Mendoza está en hora de Chile

**Postmortem:** [04](../postmortems/04-wms-horario-chile.md)

## Síntomas
Test `test_wms_mendoza_en_hora_de_chile`; control de despachos anteriores a la compra.

## Diagnóstico
```sql
SELECT count(*) FROM <cat>.silver.despachos d JOIN <cat>.silver.ordenes o USING (orden_id) WHERE d.despachada_utc < o.creada_utc;
```

## Acción
1. Confirmar el alcance con la consulta de diagnóstico (qué transportista, qué fechas).
2. Aplicar la corrección descripta en el postmortem: `silver.
3. Reprocesar lo afectado: `databricks bundle run rutas_lakeflow_refresh -t <target>` y luego `rutas_dbt`.
4. Verificar: `python scripts/verificar_contra_verdad.py --databricks <target>` (en demo) o los controles de `ops.controles`.
5. Si involucra un proveedor, avisarle con la evidencia (archivo en cuarentena, guías, factura).

## Escalamiento
Operaciones (datos de transportistas) · Finanzas/Compras (facturas y reclamos) · Data engineering (pipeline).
