# Postmortem 05 — El asistente cita una cláusula derogada por una adenda

**Severidad:** alta (reclamo con monto o base equivocados) · **Estado:** resuelto · **Runbook:** [agente-cita-mal](../runbooks/agente-cita-mal.md)

## Cómo se provoca
Preguntas trampa en `simulador/caos/inc05_clausula_derogada.py` y en el benchmark de 50 preguntas.

## Causa raíz
El texto original de la cláusula 9.2 de Transportes Norte (20 %, tolerancia 5 %) sigue en el contrato; la Adenda N° 1 la sustituye desde el 1-jul-2026 (25 %, tolerancia 4 %). Un buscador semántico devuelve las dos; sin regla de vigencia, el modelo elige cualquiera.

## Solución
Contratos partidos por cláusula con `vigencia_desde` y `es_adenda`; la función `clausula_vigente(transportista, mes, tema)` devuelve primero la adenda vigente ese mes. Los términos validados (`contrato_terminos`) tienen versiones por fecha y dbt elige la vigente.

## Detección
Benchmark MLflow: 98 % de cláusula correcta, 100 % de valores (incluidas las 5 trampas).

## Evidencia
```sql
SELECT * FROM <cat_fin>.gold.clausula_vigente('TN', '2026-08', 'penalidad');
```

## Qué aprendimos
- Los datos de proveedores fallan de formas previsibles: hay que decidir **antes** dónde se ataja cada una (borde, silver, gold o persona).
- Cada defensa tiene un test que la mantiene viva.
