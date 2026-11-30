# 08 — El orquestador: Databricks y dbt en orden, sin tokens

`orquestador.py` corre cuando cambia un Asset de la landing:

```
lakeflow_refresh → ia_documentos → dbt (Cosmos: un task por modelo y test) → calidad
```

- Los jobs de Databricks se disparan con `DatabricksRunNowOperator(job_name=...)` y la conexión usa
  `use_default_azure_credential`: el pod se autentica como su identidad administrada (workload identity).
- dbt corre con Cosmos (`ExecutionMode.DBT_RUNNER`, manifest generado en el build de la imagen). El token de Entra ID se
  obtiene fresco en `pre_execute` y se pasa por variable de entorno: no hay PAT guardados.
- Sin manifest (entorno sin dbt), dbt corre como job de Databricks.

**Por qué IA antes que dbt:** la conciliación de facturas (gold) necesita las facturas ya leídas.
