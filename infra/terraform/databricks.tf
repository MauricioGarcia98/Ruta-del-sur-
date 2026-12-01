# =====================================================================
# Azure Databricks + Unity Catalog (plataforma). Lo de "negocio" (pipelines, jobs, dbt, dashboards, Genie, app,
# agentes, Lakebase) lo despliega el bundle (databricks.yml): acá solo lo que es infraestructura compartida.
#
# Unity Catalog: los workspaces nuevos de Azure quedan asignados automáticamente al metastore de la región. Sobre él:
#   storage credential (identidad administrada del Access Connector, sin claves) → external location (nuestro ADLS)
#   → 3 catálogos por dominio (mesh liviano): operaciones, finanzas, comercial — cada uno con su storage y su dueño.
# =====================================================================

resource "azurerm_databricks_access_connector" "main" {
  name                = "ac-${local.short}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_role_assignment" "connector_storage" {
  scope                = azurerm_storage_account.lake.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_databricks_access_connector.main.identity[0].principal_id
}

resource "azurerm_databricks_workspace" "main" {
  name                        = "dbw-${var.prefix}"
  location                    = azurerm_resource_group.main.location
  resource_group_name         = azurerm_resource_group.main.name
  sku                         = var.databricks_sku
  managed_resource_group_name = "databricks-rg-${var.prefix}"
  tags                        = local.tags
}

provider "databricks" {
  host                        = "https://${azurerm_databricks_workspace.main.workspace_url}"
  azure_workspace_resource_id = azurerm_databricks_workspace.main.id
  # auth: la misma identidad que corre Terraform (OIDC en Actions / az login). Quien crea el workspace es admin.
}

locals {
  dominios = {
    operaciones = { dueno = "data_engineers", descripcion = "Órdenes, despachos, entregas, GPS, SLA (bronze/silver/gold)" }
    finanzas    = { dueno = "finanzas_analistas", descripcion = "Facturas, conciliación, contratos, penalidades, reclamos a transportistas" }
    comercial   = { dueno = "comercial_analistas", descripcion = "Promesas, reclamos de clientes, pronóstico de volumen" }
  }
  grupos   = ["data_engineers", "finanzas_analistas", "comercial_analistas", "operaciones_analistas", "compras_aprobadores", "pii_readers", "directorio"]
  lake_url = "abfss://lakehouse@${azurerm_storage_account.lake.name}.dfs.core.windows.net"
  doc_url  = "abfss://documentos@${azurerm_storage_account.lake.name}.dfs.core.windows.net"
}

resource "databricks_group" "g" {
  for_each     = toset(local.grupos)
  display_name = each.key
}

resource "databricks_storage_credential" "lake" {
  name = "rutas-del-sur-lake"
  azure_managed_identity {
    access_connector_id = azurerm_databricks_access_connector.main.id
  }
  comment    = "Identidad administrada del Access Connector: sin claves de storage"
  depends_on = [azurerm_role_assignment.connector_storage]
}

resource "databricks_external_location" "lake" {
  name            = "rutas-del-sur-lake"
  url             = local.lake_url
  credential_name = databricks_storage_credential.lake.name
  force_destroy   = true
}

resource "databricks_external_location" "documentos" {
  name            = "rutas-del-sur-documentos"
  url             = local.doc_url
  credential_name = databricks_storage_credential.lake.name
  read_only       = true # los PDF los escriben Legales y Cuentas a pagar, no la plataforma
  force_destroy   = true
}

resource "databricks_catalog" "dominio" {
  for_each     = local.dominios
  name         = "rds_${each.key}_${var.entorno}"
  storage_root = "${local.lake_url}/${each.key}_${var.entorno}"
  comment      = each.value.descripcion
  # Dueño: la identidad que despliega. Los grupos creados en el workspace son "locales" y Unity Catalog no los acepta
  # como principales (error real del primer up): los dueños por dominio requieren grupos de CUENTA (ver docs/plataforma.md).
  force_destroy = true
  properties    = { dominio = each.key, entorno = var.entorno }
  depends_on    = [databricks_external_location.lake]
}

locals {
  esquemas = {
    "operaciones.raw"    = "Volumes de landing (archivos tal cual llegan)"
    "operaciones.bronze" = "Copia fiel de las fuentes + metadatos de ingesta"
    "operaciones.silver" = "Limpio, deduplicado, con zonas horarias corregidas"
    "operaciones.gold"   = "Marts de operaciones (dbt)"
    "operaciones.ops"    = "Calidad, frescura, SLOs"
    "finanzas.raw"       = "PDF de facturas y contratos (volume externo, solo lectura)"
    "finanzas.silver"    = "Documentos parseados (ai_parse_document / ai_extract)"
    "finanzas.gold"      = "Conciliación, contratos, penalidades (dbt) y funciones del agente"
    "finanzas.agentes"   = "Reclamos propuestos, decisiones humanas, evaluación"
    "comercial.silver"   = "Reclamos de clientes clasificados"
    "comercial.gold"     = "Promesas, NPS operativo, pronóstico (dbt)"
  }
}

resource "databricks_schema" "s" {
  for_each      = local.esquemas
  catalog_name  = databricks_catalog.dominio[split(".", each.key)[0]].name
  name          = split(".", each.key)[1]
  comment       = each.value
  force_destroy = true
}

resource "databricks_volume" "landing" {
  name         = "landing"
  catalog_name = databricks_catalog.dominio["operaciones"].name
  schema_name  = databricks_schema.s["operaciones.raw"].name
  volume_type  = "MANAGED"
  comment      = "Lo que traen Airflow (SFTP, APIs, mail) y los incidentes"
}

resource "databricks_volume" "documentos" {
  name             = "documentos"
  catalog_name     = databricks_catalog.dominio["finanzas"].name
  schema_name      = databricks_schema.s["finanzas.raw"].name
  volume_type      = "EXTERNAL"
  storage_location = local.doc_url
  comment          = "Contratos, adendas y facturas en PDF (\"SharePoint\" simulado)"
}

# Permisos: Airflow (service principal, que Unity Catalog sí reconoce) escribe la landing y lee lo que orquesta.
# Los permisos a grupos por dominio quedan en src/sql/gobierno (sentencias @opcional: requieren grupos de cuenta).
resource "databricks_grants" "catalogo" {
  for_each = local.dominios
  catalog  = databricks_catalog.dominio[each.key].name
  grant {
    principal  = databricks_service_principal.airflow.application_id
    privileges = each.key == "operaciones" ? ["ALL_PRIVILEGES"] : ["USE_CATALOG", "USE_SCHEMA", "SELECT", "READ_VOLUME"]
  }
}

# ---------------------------------------------------------------- secretos (copia de Key Vault)
# Un scope respaldado por Key Vault solo lo puede crear un usuario (no un service principal): se usa un scope de
# Databricks con los valores que vienen de Key Vault/Terraform. Key Vault sigue siendo la fuente de verdad.
resource "databricks_secret_scope" "main" {
  name = "rutas-del-sur"
}

resource "databricks_secret" "s" {
  for_each     = nonsensitive(toset(local.bases ? ["eventhub-gps-listen", "oms-pg-dsn", "wms-sql-password"] : ["eventhub-gps-listen"]))
  scope        = databricks_secret_scope.main.name
  key          = each.key
  string_value = local.kv_todos[each.key]
}

# ---------------------------------------------------------------- Airflow como service principal de Databricks
resource "databricks_service_principal" "airflow" {
  application_id = azurerm_user_assigned_identity.airflow.client_id
  display_name   = "airflow-rutas-del-sur"
  # sin esto la API del workspace responde PermissionDenied (lo mostró el diagnóstico de tareas del up)
  workspace_access      = true
  databricks_sql_access = true
}

resource "databricks_group_member" "airflow_de" {
  group_id  = databricks_group.g["data_engineers"].id
  member_id = databricks_service_principal.airflow.id
}

# ---------------------------------------------------------------- SQL warehouse serverless
resource "databricks_sql_endpoint" "main" {
  name                      = "rutas-del-sur"
  cluster_size              = "2X-Small"
  max_num_clusters          = 1
  auto_stop_mins            = 10
  enable_serverless_compute = true
  warehouse_type            = "PRO"
}

resource "databricks_permissions" "warehouse" {
  sql_endpoint_id = databricks_sql_endpoint.main.id
  access_control {
    group_name       = "users"
    permission_level = "CAN_USE"
  }
}
