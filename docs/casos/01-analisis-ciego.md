# Caso 1 — Análisis a ciegas: ¿qué le pasó a Rutas del Sur en 2026?

> Escrito y commiteado **antes** de revelar el escenario sellado
> (`docs/casos/escenario_sellado.json`, SHA-256 `6395f634e365962aed9f9930ee6e58c3b13b7af1336c306f1677ad442b5b6c22`).
> Fuente: solo la plataforma (gold de dbt y Metric Views en el workspace de Databricks, target `demo`, escala 0,03).

## Nota de honestidad (léase primero)

Mientras verificaba que la plataforma calculara bien las penalidades, corrí `scripts/verificar_contra_verdad.py`, que en
ese momento **imprimía detalles de la verdad del simulador**. Esa salida dejó ver que en el escenario había
**sobrefacturación** y un **ajuste por gasoil mal aplicado**. Por eso esas dos causas **no cuentan como hallazgo a
ciegas**: de ellas solo se analizó *quién* y *desde cuándo*. El verificador ya no muestra detalles salvo con `--detalle`
(postmortem del método en este mismo documento, abajo). Las otras cuatro causas del catálogo se analizaron sin
información previa.

## Las tres preguntas del directorio

### 1. "El costo por entrega subió. ¿Por qué?"

| Mes | Facturado por entrega | Lo que correspondía según contrato |
|---|---:|---:|
| ene | $ 5.291 | $ 5.278 |
| abr | $ 6.203 | $ 6.186 |
| jul | $ 6.754 | $ 6.749 |
| oct | $ 7.096 | $ 7.051 |

Suba de **34 % entre enero y octubre**. Descomposición del costo que correspondía (índice a mezcla constante de enero,
`fct_costo_entrega`):

- **Precio: +24,8 %.** Las cláusulas de ajuste aplican el IPC real del INDEC y (en las fórmulas polinómicas) el gasoil.
  Es la mayor parte y es **contractual**: no se puede reclamar.
- **Mezcla de zonas: +7,1 %.** En **abril** la participación de la zona C (periferia, tarifa más cara) salta de ~20 % a
  ~35 % **en las cuatro ciudades a la vez** y queda ahí. Es un cambio de demanda, no de precio: no es culpa de los
  transportistas. Al ser simultáneo en todas las ciudades, apunta a una decisión comercial o de canal, no a un evento local.
- **Sobrefacturación: +0,7 % en sep-oct** (ver pregunta 3): la brecha facturado vs. contrato pasa de ~$10 a ~$45 por entrega.

### 2. "Las entregas tarde subieron. ¿De quién es la culpa?"

% tarde (promesa al cliente, horas hábiles, Metric View `mv_sla`): 4,1 % en enero, 5–7 % el resto del año, picos en
**mayo (7,4 %, Hot Sale)** y **noviembre (9,9 %, CyberMonday + Black Friday; mes incompleto)**. No hay una tendencia
sostenida de 8 % → 14 %: hay **picos de volumen** que saturan la capacidad de los transportistas (el crecimiento del
volumen ~2 %/mes es mayor que el de la capacidad).

Por causa (`fct_entregas.causa_demora`): la mayor parte es **transportista** (despacho → primer intento válido fuera del
SLA), que explota en los picos. Además:

- **Depósito de Rosario: desde junio despacha tarde.** La ola de las 23 h (turno noche) pasa de ~35 % de los despachos
  a **0 %** y las horas compra → despacho suben de **8,0 a 13,7 h**. Los otros depósitos no cambian. Lectura: se
  perdió el turno noche (personal). Impacto en el cliente moderado porque la promesa en Rosario es 72 h.
- **Comercial no cambió la promesa**: AMBA 48 h y el interior 72 h todo el año (Córdoba incluida).
- Lluvia: aparece en los días de tormentas reales (Open-Meteo), sin tendencia.

### 3. "¿Cuánto le podemos reclamar a cada transportista?"

`finanzas.gold.penalidades_mensuales` (contrato vigente con adendas, tope contractual, exclusiones por lluvia) — el
agente de reclamos usa exactamente esa función. Además de las penalidades por SLA, la conciliación de facturas PDF
(leídas con `ai_parse_document` + `ai_extract`) encontró:

- **Transportes Norte (TN) sobrefactura desde septiembre**: ~$646 mil en septiembre y ~$611 mil en octubre de
  reentregas facturadas para guías que tuvieron **un solo intento** (no hubo reentrega). Es reclamable aparte de la
  penalidad por SLA.
- **Expreso Pampa (EP) aplica mal la cláusula de ajuste desde mayo**: el efecto tarifa es sistemático (−$135 a −$214 mil
  por mes). El signo es **negativo**: con los índices reales, ajustar el componente de combustible por IPC (en vez de
  por gasoil) les da una tarifa **menor** a la del contrato. No es plata a reclamar sino un error a corregir (y una
  exposición: si EP lo detecta, puede reclamar la diferencia).
- **Logística Andina, agosto (+$68 mil)**: un solo mes, contrato ajustado solo por IPC trimestral. **Probable error de
  lectura del PDF** (la extracción de subtotales acierta el 98,8 %): a verificar a mano antes de reclamar.

## Veredicto sobre el catálogo de causas

| Causa posible | ¿Está? | Desde | Evidencia |
|---|---|---|---|
| Sobrefacturación de reentregas | **Sí** (no ciego) | sep-2026 | TN: reentregas facturadas sin intento extra |
| Promesa 72 h → 48 h en Córdoba | **No** | — | promesa de Córdoba = 72 h todos los meses |
| Depósito de Rosario despacha tarde | **Sí** | jun-2026 | ola 23 h desaparece; 8,0 → 13,7 h en depósito |
| Reemplazo de choferes (ausentes falsos) | **No** | — | ningún chofer con alta nueva; ausentes sin visita GPS sin salto sostenido |
| Mezcla de zonas | **Sí** | abr-2026 | zona C 20 % → 35 % en las 4 ciudades; +7,1 % de costo |
| Ajuste por gasoil mal aplicado | **Sí** (no ciego) | may-2026 | EP: efecto tarifa sistemático negativo |

Cuatro causas presentes (el máximo que permite el sorteo), dos ausentes.

## Postmortem del método

- **Qué pasó:** el script de verificación contra la verdad imprimía montos de sobrefacturación y de ajuste mal aplicado.
- **Por qué importa:** cualquier vistazo a la verdad antes de concluir contamina el análisis ciego.
- **Cambio:** `verificar_contra_verdad.py` ahora solo imprime ✔/✘ por criterio; los detalles requieren `--detalle`,
  que se usa en la CI (escenario `historia`, no ciego) y después de revelar.
