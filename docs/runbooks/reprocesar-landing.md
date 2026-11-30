# Runbook — Airflow reintenta una descarga y el archivo entra dos veces

**Postmortem:** [07](../postmortems/07-reintento-doble.md)

## Síntomas
Test `test_guardar_portal_idempotente_y_cuarentena` (Airflow).

## Diagnóstico
```sql
SELECT count(*) FROM <cat>.silver.intentos WHERE veces_recibido > 1;
```

## Acción
1. Confirmar el alcance con la consulta de diagnóstico (qué transportista, qué fechas).
2. Aplicar la corrección descripta en el postmortem: idempotencia en dos capas: (1) el nombre en la landing depende del **contenido** (`sha256`), así que un reintento sobrescribe en vez de duplicar (`guardar_portal` devuelve `ya_estaba`); (2) silver deduplica por (transportista, guía, intento) y guarda `veces_recibido`.
3. Reprocesar lo afectado: `databricks bundle run rutas_lakeflow_refresh -t <target>` y luego `rutas_dbt`.
4. Verificar: `python scripts/verificar_contra_verdad.py --databricks <target>` (en demo) o los controles de `ops.controles`.
5. Si involucra un proveedor, avisarle con la evidencia (archivo en cuarentena, guías, factura).

## Escalamiento
Operaciones (datos de transportistas) · Finanzas/Compras (facturas y reclamos) · Data engineering (pipeline).
