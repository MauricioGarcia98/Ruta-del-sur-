"""Incidente 6: el agente pasa el porcentaje de penalidad como 200 (leyó "veinte" como 20,0 y lo multiplicó) o la
tarifa en centavos: el monto propuesto sale x10. Los guardrails de `rutas_del_sur.penalidades` lo rechazan, el tope
contractual lo acota y la app exige aprobación humana para cualquier reclamo.
"""

from rutas_del_sur import penalidades as P


def main() -> None:
    try:
        P.calcular({"tipo": "porcentaje", "valor": 200, "tolerancia_pct": 5, "tope_pct_factura": 8}, 1000, 80, 5e6, 4e5)
    except P.ParametrosInvalidos as e:
        print(f"incidente 6: guardrail OK → {e}")
