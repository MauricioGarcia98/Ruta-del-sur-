# 01 — La biblioteca de negocio: las reglas que no pueden fallar

Antes de cualquier pipeline, escribí las reglas como funciones puras y testeadas en `src/rutas_del_sur/`. La plataforma
entera (simulador, dbt, la función de Unity Catalog, el agente) va a depender de que estas reglas sean **una sola**.

## Montos en formato argentino (`montos.py`)

Las facturas dicen `$ 1.234.567,89`, algunos Excel `1,234,567.89`, y las notas de crédito `(1.234,50)`.
`parse_monto` decide cuál es el separador decimal por la posición del último separador y por la cantidad de dígitos.

**Error real que encontró un test:** `"$ -45,50"` (el signo después del `$`) se leía como positivo. La regla del
negativo pasó de "empieza con `-`" a "hay un `-` antes del primer dígito" (`tests/test_montos.py`).

## Horas hábiles (`tiempo.py`)

Los contratos miden el SLA "sin computar domingos ni feriados nacionales". La primera versión del simulador contaba
horas corridas y daba un 33 % de entregas tarde: absurdo. `horas_habiles` descuenta 24 h por cada día no hábil
estrictamente entre las dos fechas. dbt implementa lo mismo con un acumulado de calendario (capítulo 11).

## Contratos y adendas (`contratos.py`)

`vigente(contrato, fecha)` devuelve los términos de penalidad vigentes: la última adenda con vigencia ≤ fecha gana. Este
detalle es el incidente 5: citar la cláusula derogada.

## Penalidades con guardrails (`penalidades.py`)

```python
calcular(pen, entregas=1000, tarde=80, total_facturado=5_000_000, tarifa_tarde_total=400_000)
```

Tres tipos (porcentaje de la tarifa, monto fijo con o sin IPC, escalonada por cumplimiento), tolerancia, tope sobre la
factura. Y validación de rangos: un porcentaje de 200 o un monto fijo de 18 pesos son **errores de unidades**, no
penalidades (`ParametrosInvalidos`). Así se ataja el incidente 6 aunque el agente se equivoque.

```bash
pytest -q tests/test_penalidades.py tests/test_montos.py
```
