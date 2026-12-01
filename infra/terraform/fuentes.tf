# =====================================================================
# Sistemas fuente simulados de Rutas del Sur.
# =====================================================================

# ---------------------------------------------------------------- OMS: Postgres Flexible con replicación lógica
resource "azurerm_postgresql_flexible_server" "oms" {
  count                         = local.bases ? 1 : 0
  name                          = "psql-${local.short}-${local.suffix}"
  resource_group_name           = azurerm_resource_group.main.name
  location                      = local.region_fuentes
  version                       = "16"
  administrator_login           = "rdsadmin"
  administrator_password        = random_password.p["pg-admin"].result
  sku_name                      = var.pg_sku # el más chico disponible en la región
  storage_mb                    = 32768
  public_network_access_enabled = true
  tags                          = local.tags
  lifecycle {
    ignore_changes = [zone]
  }
}

# CDC por log: Lakeflow Connect lee el WAL con un slot de replicación lógica. Cambiar wal_level requiere reiniciar
# el servidor (tf.sh lo reinicia si quedó pendiente).
resource "azurerm_postgresql_flexible_server_configuration" "wal" {
  for_each  = local.bases ? { wal_level = "logical", max_replication_slots = "10", max_wal_senders = "10" } : {}
  name      = each.key
  server_id = azurerm_postgresql_flexible_server.oms[0].id
  value     = each.value
}

resource "azurerm_postgresql_flexible_server_database" "oms" {
  count     = local.bases ? 1 : 0
  name      = "oms"
  server_id = azurerm_postgresql_flexible_server.oms[0].id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

# Trade-off de la demo: acceso público con TLS y clave fuerte. En producción: Private Link desde el
# serverless de Databricks (NCC) y sin reglas abiertas. Ver docs/decisiones-tecnicas.md (ADR-011).
resource "azurerm_postgresql_flexible_server_firewall_rule" "abierto" {
  count            = local.bases ? 1 : 0
  name             = "demo-publico"
  server_id        = azurerm_postgresql_flexible_server.oms[0].id
  start_ip_address = "0.0.0.0"
  end_ip_address   = "255.255.255.255"
}

# ---------------------------------------------------------------- WMS: Azure SQL serverless con CDC
resource "azurerm_mssql_server" "wms" {
  count                        = local.bases ? 1 : 0
  name                         = "sql-${local.short}-${local.suffix}"
  resource_group_name          = azurerm_resource_group.main.name
  location                     = local.region_fuentes
  version                      = "12.0"
  administrator_login          = "rdsadmin"
  administrator_login_password = random_password.p["sql-admin"].result
  minimum_tls_version          = "1.2"
  tags                         = local.tags
}

resource "azurerm_mssql_database" "wms" {
  count                       = local.bases ? 1 : 0
  name                        = "wms"
  server_id                   = azurerm_mssql_server.wms[0].id
  sku_name                    = "GP_S_Gen5_1" # serverless: se pausa solo; CDC necesita vCore (Basic no lo soporta)
  min_capacity                = 0.5
  auto_pause_delay_in_minutes = 60
  max_size_gb                 = 5
  tags                        = local.tags
}

resource "azurerm_mssql_firewall_rule" "abierto" {
  count            = local.bases ? 1 : 0
  name             = "demo-publico"
  server_id        = azurerm_mssql_server.wms[0].id
  start_ip_address = "0.0.0.0"
  end_ip_address   = "255.255.255.255"
}

# ---------------------------------------------------------------- GPS: Event Hubs (Kafka)
resource "azurerm_eventhub_namespace" "main" {
  name                = "ehns-${local.short}-${local.suffix}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  sku                 = "Standard" # el plan más barato con protocolo Kafka (como lo lee Databricks)
  capacity            = 1
  tags                = local.tags
}

resource "azurerm_eventhub" "gps" {
  name              = "gps"
  namespace_id      = azurerm_eventhub_namespace.main.id
  partition_count   = 4 # miles de eventos por minuto; particionado por device_id
  message_retention = 1
}

resource "azurerm_eventhub_authorization_rule" "gps_send" {
  name                = "app-choferes-send"
  namespace_name      = azurerm_eventhub_namespace.main.name
  eventhub_name       = azurerm_eventhub.gps.name
  resource_group_name = azurerm_resource_group.main.name
  send                = true
}

resource "azurerm_eventhub_authorization_rule" "gps_listen" {
  name                = "databricks-listen"
  namespace_name      = azurerm_eventhub_namespace.main.name
  eventhub_name       = azurerm_eventhub.gps.name
  resource_group_name = azurerm_resource_group.main.name
  listen              = true
}

# ---------------------------------------------------------------- Storage: lakehouse + SFTP + documentos
resource "azurerm_storage_account" "lake" {
  name                            = "st${local.short}${local.suffix}"
  location                        = azurerm_resource_group.main.location
  resource_group_name             = azurerm_resource_group.main.name
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  account_kind                    = "StorageV2"
  is_hns_enabled                  = true # ADLS Gen2 (Unity Catalog) y requisito del SFTP de Azure
  sftp_enabled                    = true # los portales de 3 transportistas dejan archivos por SFTP
  local_user_enabled              = true
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  tags                            = local.tags
}

resource "azurerm_storage_container" "c" {
  for_each           = toset(["lakehouse", "sftp", "documentos"])
  name               = each.key
  storage_account_id = azurerm_storage_account.lake.id
}

# Un usuario SFTP por transportista, encerrado en su carpeta (como un servidor SFTP de verdad).
resource "azurerm_storage_account_local_user" "sftp" {
  for_each             = toset(["transportesnorte", "correolitoral", "expresopampa"])
  name                 = each.key
  storage_account_id   = azurerm_storage_account.lake.id
  ssh_key_enabled      = false
  ssh_password_enabled = true
  home_directory       = "sftp/${each.key}"
  permission_scope {
    permissions {
      read   = true
      write  = true
      list   = true
      create = true
      delete = true
    }
    service       = "blob"
    resource_name = azurerm_storage_container.c["sftp"].name
  }
}

# Quien despliega (GitHub por OIDC) sube los archivos de los portales y los PDF como lo harían los sistemas externos.
resource "azurerm_role_assignment" "deployer_storage" {
  scope                = azurerm_storage_account.lake.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = data.azurerm_client_config.current.object_id
}
