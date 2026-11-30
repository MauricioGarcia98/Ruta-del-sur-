# Runbook — La misma factura llega dos veces (la segunda escaneada torcida)

**Postmortem:** [03](../postmortems/03-factura-duplicada.md)

## Síntomas
`copias_recibidas > 1` en el dashboard de conciliación.

## Diagnóstico
```sql
SELECT numero, copias_recibidas FROM <cat_fin>.silver.facturas_extraidas WHERE copias_recibidas > 1;
```

## Acción
1. Confirmar el alcance con la consulta de diagnóstico (qué transportista, qué fechas).
2. Aplicar la corrección descripta en el postmortem: dedupe **semántico** en `facturas_extraidas`: una fila por cuit + número de factura, quedándose con la copia de mayor confianza de extracción; `copias_recibidas` queda como evidencia.
3. Reprocesar lo afectado: `databricks bundle run rutas_lakeflow_refresh -t <target>` y luego `rutas_dbt`.
4. Verificar: `python scripts/verificar_contra_verdad.py --databricks <target>` (en demo) o los controles de `ops.controles`.
5. Si involucra un proveedor, avisarle con la evidencia (archivo en cuarentena, guías, factura).

## Escalamiento
Operaciones (datos de transportistas) · Finanzas/Compras (facturas y reclamos) · Data engineering (pipeline).
