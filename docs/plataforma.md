# Levantar y borrar toda la plataforma con un botón

`up` crea todo en Azure desde cero, carga la empresa, corre todo y saca capturas. `down` deja Azure en cero.
Se dispara desde **Actions → plataforma → Run workflow** o con GitOps: cambiar `infra/estado.yml` y hacer push.

## Una sola vez (≈ 10 minutos)

### 1. Identidad de GitHub en Azure (OIDC, sin contraseñas)

En [Azure Cloud Shell](https://portal.azure.com) (ícono `>_` → Bash), con el repo en GitHub:

```bash
curl -sL https://raw.githubusercontent.com/MauricioGarcia98/Ruta-del-sur-/main/infra/azure/bootstrap_github_oidc.sh | bash -s -- MauricioGarcia98/Ruta-del-sur-
```

Si el repo es privado, el script no puede leer los IDs de GitHub: copialo a Cloud Shell y corrélo con
`bash bootstrap_github_oidc.sh MauricioGarcia98/Ruta-del-sur-`. Crea la app `gh-rutas-del-sur` con credencial federada
solo para el environment `azure` de este repo, roles **Contributor** y **Role Based Access Control Administrator** en la
suscripción, y el permiso de Graph para el usuario temporal de capturas.

### 2. Variables del repo (no son secretos)

GitHub → Settings → Secrets and variables → Actions → **Variables**:

| Variable | Valor |
|---|---|
| `AZURE_CLIENT_ID` | lo imprime el script |
| `AZURE_TENANT_ID` | lo imprime el script |
| `AZURE_SUBSCRIPTION_ID` | lo imprime el script |
| `AZURE_DOMAIN` | lo imprime el script (para el usuario de capturas) |
| `BUDGET_EMAIL` | tu mail (alerta de presupuesto al 80 % de USD 60/mes) |

Y crear el environment **`azure`** (Settings → Environments).

### 3. Para el modo "vivo" del agente y Delta Sharing

- **Delta Sharing externo**: Databricks account console → Catalog → metastore → habilitar *External data sharing*
  (sin esto el share se crea pero no los destinatarios por transportista).
- **Grupos de cuenta** (opcional): las políticas ABAC usan grupos de Unity Catalog (`pii_readers`, etc.). Terraform los
  crea en el workspace; para que UC los reconozca deben existir a nivel cuenta (account console → User management).

## Perfiles

| Perfil | Qué crea | Para quién |
|---|---|---|
| `economico` (por defecto) | Storage con SFTP, Key Vault, Event Hubs, Container Apps (APIs + Airflow), ACR, Azure Databricks serverless, app + Lakebase | cualquier suscripción, incluidas las de prueba (sin cuota de VMs) |
| `completo` | lo anterior + Postgres Flexible + Azure SQL + Lakeflow Connect (gateway con VM) | suscripciones con cuota de VMs y Azure SQL habilitado en la región |

Se elige con `PERFIL` en `.github/workflows/plataforma.yml`. La acción `regiones` (solo lectura) muestra qué permite la
suscripción en cada región.

## `up` paso a paso (≈ 60 min)

1. Seed determinístico (escenario revelado, fecha de corte fija).
2. Terraform: resource group, Postgres Flexible (WAL lógico), Azure SQL serverless (CDC), Event Hubs, ADLS con SFTP,
   Key Vault, Container Apps (APIs simuladas y Airflow 3 standalone), Databricks premium, Unity Catalog (storage
   credential, external locations, 3 catálogos, esquemas, volúmenes, grupos, warehouse, secretos).
3. Carga de fuentes: OMS a Postgres, WMS a SQL Server, portales por SFTP, PDF al contenedor de documentos, GPS a Event Hubs.
4. Lakeflow Connect: conexiones de UC + gateway + ingesta para OMS y WMS.
5. Bundle: pipeline, jobs, dashboard, Lakebase, app.
6. Airflow: backfill de los 8 portales → landing → orquestador (pipeline → IA de documentos → dbt con Cosmos → calidad).
7. Agentes: 3 Genie Agents, evaluación MLflow, propuesta de reclamos, permisos y arranque de la app.
8. Capturas reales (portal de Azure, Airflow, Databricks con un usuario temporal de Entra ID que se borra con `down`).

## Costo

| Recurso | Aproximado |
|---|---|
| Azure mientras está prendido, perfil económico (SFTP USD 0,30/h, Event Hubs, Container Apps, ACR) | ≈ USD 10/día |
| Databricks serverless (pipeline, jobs, warehouse, AI Functions, Genie) | por uso: `system.billing` por tag |
| Un ciclo `up` → capturas → `down` | ≈ USD 5–10 |

**`down` siempre.** Los schedules quedan pausados en dev.

## Workspace de Databricks sin Azure (lo que se usó para los resultados del README)

```bash
export DATABRICKS_HOST=... DATABRICKS_WAREHOUSE_ID=...
make seed            # o: python -m simulador.run seed --escala 0.03 --reset
make deploy-demo     # catálogos por SQL, landing, bundle -t demo, bootstrap, agentes
python agentes/reclamos/proponer.py --target demo --mes ultimo
python agentes/evaluacion/evaluar.py --target demo
```
Las fuentes llegan como archivos (`modo_fuentes=archivos`): el mismo log de CDC que entregaría Lakeflow Connect, aplicado
con AUTO CDC en el pipeline.
