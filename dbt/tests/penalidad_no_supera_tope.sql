-- Guardrail: ninguna penalidad puede superar el tope contractual (incidente 6: montos x10 por unidades)
select * from {{ ref('penalidades_mensuales') }} where monto > tope + 0.01
