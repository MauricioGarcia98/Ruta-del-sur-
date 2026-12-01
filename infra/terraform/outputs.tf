output "resource_group" { value = azurerm_resource_group.main.name }
output "location" { value = azurerm_resource_group.main.location }
output "key_vault" { value = azurerm_key_vault.main.name }
output "storage_account" { value = azurerm_storage_account.lake.name }
output "acr" { value = azurerm_container_registry.main.name }
output "eventhubs_namespace" { value = azurerm_eventhub_namespace.main.name }
output "pg_server" { value = try(azurerm_postgresql_flexible_server.oms[0].name, "") }
output "pg_fqdn" { value = try(azurerm_postgresql_flexible_server.oms[0].fqdn, "") }
output "sql_server" { value = try(azurerm_mssql_server.wms[0].fully_qualified_domain_name, "") }
output "perfil" { value = var.perfil }
output "fuentes_url" { value = local.fuentes_url }
output "databricks_host" { value = "https://${azurerm_databricks_workspace.main.workspace_url}" }
output "databricks_resource_id" { value = azurerm_databricks_workspace.main.id }
output "warehouse_id" { value = databricks_sql_endpoint.main.id }
output "aks" { value = try(azurerm_kubernetes_cluster.airflow[0].name, "") }
output "catalogos" { value = { for k, c in databricks_catalog.dominio : k => c.name } }
output "airflow_url" { value = local.airflow_url }
