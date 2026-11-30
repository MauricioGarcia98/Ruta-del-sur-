"""Convierte simulador/data/publicos.json a los JSONL planos de la landing (publicos/clima, feriados, indices).

Es el mismo formato que escribe el DAG `datos_publicos` de Airflow; lo usa scripts/upload_landing.py en la carga
inicial y scripts/local_silver.py en la CI.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def filas(pub: dict | None = None) -> dict[str, list[dict]]:
    pub = pub or json.loads((ROOT / "simulador/data/publicos.json").read_text(encoding="utf-8"))
    clima = [{"ciudad": c, "fecha": f, "lluvia_mm": v["lluvia_mm"], "rafaga_kmh": v["rafaga_kmh"]}
             for c, dias in pub["clima"].items() for f, v in dias.items()]
    fer = [{"fecha": f["fecha"], "nombre": f["nombre"], "tipo": f["tipo"]} for f in pub["feriados"]]
    ind = [{"mes": m, "serie": "ipc_nivel", "provincia": None, "valor": v, "fuente": pub["fuentes"]["ipc"]}
           for m, v in pub["ipc_nivel"].items()]
    for k, v in pub["gasoil"]["precios"].items():
        prov, m = k.split("|")
        ind.append({"mes": m, "serie": "gasoil", "provincia": prov, "valor": v, "fuente": pub["gasoil"]["fuente"]})
    return {"clima": clima, "feriados": fer, "indices": ind}


def jsonl(rows: list[dict]) -> bytes:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode()


if __name__ == "__main__":
    for k, v in filas().items():
        print(k, len(v))
