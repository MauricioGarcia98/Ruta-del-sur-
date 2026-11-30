"""Modelo de los términos de un contrato de transporte y su versión vigente en una fecha (contrato + adendas)."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

BANDAS_PESO = (5.0, 20.0)  # hasta 5 kg / 5-20 kg / más de 20 kg


def banda_peso(kg: float) -> int:
    return 0 if kg <= BANDAS_PESO[0] else 1 if kg <= BANDAS_PESO[1] else 2


@dataclass(frozen=True)
class TerminosVigentes:
    transportista: str
    penalidad: dict
    sla_horas: int
    clausula_penalidad: str
    clausula_tope: str
    documento: str            # "contrato RS-2025-014" o "Adenda N° 1"
    adenda: int | None


def cargar(path: str | Path) -> dict[str, dict]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return {t["id"]: t for t in data["transportistas"]}


def vigente(t: dict, d: date) -> TerminosVigentes:
    """Términos de penalidad vigentes en la fecha `d`: la última adenda con vigencia <= d gana."""
    pen, doc, ad, cl = copy.deepcopy(t["penalidad"]), f"Contrato {t['contrato']['numero']}", None, t["clausulas"]["penalidad"]
    for a in sorted(t.get("adendas", []), key=lambda a: a["vigencia_desde"]):
        if date.fromisoformat(a["vigencia_desde"]) <= d:
            pen, doc, ad = copy.deepcopy(a["penalidad"]), f"Adenda N° {a['numero']} al contrato {t['contrato']['numero']}", a["numero"]
            cl = f"{t['clausulas']['penalidad']} (texto según cláusula {a['clausula']} de la Adenda N° {a['numero']})"
    return TerminosVigentes(t["id"], pen, t["sla"]["horas"], cl, t["clausulas"]["tope"], doc, ad)
