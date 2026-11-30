# 10 — IA de documentos: facturas y contratos a tablas

`src/jobs/ia_documentos.py` (job serverless, incremental: cada documento se procesa una vez).

## Facturas

1. `ai_parse_document` sobre los PDF nuevos (`LEFT ANTI JOIN` con lo ya parseado).
2. `ai_extract` con esquema: CUIT, número, fechas, neto, IVA, total y el resumen. Los montos se copian **tal cual** y los
   convierte una expresión SQL determinística.
3. El anexo de reentregas se extrae **página por página**: en una sola llamada, las facturas largas perdían filas
   (96 % → 99,3 % de líneas).
4. Dedupe semántico por CUIT + número (incidente 3).

**Errores reales:** conflicto de `MERGE` concurrente (facturas y contratos en paralelo sobre la misma tabla → en serie);
el modelo devolvió `"02/2026"` como fecha de emisión (`try_to_date` con varios formatos); `aggregate` con acumulador
`DECIMAL` incompatible (acumular en `DOUBLE`); en serverless no existe `__file__` (rutas por parámetro con
`${workspace.file_path}`).

## Contratos por cláusula

El texto parseado se parte por cláusula (`9.2.`, `CLÁUSULA PRIMERA` en adendas) con transportista, documento, vigencia y
título → `silver.contratos_clausulas` (659 fragmentos de 10 documentos). Es la base del asistente de contratos.

## Reclamos de clientes

`ai_classify` multietiqueta con descripciones, `ai_analyze_sentiment`, y la guía por **regex** (no hace falta IA).
