# Runbook — Transportes Norte renombra dos columnas del CSV sin avisar

**Postmortem:** [02](../postmortems/02-columnas-renombradas.md)

## Síntomas
Test `tests/test_portales.py::test_incidente2_columnas_renombradas_rompen_el_contrato`; DAG en rojo; control de frescura de `silver.intentos`.

## Diagnóstico
```sql
-- archivos en cuarentena
LIST '/Volumes/<cat>/raw/landing/cuarentena/TN/';
```

## Acción
1. Confirmar el alcance con la consulta de diagnóstico (qué transportista, qué fechas).
2. Aplicar la corrección descripta en el postmortem: contrato de datos `contratos/datos/transportistas.
3. Reprocesar lo afectado: `databricks bundle run rutas_lakeflow_refresh -t <target>` y luego `rutas_dbt`.
4. Verificar: `python scripts/verificar_contra_verdad.py --databricks <target>` (en demo) o los controles de `ops.controles`.
5. Si involucra un proveedor, avisarle con la evidencia (archivo en cuarentena, guías, factura).

## Escalamiento
Operaciones (datos de transportistas) · Finanzas/Compras (facturas y reclamos) · Data engineering (pipeline).
