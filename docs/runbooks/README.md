# Runbooks

Qué hacer cuando salta cada alerta. Cada uno enlaza su postmortem.

| Runbook | Alerta | Postmortem |
|---|---|---|
| [gps-latencia](gps-latencia.md) | Métrica `gps_latencia_p95_s` en el job de calidad | [01](../postmortems/01-gps-offline.md) |
| [contrato-de-datos-roto](contrato-de-datos-roto.md) | Test `tests/test_portales.py::test_incidente2_columnas_renombradas_rompen_el_contrato` | [02](../postmortems/02-columnas-renombradas.md) |
| [factura-duplicada](factura-duplicada.md) | `copias_recibidas > 1` en el dashboard de conciliación. | [03](../postmortems/03-factura-duplicada.md) |
| [zona-horaria](zona-horaria.md) | Test `test_wms_mendoza_en_hora_de_chile` | [04](../postmortems/04-wms-horario-chile.md) |
| [agente-cita-mal](agente-cita-mal.md) | Benchmark MLflow: 98 % de cláusula correcta, 100 % de valores (incluidas las 5 trampas). | [05](../postmortems/05-clausula-derogada.md) |
| [agente-monto-anomalo](agente-monto-anomalo.md) | Test `test_guardrails_rechazan_parametros_absurdos` | [06](../postmortems/06-monto-x10.md) |
| [reprocesar-landing](reprocesar-landing.md) | Test `test_guardar_portal_idempotente_y_cuarentena` (Airflow). | [07](../postmortems/07-reintento-doble.md) |
| [transportista-sin-contrato](transportista-sin-contrato.md) | dbt build en rojo en la CI y en el job | [08](../postmortems/08-transportista-nuevo.md) |
