# Evaluación de la IA

Regla del proyecto: **ninguna pieza de IA entra sin (a) una métrica de negocio y (b) una evaluación automática**. Todo se
mide contra la verdad del simulador o contra respuestas conocidas, en el workspace real (target `demo`).

## 1. Lectura de facturas PDF (`ai_parse_document` + `ai_extract`)

80 facturas (8 transportistas × 10 meses); las de Flete Cuyo y Envíos Delta llegan **escaneadas** (imagen torcida, ruido,
sello).

| Campo | Exactitud | Notas |
|---|---:|---|
| Número de factura | 100 % | clave del dedupe semántico |
| Neto | 100 % (±$1) | lo que decide el veredicto de conciliación |
| Cantidad de entregas / subtotal | 98,8 % | 1 error: 1.644 leído donde decía 1.640 (escaneada) |
| Líneas del anexo de reentregas | 96,0 % → **99,3 %** | primero en una llamada (se cortaba en facturas largas), después **por página** |
| Montos de esas líneas | 99,3 % | 54 líneas "inventadas": guías mal leídas por OCR |
| Reentregas fantasma (las sorteadas) | **100 %** (355/355) | |

Errores reales del camino: el modelo devolvió `"02/2026"` como fecha de emisión (se pasó a `try_to_date` con varios
formatos); un `aggregate` con acumulador DECIMAL que no coincidía en tipo.

## 2. Conciliación de facturas contra entregas

| Métrica | Resultado |
|---|---:|
| Facturas cruzadas automáticamente | 80/80 |
| Veredicto correcto ("conciliada" / "con diferencias") | **100 %** (12 con diferencias reales, 12 marcadas) |
| Sobrefacturación detectada | **100 %** ($1.257.460) |
| Falsos positivos | 1 (Logística Andina, agosto: efecto tarifa por la lectura 1.644/1.640) |

## 3. Penalidades (dbt + función de UC)

Contra `data/sim/verdad/penalidades.json`: **error total 0,09 %**, ningún transportista-mes con error > 2 % (80 casos).
La equivalencia SQL ↔ Python está probada en la CI (DuckDB, error 0,00 % con el escenario `historia`).

## 4. Asistente de contratos (Genie Agent de contratos)

Benchmark generado desde los términos reales (`agentes/evaluacion/benchmark_contratos.py`): 50 preguntas sobre plazos,
penalidades, topes, ajustes, reentregas, lluvia, número de contrato y **5 trampas de adendas** (incidente 5).
Scorers de MLflow: la respuesta cita el número de cláusula esperado; contiene los valores esperados.

| Métrica | Resultado | Umbral |
|---|---:|---:|
| Cláusula correcta | **98 %** | 80 % |
| Valores correctos | **100 %** | 80 % |

## 5. Agente de reclamos (Genie Agent con funciones de UC)

16 transportista-mes con penalidad (los más recientes), contra la verdad del simulador:

| Métrica | Resultado | Umbral |
|---|---:|---:|
| Monto con error < 2 % | **100 %** | 95 % |
| Cláusula citada correcta (incluida la adenda vigente) | **100 %** | 90 % |

El guardrail (`agentes/reclamos/proponer.py`) compara el monto del borrador con la función: en octubre los 7 borradores
coincidieron exactamente. El incidente 6 (monto ×10 por unidades) lo rechaza la validación de parámetros de la función.

## 6. Decisiones humanas

Las decisiones de la app quedan en `rds_lakebase_<target>.reclamos.decisiones` y la evaluación las lee (% aprobado,
montos ajustados). **Todavía no hay decisiones**: aprobar o rechazar le toca a una persona de Compras en la app; el
proyecto no las simula.

## 7. Clasificación de reclamos de clientes

1.777 reclamos clasificados con `ai_classify` (multietiqueta) y `ai_analyze_sentiment`; la guía mencionada sale por regex
(no hace falta IA para un patrón fijo). Evaluación contra las etiquetas del simulador: pendiente de sumar a
`evaluar.py` como scorer (las etiquetas están en `data/sim/verdad/reclamos_etiquetas.parquet`).

## Cómo correr

```bash
python agentes/evaluacion/evaluar.py --target demo            # contratos, reclamos, decisiones humanas → MLflow
python scripts/verificar_contra_verdad.py --databricks demo    # penalidades, conciliación, SLA (✔/✘)
```
