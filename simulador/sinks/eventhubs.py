"""Manda eventos GPS a Event Hubs (hub `gps`), en orden de recepción y con los defectos del archivo (duplicados, lotes).

    python -m simulador.sinks.eventhubs --dias 3      # re-emite los últimos N días ("la empresa en vivo")
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from simulador import config as C


def enviar(dias: int) -> int:
    from azure.eventhub import EventData, EventHubProducerClient

    files = sorted(Path(C.SALIDA / "sistemas/gps").rglob("*.jsonl"))[-dias:]
    prod = EventHubProducerClient.from_connection_string(os.environ["EVENTHUB_SEND_CONNECTION_STRING"], eventhub_name="gps")
    n = 0
    with prod:
        for f in files:
            batch = prod.create_batch()
            for line in f.read_text(encoding="utf-8").splitlines():
                try:
                    batch.add(EventData(line))
                except ValueError:
                    prod.send_batch(batch)
                    batch = prod.create_batch()
                    batch.add(EventData(line))
                n += 1
            prod.send_batch(batch)
    print(f"Event Hubs: {n:,} eventos GPS enviados ({len(files)} días)")
    return n


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=3)
    enviar(ap.parse_args().dias)
