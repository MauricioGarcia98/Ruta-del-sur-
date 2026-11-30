# Postmortem 06 — El agente propone un monto ×10 por un error de unidades

**Severidad:** crítica si saliera (reclamo absurdo a un proveedor) · **Estado:** resuelto · **Runbook:** [agente-monto-anomalo](../runbooks/agente-monto-anomalo.md)

## Cómo se provoca
`python -m simulador.caos 6`: porcentaje 200 en vez de 20.

## Causa raíz
Un LLM que interpreta "veinte por ciento" o una tarifa en centavos puede multiplicar por 10. Si el agente hiciera la cuenta, nadie lo notaría hasta el reclamo.

## Solución
Tres capas: (1) el monto lo calcula una función con validación de rangos (porcentaje 0–100, monto fijo 100–100.000, tope ≤ 30 %); (2) el tope contractual siempre se aplica; (3) `proponer.py` compara el monto del borrador con la función y, si difieren, usa el de la función y marca el reclamo; (4) aprobación humana obligatoria en la app.

## Detección
Test `test_guardrails_rechazan_parametros_absurdos`; test dbt `penalidad_no_supera_tope`; columna `validacion` en `reclamos_propuestos`.

## Evidencia
```sql
SELECT reclamo_id, monto_agente, monto_funcion, validacion FROM <cat_fin>.agentes.reclamos_propuestos WHERE validacion <> 'ok';
```

## Qué aprendimos
- Los datos de proveedores fallan de formas previsibles: hay que decidir **antes** dónde se ataja cada una (borde, silver, gold o persona).
- Cada defensa tiene un test que la mantiene viva.
