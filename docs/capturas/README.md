# Capturas reales (corrida `up` del 2026-12-01 en Azure)

Todas las imágenes de esta carpeta son **capturas de pantalla de la interfaz real**, sacadas por el workflow `up` con
Playwright: Azure Databricks y el portal de Azure con un usuario temporal de Entra ID (con verificación en dos pasos, que
el robot registra con una app TOTP; `down` borra el usuario), Airflow con su usuario admin, GitHub sin login.
Los reportes armados con datos de la API, que **no** son capturas, están aparte en [`../evidencias/`](../evidencias/).

No hay capturas de la app de aprobación, Lakebase ni Delta Sharing en Azure: en esa suscripción la app no quedó
corriendo y Delta Sharing necesita un admin de cuenta (ver el README principal). Se sacaron de la galería en vez de
mostrar pantallas vacías.

## 1. GitHub: un botón

| | |
|---|---|
| ![](azure/01-github-repo.png) | ![](azure/02-github-actions-up.png) |
| El repo | La corrida del workflow `up` (OIDC, Terraform, todos los pasos) |

## 2. Portal de Azure: lo que crea Terraform (perfil económico)

| | |
|---|---|
| ![](azure/10-portal-resource-group.png) | ![](azure/11-portal-workspaces-overview.png) |
| Resource group: 13 recursos, todos con tag `gestionado_por: terraform` | Workspace de Azure Databricks (premium) |
| ![](azure/12-portal-containerapps-overview.png) | ![](azure/13-portal-containerapps-overview.png) |
| Container App de Airflow 3 | Container App de las APIs simuladas de los transportistas |
| ![](azure/14-portal-namespaces-overview.png) | ![](azure/15-portal-storageaccounts-sftp.png) |
| Event Hubs (GPS de los choferes) con métricas | Storage con SFTP: un usuario local por transportista |
| ![](azure/16-portal-storageaccounts-containerslist.png) | ![](azure/17-portal-vaults-secrets.png) |
| Contenedores: documentos, sftp, tfstate | Key Vault: el usuario de capturas (Reader) **no** puede ver los secretos |
| ![](azure/18-portal-registries-repositories.png) | |
| Container Registry (imágenes de Airflow y de las APIs) | |

## 3. Airflow 3: orquestación

| | |
|---|---|
| ![](azure/70-airflow-dags.png) | ![](azure/71-airflow-orquestador.png) |
| 11 DAGs con sus corridas | Orquestador disparado por Assets (Lakeflow → IA de documentos → dbt con Cosmos → calidad) |
| ![](azure/72-airflow-orquestador-corridas.png) | ![](azure/73-airflow-orquestador-tareas-cosmos.png) |
| Corridas del orquestador (asset-triggered) | Cada modelo de dbt es una tarea (Cosmos): `run` y `test` |
| ![](azure/74-airflow-portal-rs-api.png) | ![](azure/75-airflow-portal-tn-sftp.png) |
| Portal por API (Rápido Sur: cursor, 429) | Portal por SFTP (Transportes Norte: espera el archivo) |
| ![](azure/76-airflow-portal-ed-mail.png) | ![](azure/77-airflow-reclamos-mensajeria.png) |
| Portal por mail (Excel adjunto en el buzón) | Reclamos de clientes desde la mensajería |
| ![](azure/78-airflow-datos-publicos.png) | ![](azure/79-airflow-assets.png) |
| Datos públicos (clima, feriados, IPC) | Assets: los portales publican, el orquestador consume |
| ![](azure/80-airflow-backfills.png) | ![](azure/81-airflow-conexiones.png) |
| Backfill de los últimos días | Sin conexiones en la base: salen de Key Vault (secrets backend) |

En la corrida del orquestador fallaron 3 tareas de seeds de dbt dentro de Cosmos (se ven en rojo); la corrida
terminó en `success` porque `calidad` usa `all_done` y los seeds ya los había cargado el bootstrap. Queda pendiente.

## 4. Azure Databricks: datos, IA y gobierno

| | |
|---|---|
| ![](azure/30-ui-catalogo.png) | ![](azure/31-ui-volumen-landing.png) |
| Unity Catalog: 3 catálogos (operaciones, finanzas, comercial) | Volume `landing`: lo que dejan Airflow y los incidentes |
| ![](azure/32-ui-volumen-documentos.png) | ![](azure/33-ui-pipeline-lakeflow.png) |
| Volume `documentos`: contratos, adendas y facturas PDF | Pipeline de Lakeflow (bronze/silver, AUTO CDC, GPS con watermark) |
| ![](azure/34-ui-jobs.png) | ![](azure/35-ui-corrida-rutas_bootstrap.png) |
| Jobs del bundle | Corrida del bootstrap: pipeline → IA → dbt → funciones → gobierno → calidad |
| ![](azure/36-ui-corrida-rutas_dbt.png) | ![](azure/37-ui-corrida-rutas_ia_documentos.png) |
| dbt build en Databricks | IA de documentos: facturas, contratos por cláusula, reclamos |
| ![](azure/38-ui-corrida-rutas_calidad.png) | ![](azure/40-ui-gold-finanzas.png) |
| Controles de calidad | Gold de finanzas: costo, conciliación, penalidades y funciones |
| ![](azure/41-ui-linaje-penalidades.png) | ![](azure/42-ui-metric-view-costo.png) |
| Linaje de `penalidades_mensuales` | Metric View de costo |
| ![](azure/43-ui-metric-view-sla.png) | ![](azure/45-ui-funciones-uc.png) |
| Metric View de SLA | Funciones de UC: la penalidad la calcula una función, no el LLM |
| ![](azure/46-ui-dashboard.png) | ![](azure/47-ui-genie.png) |
| Dashboard AI/BI publicado | Genie de operaciones: ¿por qué subió el costo por entrega? |
| ![](azure/48-ui-genie_contratos.png) | ![](azure/49-ui-genie_reclamos.png) |
| Genie de contratos: cita la cláusula de la adenda vigente | Genie de reclamos: borrador con monto de la función de UC |
| ![](azure/55-ui-mlflow.png) | ![](azure/57-ui-sql-warehouse.png) |
| Experimento de evaluación en MLflow | SQL warehouse serverless |
| ![](azure/58-ui-historial-consultas.png) | ![](azure/44-ui-reclamos-clientes.png) |
| Historial de consultas (Genie, dashboard, jobs) | Gold comercial: reclamos de clientes |
