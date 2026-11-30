# 04 — El escenario sellado: cómo probar que el análisis no está arreglado

`simulador/escenario.py` sortea 2 a 4 causas de un catálogo de 6 (sobrefacturación, promesa 48 h en Córdoba, depósito
de Rosario, reemplazo de choferes, mezcla de zonas, ajuste por gasoil mal aplicado), con fechas y fuerzas al azar.

```bash
python -m simulador.escenario sortear     # publica solo el SHA-256 en docs/casos/escenario_sellado.json
python -m simulador.escenario revelar     # recalcula el hash y muestra las causas (recién después del análisis)
```

La lluvia y la inflación **no** se sortean: son datos reales y siempre están, para que el análisis tenga que separarlas.

**Lección real de este proyecto:** al verificar la plataforma contra la verdad, el script imprimía detalles que revelaron
dos causas antes del análisis. Se documentó en el caso y el script pasó a mostrar solo ✔/✘ salvo con `--detalle`.
