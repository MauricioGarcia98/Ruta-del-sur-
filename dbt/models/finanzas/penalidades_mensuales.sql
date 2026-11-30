-- Penalidad que corresponde por incumplimiento de SLA, transportista × mes, según la versión VIGENTE del contrato
-- (adendas incluidas). Misma lógica que rutas_del_sur.penalidades.calcular (y la función de UC que usa el agente);
-- tests/test_dbt_penalidades.py verifica que den igual.
{{ config(contract={'enforced': true}) }}
with e as (select * from {{ ref('fct_entregas') }}),
c as (select * from {{ ref('fct_costo_entrega') }}),
v as (  -- versión vigente al primer día del mes
  select t.*, m.mes_servicio,
         row_number() over (partition by t.transportista, m.mes_servicio order by t.vigencia_desde desc) as rn
  from {{ ref('contrato_terminos') }} t
  join (select distinct transportista, mes_servicio from e) m
    on m.transportista = t.transportista and t.vigencia_desde <= cast(m.mes_servicio || '-01' as date)),
vig as (select * from v where rn = 1),
neto as (select transportista, mes_servicio, sum(costo_correcto) as neto_correcto, max(factor_ipc) as factor_ipc from c group by 1, 2),
base as (
  select e.transportista, e.mes_servicio,
         count(*) as entregas_mes,
         sum(case when vig.fuerza_mayor_lluvia_mm is not null and coalesce(e.lluvia_vencimiento_mm, 0) >= vig.fuerza_mayor_lluvia_mm then 1 else 0 end) as excluidas_fuerza_mayor,
         sum(case when not (vig.fuerza_mayor_lluvia_mm is not null and coalesce(e.lluvia_vencimiento_mm, 0) >= vig.fuerza_mayor_lluvia_mm) and e.tarde_sla then 1 else 0 end) as tarde,
         sum(case when not (vig.fuerza_mayor_lluvia_mm is not null and coalesce(e.lluvia_vencimiento_mm, 0) >= vig.fuerza_mayor_lluvia_mm) and e.tarde_sla then c.tarifa_correcta else 0 end) as tarifa_tarde_total
  from e join c on c.orden_id = e.orden_id
  join vig on vig.transportista = e.transportista and vig.mes_servicio = e.mes_servicio
  group by 1, 2),
calc as (
  select b.*, vig.tipo, vig.valor, vig.tolerancia_pct, vig.tope_pct_factura, vig.ajusta_ipc, vig.clausula_penalidad,
         vig.clausula_tope, vig.documento, vig.vigencia_desde, n.neto_correcto, n.factor_ipc,
         b.entregas_mes - b.excluidas_fuerza_mayor as entregas,
         floor((b.entregas_mes - b.excluidas_fuerza_mayor) * vig.tolerancia_pct / 100.0) as tolerancia_entregas,
         100.0 * (1 - b.tarde / nullif(b.entregas_mes - b.excluidas_fuerza_mayor, 0)) as cumplimiento_pct
  from base b
  join vig on vig.transportista = b.transportista and vig.mes_servicio = b.mes_servicio
  join neto n on n.transportista = b.transportista and n.mes_servicio = b.mes_servicio),
tramo as (
  select calc.transportista, calc.mes_servicio, min(tr.cumplimiento_menor_a) as umbral
  from calc join {{ ref('contrato_tramos') }} tr on tr.transportista = calc.transportista and tr.vigencia_desde = calc.vigencia_desde
  where calc.cumplimiento_pct < tr.cumplimiento_menor_a group by 1, 2),
bruto as (
  select calc.*,
    case calc.tipo
      when 'porcentaje' then greatest(calc.tarde - calc.tolerancia_entregas, 0) * (calc.tarifa_tarde_total / nullif(calc.tarde, 0)) * calc.valor / 100.0
      when 'monto_fijo' then greatest(calc.tarde - calc.tolerancia_entregas, 0) * calc.valor * case when calc.ajusta_ipc then calc.factor_ipc else 1 end
      else calc.neto_correcto * coalesce(tr2.pct_factura, 0) / 100.0 end as monto_bruto
  from calc
  left join tramo on tramo.transportista = calc.transportista and tramo.mes_servicio = calc.mes_servicio
  left join {{ ref('contrato_tramos') }} tr2 on tr2.transportista = calc.transportista and tr2.vigencia_desde = calc.vigencia_desde
                                            and tr2.cumplimiento_menor_a = tramo.umbral)
select cast(transportista as string) as transportista, cast(mes_servicio as string) as mes,
       cast(tipo as string) as tipo, cast(entregas as bigint) as entregas, cast(tarde as bigint) as tarde_computables,
       cast(excluidas_fuerza_mayor as bigint) as excluidas_fuerza_mayor, cast(round(cumplimiento_pct, 2) as double) as cumplimiento_pct,
       cast(case when tipo = 'escalonada' then 0 else tolerancia_entregas end as bigint) as tolerancia_entregas,
       cast(case when tipo = 'escalonada' then tarde else greatest(tarde - tolerancia_entregas, 0) end as bigint) as excedentes,
       cast(round(coalesce(monto_bruto, 0), 2) as decimal(18,2)) as monto_bruto,
       cast(round(neto_correcto * tope_pct_factura / 100.0, 2) as decimal(18,2)) as tope,
       cast(round(least(coalesce(monto_bruto, 0), neto_correcto * tope_pct_factura / 100.0), 2) as decimal(18,2)) as monto,
       cast(coalesce(monto_bruto, 0) > neto_correcto * tope_pct_factura / 100.0 as boolean) as tope_aplicado,
       cast(round(neto_correcto, 2) as decimal(18,2)) as neto_correcto,
       cast(clausula_penalidad as string) as clausula, cast(clausula_tope as string) as clausula_tope,
       cast(documento as string) as documento
from bruto
