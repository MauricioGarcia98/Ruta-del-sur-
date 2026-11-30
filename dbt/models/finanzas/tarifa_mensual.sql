-- Tarifa que CORRESPONDE cobrar cada mes según la cláusula de ajuste de cada contrato:
--   ipc         Tarifa base × IPC(ref) / IPC(base)
--   polinomica  Tarifa base × ((1 − w) × IPC(ref)/IPC(base) + w × Gasoil(ref)/Gasoil(base))   ← el gasoil NO se ajusta por IPC
-- ref = mes anterior al de servicio (trimestral: mes anterior al inicio del trimestre), nunca antes del mes base.
with meses as (select distinct cast(mes_servicio || '-01' as date) as mes_fecha, ciudad, transportista from {{ ref('fct_entregas') }}),
aj as (select *, cast(base || '-01' as date) as base_fecha from {{ ref('contrato_ajuste') }}),
m as (
  select me.mes_fecha, me.ciudad, me.transportista, aj.tipo, aj.peso_gasoil, aj.base_fecha, z.provincia,
         greatest(aj.base_fecha, case when aj.frecuencia = 'trimestral'
                                      then {{ dbt.dateadd('month', -1, "date_trunc('quarter', me.mes_fecha)") }}
                                      else {{ dbt.dateadd('month', -1, 'me.mes_fecha') }} end) as ref_fecha
  from meses me join aj on aj.transportista = me.transportista
  join (select distinct ciudad, provincia from {{ ref('dim_zona') }}) z on z.ciudad = me.ciudad
),
f as (
  select m.*,
         ipc_r.valor / ipc_b.valor as f_ipc,
         gas_r.valor / gas_b.valor as f_gasoil
  from m
  join {{ ref('indices_mensuales') }} ipc_r on ipc_r.serie = 'ipc_nivel' and ipc_r.mes_fecha = cast(m.ref_fecha as date)
  join {{ ref('indices_mensuales') }} ipc_b on ipc_b.serie = 'ipc_nivel' and ipc_b.mes_fecha = m.base_fecha
  left join {{ ref('indices_mensuales') }} gas_r on gas_r.serie = 'gasoil' and gas_r.provincia = m.provincia and gas_r.mes_fecha = cast(m.ref_fecha as date)
  left join {{ ref('indices_mensuales') }} gas_b on gas_b.serie = 'gasoil' and gas_b.provincia = m.provincia and gas_b.mes_fecha = m.base_fecha
)
select f.transportista, f.ciudad, {{ mes('f.mes_fecha') }} as mes_servicio, t.tier, t.banda_peso, t.tarifa_base,
       case when f.tipo = 'ipc' then f.f_ipc else (1 - f.peso_gasoil) * f.f_ipc + f.peso_gasoil * f.f_gasoil end as factor_ajuste,
       round(t.tarifa_base * case when f.tipo = 'ipc' then f.f_ipc else (1 - f.peso_gasoil) * f.f_ipc + f.peso_gasoil * f.f_gasoil end, 2) as tarifa_correcta,
       f.f_ipc as factor_ipc
from f join {{ ref('tarifas_base') }} t on t.transportista = f.transportista
