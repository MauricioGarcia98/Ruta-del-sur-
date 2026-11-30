# Postmortem 08 — Un transportista nuevo entrega antes de tener contrato cargado

**Severidad:** media (costo y SLA sin contrato) · **Estado:** resuelto · **Runbook:** [transportista-sin-contrato](../runbooks/transportista-sin-contrato.md)

## Cómo se provoca
`python -m simulador.caos 8`: 10 entregas de "NX — Nexo Envíos".

## Causa raíz
Operaciones dio de alta al transportista antes de que Compras cargara su contrato en el maestro.

## Solución
El test `relationships` de dbt (`fct_entregas.transportista → dim_transportista`) falla y frena el build: el test hizo su trabajo. El arreglo es el **proceso** (alta en el maestro antes de despachar), no borrar el test. Control `entregas_sin_transportista_en_maestro` en `ops.controles`.

## Detección
dbt build en rojo en la CI y en el job; control de calidad.

## Evidencia
```sql
SELECT DISTINCT e.transportista FROM <cat>.gold.fct_entregas e LEFT ANTI JOIN <cat_fin>.gold.dim_transportista t USING (transportista);
```

## Qué aprendimos
- Los datos de proveedores fallan de formas previsibles: hay que decidir **antes** dónde se ataja cada una (borde, silver, gold o persona).
- Cada defensa tiene un test que la mantiene viva.
