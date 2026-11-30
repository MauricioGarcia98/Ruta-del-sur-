# 17 — Gobierno: dominios, ABAC, Delta Sharing

`src/sql/gobierno/abac_row_filters.sql` (lo corre `run_sql.py`; las sentencias `@opcional` informan y siguen si falta un
permiso o una feature):

- Tags `pii` y `contrato_confidencial`; función de máscara y **una política ABAC por tag** en el catálogo comercial.
- `v_cumplimiento_transportista`: filtrada por `current_recipient('transportista')`. Un solo share, 8 destinatarios.
  Si una vista ya está compartida no se puede recrear: `CREATE VIEW IF NOT EXISTS` + `ALTER VIEW`.
- Permisos por dominio a grupos.

**Lo que no se pudo en el workspace de demo** (documentado): los grupos locales del workspace no son principales de Unity
Catalog (hacen falta grupos de cuenta), y el Delta Sharing externo está deshabilitado en el metastore.

**Bug real del ejecutor de SQL:** una línea en blanco hacía que un comentario anterior quedara como primera línea y se
perdiera la marca `@opcional`. Ahora hay un test (`tests/test_run_sql.py`).
