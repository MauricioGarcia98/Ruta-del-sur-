# Estado remoto en un storage de Azure (lo crea tf.sh antes del init). Cada corrida de GitHub Actions arranca en una
# máquina nueva: sin estado compartido, `down` no sabría qué borrar.
terraform {
  backend "azurerm" {
    key = "rutas-del-sur.tfstate"
  }
}
