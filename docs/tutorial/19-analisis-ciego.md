# 19 — Contestar al directorio sin hacer trampa

Con la plataforma armada, el análisis usa solo gold y Metric Views:

- Promesa por ciudad y mes → Córdoba siempre 72 h: **no** cambió la promesa.
- Horas en depósito y % de despachos en la ola de las 23 h → Rosario pierde el turno noche en **junio**.
- Ausentes sin visita GPS y choferes con alta nueva → ningún cambio: **no** hubo reemplazo de choferes.
- % de zona C por ciudad → salta en **abril** en las 4 ciudades: **mezcla de zonas** (+7,1 % de costo).
- Reentregas sin intento extra → **TN desde septiembre**. Efecto tarifa → **EP desde mayo** (signo negativo).

Se commitea ([caso 1](../casos/01-analisis-ciego.md)) y recién ahí se revela ([caso 2](../casos/02-revelacion.md)):
4/4 con mes y transportista, 2/2 ausentes descartadas, un falso positivo marcado como "verificar a mano" que resultó ser
un error de lectura del PDF.
