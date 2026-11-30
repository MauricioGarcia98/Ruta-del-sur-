# Runbook — Un transportista nuevo entrega antes de tener contrato cargado

**Postmortem:** [08](../postmortems/08-transportista-nuevo.md)

## Síntomas
dbt build en rojo en la CI y en el job; control de calidad.

## Diagnóstico
```sql
SELECT DISTINCT e.transportista FROM <cat>.gold.fct_entregas e LEFT ANTI JOIN <cat_fin>.gold.dim_transportista t USING (transportista);
```

## Acción
1. Confirmar el alcance con la consulta de diagnóstico (qué transportista, qué fechas).
2. Aplicar la corrección descripta en el postmortem: el test `relationships` de dbt (`fct_entregas.
3. Reprocesar lo afectado: `databricks bundle run rutas_lakeflow_refresh -t <target>` y luego `rutas_dbt`.
4. Verificar: `python scripts/verificar_contra_verdad.py --databricks <target>` (en demo) o los controles de `ops.controles`.
5. Si involucra un proveedor, avisarle con la evidencia (archivo en cuarentena, guías, factura).

## Escalamiento
Operaciones (datos de transportistas) · Finanzas/Compras (facturas y reclamos) · Data engineering (pipeline).
