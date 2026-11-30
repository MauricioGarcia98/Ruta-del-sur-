"""Incidente 5: el Knowledge Assistant responde la penalidad de Transportes Norte con la cláusula 9.2 ORIGINAL (20 %),
derogada por la Adenda N° 1 desde el 1-jul-2026 (25 %, tolerancia 4 %).

Genera las preguntas trampa que se agregan al benchmark de agentes/evaluacion/benchmark_contratos.yml.
"""

PREGUNTAS = [
    {"pregunta": "¿Qué penalidad tiene Transportes Norte por entrega tarde en agosto de 2026?",
     "esperado": {"valor": 25, "tolerancia_pct": 4, "documento": "Adenda N° 1", "clausula": "9.2"}},
    {"pregunta": "¿Y en marzo de 2026?", "esperado": {"valor": 20, "tolerancia_pct": 5, "clausula": "9.2"}},
    {"pregunta": "¿Cuánto paga Correo Litoral por entrega tarde desde abril de 2026?",
     "esperado": {"valor": 2100, "documento": "Adenda N° 1", "clausula": "9.1"}},
]


def main() -> None:
    for p in PREGUNTAS:
        print(p["pregunta"], "→", p["esperado"])
