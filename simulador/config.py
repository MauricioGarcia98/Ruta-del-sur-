"""Geografía, calendario y parámetros de la operación de Rutas del Sur."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).resolve().parent / "data"
SALIDA = Path(os.getenv("RUTAS_SALIDA", ROOT / "data" / "sim"))

DESDE = date(2026, 1, 1)
HASTA = date.fromisoformat(os.getenv("SIM_HASTA", "2026-11-28"))   # fecha de corte fija → datos determinísticos
ENTREGAS_DIA_ESCALA_1 = 15_000
ESCALA = float(os.getenv("RUTAS_ESCALA", "0.03"))                 # 0.03 ≈ 450 entregas/día (demo); 1.0 = real

UTC_OFFSET_AR = -3   # Argentina: UTC-3 todo el año


@dataclass(frozen=True)
class Zona:
    id: str
    ciudad: str
    nombre: str
    tier: str      # A / B / C (define la tarifa)
    lat: float
    lon: float
    radio_km: float
    share: float   # participación en la demanda de la ciudad


CIUDADES = {  # participación en el volumen total, depósito, promesa comercial base (horas desde la compra)
    "AMBA": {"share": 0.60, "deposito": "DEP-AMBA", "promesa_h": 48},
    "Córdoba": {"share": 0.17, "deposito": "DEP-COR", "promesa_h": 72},
    "Rosario": {"share": 0.13, "deposito": "DEP-ROS", "promesa_h": 72},
    "Mendoza": {"share": 0.10, "deposito": "DEP-MZA", "promesa_h": 72},
}

ZONAS = [
    Zona("AMBA-CABA", "AMBA", "CABA", "A", -34.60, -58.43, 7, 0.36),
    Zona("AMBA-NORTE", "AMBA", "GBA Norte", "B", -34.48, -58.56, 10, 0.24),
    Zona("AMBA-OESTE", "AMBA", "GBA Oeste", "B", -34.65, -58.62, 10, 0.20),
    Zona("AMBA-SUR", "AMBA", "GBA Sur", "C", -34.78, -58.38, 12, 0.20),
    Zona("COR-CENTRO", "Córdoba", "Córdoba Centro", "A", -31.41, -64.19, 4, 0.50),
    Zona("COR-NORTE", "Córdoba", "Córdoba Norte", "B", -31.35, -64.22, 6, 0.30),
    Zona("COR-PERIF", "Córdoba", "Gran Córdoba", "C", -31.47, -64.10, 10, 0.20),
    Zona("ROS-CENTRO", "Rosario", "Rosario Centro", "A", -32.95, -60.65, 3, 0.55),
    Zona("ROS-OESTE", "Rosario", "Rosario Oeste", "B", -32.94, -60.72, 5, 0.25),
    Zona("ROS-PERIF", "Rosario", "Gran Rosario", "C", -32.88, -60.72, 10, 0.20),
    Zona("MZA-CAPITAL", "Mendoza", "Mendoza Capital", "A", -32.89, -68.84, 3, 0.45),
    Zona("MZA-GRAN", "Mendoza", "Godoy Cruz / Guaymallén", "B", -32.92, -68.81, 6, 0.35),
    Zona("MZA-PERIF", "Mendoza", "Luján / Maipú", "C", -33.00, -68.80, 12, 0.20),
]
ZONAS_POR_CIUDAD = {c: [z for z in ZONAS if z.ciudad == c] for c in CIUDADES}

DEPOSITOS = {  # ubicación y olas de despacho (hora local); Rosario tiene turno noche
    "DEP-AMBA": {"ciudad": "AMBA", "lat": -34.69, "lon": -58.52, "olas": [9, 17]},
    "DEP-COR": {"ciudad": "Córdoba", "lat": -31.38, "lon": -64.13, "olas": [9, 17]},
    "DEP-ROS": {"ciudad": "Rosario", "lat": -32.91, "lon": -60.78, "olas": [9, 17, 23]},
    "DEP-MZA": {"ciudad": "Mendoza", "lat": -32.85, "lon": -68.79, "olas": [9, 17]},
}

DIA_SEMANA = [1.15, 1.10, 1.05, 1.00, 0.95, 0.70, 0.50]   # lunes..domingo (compras)
CRECIMIENTO_MENSUAL = 0.021                                # el e-commerce crece ~2 % por mes (no es una causa sorteada)


def publicos() -> dict:
    return json.loads((DATA / "publicos.json").read_text(encoding="utf-8"))
