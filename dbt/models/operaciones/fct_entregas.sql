-- Hecho central: una fila por orden despachada. Separa el tiempo de cada responsable:
--   deposito      compra → despacho (Rutas del Sur)
--   transportista despacho → primer intento VÁLIDO (contra el SLA de su contrato, en horas hábiles)
--   cliente       compra → entrega final (contra la PROMESA comercial, en horas hábiles)
-- y clasifica la causa de cada entrega tarde (ver docs/casos/02-de-quien-es-la-culpa.md).
with o as (select * from {{ source('operaciones', 'ordenes') }}),
d as (select orden_id, deposito, ola, turno, despachada_utc from {{ source('operaciones', 'despachos') }}),
it as (select * from {{ ref('fct_intentos') }}),
x as (
  select guia, min(transportista) as transportista, count(*) as intentos_reportados,
         sum(case when ausente_sin_visita then 1 else 0 end) as ausentes_sin_visita,
         sum(case when valido then 1 else 0 end) as intentos_validos,
         min(case when intento = 1 then ts_utc end) as primer_intento_utc,
         min(case when valido then ts_utc end) as primer_intento_valido_utc,
         min(case when resultado = 'entregado' then ts_utc end) as entregada_utc,
         max(ts_utc) as ultimo_intento_utc,
         max(case when resultado = 'rechazado' then 1 else 0 end) as rechazada,
         max(case when resultado = 'direccion_erronea' then 1 else 0 end) as con_direccion_erronea
  from it group by guia),
base as (
  select o.orden_id, o.guia, x.transportista, o.ciudad, o.zona_id, z.tier, o.peso_kg,
         case when o.peso_kg <= 5 then 0 when o.peso_kg <= 20 then 1 else 2 end as banda_peso,
         o.canal_venta, o.promesa_h, aj.sla_h, d.deposito, d.ola, d.turno,
         o.creada_utc, d.despachada_utc, x.primer_intento_utc, x.primer_intento_valido_utc, x.entregada_utc,
         coalesce(x.entregada_utc, x.ultimo_intento_utc) as fin_utc,
         case when x.entregada_utc is not null then 'entregado' when x.rechazada = 1 then 'rechazado' else 'devuelto' end as estado_final,
         x.intentos_reportados, x.intentos_validos, x.ausentes_sin_visita, x.con_direccion_erronea,
         coalesce(c.cambios_direccion, 0) as cambios_direccion,
         (c.ultimo_cambio_direccion > d.despachada_utc) as cambio_direccion_post_despacho
  from o
  join d on d.orden_id = o.orden_id
  join x on x.guia = o.guia
  left join {{ ref('dim_zona') }} z on z.zona_id = o.zona_id
  left join {{ ref('contrato_ajuste') }} aj on aj.transportista = x.transportista
  left join {{ source('operaciones', 'ordenes_cambios') }} c on c.orden_id = o.orden_id
),
h as (
  select b.*,
    {{ mes(a_local_ar('b.despachada_utc')) }} as mes_servicio,
    cast({{ a_local_ar('b.despachada_utc') }} as date) as fecha_despacho,
    {{ horas_habiles(a_local_ar('b.creada_utc'), a_local_ar('b.despachada_utc'), 'c1', 'c2') }} as horas_deposito,
    {{ horas_habiles(a_local_ar('b.despachada_utc'), a_local_ar('coalesce(b.primer_intento_valido_utc, b.fin_utc)'), 'c2', 'c3') }} as horas_sla,
    {{ horas_habiles(a_local_ar('b.despachada_utc'), a_local_ar('b.primer_intento_utc'), 'c2', 'c4') }} as horas_sla_reportado,
    {{ horas_habiles(a_local_ar('b.creada_utc'), a_local_ar('b.fin_utc'), 'c1', 'c5') }} as horas_cliente,
    cast({{ a_local_ar('b.despachada_utc') }} + {{ horas_intervalo('b.sla_h') }} as date) as fecha_vencimiento_sla
  from base b
  join {{ ref('dim_calendario') }} c1 on c1.fecha = cast({{ a_local_ar('b.creada_utc') }} as date)
  join {{ ref('dim_calendario') }} c2 on c2.fecha = cast({{ a_local_ar('b.despachada_utc') }} as date)
  join {{ ref('dim_calendario') }} c3 on c3.fecha = cast({{ a_local_ar('coalesce(b.primer_intento_valido_utc, b.fin_utc)') }} as date)
  join {{ ref('dim_calendario') }} c4 on c4.fecha = cast({{ a_local_ar('b.primer_intento_utc') }} as date)
  join {{ ref('dim_calendario') }} c5 on c5.fecha = cast({{ a_local_ar('b.fin_utc') }} as date)
)
select h.*,
       cl.lluvia_mm as lluvia_vencimiento_mm,
       h.horas_sla > h.sla_h as tarde_sla,
       h.horas_sla_reportado > h.sla_h as tarde_sla_reportado,
       h.horas_cliente > h.promesa_h as tarde_cliente,
       case
         when not (h.horas_cliente > h.promesa_h) then null
         when h.cambio_direccion_post_despacho then 'cliente_cambio_direccion'
         when h.horas_sla > h.sla_h and coalesce(cl.lluvia_mm, 0) >= 20 then 'clima'
         when h.horas_sla > h.sla_h then 'transportista'
         when h.horas_deposito > 24 then 'deposito'
         when h.horas_deposito + h.sla_h <= h.promesa_h then 'reentrega_o_ausencia'
         else 'promesa_comercial'
       end as causa_demora
from h
left join {{ source('operaciones', 'clima_diario') }} cl on cl.ciudad = h.ciudad and cl.fecha = h.fecha_vencimiento_sla
