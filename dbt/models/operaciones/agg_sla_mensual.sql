-- Cumplimiento mensual por transportista y ciudad: la base del dashboard, de la Metric View y del agente de reclamos.
select transportista, ciudad, mes_servicio,
       count(*) as entregas,
       sum(case when tarde_sla then 1 else 0 end) as tarde_sla,
       sum(case when tarde_sla_reportado then 1 else 0 end) as tarde_sla_segun_transportista,
       sum(case when tarde_cliente then 1 else 0 end) as tarde_cliente,
       sum(ausentes_sin_visita) as ausentes_sin_visita,
       round(100.0 * (1 - avg(case when tarde_sla then 1.0 else 0.0 end)), 2) as cumplimiento_sla_pct,
       round(avg(horas_sla), 2) as horas_sla_promedio
from {{ ref('fct_entregas') }}
group by transportista, ciudad, mes_servicio
