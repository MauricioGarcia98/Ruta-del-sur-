-- =====================================================================================================================
-- Funciones de Unity Catalog (herramientas del agente) y Metric Views (definición única de costo y SLA).
-- Lo ejecuta el job rutas_bootstrap con src/jobs/run_sql.py (reemplaza ${cat_*}).
-- =====================================================================================================================

-- Cálculo determinístico de una penalidad: MISMA lógica que src/rutas_del_sur/penalidades.py
-- (tests/test_funcion_uc.py ejecuta este cuerpo y lo compara con la biblioteca). El agente nunca hace cuentas.
CREATE OR REPLACE FUNCTION ${cat_finanzas}.gold.calcular_penalidad(
  tipo STRING COMMENT 'porcentaje | monto_fijo | escalonada',
  valor DOUBLE COMMENT 'porcentaje por envío (ej. 20) o monto fijo en ARS (ej. 1800); NULL para escalonada',
  tolerancia_pct DOUBLE, tope_pct_factura DOUBLE, ajusta_ipc BOOLEAN,
  tramos STRING COMMENT 'JSON [{"cumplimiento_menor_a":95,"pct_factura":3},...] para escalonada',
  entregas BIGINT, tarde BIGINT, total_facturado DOUBLE, tarifa_tarde_total DOUBLE, factor_ipc DOUBLE)
RETURNS STRING
LANGUAGE PYTHON
COMMENT 'Penalidad mensual por incumplimiento de SLA según los términos del contrato. Valida unidades (guardrail) y aplica el tope. Devuelve JSON.'
AS $$
import json, math
def r2(x):
    return float(math.floor(x * 100 + 0.5) / 100)
if tipo not in ("porcentaje", "monto_fijo", "escalonada"):
    return json.dumps({"error": "tipo de penalidad desconocido"})
if not (0 < (tope_pct_factura or 0) <= 30):
    return json.dumps({"error": "tope_pct_factura fuera de rango (0-30 %)"})
if tipo == "porcentaje" and not (0 < (valor or 0) <= 100):
    return json.dumps({"error": "porcentaje por entrega fuera de rango (0-100 %): ¿unidades?"})
if tipo == "monto_fijo" and not (100 <= (valor or 0) <= 100000):
    return json.dumps({"error": "monto fijo fuera de rango (100-100.000 ARS): ¿unidades?"})
if not (0 <= (tolerancia_pct or 0) <= 20):
    return json.dumps({"error": "tolerancia fuera de rango (0-20 %)"})
if entregas < 0 or tarde < 0 or tarde > entregas or total_facturado < 0:
    return json.dumps({"error": "conteos o montos inválidos"})
cumpl = 100.0 * (1 - tarde / entregas) if entregas else 100.0
tol = int(entregas * (tolerancia_pct or 0) / 100)
exced = max(0, tarde - tol)
if tipo == "porcentaje":
    media = (tarifa_tarde_total or 0) / tarde if tarde else 0.0
    bruto = exced * media * valor / 100
elif tipo == "monto_fijo":
    bruto = exced * valor * ((factor_ipc or 1.0) if ajusta_ipc else 1.0)
else:
    pct = 0.0
    for t in sorted(json.loads(tramos or "[]"), key=lambda x: x["cumplimiento_menor_a"]):
        if cumpl < t["cumplimiento_menor_a"]:
            pct = float(t["pct_factura"])
            break
    bruto, exced, tol = total_facturado * pct / 100, tarde, 0
tope = total_facturado * tope_pct_factura / 100
return json.dumps({"tipo": tipo, "entregas": entregas, "tarde": tarde, "cumplimiento_pct": round(cumpl, 2),
                   "tolerancia_entregas": tol, "excedentes": exced, "monto_bruto": r2(bruto), "tope": r2(tope),
                   "monto": r2(min(bruto, tope)), "tope_aplicado": bruto > tope})
$$;

-- Herramienta del agente: la penalidad ya calculada para un transportista y mes, con la cláusula vigente.
CREATE OR REPLACE FUNCTION ${cat_finanzas}.gold.penalidad_transportista(p_transportista STRING, p_mes STRING)
RETURNS TABLE (transportista STRING, mes STRING, tipo STRING, entregas BIGINT, tarde_computables BIGINT,
               excluidas_fuerza_mayor BIGINT, cumplimiento_pct DOUBLE, excedentes BIGINT, monto DECIMAL(18,2),
               tope DECIMAL(18,2), tope_aplicado BOOLEAN, clausula STRING, documento STRING)
COMMENT 'Penalidad por SLA de un transportista (código de 2 letras, ej. TN) en un mes (aaaa-mm), según el contrato vigente.'
RETURN SELECT transportista, mes, tipo, entregas, tarde_computables, excluidas_fuerza_mayor, cumplimiento_pct, excedentes,
              monto, tope, tope_aplicado, clausula, documento
       FROM ${cat_finanzas}.gold.penalidades_mensuales
       WHERE transportista = upper(p_transportista) AND mes = p_mes;

-- Herramienta del agente: evidencia (guías tarde) para adjuntar al reclamo.
CREATE OR REPLACE FUNCTION ${cat_finanzas}.gold.evidencia_entregas_tarde(p_transportista STRING, p_mes STRING)
RETURNS TABLE (guia STRING, ciudad STRING, despachada_utc TIMESTAMP, primer_intento_valido_utc TIMESTAMP,
               horas_sla DOUBLE, sla_h INT, ausentes_sin_visita BIGINT)
