# 15 — La persona en el circuito: Databricks App + Lakebase

`app/` (FastAPI) lista los borradores con monto, cláusula, cita y guías de evidencia. La persona de Compras aprueba
(puede bajar el monto, nunca subirlo) o rechaza con motivo.

- Lee las propuestas con el warehouse (recurso `sql-warehouse` del bundle).
- Escribe en **Lakebase** (`database_instances` + recurso `database` de la app), con token OAuth del service principal.
- La base se registra en Unity Catalog (`database_catalogs`): la evaluación lee `rds_lakebase_<target>.reclamos.decisiones`.
- `databricks_setup.py permisos-app` le da al service principal de la app SELECT sobre las propuestas.

El usuario que decide sale del header `X-Forwarded-Email` que inyecta Databricks Apps.
