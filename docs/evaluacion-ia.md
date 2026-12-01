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

1.777 reclamos (WhatsApp, mail, audios transcriptos, sarcasmo, varios temas por mensaje) contra las etiquetas del simulador:

| Métrica | Resultado | Umbral |
|---|---:|---:|
| Motivo principal (`ai_classify` multietiqueta) | **89 %** | 75 % |
| Motivo dentro de los motivos del mensaje | 95 % | — |
| Guía mencionada (regex, no IA) | 64 % → **100 %** | 95 % |
| Reclamos negativos detectados (`ai_analyze_sentiment`) | 97 % | — |

La confusión más frecuente: "otro" y "cobro" clasificados como "demora". Dos errores reales encontrados al medir:
la regex distinguía mayúsculas y los **audios transcriptos llegan en minúsculas**; y el **simulador etiquetaba "menciona la
guía"** en mensajes cuyo texto no la tenía (agregaba la guía mirando todas las plantillas del motivo y no la elegida).
Los dos se corrigieron; la regex se re-aplicó con un `MERGE` sin volver a llamar al modelo.

## 8. Pronóstico de volumen (`ai_forecast`)

Backtest: entrenado con datos hasta el 30-sep, pronóstico de oct-nov (que ya pasaron) por ciudad
(`comercial.gold.pronostico_backtest_metricas`).

| Ciudad | Error semanal (MAPE) | Cobertura del intervalo del 90 % |
|---|---:|---:|
| AMBA | 20,2 % | 68,4 % |
| Córdoba | 20,5 % | 70,2 % |
| Mendoza | 17,1 % | 68,4 % |
| Rosario | 13,1 % | 82,5 % |

Lectura honesta: el error semanal ronda el 17 % y el intervalo es **demasiado angosto** (cubre 68–82 % en vez de 90 %),
porque CyberMonday y Black Friday no están en el período de entrenamiento: el modelo no sabe que vienen. Para dimensionar
transportistas en picos hace falta sumar el calendario de eventos de e-commerce como regresor (o un multiplicador por
evento calibrado con Hot Sale). `pronostico_volumen` (hasta fin de año) queda en Genie con esa advertencia.

## Cómo correr

```bash
python agentes/evaluacion/evaluar.py --target demo            # contratos, reclamos, decisiones humanas → MLflow
python scripts/verificar_contra_verdad.py --databricks demo    # penalidades, conciliación, SLA (✔/✘)
```