COMMENT 'Hasta 50 guías entregadas fuera de SLA (las más demoradas) como evidencia para un reclamo.'
RETURN SELECT guia, ciudad, despachada_utc, primer_intento_valido_utc, round(horas_sla, 1), sla_h, ausentes_sin_visita
       FROM ${cat_operaciones}.gold.fct_entregas
       WHERE transportista = upper(p_transportista) AND mes_servicio = p_mes AND tarde_sla
       ORDER BY horas_sla DESC LIMIT 50;

-- Metric View de SLA: la definición oficial de "tarde" que usan el dashboard, Genie y el agente.
CREATE OR REPLACE VIEW ${cat_operaciones}.gold.mv_sla
WITH METRICS
LANGUAGE YAML
AS $$
  version: 1.1
  source: ${cat_operaciones}.gold.fct_entregas
  comment: "Cumplimiento de entregas: contra el SLA de cada contrato (transportista) y contra la promesa comercial (cliente). Horas hábiles."
  dimensions:
    - name: Mes
      expr: mes_servicio
      comment: "Mes del despacho (aaaa-mm)"
    - name: Transportista
      expr: transportista
    - name: Ciudad
      expr: ciudad
    - name: Zona
      expr: zona_id
    - name: Causa de la demora
      expr: causa_demora
      synonyms: ["culpa", "responsable", "motivo de la demora"]
    - name: Depósito
      expr: deposito
    - name: Turno de despacho
      expr: turno
  measures:
    - name: Entregas
      expr: COUNT(1)
    - name: Entregas tarde (cliente)
      expr: COUNT_IF(tarde_cliente)
    - name: Porcentaje tarde
      expr: MEASURE(`Entregas tarde (cliente)`) / MEASURE(`Entregas`)
      comment: "Métrica oficial del directorio: entregas fuera de la promesa comercial / entregas"
      synonyms: ["% tarde", "entregas tarde", "porcentaje de entregas tarde"]
    - name: Entregas fuera de SLA
      expr: COUNT_IF(tarde_sla)
    - name: Porcentaje fuera de SLA
      expr: MEASURE(`Entregas fuera de SLA`) / MEASURE(`Entregas`)
      comment: "Responsabilidad del transportista: despacho → primer intento válido > SLA del contrato"
    - name: Ausentes sin visita GPS
      expr: SUM(ausentes_sin_visita)
    - name: Horas promedio en depósito
      expr: AVG(horas_deposito)
    - name: Horas promedio del transportista
      expr: AVG(horas_sla)
$$;

-- Metric View de costo: costo por entrega facturado vs. el que correspondía (sobrecosto explicado).
CREATE OR REPLACE VIEW ${cat_finanzas}.gold.mv_costo
WITH METRICS
LANGUAGE YAML
AS $$
  version: 1.1
  source: ${cat_finanzas}.gold.conciliacion_facturas
  comment: "Costo de transporte por entrega: lo facturado (leído de las facturas PDF) contra lo que correspondía según contrato."
  dimensions:
    - name: Mes
      expr: mes_servicio
    - name: Transportista
      expr: transportista
    - name: Estado de conciliación
      expr: estado
  measures:
    - name: Facturado neto
      expr: SUM(neto_facturado)
    - name: Esperado neto
      expr: SUM(neto_esperado)
    - name: Entregas
      expr: SUM(entregas_reales)
    - name: Costo por entrega
      expr: MEASURE(`Facturado neto`) / MEASURE(`Entregas`)
      comment: "Métrica oficial del directorio"
      synonyms: ["costo unitario", "costo por envío"]
    - name: Costo esperado por entrega
      expr: MEASURE(`Esperado neto`) / MEASURE(`Entregas`)
    - name: Sobrefacturación
      expr: SUM(diferencia)
    - name: Reentregas fantasma
      expr: SUM(reentregas_fantasma)
    - name: Reentregas por ausentes sin visita
      expr: SUM(reentregas_ausente_sin_visita)
    - name: Efecto tarifa
      expr: SUM(efecto_tarifa)
$$;

-- Herramienta del agente: la cláusula VIGENTE de un tema (penalidad, tope, plazo, ajuste, reentrega, lluvia) para un
-- transportista y mes. Lee los contratos y adendas partidos por cláusula (salen de los PDF con ai_parse_document). Si una
-- adenda vigente ese mes sustituye la cláusula, aparece primero (incidente 5: nunca citar una cláusula derogada).
CREATE OR REPLACE FUNCTION ${cat_finanzas}.gold.clausula_vigente(p_transportista STRING, p_mes STRING, p_tema STRING)
RETURNS TABLE (transportista STRING, documento STRING, vigente_desde STRING, clausula STRING, titulo STRING, es_adenda BOOLEAN, texto STRING)
COMMENT 'Cláusulas de contrato/adenda vigentes para un transportista (código de 2 letras), mes (aaaa-mm) y tema (ej. penalidad, tope, plazo, ajuste, reentrega, lluvia). Primero la adenda que la sustituye, si la hay.'
RETURN SELECT transportista, documento, vigencia_desde, clausula, titulo, es_adenda, texto
       FROM ${cat_finanzas}.silver.contratos_clausulas
       WHERE transportista = upper(p_transportista)
         AND vigencia_desde <= concat(p_mes, '-31')
         AND (titulo ILIKE concat('%', p_tema, '%') OR texto ILIKE concat('%', p_tema, '%') OR (es_adenda AND texto ILIKE '%sustituye%'))
       ORDER BY (es_adenda AND texto ILIKE '%sustituye%') DESC, titulo ILIKE concat('%', p_tema, '%') DESC, clausula
       LIMIT 6;
