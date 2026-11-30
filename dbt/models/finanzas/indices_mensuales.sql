-- IPC (INDEC) y gasoil por provincia, por mes (fecha = primer día del mes)
select cast(mes || '-01' as date) as mes_fecha, serie, coalesce(provincia, 'NACIONAL') as provincia, max(valor) as valor
from {{ source('operaciones_bronze', 'indices') }}
group by 1, 2, 3
