# Postmortem 10 — Airflow (standalone en Container Apps) se cae bajo el backfill y pierde su historial

**Fecha:** 2026-12-01 · **Severidad:** media (la orquestación de Airflow no corrió en Azure; Databricks sí) · **Detectado por:** capturas vacías

## Qué pasó
En el perfil económico Airflow corre como `airflow standalone` (scheduler, api-server, dag-processor y triggerer en un
solo contenedor) con metadatos en SQLite dentro del contenedor. Al crear los backfills de los 8 portales la API devolvió
500 y luego 503 *connection refused*: el contenedor se reinició. Al volver, SQLite estaba vacío: DAGs pausados y sin
corridas. Las capturas mostraban un Airflow "nuevo". En otra corrida, 57 corridas quedaron en cola 76 minutos.

## Causa
2 vCPU / 4 GiB para cuatro procesos, con los valores por defecto del standalone: 4 workers de API y paralelismo 32, más
Cosmos parseando el proyecto dbt. Bajo carga, el chequeo de salud por defecto de Container Apps lo reiniciaba.

## Arreglo
- 4 vCPU / 8 GiB, `AIRFLOW__API__WORKERS=1`, paralelismo 4, 2 tareas y 2 corridas activas por DAG, parseo cada 5 min.
- Chequeo de vida TCP tolerante (10 fallas × 30 s).
- El `up` saca las capturas de Airflow apenas termina de orquestar y, si en 8 minutos ningún portal terminó, imprime el
  error real de cada tarea (API de logs) y corta la espera en lugar de bloquear 2 horas.

## Lección
"Standalone" es para una laptop. En la nube, un orquestador sin base de datos persistente pierde su estado con cualquier
reinicio: el perfil `completo` lo resuelve con Postgres; el económico lo acepta y lo hace visible.
