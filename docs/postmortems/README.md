# Postmortems

Un incidente por fila: cómo se provoca, por qué pasó y qué cambió. Formato sin culpables.

| # | Incidente | Severidad | Runbook |
|---|---|---|---|
| 1 | [Un celular sin señal manda 3 horas de eventos juntos](01-gps-offline.md) | media (SLA y validación de visitas) | [gps-latencia](../runbooks/gps-latencia.md) |
| 2 | [Transportes Norte renombra dos columnas del CSV sin avisar](02-columnas-renombradas.md) | alta (estados de un transportista sin cargar) | [contrato-de-datos-roto](../runbooks/contrato-de-datos-roto.md) |
| 3 | [La misma factura llega dos veces (la segunda escaneada torcida)](03-factura-duplicada.md) | alta (pago doble) | [factura-duplicada](../runbooks/factura-duplicada.md) |
| 4 | [El servidor del WMS de Mendoza está en hora de Chile](04-wms-horario-chile.md) | media (demoras de depósito mal atribuidas) | [zona-horaria](../runbooks/zona-horaria.md) |
| 5 | [El asistente cita una cláusula derogada por una adenda](05-clausula-derogada.md) | alta (reclamo con monto o base equivocados) | [agente-cita-mal](../runbooks/agente-cita-mal.md) |
| 6 | [El agente propone un monto ×10 por un error de unidades](06-monto-x10.md) | crítica si saliera (reclamo absurdo a un proveedor) | [agente-monto-anomalo](../runbooks/agente-monto-anomalo.md) |
| 7 | [Airflow reintenta una descarga y el archivo entra dos veces](07-reintento-doble.md) | media (estados duplicados) | [reprocesar-landing](../runbooks/reprocesar-landing.md) |
| 8 | [Un transportista nuevo entrega antes de tener contrato cargado](08-transportista-nuevo.md) | media (costo y SLA sin contrato) | [transportista-sin-contrato](../runbooks/transportista-sin-contrato.md) |
| 9 | [La clave del admin de Airflow quedó en el log público del repo](09-secreto-en-log-publico.md) | alta (credencial expuesta, rotada) | — (filtro por origen en el workflow) |
| 10 | [Airflow standalone se cae bajo el backfill y pierde su historial](10-airflow-standalone-se-cae.md) | media (orquestación de Airflow sin correr en Azure) | — (recursos y límites en Terraform) |
