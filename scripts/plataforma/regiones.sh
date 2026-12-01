#!/usr/bin/env bash
# Qué permite la suscripción en cada región candidata (solo lectura): Postgres Flexible (SKU burstable), Azure SQL
# (si se pueden crear servidores) y cuotas de vCPU. Las suscripciones nuevas/de prueba tienen restricciones por región.
set +e
REGIONES="${REGIONES:-eastus2 eastus centralus southcentralus westus2 westus3 brazilsouth canadacentral}"
for r in $REGIONES; do
  echo "################ $r"
  pg=$(az postgres flexible-server list-skus -l "$r" -o json 2>/dev/null | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
except Exception:
    print('error'); sys.exit()
skus = set()
for cap in d:
    for e in cap.get('supportedFlexibleServerEditions', []):
        for s in e.get('supportedServerSkus', []):
            skus.add(s['name'])
print('B1ms=' + ('si' if 'Standard_B1ms' in skus else 'no') + ' D2s_v3=' + ('si' if 'Standard_D2s_v3' in skus else 'no') + ' D2ds_v4=' + ('si' if 'Standard_D2ds_v4' in skus else 'no'))
")
  echo "postgres: $pg"
  sub=$(az account show --query id -o tsv)
  sql=$(az rest --method get --url "https://management.azure.com/subscriptions/$sub/providers/Microsoft.Sql/locations/$r/capabilities?api-version=2021-11-01" \
        --query "{estado:status, motivo:reason}" -o tsv 2>&1 | head -1)
  echo "azure sql: ${sql:-sin respuesta}"
  az vm list-usage -l "$r" -o tsv --query "[].[name.value, currentValue, limit]" 2>/dev/null \
    | awk '$1=="cores" || $1 ~ /standardBsv2Family|standardDSv3Family|standardDSv5Family|standardDDSv4Family|standardEDSv4Family/ {print "cuota", $1, $2 "/" $3}'
done
