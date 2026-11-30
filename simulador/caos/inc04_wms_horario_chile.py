"""Incidente 4: el servidor del WMS de Mendoza está configurado en America/Santiago. Chile cambia de horario
(5-abr-2026 y 6-sep-2026), Argentina no. Si silver asume UTC-3 para todos los depósitos, los despachos de Mendoza quedan
corridos 1 hora en invierno (y algunos "despachados antes de ser comprados").

Este script cuenta cuántos despachos quedarían mal con la conversión ingenua.
"""

from datetime import timedelta

import pandas as pd

from rutas_del_sur.tiempo import TZ_SERVIDOR_WMS, local_naive_a_utc
from simulador import config as C


def main() -> None:
    d = pd.read_parquet(C.SALIDA / "sistemas/wms/despachos.parquet")
    m = d[d.deposito == "DEP-MZA"].copy()
    m["utc_ok"] = [local_naive_a_utc(t.to_pydatetime(), TZ_SERVIDOR_WMS["DEP-MZA"]) for t in m.fecha_hora_despacho]
    m["utc_ingenuo"] = m.fecha_hora_despacho + timedelta(hours=3)
    mal = (m.utc_ok != m.utc_ingenuo).sum()
    print(f"incidente 4: {mal:,} de {len(m):,} despachos de Mendoza quedan corridos con la conversión ingenua UTC-3")
