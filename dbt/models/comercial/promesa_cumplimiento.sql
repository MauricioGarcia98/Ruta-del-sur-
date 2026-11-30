-- ¿Comercial promete plazos que la operación no puede cumplir? Cumplimiento de la promesa por ciudad, mes y promesa.
select ciudad, mes_servicio, promesa_h, count(*) as entregas,
       round(100.0 * avg(case when tarde_cliente then 1.0 else 0.0 end), 2) as tarde_cliente_pct,
       round(avg(horas_deposito), 2) as horas_deposito_prom, round(avg(horas_sla), 2) as horas_transportista_prom,
       sum(case when causa_demora = 'promesa_comercial' then 1 else 0 end) as tarde_por_promesa,
       sum(case when causa_demora = 'deposito' then 1 else 0 end) as tarde_por_deposito,
       sum(case when causa_demora = 'transportista' then 1 else 0 end) as tarde_por_transportista,
       sum(case when causa_demora = 'clima' then 1 else 0 end) as tarde_por_clima
from {{ ref('fct_entregas') }}
group by ciudad, mes_servicio, promesa_h
