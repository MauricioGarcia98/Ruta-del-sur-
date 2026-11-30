# Caso 2 — Revelación del escenario y calificación del análisis

```text
python -m simulador.escenario revelar
hash publicado:   6395f634e365962aed9f9930ee6e58c3b13b7af1336c306f1677ad442b5b6c22
hash del secreto: 6395f634e365962aed9f9930ee6e58c3b13b7af1336c306f1677ad442b5b6c22   ✔ coincide
  2026-04-01  mezcla_zonas             {'mult_zona_c': 2.19}
  2026-05-01  ajuste_gasoil_mal        {'transportista': 'EP'}
  2026-06-01  despacho_tarde_rosario   {'demora_extra_h': 6, 'prob_atraso': 0.42}
  2026-09-01  sobrefacturacion         {'transportista': 'TN', 'tasa': 0.074}
```

El análisis ([caso 1](01-analisis-ciego.md)) se commiteó antes de revelar (commit `88b150a`).

| Causa | Real | Análisis | Calificación |
|---|---|---|---|
| Mezcla de zonas | abr-2026, zona C ×2,19 | abr-2026, zona C 20 % → 35 %, +7,1 % de costo | ✔ ciego |
| Depósito de Rosario | jun-2026, +6 h al 42 % de los despachos | jun-2026, sin turno noche, 8,0 → 13,7 h | ✔ ciego |
| Sobrefacturación | TN, sep-2026, 7,4 % de las entregas | TN, sep-2026, ~$630 mil/mes | ✔ quién y cuándo (la existencia se filtró) |
| Ajuste por gasoil mal aplicado | EP, may-2026 | EP, may-2026, efecto negativo | ✔ quién y cuándo (la existencia se filtró) |
| Promesa 48 h en Córdoba | no estaba | descartada | ✔ |
| Reemplazo de choferes | no estaba | descartada | ✔ |

**Lo que salió mal o quedó a medias**

- **Filtración de la verdad** (ver nota de honestidad del caso 1): dos de las cuatro causas presentes no se pueden contar
  como hallazgo a ciegas. El postmortem cambió la herramienta para que no vuelva a pasar.
- **Falso positivo a medias — Logística Andina, agosto:** el "efecto tarifa" de +$68 mil era un error de lectura del
  PDF (la IA leyó 1.644 entregas donde la factura decía 1.640). El análisis lo había marcado como "probable error de
  lectura, verificar a mano", lo que es correcto como proceso, pero muestra el límite de la extracción: 98,8 % de
  aciertos en cantidades y subtotales. El neto, que es lo que decide el veredicto de conciliación, se leyó bien en el 100 %.
- **La narrativa del directorio no se confirmó:** el plan hablaba de un 22 % de suba en seis meses y de pasar de 8 % a
  14 % de entregas tarde. Con este escenario, el costo subió 34 % entre enero y octubre (sobre todo inflación contractual)
  y el % tarde no tiene tendencia, sino picos en Hot Sale y CyberMonday. El análisis lo dice así en lugar de forzar la
  historia.

## Verificación de la plataforma contra la verdad (después de revelar)

`python scripts/verificar_contra_verdad.py --databricks demo --detalle`

- Penalidades por SLA: error total **0,09 %** sobre 80 transportista-mes, **ningún mes con error mayor al 2 %**.
- Sobrefacturación detectada: **100 %** ($1.257.460 de $1.257.460).
- Conciliación: veredicto correcto (con o sin diferencias) en **100 %** de las 80 facturas.
- % fuera de SLA por transportista y mes: diferencia media de **0,01 puntos** con la realidad.
