# 18 — Todo con un botón: up/down, CI y deploy

- `ci.yml`: lint, tests, dbt contra DuckDB + verificación contra la verdad, tests de Airflow con constraints oficiales,
  `terraform validate`, `bundle validate`.
- `deploy.yml`: dev al mergear; prod manual con aprobación y compuerta de evaluación (agentes y Genie).
- `plataforma.yml`: `up` / `capturas` / `diagnostico` / `down`, también por GitOps con `infra/estado.yml`.

Ver [docs/plataforma.md](../plataforma.md) para la configuración de una sola vez (OIDC y variables).
