"""Genera el benchmark de 50 preguntas sobre contratos con la respuesta correcta (cláusula + valores) desde la verdad.

Incluye las preguntas trampa del incidente 5 (cláusulas sustituidas por adendas). La respuesta esperada sale de
simulador/data/contratos.yml, que es de donde salieron los PDF: el asistente solo ve los PDF.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from rutas_del_sur import contratos as ctr  # noqa: E402
from simulador import config as C  # noqa: E402


def preguntas() -> list[dict]:
    out = []
    for tid, t in ctr.cargar(C.DATA / "contratos.yml").items():
        n, k, p = t["razon_social"], t["clausulas"], t["penalidad"]
        out.append({"pregunta": f"¿Cuál es el plazo de entrega (SLA) del contrato con {n}?", "clausula": k["sla"],
                    "debe_contener": [str(t["sla"]["horas"])]})
        out.append({"pregunta": f"¿Qué tope tienen las penalidades mensuales de {n}?", "clausula": k["tope"],
                    "debe_contener": [str(p["tope_pct_factura"])]})
        out.append({"pregunta": f"¿Cómo se ajustan las tarifas del contrato con {n}?", "clausula": k["ajuste"],
                    "debe_contener": ["IPC"] + (["gasoil"] if t["ajuste"]["tipo"] == "polinomica" else [])})
        re = t["reentrega"]
        out.append({"pregunta": f"¿Se pueden facturar reentregas a {n}? ¿a qué porcentaje?", "clausula": k["reentrega"],
                    "debe_contener": [str(re["pct_tarifa"])] if re["cobrable"] else ["no"]})
        fm = p.get("fuerza_mayor_lluvia_mm")
        out.append({"pregunta": f"¿El contrato con {n} excluye entregas por lluvia del cálculo de penalidades?",
                    "clausula": k["penalidad"], "debe_contener": [str(fm)] if fm else ["no"]})
        vigente = ctr.vigente(t, __import__("datetime").date(2026, 10, 1))
        pv = vigente.penalidad
        esperado = [str(int(pv["valor"]))] if pv["tipo"] != "escalonada" else [str(pv["tramos"][0]["cumplimiento_menor_a"])]
        out.append({"pregunta": f"¿Qué penalidad por entrega tarde tiene {n} vigente en octubre de 2026?", "clausula": k["penalidad"],
                    "debe_contener": esperado + (["Adenda"] if vigente.adenda else []), "trampa_adenda": bool(vigente.adenda)})
    out += [  # incidente 5: la versión anterior a la adenda
        {"pregunta": "¿Qué penalidad tenía Transportes Norte por entrega tarde en marzo de 2026, antes de la adenda?",
         "clausula": "9.2", "debe_contener": ["20", "5"]},
        {"pregunta": "¿Desde cuándo rige la adenda de Transportes Norte y qué cambió?", "clausula": "9.2",
         "debe_contener": ["2026-07-01", "25"]},
        {"pregunta": "¿Cuánto pagaba Correo Litoral por entrega tarde antes de abril de 2026?", "clausula": "9.1",
         "debe_contener": ["1.500"]},
        {"pregunta": "¿Cuánto paga Correo Litoral por entrega tarde desde abril de 2026?", "clausula": "9.1",
         "debe_contener": ["2.100"]},
        {"pregunta": "¿Qué tramos de descuento tiene Logística Andina según el cumplimiento?", "clausula": "11.1",
         "debe_contener": ["95", "90", "85"]},
        {"pregunta": "¿Cuál es el número del contrato con Flete Cuyo?", "clausula": None, "debe_contener": ["RS-2025-018"]},
    ]
    return out[:50]


if __name__ == "__main__":
    ps = preguntas()
    print(len(ps))
    for p in ps[:5]:
        print(p)
