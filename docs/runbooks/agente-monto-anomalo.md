# Runbook — El agente propone un monto ×10 por un error de unidades

**Postmortem:** [06](../postmortems/06-monto-x10.md)

## Síntomas
Test `test_guardrails_rechazan_parametros_absurdos`; test dbt `penalidad_no_supera_tope`; columna `validacion` en `reclamos_propuestos`.

## Diagnóstico
```sql
SELECT reclamo_id, monto_agente, monto_funcion, validacion FROM <cat_fin>.agentes.reclamos_propuestos WHERE validacion <> 'ok';
```

## Acción
1. Confirmar el alcance con la consulta de diagnóstico (qué transportista, qué fechas).
2. Aplicar la corrección descripta en el postmortem: tres capas: (1) el monto lo calcula una función con validación de rangos (porcentaje 0–100, monto fijo 100–100.
3. Reprocesar lo afectado: `databricks bundle run rutas_lakeflow_refresh -t <target>` y luego `rutas_dbt`.
4. Verificar: `python scripts/verificar_contra_verdad.py --databricks <target>` (en demo) o los controles de `ops.controles`.
5. Si involucra un proveedor, avisarle con la evidencia (archivo en cuarentena, guías, factura).

## Escalamiento
Operaciones (datos de transportistas) · Finanzas/Compras (facturas y reclamos) · Data engineering (pipeline).
