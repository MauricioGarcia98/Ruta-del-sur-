# 14 — Agentes: Genie con funciones, el monto no lo calcula el modelo

## El plan original y lo que pasó

El plan era Knowledge Assistant (contratos) + Supervisor Agent (reclamos). Al desplegar, Databricks respondió que ambos son
**legacy** y no se pueden crear. El plan B ya estaba previsto: `agentes/desplegar.py` intenta los originales y cae a
**Genie Agents** (ADR-014).

## Las tres piezas

| Genie Agent | Datos | Funciones de UC |
|---|---|---|
| Operaciones | Metric Views, gold | — |
| Contratos | `contratos_clausulas` | `clausula_vigente(transportista, mes, tema)` |
| Reclamos | penalidades, SLA, cláusulas | `penalidad_transportista`, `evidencia_entregas_tarde`, `clausula_vigente` |

Se consultan en **modo agente** (`/api/2.0/genie/agents/{id}/responses`, Server-Sent Events) porque un reclamo requiere
varios pasos. El campo `sql_functions` del espacio no estaba documentado: se descubrió probando contra la API.

## Propuesta con guardrail

```bash
python agentes/reclamos/proponer.py --target demo --mes 2026-10
```

Cada borrador termina en un JSON; el monto se compara con la función y, si difiere, gana la función. En octubre: 7
borradores, todos idénticos a la función, citando las adendas vigentes de TN y CL.
