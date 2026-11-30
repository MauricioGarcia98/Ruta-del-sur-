-- Lo que se DEBIÓ pagar por cada entrega: tarifa del mes + reentregas cobrables (solo visitas verificadas por GPS,
-- cláusula de reentregas de cada contrato: "debidamente acreditada con registro de geolocalización").
select e.orden_id, e.guia, e.transportista, e.ciudad, e.zona_id, e.tier, e.banda_peso, e.mes_servicio,
       t.tarifa_correcta, t.factor_ipc,
       greatest(e.intentos_validos - 1, 0) as reentregas_cobrables,
       greatest(e.intentos_reportados - 1, 0) as reentregas_reportadas,
       round(t.tarifa_correcta * aj.reentrega_pct / 100.0, 2) * greatest(e.intentos_validos - 1, 0) as monto_reentregas_correcto,
       t.tarifa_correcta + round(t.tarifa_correcta * aj.reentrega_pct / 100.0, 2) * greatest(e.intentos_validos - 1, 0) as costo_correcto
from {{ ref('fct_entregas') }} e
join {{ ref('tarifa_mensual') }} t on t.transportista = e.transportista and t.ciudad = e.ciudad and t.mes_servicio = e.mes_servicio
                                   and t.tier = e.tier and t.banda_peso = e.banda_peso
join {{ ref('contrato_ajuste') }} aj on aj.transportista = e.transportista
