-- Conciliación de cada factura (leída del PDF con IA) contra las entregas reales.
-- Diferencia total = efecto tarifa (ajuste mal aplicado) + reentregas sin ningún intento extra (fantasma)
--                  + reentregas por "ausentes" sin visita GPS + resto.
{{ config(contract={'enforced': true}) }}
with f as (select * from {{ source('finanzas', 'facturas_extraidas') }}),
l as (select * from {{ source('finanzas', 'facturas_lineas_extraidas') }}),
e as (select * from {{ ref('fct_entregas') }}),
c as (select transportista, mes_servicio, count(*) as entregas, sum(costo_correcto) as neto_esperado,
             sum(tarifa_correcta) as tarifas_esperadas from {{ ref('fct_costo_entrega') }} group by 1, 2),
lin as (
  select l.factura_id, count(*) as reentregas_facturadas, sum(l.monto) as monto_reentregas,
         sum(case when e.intentos_reportados <= 1 then l.monto else 0 end) as monto_reentregas_sin_intento,
         sum(case when e.intentos_reportados > 1 and e.ausentes_sin_visita > 0 then l.monto else 0 end) as monto_reentregas_ausente_sin_visita,
         sum(case when e.guia is null then l.monto else 0 end) as monto_reentregas_guia_desconocida
  from l left join e on e.guia = l.guia
  group by l.factura_id)
select cast(f.factura_id as string) as factura_id, cast(f.transportista as string) as transportista,
       cast(f.cuit as string) as cuit, cast(f.numero as string) as numero, cast(f.mes_servicio as string) as mes_servicio,
       cast(f.neto as decimal(18,2)) as neto_facturado,
       cast(round(c.neto_esperado, 2) as decimal(18,2)) as neto_esperado,
       cast(round(f.neto - c.neto_esperado, 2) as decimal(18,2)) as diferencia,
       cast(round(100.0 * (f.neto - c.neto_esperado) / c.neto_esperado, 3) as double) as diferencia_pct,
       cast(coalesce(f.cantidad_entregas, 0) as bigint) as entregas_facturadas, cast(c.entregas as bigint) as entregas_reales,
       cast(round(coalesce(f.subtotal_entregas, 0) - c.tarifas_esperadas, 2) as decimal(18,2)) as efecto_tarifa,
       cast(coalesce(lin.reentregas_facturadas, 0) as bigint) as reentregas_facturadas,
       cast(round(coalesce(lin.monto_reentregas_sin_intento, 0), 2) as decimal(18,2)) as reentregas_fantasma,
       cast(round(coalesce(lin.monto_reentregas_ausente_sin_visita, 0), 2) as decimal(18,2)) as reentregas_ausente_sin_visita,
       cast(case when abs(f.neto - c.neto_esperado) <= 0.005 * c.neto_esperado then 'conciliada' else 'con_diferencias' end as string) as estado,
       cast(f.confianza_extraccion as double) as confianza_extraccion
from f
left join c on c.transportista = f.transportista and c.mes_servicio = f.mes_servicio
left join lin on lin.factura_id = f.factura_id
