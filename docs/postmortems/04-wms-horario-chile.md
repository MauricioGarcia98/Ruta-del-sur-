# Postmortem 04 — El servidor del WMS de Mendoza está en hora de Chile

**Severidad:** media (demoras de depósito mal atribuidas) · **Estado:** resuelto · **Runbook:** [zona-horaria](../runbooks/zona-horaria.md)

## Cómo se provoca
Siempre presente en los datos; `python -m simulador.caos 4` cuantifica el daño: **2.346 de 5.033** despachos (escala chica; 7.031 en la demo) quedan corridos con un "+3" fijo.

## Causa raíz
El WMS guarda `datetime2` sin zona. Argentina no tiene horario de verano; Chile sí (abril y septiembre). Con UTC−3 fijo, en invierno Mendoza "despacha" una hora antes de lo real y aparecen despachos anteriores a la compra.

## Solución
`silver.despachos` convierte con `to_utc_timestamp` usando la zona del **servidor de cada depósito** (`America/Santiago` para DEP-MZA).

## Detección
Test `test_wms_mendoza_en_hora_de_chile`; control de despachos anteriores a la compra.

## Evidencia
```sql
SELECT count(*) FROM <cat>.silver.despachos d JOIN <cat>.silver.ordenes o USING (orden_id) WHERE d.despachada_utc < o.creada_utc;
```

## Qué aprendimos
- Los datos de proveedores fallan de formas previsibles: hay que decidir **antes** dónde se ataja cada una (borde, silver, gold o persona).
- Cada defensa tiene un test que la mantiene viva.
