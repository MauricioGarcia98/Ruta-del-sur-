# 11 — dbt: la capa gold que mantienen analistas

`dbt/` con modelos por dominio (cada carpeta escribe en su catálogo):

- `operaciones/fct_entregas`: tiempos por responsable en **horas hábiles** (macro `horas_habiles` con
  `dim_calendario.no_habiles_acum`), tarde contra SLA y contra promesa, **causa de la demora**.
- `finanzas/tarifa_mensual`: la cláusula de ajuste (IPC o polinómica con gasoil) con índices reales.
- `finanzas/conciliacion_facturas` y `penalidades_mensuales`: con **contrato de modelo** (columnas y tipos exigidos).
- `comercial/promesa_cumplimiento`, `fct_reclamos`.
- Seeds = maestros validados por Compras (`scripts/generar_seeds.py`; la CI verifica que no haya drift).

Tests: `unique`, `not_null`, `accepted_values`, `relationships` contra el maestro (incidente 8), rangos, unicidad compuesta
y `penalidad_no_supera_tope`.

**Errores reales:** las variables con default no están disponibles al renderizar `dbt_project.yml` (hay que pasar el
default en cada `var()`); en el job de Databricks, `profiles_directory` hace que use tu `profiles.yml` sin token: hay
que dejar que Databricks genere el perfil.
