-- =====================================================================================================================
-- Pronóstico de volumen por ciudad con ai_forecast (para dimensionar transportistas en los picos) y su BACKTEST:
-- se entrena con datos hasta el 30-sep y se pronostica oct-nov, que ya pasaron, para medir el error antes de confiar.
-- =====================================================================================================================

-- @opcional: ai_forecast está en preview y puede venir deshabilitado en el workspace (Azure dev); no frena el bootstrap
CREATE OR REPLACE TABLE ${cat_comercial}.gold.pronostico_backtest
COMMENT 'Backtest de ai_forecast: entrenado hasta 2026-09-30, pronóstico vs. real de oct-nov por ciudad y día'
AS WITH obs AS (
  SELECT ciudad, fecha_despacho AS fecha, count(*) AS entregas FROM ${cat_operaciones}.gold.fct_entregas GROUP BY ALL),
f AS (
  SELECT * FROM ai_forecast(
    observed => TABLE(SELECT * FROM obs WHERE fecha <= '2026-09-30'), horizon => '2026-11-27',
    time_col => 'fecha', value_col => 'entregas', group_col => 'ciudad', prediction_interval_width => 0.9))
SELECT f.ciudad, f.fecha, round(f.entregas_forecast, 1) AS pronostico, round(f.entregas_lower, 1) AS inferior,
       round(f.entregas_upper, 1) AS superior, coalesce(o.entregas, 0) AS real
FROM f LEFT JOIN obs o ON o.ciudad = f.ciudad AND o.fecha = f.fecha;

-- @opcional: ai_forecast está en preview y puede venir deshabilitado en el workspace (Azure dev); no frena el bootstrap
CREATE OR REPLACE VIEW ${cat_comercial}.gold.pronostico_backtest_metricas
COMMENT 'Error del pronóstico por ciudad: MAPE semanal y cobertura del intervalo del 90 %'
AS WITH s AS (
  SELECT ciudad, date_trunc('week', fecha) AS semana, sum(pronostico) AS pronostico, sum(real) AS real
  FROM ${cat_comercial}.gold.pronostico_backtest GROUP BY ALL),
m AS (SELECT ciudad, round(100 * avg(abs(pronostico - real) / nullif(real, 0)), 1) AS mape_semanal_pct FROM s GROUP BY ciudad),
c AS (SELECT ciudad, round(100 * avg(CASE WHEN real BETWEEN inferior AND superior THEN 1 ELSE 0 END), 1) AS cobertura_intervalo_pct
      FROM ${cat_comercial}.gold.pronostico_backtest GROUP BY ciudad)
SELECT m.ciudad, m.mape_semanal_pct, c.cobertura_intervalo_pct FROM m JOIN c USING (ciudad);

-- @opcional: ai_forecast está en preview y puede venir deshabilitado en el workspace (Azure dev); no frena el bootstrap
CREATE OR REPLACE TABLE ${cat_comercial}.gold.pronostico_volumen
COMMENT 'Pronóstico diario de entregas por ciudad hasta fin de año (ai_forecast con todo el histórico)'
AS SELECT ciudad, fecha, round(entregas_forecast, 1) AS pronostico, round(entregas_lower, 1) AS inferior,
          round(entregas_upper, 1) AS superior
FROM ai_forecast(
  observed => TABLE(SELECT ciudad, fecha_despacho AS fecha, count(*) AS entregas FROM ${cat_operaciones}.gold.fct_entregas
                    WHERE fecha_despacho <= '2026-11-27' GROUP BY ALL),
  horizon => '2026-12-31', time_col => 'fecha', value_col => 'entregas', group_col => 'ciudad', prediction_interval_width => 0.9);
