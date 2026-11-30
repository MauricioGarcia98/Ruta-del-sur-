# 06 — Terraform y OIDC: la infraestructura sin contraseñas

`infra/terraform/` crea todo en un resource group (que `destroy` borra entero):

- `fuentes.tf`: Postgres Flexible con `wal_level=logical` (CDC), Azure SQL serverless (CDC requiere vCore), Event Hubs
  Standard (el plan más barato con Kafka), ADLS con **SFTP habilitado** y un usuario local por transportista.
- `computo.tf`: ACR, Container Apps (APIs), AKS de 1 nodo con **workload identity** y el Helm chart oficial de Airflow.
- `databricks.tf`: workspace premium, Access Connector, storage credential, external locations, 3 catálogos por dominio,
  esquemas, volúmenes, grupos, permisos, secret scope, warehouse serverless, service principal de Airflow.
- `main.tf`: Key Vault con RBAC y los secretos generados.

`tf.sh` hace dos pasadas: primero ACR, workspace y AKS (para construir las imágenes y configurar el provider de
Databricks), después todo lo demás. Reinicia Postgres si `wal_level` quedó pendiente.

```bash
terraform -chdir=infra/terraform init -backend=false && terraform -chdir=infra/terraform validate
```

**Detalle real:** `enable_rbac_authorization` está deprecado en azurerm 4.x: es `rbac_authorization_enabled`.
