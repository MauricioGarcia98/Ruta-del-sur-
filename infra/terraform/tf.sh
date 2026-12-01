#!/usr/bin/env bash
# =====================================================================
# Envoltorio de Terraform (lo usa .github/workflows/plataforma.yml; también sirve en local después de `az login`).
#
#   bash infra/terraform/tf.sh apply     # storage del estado, init, 1.ª pasada (ACR, workspace), imágenes, 2.ª pasada
#   bash infra/terraform/tf.sh destroy   # destroy + borra el storage del estado (no queda nada en Azure)
#   bash infra/terraform/tf.sh plan
#
# Salidas (nombres y URLs, ningún secreto) → infra/azure/.outputs.env y $GITHUB_ENV.
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$(cd ../.. && pwd)

ACTION="${1:-plan}"
PREFIX="${PREFIX:-rutasdelsur}"
LOCATION="${LOCATION:-eastus2}"
SUB_ID=$(az account show --query id -o tsv)
SUFFIX=$(echo -n "${PREFIX}${SUB_ID}" | md5sum | cut -c1-5)
SHORT="${PREFIX:0:10}"
STATE_RG="rg-${PREFIX}-tfstate"
STATE_SA="st${SHORT}tf${SUFFIX}"
OUT="../azure/.outputs.env"

export ARM_SUBSCRIPTION_ID="$SUB_ID"
if [ -n "${ACTIONS_ID_TOKEN_REQUEST_URL:-}" ]; then
  export ARM_USE_OIDC=true ARM_CLIENT_ID="${AZURE_CLIENT_ID}" ARM_TENANT_ID="${AZURE_TENANT_ID}"
else
  export ARM_USE_CLI=true
fi
export TF_VAR_prefix="$PREFIX" TF_VAR_location="$LOCATION" TF_VAR_budget_email="${BUDGET_EMAIL:-}" \
       TF_VAR_notification_email="${NOTIFICATION_EMAIL:-}" TF_VAR_airflow_en_aks="${AIRFLOW_EN_AKS:-false}" \
       TF_VAR_location_fuentes="${LOCATION_FUENTES:-}" TF_VAR_pg_sku="${PG_SKU:-B_Standard_B1ms}" \
       TF_VAR_perfil="${PERFIL:-economico}"

state_storage() {
  for rp in Microsoft.App Microsoft.ContainerRegistry Microsoft.OperationalInsights Microsoft.ManagedIdentity \
            Microsoft.ContainerService Microsoft.DBforPostgreSQL Microsoft.Sql Microsoft.EventHub Microsoft.Databricks; do
    az provider register --namespace "$rp" --wait -o none
  done
  echo "==> Storage del estado ($STATE_RG / $STATE_SA)"
  az group create -n "$STATE_RG" -l "$LOCATION" --tags proyecto=rutas-del-sur uso=terraform-state -o none
  az storage account show -g "$STATE_RG" -n "$STATE_SA" -o none 2>/dev/null || \
    az storage account create -g "$STATE_RG" -n "$STATE_SA" -l "$LOCATION" --sku Standard_LRS \
      --min-tls-version TLS1_2 --allow-blob-public-access false -o none
  KEY=$(az storage account keys list -g "$STATE_RG" -n "$STATE_SA" --query "[0].value" -o tsv)
  az storage container create --account-name "$STATE_SA" --account-key "$KEY" -n tfstate -o none
}

init() {
  terraform init -input=false -reconfigure \
    -backend-config="resource_group_name=$STATE_RG" -backend-config="storage_account_name=$STATE_SA" \
    -backend-config="container_name=tfstate"
}

imagenes() {
  # Construye y sube las dos imágenes propias: APIs simuladas (con los datos del seed) y Airflow (DAGs + dbt).
  local acr="acr${SHORT}${SUFFIX}" tag; tag=$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || date +%s)
  local server; server=$(az acr show -n "$acr" --query loginServer -o tsv)
  az acr login -n "$acr"
  [ -d "$ROOT/data/sim/portales" ] || { echo "Falta el seed: python -m simulador.run seed"; exit 1; }
  docker build -q -f "$ROOT/fuentes/Dockerfile" -t "$server/rutas-fuentes:$tag" "$ROOT" && docker push -q "$server/rutas-fuentes:$tag"
  export TF_VAR_fuentes_image="$server/rutas-fuentes:$tag"
  docker build -q -f "$ROOT/airflow/Dockerfile" -t "$server/rutas-airflow:$tag" "$ROOT" && docker push -q "$server/rutas-airflow:$tag"
  export TF_VAR_airflow_image="$server/rutas-airflow:$tag"
}

export_outputs() {
  local j; j=$(terraform output -json)
  python3 - "$j" "$OUT" <<'PY'
import json, os, sys
o = {k: v["value"] for k, v in json.loads(sys.argv[1]).items()}
env = {"RG": o["resource_group"], "LOCATION": o["location"], "KEY_VAULT": o["key_vault"], "STORAGE_ACCOUNT": o["storage_account"],
       "ACR": o["acr"], "EVENTHUBS_NAMESPACE": o["eventhubs_namespace"], "PG_SERVER": o["pg_server"], "PG_FQDN": o["pg_fqdn"],
       "WMS_SQL_SERVER": o["sql_server"], "FUENTES_URL": o["fuentes_url"], "DATABRICKS_HOST": o["databricks_host"],
       "DATABRICKS_AZURE_RESOURCE_ID": o["databricks_resource_id"], "DATABRICKS_WAREHOUSE_ID": o["warehouse_id"], "AKS": o["aks"],
       "AIRFLOW_URL": o["airflow_url"], "PERFIL": o["perfil"],
       "CAT_OPERACIONES": o["catalogos"]["operaciones"], "CAT_FINANZAS": o["catalogos"]["finanzas"],
       "CAT_COMERCIAL": o["catalogos"]["comercial"]}
text = "".join(f"{k}={v}\n" for k, v in env.items())
open(sys.argv[2], "w").write(text)
if os.getenv("GITHUB_ENV"):
    open(os.environ["GITHUB_ENV"], "a").write(text)
print(text)
PY
}

case "$ACTION" in
  plan) state_storage; init; terraform plan -input=false ;;
  apply)
    state_storage; init
    # 1.ª pasada: lo que hace falta para construir imágenes y para configurar el provider de Databricks
    terraform apply -input=false -auto-approve -target=azurerm_container_registry.main \
      -target=azurerm_databricks_workspace.main
    imagenes
    # 2.ª pasada: todo lo demás
    terraform apply -input=false -auto-approve
    # wal_level=logical queda "pendiente de reinicio" en Postgres Flexible
    PG=$(terraform output -raw pg_server)
    if [ -n "$PG" ] && [ "$(az postgres flexible-server parameter show -g "rg-$PREFIX" -s "$PG" -n wal_level --query value -o tsv)" != "logical" ] || \
       az postgres flexible-server show -g "rg-$PREFIX" -n "$PG" --query "state" -o tsv | grep -qi pending; then
      az postgres flexible-server restart -g "rg-$PREFIX" -n "$PG" -o none
    fi
    export_outputs ;;
  destroy)
    if ! az group exists -n "$STATE_RG" | grep -q true; then echo "No hay estado: nada que destruir."; exit 0; fi
    init
    terraform destroy -input=false -auto-approve
    az group delete -n "$STATE_RG" --yes
    ;;
  *) echo "Uso: tf.sh plan|apply|destroy"; exit 1 ;;
esac
