"""Incidente 2: Transportes Norte cambia el nombre de 2 columnas del CSV sin avisar (guia→nro_guia, estado→status).

El contrato de datos (contratos/datos/transportistas.yml) exige las columnas originales: Airflow valida el header antes
de subir el archivo a la landing y falla con un error claro; si igual entra, Auto Loader manda las columnas nuevas a
`_rescued_data` y la expectativa `guia IS NOT NULL` lo frena en silver.
"""

import csv
from pathlib import Path

from simulador import config as C

RENOMBRE = {"guia": "nro_guia", "estado": "status"}


def renombrar(p: Path) -> Path:
    rows = list(csv.reader(p.open(encoding="utf-8")))
    rows[0] = [RENOMBRE.get(c, c) for c in rows[0]]
    out = p.with_name(p.stem + "_v2.csv")
    with out.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    return out


def main() -> None:
    p = sorted((C.SALIDA / "portales/TN").glob("TN_estados_*.csv"))[-1]
    print(f"incidente 2: {renombrar(p)} (columnas renombradas)")
