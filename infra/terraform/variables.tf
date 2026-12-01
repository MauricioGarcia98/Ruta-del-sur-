variable "prefix" {
  description = "Prefijo de todos los recursos"
  type        = string
  default     = "rutasdelsur"
}

variable "location" {
  description = "Región de Azure (tiene que tener Databricks serverless, Agent Bricks y Lakebase)"
  type        = string
  default     = "eastus2"
}

variable "fuentes_image" {
  description = "Imagen de las APIs simuladas (la construye tf.sh en la 2.ª pasada). Vacío = no crear la Container App"
  type        = string
  default     = ""
}

variable "airflow_image" {
  description = "Imagen de Airflow con DAGs y proyecto dbt. Vacío = no instalar Airflow en AKS"
  type        = string
  default     = ""
}

variable "airflow_en_aks" {
  description = "true = Airflow en AKS con el Helm chart oficial (requiere cuota de vCPU de VMs en la región)"
  type        = bool
  default     = false
}

variable "airflow_en_container_apps" {
  description = "true = Airflow standalone en Azure Container Apps (no consume cuota de VMs: es el camino por defecto)"
  type        = bool
  default     = true
}

variable "databricks_sku" {
  type    = string
  default = "premium" # Unity Catalog, ABAC, serverless y Agent Bricks requieren premium
}

variable "budget_email" {
  type    = string
  default = ""
}

variable "budget_usd" {
  type    = number
  default = 60
}

variable "entorno" {
  description = "dev / prod (sufijo de los catálogos de Unity Catalog)"
  type        = string
  default     = "dev"
}

variable "notification_email" {
  type    = string
  default = ""
}

variable "aks_vm_size" {
  description = "Tamaño del nodo de AKS (si la suscripción no tiene cuota de D-series, usar Standard_B4ms)"
  type        = string
  default     = "Standard_B4s_v2" # la suscripción solo permite B-series v2 en eastus2 (error real del primer up)
}

variable "location_fuentes" {
  description = "Región de las bases simuladas (Postgres, Azure SQL). Las suscripciones de prueba restringen regiones: ver la acción `regiones`"
  type        = string
  default     = ""
}

variable "pg_sku" {
  description = "SKU de Postgres Flexible (B_Standard_B1ms es el más barato; si la región no lo ofrece, GP_Standard_D2ds_v4)"
  type        = string
  default     = "B_Standard_B1ms"
}

variable "perfil" {
  description = <<-EOT
    economico (por defecto): sin servidores de bases ni VMs. OMS/WMS llegan como log de CDC en archivos (AUTO CDC),
      Airflow en Container Apps con SQLite, Databricks solo serverless. Funciona en suscripciones con restricciones.
    completo: además Postgres Flexible + Azure SQL y Lakeflow Connect (requiere cuota de VMs y regiones habilitadas).
  EOT
  type        = string
  default     = "economico"
  validation {
    condition     = contains(["economico", "completo"], var.perfil)
    error_message = "perfil: economico o completo"
  }
}
