"""Incidente 1: el celular de un chofer queda sin señal 3 horas y manda todos los eventos juntos al recuperarla.

Escribe un archivo de GPS "tardío" en la landing: eventos con ts_dispositivo de hace 3 h y ts_recibido = ahora.
El pipeline de streaming tiene que: (a) no perderlos (watermark suficientemente amplio para silver), (b) ubicarlos
en su hora real (ts_dispositivo, no ts_recibido), (c) no duplicar los que sí habían llegado.
"""

import json
import random
from datetime import UTC, datetime, timedelta

from simulador import config as C


def generar(chofer: str = "TN-AMB-007", horas: float = 3.0, n: int = 60) -> list[dict]:
    r = random.Random(1)
    ahora = datetime.now(UTC).replace(tzinfo=None)
    evs = []
    for i in range(n):
        ts = ahora - timedelta(hours=horas) + timedelta(minutes=i * horas * 60 / n)
        evs.append({"event_id": f"inc01-{i:04d}", "device_id": "DV-inc01", "chofer_id": chofer, "transportista": "TN",
                    "guia": f"RDSINC01{i // 6:04d}", "tipo": "ping", "ts_dispositivo": ts.isoformat(),
                    "ts_recibido": ahora.isoformat(), "lat": -34.6 + r.gauss(0, 0.02), "lon": -58.45 + r.gauss(0, 0.02),
                    "precision_m": 12.0, "bateria_pct": 9})
    return evs


def main() -> None:
    p = C.SALIDA / "sistemas/gps/incidentes/gps_inc01_offline.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(e) for e in generar()) + "\n")
    print(f"incidente 1: 60 eventos con 3 h de atraso → {p}")
