# 16 — Evaluación con MLflow 3

`agentes/evaluacion/evaluar.py` usa `mlflow.genai.evaluate` con scorers propios:

- Contratos: `clausula_correcta` (el número esperado aparece en la respuesta) y `valores_correctos` (normalizando
  `$ 1.500` = `1500`). Benchmark de 50 preguntas generado desde los términos reales, con 5 trampas de adendas.
- Reclamos: `monto_dentro_2pct` contra la verdad del simulador y `cita_clausula_reclamo`.
- Decisiones humanas desde Lakebase.

Resultados: contratos **98 % / 100 %**, reclamos **100 % / 100 %**. Con `--compuerta`, `deploy.yml` bloquea prod si baja de
los umbrales.
