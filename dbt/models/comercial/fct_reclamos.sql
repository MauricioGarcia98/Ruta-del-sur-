-- Reclamos de clientes con su clasificación de IA (si ya corrió) y el vínculo con la entrega cuando el cliente
-- mencionó la guía.
select r.reclamo_id, r.ts_utc, r.canal, r.cliente_id, r.texto,
       k.motivo, k.guia_mencionada, k.sentimiento, k.sarcasmo,
       e.transportista, e.ciudad, e.tarde_cliente, e.causa_demora, e.ausentes_sin_visita
from {{ source('operaciones', 'reclamos') }} r
left join {{ source('comercial', 'reclamos_clasificados') }} k on k.reclamo_id = r.reclamo_id
left join {{ ref('fct_entregas') }} e on e.guia = k.guia_mencionada
