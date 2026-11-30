"""Genera los seeds de dbt (maestros validados por personas) desde simulador/data/contratos.yml y la geografía.

En la empresa, estas tablas las carga Compras después de validar lo que la IA extrajo de los PDF (finanzas.silver.
contratos_terminos_extraidos). La CI verifica que los seeds commiteados coincidan con este script (sin drift).
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from rutas_del_sur import contratos as ctr  # noqa: E402
from simulador import config as C  # noqa: E402

SEEDS = ROOT / "dbt" / "seeds"


def _w(nombre: str, filas: list[dict]) -> None:
    with (SEEDS / f"{nombre}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(filas)


def main() -> None:
    SEEDS.mkdir(parents=True, exist_ok=True)
    t = ctr.cargar(C.DATA / "contratos.yml")
    _w("dim_transportista", [{"transportista": k, "razon_social": v["razon_social"], "cuit": v["cuit"], "canal": v["canal"],
                              "contrato": v["contrato"]["numero"], "vigencia_desde": v["contrato"]["vigencia_desde"],
                              "ciudades": "|".join(v["ciudades"])} for k, v in t.items()])
    _w("dim_zona", [{"zona_id": z.id, "ciudad": z.ciudad, "zona": z.nombre, "tier": z.tier,
                     "provincia": {"AMBA": "CAPITAL FEDERAL", "Córdoba": "CORDOBA", "Rosario": "SANTA FE", "Mendoza": "MENDOZA"}[z.ciudad]}
                    for z in C.ZONAS])
    tar, term, tramos, ajuste = [], [], [], []
    for k, v in t.items():
        for tier, vals in v["tarifas"].items():
            for banda, base in enumerate(vals):
                tar.append({"transportista": k, "tier": tier, "banda_peso": banda, "tarifa_base": base})
        aj = v["ajuste"]
        ajuste.append({"transportista": k, "tipo": aj["tipo"], "peso_gasoil": aj.get("peso_gasoil", 0), "base": aj["base"],
                       "frecuencia": aj["frecuencia"], "reentrega_pct": v["reentrega"]["pct_tarifa"] if v["reentrega"]["cobrable"] else 0,
                       "sla_h": v["sla"]["horas"], "clausula_sla": v["clausulas"]["sla"], "clausula_ajuste": v["clausulas"]["ajuste"],
                       "clausula_reentrega": v["clausulas"]["reentrega"]})
        versiones = [("contrato", v["contrato"]["vigencia_desde"], v["penalidad"], None, v["clausulas"]["penalidad"])]
        versiones += [("adenda", a["vigencia_desde"], a["penalidad"], a["numero"],
                       f"{a['modifica']} (texto según cláusula {a['clausula']} de la Adenda N° {a['numero']})")
                      for a in v.get("adendas", [])]
        for origen, desde, p, ad, cl in versiones:
            term.append({"transportista": k, "vigencia_desde": desde, "origen": origen, "adenda": ad or "",
                         "tipo": p["tipo"], "valor": p.get("valor", ""), "tolerancia_pct": p.get("tolerancia_pct", 0),
                         "tope_pct_factura": p["tope_pct_factura"], "ajusta_ipc": str(bool(p.get("ajusta_ipc", False))).lower(),
                         "fuerza_mayor_lluvia_mm": p.get("fuerza_mayor_lluvia_mm", ""), "clausula_penalidad": cl,
                         "clausula_tope": v["clausulas"]["tope"],
                         "documento": f"Adenda N° {ad} al contrato {v['contrato']['numero']}" if ad else f"Contrato {v['contrato']['numero']}"})
            for tr in p.get("tramos", []):
                tramos.append({"transportista": k, "vigencia_desde": desde, "cumplimiento_menor_a": tr["cumplimiento_menor_a"],
                               "pct_factura": tr["pct_factura"]})
    _w("tarifas_base", tar)
    _w("contrato_ajuste", ajuste)
    _w("contrato_terminos", term)
    _w("contrato_tramos", tramos)
    print(f"seeds → {SEEDS}")


if __name__ == "__main__":
    main()
