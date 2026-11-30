# Runbook — El asistente cita una cláusula derogada por una adenda

**Postmortem:** [05](../postmortems/05-clausula-derogada.md)

## Síntomas
Benchmark MLflow: 98 % de cláusula correcta, 100 % de valores (incluidas las 5 trampas).

## Diagnóstico
```sql
SELECT * FROM <cat_fin>.gold.clausula_vigente('TN', '2026-08', 'penalidad');
```

## Acción
1. Confirmar el alcance con la consulta de diagnóstico (qué transportista, qué fechas).
2. Aplicar la corrección descripta en el postmortem: contratos partidos por cláusula con `vigencia_desde` y `es_adenda`; la función `clausula_vigente(transportista, mes, tema)` devuelve primero la adenda vigente ese mes.
3. Reprocesar lo afectado: `databricks bundle run rutas_lakeflow_refresh -t <target>` y luego `rutas_dbt`.
4. Verificar: `python scripts/verificar_contra_verdad.py --databricks <target>` (en demo) o los controles de `ops.controles`.
5. Si involucra un proveedor, avisarle con la evidencia (archivo en cuarentena, guías, factura).

## Escalamiento
Operaciones (datos de transportistas) · Finanzas/Compras (facturas y reclamos) · Data engineering (pipeline).
