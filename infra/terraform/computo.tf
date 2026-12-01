# =====================================================================
# Cómputo fuera de Databricks: APIs simuladas (Container Apps) y Airflow (AKS + Helm chart oficial).
# =====================================================================

resource "azurerm_container_registry" "main" {
  name                = "acr${local.short}${local.suffix}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  sku                 = "Basic"
  admin_enabled       = false
  tags                = local.tags
}

resource "azurerm_user_assigned_identity" "fuentes" {
  name                = "id-${local.short}-fuentes"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
}

resource "azurerm_role_assignment" "fuentes_pull" {
  scope                = azurerm_container_registry.main.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.fuentes.principal_id
}

resource "azurerm_log_analytics_workspace" "main" {
  name                = "log-${local.short}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
}

resource "azurerm_container_app_environment" "main" {
  name                       = "cae-${local.short}"
  location                   = azurerm_resource_group.main.location
  resource_group_name        = azurerm_resource_group.main.name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id
  tags                       = local.tags
}

resource "azurerm_container_app" "fuentes" {
  count                        = var.fuentes_image == "" ? 0 : 1
  name                         = "ca-${local.short}-fuentes"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"
  tags                         = local.tags
  depends_on                   = [azurerm_role_assignment.fuentes_pull]

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.fuentes.id]
  }
  registry {
    server   = azurerm_container_registry.main.login_server
    identity = azurerm_user_assigned_identity.fuentes.id
  }
  ingress {
    external_enabled = true
    target_port      = 8000
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }
  secret {
    name  = "admin-token"
    value = random_password.p["admin-token"].result
  }
  secret {
    name  = "oauth-clients"
    value = jsonencode({ "rutas-ingesta" = random_password.p["la-client-secret"].result })
  }
  secret {
    name  = "api-keys"
    value = jsonencode({ RS = random_password.p["rs-api-key"].result, MY = random_password.p["my-api-key"].result })
  }
  template {
    min_replicas = 0 # escala a cero cuando nadie consulta las APIs
    max_replicas = 1
    container {
      name   = "fuentes"
      image  = var.fuentes_image
      cpu    = 0.5
      memory = "1Gi"
      env {
        name        = "ADMIN_TOKEN"
        secret_name = "admin-token"
      }
      env {
        name        = "OAUTH_CLIENTS"
        secret_name = "oauth-clients"
      }
      env {
        name        = "CARRIER_API_KEYS"
        secret_name = "api-keys"
      }
    }
  }
}

locals {
  fuentes_url = var.fuentes_image == "" ? "" : "https://${azurerm_container_app.fuentes[0].ingress[0].fqdn}"
}

# ---------------------------------------------------------------- AKS para Airflow
resource "azurerm_kubernetes_cluster" "airflow" {
  count                     = var.airflow_en_aks ? 1 : 0
  name                      = "aks-${local.short}"
  location                  = azurerm_resource_group.main.location
  resource_group_name       = azurerm_resource_group.main.name
  dns_prefix                = "aks-${local.short}"
  oidc_issuer_enabled       = true # identidad de carga de trabajo: los pods de Airflow leen Key Vault sin claves
  workload_identity_enabled = true
  sku_tier                  = "Free"
  tags                      = local.tags

  default_node_pool {
    name       = "sistema"
    vm_size    = var.aks_vm_size # 1 nodo: scheduler, api-server, triggerer, worker y Postgres de metadatos
    node_count = 1
  }
  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_role_assignment" "aks_pull" {
  count                            = var.airflow_en_aks ? 1 : 0
  scope                            = azurerm_container_registry.main.id
  role_definition_name             = "AcrPull"
  principal_id                     = azurerm_kubernetes_cluster.airflow[0].kubelet_identity[0].object_id
  skip_service_principal_aad_check = true
}

resource "azurerm_user_assigned_identity" "airflow" {
  name                = "id-${local.short}-airflow"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
}

resource "azurerm_role_assignment" "airflow_kv" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets User" # solo lectura
  principal_id         = azurerm_user_assigned_identity.airflow.principal_id
}

resource "azurerm_federated_identity_credential" "airflow" {
  for_each            = var.airflow_en_aks ? toset(["airflow-worker", "airflow-scheduler", "airflow-triggerer", "airflow-api-server", "airflow-dag-processor"]) : toset([])
  name                = each.key
  resource_group_name = azurerm_resource_group.main.name
  parent_id           = azurerm_user_assigned_identity.airflow.id
  audience            = ["api://AzureADTokenExchange"]
  issuer              = azurerm_kubernetes_cluster.airflow[0].oidc_issuer_url
  subject             = "system:serviceaccount:airflow:${each.key}"
}

provider "helm" {
  kubernetes {
    host                   = try(azurerm_kubernetes_cluster.airflow[0].kube_config[0].host, "")
    client_certificate     = try(base64decode(azurerm_kubernetes_cluster.airflow[0].kube_config[0].client_certificate), "")
    client_key             = try(base64decode(azurerm_kubernetes_cluster.airflow[0].kube_config[0].client_key), "")
    cluster_ca_certificate = try(base64decode(azurerm_kubernetes_cluster.airflow[0].kube_config[0].cluster_ca_certificate), "")
  }
}

