-- Controles de calidad y SLOs (job rutas_calidad, después de cada corrida). Resultado en ops.controles: lo lee el
-- tablero de SLOs y Genie de operaciones ("¿qué falló hoy?").
CREATE TABLE IF NOT EXISTS ${cat_operaciones}.ops.controles (
  ts TIMESTAMP, control STRING, objeto STRING, valor DOUBLE, umbral DOUBLE, estado STRING, detalle STRING);

INSERT INTO ${cat_operaciones}.ops.controles
SELECT current_timestamp(), 'frescura_horas', 'silver.intentos',
       (unix_timestamp(current_timestamp()) - unix_timestamp(max(_ingestado))) / 3600, 30,
       CASE WHEN (unix_timestamp(current_timestamp()) - unix_timestamp(max(_ingestado))) / 3600 <= 30 THEN 'OK' ELSE 'FAIL' END,
       'horas desde el último archivo de portales'
FROM ${cat_operaciones}.silver.intentos
UNION ALL
SELECT current_timestamp(), 'facturas_conciliadas_pct', 'gold.conciliacion_facturas',
       100.0 * count_if(neto_esperado IS NOT NULL) / count(*), 95,
       CASE WHEN 100.0 * count_if(neto_esperado IS NOT NULL) / count(*) >= 95 THEN 'OK' ELSE 'FAIL' END,
       'facturas leídas del PDF y cruzadas contra entregas sin intervención manual'
FROM ${cat_finanzas}.gold.conciliacion_facturas
UNION ALL
SELECT current_timestamp(), 'gps_latencia_p95_s', 'silver.gps_eventos_unicos',
       percentile(demora_recepcion_s, 0.95), 600,
       CASE WHEN percentile(demora_recepcion_s, 0.95) <= 600 THEN 'OK' ELSE 'WARN' END,
       'segundos entre el evento en el celular y su recepción (p95)'
FROM ${cat_operaciones}.silver.gps_eventos_unicos
UNION ALL
SELECT current_timestamp(), 'entregas_sin_transportista_en_maestro', 'gold.fct_entregas',
       count_if(t.transportista IS NULL), 0, CASE WHEN count_if(t.transportista IS NULL) = 0 THEN 'OK' ELSE 'FAIL' END,
       'incidente 8: transportista que entrega sin contrato cargado'
FROM ${cat_operaciones}.gold.fct_entregas e LEFT JOIN ${cat_finanzas}.gold.dim_transportista t USING (transportista)
UNION ALL
SELECT current_timestamp(), 'ordenes_despachadas_sin_estado', 'silver.despachos',
       count_if(i.guia IS NULL), 0, CASE WHEN 100.0 * count_if(i.guia IS NULL) / count(*) < 1 THEN 'OK' ELSE 'WARN' END,
       'despachos sin ningún estado reportado por el transportista'
FROM ${cat_operaciones}.silver.despachos d JOIN ${cat_operaciones}.silver.ordenes o USING (orden_id)
LEFT JOIN (SELECT DISTINCT guia FROM ${cat_operaciones}.silver.intentos) i ON i.guia = o.guia;
