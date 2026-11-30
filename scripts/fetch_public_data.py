"""Baja los datos públicos REALES que usa Rutas del Sur y los guarda en simulador/data/publicos.json.

Fuentes (todas abiertas, sin clave):
  - Clima diario por ciudad (lluvia, viento, temperatura): Open-Meteo Archive API (ERA5).
  - Feriados nacionales: api.argentinadatos.com (espejo de los decretos publicados en el Boletín Oficial).
  - IPC nacional (nivel general, base dic-2016) e IPC "Regulados": API de Series de Tiempo de datos.gob.ar (INDEC).
  - Precio del gasoil en surtidor por provincia: Secretaría de Energía (Res. 314/2016). Si el sitio no responde,
    se usa como aproximación el IPC Regulados (incluye combustibles) y queda anotado en el archivo (`gasoil.fuente`).

El simulador y el lakehouse leen el MISMO archivo: la lluvia que hace llegar tarde los paquetes es la lluvia que
realmente cayó. Se commitea para que `up` sea determinístico; este script solo se corre para refrescarlo.

    python scripts/fetch_public_data.py --desde 2025-12-01 --hasta 2026-11-28
"""

from __future__ import annotations

import argparse
import csv
import io
import json
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "simulador" / "data" / "publicos.json"

CIUDADES = {  # centroide aproximado de cada ciudad (lat, lon) y provincia (para el gasoil)
    "AMBA": (-34.61, -58.44, "CAPITAL FEDERAL"),
    "Córdoba": (-31.42, -64.18, "CORDOBA"),
    "Rosario": (-32.95, -60.65, "SANTA FE"),
    "Mendoza": (-32.89, -68.83, "MENDOZA"),
}
SERIES = {"ipc_nivel": "148.3_INIVELNAL_DICI_M_26", "ipc_regulados_var": "173.1_RLADOSDOS_DIC-_0_9"}
ENERGIA_CSV = ("https://datos.energia.gob.ar/dataset/1c181390-5045-475e-94dc-410429be4b17/resource/"
               "80ac25de-a44a-4445-9215-090cf55cfda5/download/precios-en-surtidor-resolucin-3142016.csv")
# Calendario comercial (CACE). Son fechas publicadas por los organizadores; se cargan a mano.
EVENTOS_ECOMMERCE = [
    {"evento": "Hot Sale", "desde": "2026-05-11", "hasta": "2026-05-13"},
    {"evento": "CyberMonday", "desde": "2026-11-02", "hasta": "2026-11-04"},
    {"evento": "Black Friday", "desde": "2026-11-27", "hasta": "2026-11-27"},
]


def clima(c: httpx.Client, desde: str, hasta: str) -> dict:
    out = {}
    for ciudad, (lat, lon, _) in CIUDADES.items():
        r = c.get("https://archive-api.open-meteo.com/v1/archive", params={
            "latitude": lat, "longitude": lon, "start_date": desde, "end_date": hasta,
            "daily": "precipitation_sum,wind_gusts_10m_max,temperature_2m_max", "timezone": "America/Argentina/Buenos_Aires"})
        r.raise_for_status()
        d = r.json()["daily"]
        out[ciudad] = {t: {"lluvia_mm": p or 0.0, "rafaga_kmh": w or 0.0, "temp_max": tm}
                       for t, p, w, tm in zip(d["time"], d["precipitation_sum"], d["wind_gusts_10m_max"],
                                              d["temperature_2m_max"], strict=True)}
        print(f"clima {ciudad}: {len(out[ciudad])} días")
    return out


def feriados(c: httpx.Client, anios: list[int]) -> list[dict]:
    out = []
    for a in anios:
        r = c.get(f"https://api.argentinadatos.com/v1/feriados/{a}")
        r.raise_for_status()
        out += [{"fecha": f["fecha"], "nombre": f["nombre"], "tipo": f["tipo"]} for f in r.json()]
    print(f"feriados: {len(out)}")
    return out


def series(c: httpx.Client) -> dict:
    r = c.get("https://apis.datos.gob.ar/series/api/series/",
              params={"ids": ",".join(SERIES.values()), "start_date": "2024-12-01", "format": "json", "limit": 1000})
    r.raise_for_status()
    rows = r.json()["data"]
    return {k: {row[0][:7]: row[i + 1] for row in rows if row[i + 1] is not None} for i, k in enumerate(SERIES)}


def gasoil(c: httpx.Client, regulados_var: dict[str, float]) -> dict:
    """Precio promedio mensual del gasoil grado 2 por provincia. Respaldo: índice armado con IPC Regulados."""
    try:
        r = c.get(ENERGIA_CSV, timeout=60)
        r.raise_for_status()
        acc: dict[tuple[str, str], list[float]] = {}
        for row in csv.DictReader(io.StringIO(r.content.decode("utf-8", "replace"))):
            if "Gas Oil Grado 2" not in row.get("producto", "") or row.get("idtipohorario") != "2":
                continue
            prov, mes = row["provincia"].upper(), row["fecha_vigencia"][:7]
            if prov in {p for *_, p in CIUDADES.values()} and mes >= "2024-12":
                acc.setdefault((prov, mes), []).append(float(row["precio"]))
        if not acc:
            raise ValueError("CSV sin filas de gasoil")
        precios = {f"{p}|{m}": round(sum(v) / len(v), 2) for (p, m), v in sorted(acc.items())}
        return {"fuente": "Secretaría de Energía, precios en surtidor (Res. 314/2016)", "unidad": "ARS/litro",
                "precios": precios}
    except Exception as e:  # noqa: BLE001 - el sitio de Energía se cae seguido
        print(f"gasoil: Secretaría de Energía no disponible ({e}); uso IPC Regulados como aproximación")
        nivel, out = 1000.0, {}  # ARS/litro de referencia en dic-2024 (orden de magnitud real)
        for mes in sorted(regulados_var):
            nivel *= 1 + regulados_var[mes]
            for *_, prov in CIUDADES.values():
                out[f"{prov}|{mes}"] = round(nivel, 2)
        return {"fuente": "APROXIMACIÓN: índice IPC Regulados (INDEC) escalado a 1000 ARS/l en dic-2024. "
                          "Refrescar con la Secretaría de Energía cuando responda.", "unidad": "ARS/litro (aprox.)",
                "precios": out}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="2025-12-01")
    ap.add_argument("--hasta", default="2026-11-28")
    a = ap.parse_args()
    anios = sorted({date.fromisoformat(a.desde).year, date.fromisoformat(a.hasta).year})
    with httpx.Client(timeout=60, follow_redirects=True) as c:
        s = series(c)
        data = {
            "generado": date.today().isoformat(), "desde": a.desde, "hasta": a.hasta,
            "fuentes": {"clima": "Open-Meteo Archive (ERA5)", "feriados": "api.argentinadatos.com",
                        "ipc": "INDEC vía apis.datos.gob.ar", "eventos": "CACE (carga manual)"},
            "ciudades": {k: {"lat": v[0], "lon": v[1], "provincia": v[2]} for k, v in CIUDADES.items()},
            "clima": clima(c, a.desde, a.hasta),
            "feriados": feriados(c, anios),
            "ipc_nivel": s["ipc_nivel"],
            "ipc_regulados_var": s["ipc_regulados_var"],
            "gasoil": gasoil(c, s["ipc_regulados_var"]),
            "eventos_ecommerce": EVENTOS_ECOMMERCE,
        }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
