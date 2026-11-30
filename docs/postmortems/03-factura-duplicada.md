# Postmortem 03 — La misma factura llega dos veces (la segunda escaneada torcida)

**Severidad:** alta (pago doble) · **Estado:** resuelto · **Runbook:** [factura-duplicada](../runbooks/factura-duplicada.md)

## Cómo se provoca
`python -m simulador.caos 3`: la factura de TN del último mes, re-escaneada con 4,5° de inclinación y otro nombre.

## Causa raíz
El hash del archivo es distinto: deduplicar por archivo no sirve. Cuentas a pagar la habría cargado dos veces.

## Solución
Dedupe **semántico** en `facturas_extraidas`: una fila por CUIT + número de factura, quedándose con la copia de mayor confianza de extracción; `copias_recibidas` queda como evidencia.

## Detección
`copias_recibidas > 1` en el dashboard de conciliación.

## Resultado en el workspace real
Se subió la factura `A-0003-00026010` de TN re-escaneada (4,5° de inclinación, otro nombre de archivo). Después del job:
`copias_recibidas = 2`, se conservó la copia digital (confianza 0,998) y `facturas_extraidas` siguió con **80 facturas únicas**.

## Evidencia
```sql
SELECT numero, copias_recibidas FROM <cat_fin>.silver.facturas_extraidas WHERE copias_recibidas > 1;
```

## Qué aprendimos
- Los datos de proveedores fallan de formas previsibles: hay que decidir **antes** dónde se ataja cada una (borde, silver, gold o persona).
- Cada defensa tiene un test que la mantiene viva.
