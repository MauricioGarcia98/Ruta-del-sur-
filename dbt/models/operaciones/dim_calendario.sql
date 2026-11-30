-- Calendario hábil: domingos y feriados nacionales no cuentan para el SLA ni para la promesa (cláusulas de cada contrato).
with dias as ({{ serie_fechas('2025-11-01', '2027-02-28') }}),
fer as (select distinct cast(fecha as date) as fecha, max(nombre) as feriado from {{ source('operaciones_bronze', 'feriados') }} group by 1)
select d.fecha,
       {{ dia_semana_iso('d.fecha') }} as dia_semana,
       f.feriado,
       ({{ dia_semana_iso('d.fecha') }} <> 7 and f.fecha is null) as es_habil,
       sum(case when {{ dia_semana_iso('d.fecha') }} = 7 or f.fecha is not null then 1 else 0 end)
         over (order by d.fecha rows between unbounded preceding and current row) as no_habiles_acum,
       {{ mes('d.fecha') }} as mes
from dias d left join fer f on f.fecha = d.fecha
