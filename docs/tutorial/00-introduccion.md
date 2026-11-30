# 00 — Introducción: qué vamos a construir y en qué orden

Vas a construir la plataforma de datos e IA de **Rutas del Sur**, un operador logístico de última milla con 8 transportistas
tercerizados. Al final vas a poder contestar con datos tres preguntas del directorio (costo, demoras, reclamos) y vas a
tener un agente que prepara reclamos de penalidades con la cláusula del contrato como evidencia, que una persona aprueba.

## El orden importa

| Capítulo | Qué construís | Por qué en ese orden |
|---|---|---|
| 1 | La biblioteca de negocio (montos, horas hábiles, contratos, penalidades) | Todo lo demás depende de estas reglas |
| 2-4 | El simulador: la empresa, los documentos, el escenario sellado | Sin datos realistas no hay nada que probar |
| 5 | Fuentes simuladas e incidentes | Las fallas tienen que existir antes que las defensas |
| 6 | Terraform y OIDC | La infraestructura reproducible |
| 7-8 | Airflow | Lo que pasa fuera de Databricks |
| 9 | Lakeflow (bronze/silver) | Streaming y CDC |
| 10 | IA de documentos | Facturas y contratos a tablas |
| 11-12 | dbt gold y verificación contra la verdad | Las reglas de negocio, probadas |
| 13 | Metric Views y dashboard | Una sola definición de cada métrica |
| 14 | Agentes (Genie) y funciones | El agente que no hace cuentas |
| 15 | App + Lakebase | La persona en el circuito |
| 16 | Evaluación con MLflow | Medir antes de confiar |
| 17 | Gobierno | Quién ve qué |
| 18 | up/down y CI/CD | Todo con un botón |
| 19 | Análisis ciego | Contestar al directorio sin hacer trampa |

## Requisitos

Python 3.12, `uv`, Docker, Node 20, Databricks CLI ≥ 1.0. Para Azure: una suscripción y permisos para crear una app
registration. Para el camino sin Azure alcanza un workspace de Databricks con serverless.

```bash
git clone https://github.com/MauricioGarcia98/Ruta-del-sur- && cd Ruta-del-sur-
make install && make test
```
