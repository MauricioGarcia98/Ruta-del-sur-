"""Incidente 8: Operaciones da de alta un transportista nuevo ("NX — Nexo Envíos") que empieza a reportar entregas
antes de que Compras cargue su contrato en el maestro. El test `relationships` de dbt entre fct_entregas y
dim_transportista falla en prod. El test hace su trabajo: el arreglo es el proceso de alta, no borrar el test.
"""

import json

from simulador import config as C


def main() -> None:
    src = sorted((C.SALIDA / "portales/MY").glob("MY_*.json"))[-1]
    rows = json.loads(src.read_text())
    for r in rows[:10]:
        r["driver"] = r["driver"].replace("MY-", "NX-")
    out = C.SALIDA / "portales/NX"
    out.mkdir(parents=True, exist_ok=True)
    (out / src.name.replace("MY_", "NX_")).write_text(json.dumps(rows[:10]))
    print(f"incidente 8: 10 entregas del transportista NX sin contrato → {out}")
