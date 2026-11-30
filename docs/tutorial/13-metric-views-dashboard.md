# 13 — Metric Views y dashboard: una sola definición

`src/sql/plataforma/funciones_metricas.sql` crea `mv_sla` y `mv_costo` (YAML 1.1). Las medidas son ratios con `MEASURE()`
para que se reagreguen bien a cualquier nivel ("Porcentaje tarde" = tarde / entregas).

El dashboard (`scripts/build_dashboard.py` → `src/dashboards/directorio_<target>.lvdash.json`) consulta las Metric Views;
cada consulta se probó contra el warehouse antes de publicar (`--probar`).

`scripts/genie_eval.py` pregunta a Genie y compara con la Metric View: **4/4 iguales** (% tarde, costo por entrega,
entregas, reclamo total).
