terraform {
  required_version = ">= 1.9"

  required_providers {
    azurerm    = { source = "hashicorp/azurerm", version = "~> 4.14" }
    random     = { source = "hashicorp/random", version = "~> 3.6" }
    databricks = { source = "databricks/databricks", version = "~> 1.80" }
    helm       = { source = "hashicorp/helm", version = "~> 2.17" }
    time       = { source = "hashicorp/time", version = "~> 0.12" }
  }
}
