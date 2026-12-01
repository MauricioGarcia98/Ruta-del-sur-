#!/usr/bin/env bash
# Qué permite la suscripción en cada región candidata (solo lectura): Postgres Flexible (SKU burstable), Azure SQL
# (si se pueden crear servidores) y cuotas de vCPU. Las suscripciones nuevas/de prueba tienen restricciones por región.
set +e
REGIONES="${REGIONES:-centralus southcentralus westus3 brazilsouth eastus2}"
for r in $REGIONES; do
  echo "################ $r"
  pg=$(az postgres flexible-server list-skus -l "$r" -o json 2>&1 | python3 -c "
import sys, json
raw = sys.stdin.read()
try:
    d = json.loads(raw)
except Exception:
    print('error: ' + raw[:200].replace(chr(10), ' ')); sys.exit()
skus, estado = set(), set()
def recorrer(x):
    if isinstance(x, dict):
        if 'name' in x and str(x.get('name', '')).startswith('Standard_'):
            skus.add(x['name'])
        for k in ('status', 'reason', 'restrictedRegion'):
            if k in x and isinstance(x[k], str) and x[k]:
                estado.add(f'{k}={x[k]}')
        for v in x.values():
            recorrer(v)
    elif isinstance(x, list):
        for v in x:
            recorrer(v)
recorrer(d)
quiero = ['Standard_B1ms', 'Standard_B2s', 'Standard_D2s_v3', 'Standard_D2ds_v4', 'Standard_D2ds_v5']
print(f'{len(skus)} skus; ' + ' '.join(f\"{q.replace('Standard_', '')}={'si' if q in skus else 'no'}\" for q in quiero) + ' | ' + ' '.join(sorted(estado))[:200])
")
  echo "postgres: $pg"
  sub=$(az account show --query id -o tsv)
  sql=$(az rest --method get --url "https://management.azure.com/subscriptions/$sub/providers/Microsoft.Sql/locations/$r/capabilities?api-version=2021-11-01" \
        --query "{estado:status, motivo:reason}" -o tsv 2>&1 | head -1)
  echo "azure sql: ${sql:-sin respuesta}"
  az vm list-usage -l "$r" -o tsv --query "[].[name.value, currentValue, limit]" 2>/dev/null \
    | awk '$1=="cores" || $1 ~ /standardBsv2Family|standardDSv3Family|standardDSv5Family|standardDDSv4Family|standardEDSv4Family/ {print "cuota", $1, $2 "/" $3}'
done