resource "helm_release" "airflow" {
  count            = var.airflow_en_aks && var.airflow_image != "" ? 1 : 0
  name             = "airflow"
  repository       = "https://airflow.apache.org"
  chart            = "airflow"
  version          = "1.18.0"
  namespace        = "airflow"
  create_namespace = true
  timeout          = 1200
  values = [templatefile("${path.module}/../../airflow/helm/values.yaml.tftpl", {
    image_repo   = split(":", var.airflow_image)[0]
    image_tag    = split(":", var.airflow_image)[1]
    client_id    = azurerm_user_assigned_identity.airflow.client_id
    tenant_id    = data.azurerm_client_config.current.tenant_id
    key_vault    = azurerm_key_vault.main.vault_uri
    databricks   = "https://${azurerm_databricks_workspace.main.workspace_url}"
    warehouse_id = databricks_sql_endpoint.main.id
  })]
  depends_on = [azurerm_role_assignment.aks_pull, azurerm_federated_identity_credential.airflow]
}

# ---------------------------------------------------------------- Airflow en Container Apps (camino por defecto)
# Primer up real: la suscripción tenía cuota de vCPU 0 para las familias de VM permitidas en eastus2 (AKS no se podía
# crear). Container Apps usa otra cuota, cobra por uso y alcanza para Airflow standalone con LocalExecutor.
# Metadatos en SQLite dentro del contenedor: Airflow existe solo durante `up` (no hace falta un servidor de base).
resource "azurerm_role_assignment" "airflow_pull" {
  scope                = azurerm_container_registry.main.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.airflow.principal_id
}

resource "azurerm_container_app" "airflow" {
  count                        = var.airflow_en_container_apps && var.airflow_image != "" ? 1 : 0
  name                         = "ca-${local.short}-airflow"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"
  tags                         = local.tags
  depends_on                   = [azurerm_role_assignment.airflow_pull, azurerm_role_assignment.airflow_kv]

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.airflow.id]
  }
  registry {
    server   = azurerm_container_registry.main.login_server
    identity = azurerm_user_assigned_identity.airflow.id
  }
  ingress {
    external_enabled = true # UI y API REST durante la demo (con usuario y clave de Key Vault); se borra con `down`
    target_port      = 8080
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }
  secret {
    name  = "admin-pass"
    value = random_password.p["airflow-admin-r2"].result
  }
  template {
    min_replicas = 1
    max_replicas = 1
    container {
      name  = "airflow"
      image = var.airflow_image
      # 4 vCPU / 8 GiB (máximo del plan Consumption): con 2/4 el standalone se caía bajo el backfill (500 → 503) y, al
      # reiniciar, perdía su SQLite. Además: 1 worker de API y paralelismo acotado (postmortem 10).
      cpu     = 4
      memory  = "8Gi"
      command = ["bash", "-c", "printf '{\"admin\": \"%s\"}' \"$ADMIN_PASS\" > /opt/airflow/passwords.json && exec airflow standalone"]
      liveness_probe {
        transport               = "TCP"
        port                    = 8080
        initial_delay           = 60
        interval_seconds        = 30
        failure_count_threshold = 10
      }
      dynamic "env" {
        for_each = { AIRFLOW__API__WORKERS = "1", AIRFLOW__CORE__PARALLELISM = "4", AIRFLOW__CORE__MAX_ACTIVE_TASKS_PER_DAG = "2",
        AIRFLOW__CORE__MAX_ACTIVE_RUNS_PER_DAG = "2", AIRFLOW__DAG_PROCESSOR__MIN_FILE_PROCESS_INTERVAL = "300" }
        content {
          name  = env.key
          value = env.value
        }
      }
      env {
        name        = "ADMIN_PASS"
        secret_name = "admin-pass"
      }
      env {
        name  = "AIRFLOW__CORE__LOAD_EXAMPLES"
        value = "False"
      }
      env {
        name  = "AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_USERS"
        value = "admin:admin"
      }
      env {
        name  = "AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_PASSWORDS_FILE"
        value = "/opt/airflow/passwords.json"
      }
      env {
        name  = "AZURE_CLIENT_ID" # DefaultAzureCredential → identidad administrada de la app (Key Vault y Databricks)
        value = azurerm_user_assigned_identity.airflow.client_id
      }
      env {
        name  = "AIRFLOW__SECRETS__BACKEND"
        value = "airflow.providers.microsoft.azure.secrets.key_vault.AzureKeyVaultBackend"
      }
      env {
        name  = "AIRFLOW__SECRETS__BACKEND_KWARGS"
        value = jsonencode({ connections_prefix = "airflow-connections", variables_prefix = "airflow-variables", vault_url = azurerm_key_vault.main.vault_uri, sep = "-" })
      }
      env {
        name  = "AIRFLOW_CONN_DATABRICKS_DEFAULT"
        value = jsonencode({ conn_type = "databricks", host = "https://${azurerm_databricks_workspace.main.workspace_url}", extra = { use_default_azure_credential = true, http_path = "/sql/1.0/warehouses/${databricks_sql_endpoint.main.id}" } })
      }
      env {
        name  = "RUTAS_WAREHOUSE_ID"
        value = databricks_sql_endpoint.main.id
      }
      env {
        name  = "RUTAS_CAT_OPERACIONES"
        value = databricks_catalog.dominio["operaciones"].name
      }
      env {
        name  = "DATABRICKS_HOST"
        value = "https://${azurerm_databricks_workspace.main.workspace_url}"
      }
    }
  }
}

locals {
  airflow_url = var.airflow_en_container_apps && var.airflow_image != "" ? "https://${azurerm_container_app.airflow[0].ingress[0].fqdn}" : ""
}
