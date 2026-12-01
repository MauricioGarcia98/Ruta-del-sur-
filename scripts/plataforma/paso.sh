#!/usr/bin/env bash
# Envoltorio de cada paso del workflow plataforma: corre el script del paso con -eo pipefail y deja su salida en
# estado/plataforma.log (que el último paso filtra y commitea para poder diagnosticar sin acceso a los logs de Actions).
#
# OIDC que no vence: la aserción federada que azure/login le pasa a `az` dura 5 minutos y la CLI no la renueva
# (AADSTS700024 en el primer `up` real, 35 min después del login). Antes de cada paso y cada 4 minutos mientras corre:
#   - pide un token nuevo a GitHub y lo escribe en $AZURE_FEDERATED_TOKEN_FILE (los SDKs de Python usan
#     WorkloadIdentityCredential, que relee el archivo en cada pedido);
#   - vuelve a hacer `az login --federated-token` (para la CLI, Terraform y la CLI de Databricks con azure-cli).
set -o pipefail
mkdir -p "$GITHUB_WORKSPACE/estado"
LOG="$GITHUB_WORKSPACE/estado/plataforma.log"
echo "=== ${GITHUB_ACTION:-paso}" >> "$LOG"

refrescar_oidc() {
  [ -n "${ACTIONS_ID_TOKEN_REQUEST_URL:-}" ] && [ -n "${AZURE_CLIENT_ID:-}" ] || return 0
  local tok
  tok=$(curl -sf -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
    "${ACTIONS_ID_TOKEN_REQUEST_URL}&audience=api://AzureADTokenExchange" | jq -r .value) || return 0
  [ -n "$tok" ] && [ "$tok" != null ] || return 0
  echo "::add-mask::$tok"
  umask 077; printf '%s' "$tok" > "$AZURE_FEDERATED_TOKEN_FILE.tmp" && mv "$AZURE_FEDERATED_TOKEN_FILE.tmp" "$AZURE_FEDERATED_TOKEN_FILE"
  az login --service-principal -u "$AZURE_CLIENT_ID" -t "$AZURE_TENANT_ID" --federated-token "$tok" \
    --allow-no-subscriptions -o none 2>/dev/null || return 0
  [ -n "${AZURE_SUBSCRIPTION_ID:-}" ] && az account set -s "$AZURE_SUBSCRIPTION_ID" 2>/dev/null
  return 0
}

export AZURE_FEDERATED_TOKEN_FILE="${RUNNER_TEMP:-/tmp}/azure_oidc_token"
refrescar_oidc
( while sleep 240; do refrescar_oidc; done ) &
REFRESCO=$!
trap 'kill $REFRESCO 2>/dev/null' EXIT

bash --noprofile --norc -eo pipefail "$1" 2>&1 | tee -a "$LOG"
