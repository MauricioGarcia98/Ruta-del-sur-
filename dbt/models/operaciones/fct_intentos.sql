-- Un registro por intento de entrega reportado. `valido` = el intento cuenta para el contrato: hubo visita
-- verificada por GPS o un resultado que la implica (entregado / rechazado en mano).
select i.transportista, i.guia, i.intento, i.chofer_id, i.resultado, i.estado_original,
       i.ts_utc, {{ a_local_ar('i.ts_utc') }} as ts_local, i.visita_verificada, i.veces_recibido,
       (i.resultado in ('entregado', 'rechazado') or i.visita_verificada) as valido,
       (i.resultado = 'ausente' and not i.visita_verificada) as ausente_sin_visita
from {{ source('operaciones', 'intentos_validados') }} i
