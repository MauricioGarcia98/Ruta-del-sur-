# 05 — Fuentes simuladas e incidentes provocados

## APIs con mañas (`fuentes/app/main.py`, FastAPI → Container Apps)

| Transportista | Autenticación | Paginado | Falla |
|---|---|---|---|
| LA | OAuth2 client credentials (token de 15 min) | page/size | token vencido |
| RS | API key en header | cursor | 429 con Retry-After |
| MY | API key en query | offset/limit | 3 % de 500 transitorios |

Más la API de mensajería (reclamos con cursor por timestamp) y un buzón estilo Graph (mails con Excel adjunto).

## Portales por archivo

TN: CSV UTF-8 · CL: CSV Latin-1 con `;` y fechas dd/mm/aaaa · EP: Excel con título y celdas combinadas.

## Los 8 incidentes (`python -m simulador.caos <n>`)

GPS offline 3 h · columnas renombradas · factura duplicada escaneada · WMS en hora de Chile · cláusula derogada · monto
×10 · reintento doble de Airflow · transportista sin contrato. Cada uno tiene postmortem y runbook en `docs/`.
