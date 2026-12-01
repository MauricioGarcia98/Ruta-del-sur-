# =====================================================================
# Rutas del Sur — infraestructura de Azure.
#
# Qué crea (todo en UN resource group, `terraform destroy` lo borra entero):
#   fuentes simuladas   Postgres Flexible (OMS, replicación lógica), Azure SQL (WMS, CDC), Event Hubs (GPS),
#                       ADLS con SFTP (portales de transportistas), contenedor "documentos" (contratos y facturas PDF),
#                       Container Apps (APIs de transportistas, mensajería, buzón)
#   orquestación        AKS chico + Airflow 3 (Helm chart oficial) con identidad de carga de trabajo → Key Vault
#   lakehouse           Azure Databricks premium, Access Connector, storage de Unity Catalog
#   secretos            Key Vault (única fuente de verdad)
# Lo de adentro de Databricks a nivel plataforma (storage credential, external location, catálogos, grupos, secretos,
# warehouse) está en databricks.tf. Pipelines, jobs, dashboards, app y agentes: bundle (databricks.yml).
# =====================================================================

provider "azurerm" {
  # GitHub Actions: OIDC (ARM_USE_OIDC). En tu máquina: az login. Ninguna contraseña en el código.
  features {
    key_vault {
      purge_soft_delete_on_destroy    = true
      recover_soft_deleted_key_vaults = true
    }
    resource_group {
      prevent_deletion_if_contains_resources = false
    }
  }
}

data "azurerm_client_config" "current" {}

locals {
  suffix         = substr(md5("${var.prefix}${data.azurerm_client_config.current.subscription_id}"), 0, 5)
  short          = substr(var.prefix, 0, 10)
  region_fuentes = var.location_fuentes == "" ? var.location : var.location_fuentes
  bases          = var.perfil == "completo"
  tags           = { proyecto = "rutas-del-sur", gestionado_por = "terraform" }
}

resource "azurerm_resource_group" "main" {
  name     = "rg-${var.prefix}"
  location = var.location
  tags     = local.tags
}

# ---------------------------------------------------------------- secretos generados (quedan en Key Vault)
resource "random_password" "p" {
  for_each = toset(["pg-admin", "sql-admin", "admin-token", "la-client-secret", "rs-api-key", "my-api-key", "airflow-admin-r2"])  # r2: rotada tras quedar en un log público (postmortem 09)
  length   = 28
  special  = false
}

# ---------------------------------------------------------------- Key Vault
resource "azurerm_key_vault" "main" {
  name                       = "kv-${local.short}-${local.suffix}"
  location                   = azurerm_resource_group.main.location
  resource_group_name        = azurerm_resource_group.main.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  soft_delete_retention_days = 7
  purge_protection_enabled   = false
  rbac_authorization_enabled = true # permisos por RBAC: quien despliega escribe, Airflow solo lee
  tags                       = local.tags
}

resource "azurerm_role_assignment" "kv_deployer" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}

locals {
  kv_secrets = {
    # convención del secrets backend de Airflow: airflow-connections-<conn_id> (URI) y airflow-variables-<var>
    "airflow-connections-sftp-tn"       = "sftp://${azurerm_storage_account.lake.name}.transportesnorte:${urlencode(azurerm_storage_account_local_user.sftp["transportesnorte"].password)}@${azurerm_storage_account.lake.primary_blob_host}:22"
    "airflow-connections-sftp-cl"       = "sftp://${azurerm_storage_account.lake.name}.correolitoral:${urlencode(azurerm_storage_account_local_user.sftp["correolitoral"].password)}@${azurerm_storage_account.lake.primary_blob_host}:22"
    "airflow-connections-sftp-ep"       = "sftp://${azurerm_storage_account.lake.name}.expresopampa:${urlencode(azurerm_storage_account_local_user.sftp["expresopampa"].password)}@${azurerm_storage_account.lake.primary_blob_host}:22"
    "airflow-variables-fuentes-url"     = local.fuentes_url
    "airflow-variables-la-client-id"    = "rutas-ingesta"
    "airflow-variables-la-secret"       = random_password.p["la-client-secret"].result
    "airflow-variables-rs-api-key"      = random_password.p["rs-api-key"].result
    "airflow-variables-my-api-key"      = random_password.p["my-api-key"].result
    "airflow-variables-databricks-host" = "https://${azurerm_databricks_workspace.main.workspace_url}"
    "eventhub-gps-listen"               = azurerm_eventhub_authorization_rule.gps_listen.primary_connection_string
    "eventhub-gps-send"                 = azurerm_eventhub_authorization_rule.gps_send.primary_connection_string
    "admin-token"                       = random_password.p["admin-token"].result
    "airflow-admin-pass"                = random_password.p["airflow-admin-r2"].result
  }
}

# Los roles de Azure tardan en propagarse: sin esta espera, la primera escritura en Key Vault devuelve 403.
resource "time_sleep" "rbac" {
  create_duration = "90s"
  depends_on      = [azurerm_role_assignment.kv_deployer, azurerm_role_assignment.deployer_storage]
}

locals {
  kv_secrets_bases = local.bases ? {
    "oms-pg-dsn"       = "postgresql://rdsadmin:${random_password.p["pg-admin"].result}@${azurerm_postgresql_flexible_server.oms[0].fqdn}:5432/oms?sslmode=require"
    "wms-sql-password" = random_password.p["sql-admin"].result
  } : {}
  kv_todos = merge(local.kv_secrets, local.kv_secrets_bases)
}

resource "azurerm_key_vault_secret" "main" {
  for_each     = nonsensitive(toset(keys(local.kv_todos)))
  name         = each.key
  value        = local.kv_todos[each.key]
  key_vault_id = azurerm_key_vault.main.id
  depends_on   = [time_sleep.rbac]
}

# ---------------------------------------------------------------- presupuesto
resource "azurerm_consumption_budget_resource_group" "main" {
  count             = var.budget_email == "" ? 0 : 1
  name              = "budget-${var.prefix}"
  resource_group_id = azurerm_resource_group.main.id
  amount            = var.budget_usd
  time_grain        = "Monthly"
  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", timestamp())
  }
  notification {
    enabled        = true
    operator       = "GreaterThan"
    threshold      = 80
    contact_emails = [var.budget_email]
  }
  lifecycle {
    ignore_changes = [time_period]
  }
}
