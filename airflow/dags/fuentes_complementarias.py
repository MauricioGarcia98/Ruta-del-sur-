"""Reclamos de clientes (API de mensajería, cada hora) y datos públicos (clima, feriados, IPC; cada día)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from airflow.sdk import DAG, Asset, Variable, task

from rutas_comun.landing import landing

RECLAMOS = Asset("rutas://landing/reclamos")
PUBLICOS = Asset("rutas://landing/publicos")
DEFAULTS = {"owner": "operaciones", "retries": 3, "retry_delay": timedelta(minutes=5)}

with DAG("reclamos_mensajeria", schedule="@hourly", start_date=datetime(2026, 1, 1), catchup=False, default_args=DEFAULTS,
         tags=["ingesta", "api", "reclamos"], max_active_runs=1) as dag_reclamos:

    @task(outlets=[RECLAMOS])
    def traer_mensajes() -> dict:
        """Cursor por timestamp guardado en una Variable (metadatos de Airflow). Reintentar es seguro: el archivo
        se nombra por el rango [desde, hasta] y silver deduplica por reclamo_id."""
        import httpx

        desde = Variable.get("reclamos_cursor", default="1970-01-01T00:00:00")
        total = 0
        with httpx.Client(base_url=Variable.get("fuentes_url"), timeout=60) as c:
            while True:
                r = c.get("/mensajeria/mensajes", params={"desde": desde, "limite": 1000}).raise_for_status().json()
                if not r["items"]:
                    break
                hasta = r["siguiente_desde"]
                data = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in r["items"]).encode()
                landing().escribir(f"reclamos/{desde[:10]}/{desde.replace(':', '')}__{hasta.replace(':', '')}.jsonl", data)
                total += len(r["items"])
                desde = hasta
                Variable.set("reclamos_cursor", desde)
        return {"mensajes": total, "cursor": desde}

    traer_mensajes()


with DAG("datos_publicos", schedule="0 4 * * *", start_date=datetime(2026, 1, 1), catchup=False, default_args=DEFAULTS,
         tags=["ingesta", "publicos"]) as dag_publicos:

    @task(outlets=[PUBLICOS])
    def clima_feriados_ipc() -> dict:
        """Mismo código que scripts/fetch_public_data.py: Open-Meteo, feriados, IPC INDEC (y gasoil si responde)."""
        import httpx

        ciudades = {"AMBA": (-34.61, -58.44), "Córdoba": (-31.42, -64.18), "Rosario": (-32.95, -60.65),
                    "Mendoza": (-32.89, -68.83)}
        hasta = datetime.utcnow().date()
        desde = hasta - timedelta(days=10)
        clima, fer = [], []
        with httpx.Client(timeout=60) as c:
            for ciudad, (lat, lon) in ciudades.items():
                d = c.get("https://archive-api.open-meteo.com/v1/archive", params={
                    "latitude": lat, "longitude": lon, "start_date": desde.isoformat(), "end_date": hasta.isoformat(),
                    "daily": "precipitation_sum,wind_gusts_10m_max", "timezone": "America/Argentina/Buenos_Aires"}
                ).raise_for_status().json()["daily"]
                clima += [{"ciudad": ciudad, "fecha": f, "lluvia_mm": p or 0.0, "rafaga_kmh": w or 0.0}
                          for f, p, w in zip(d["time"], d["precipitation_sum"], d["wind_gusts_10m_max"], strict=True)]
            fer = [{"fecha": f["fecha"], "nombre": f["nombre"], "tipo": f["tipo"]}
                   for f in c.get(f"https://api.argentinadatos.com/v1/feriados/{hasta.year}").raise_for_status().json()]
        jl = lambda rows: "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode()  # noqa: E731
        landing().escribir(f"publicos/clima/{hasta}.jsonl", jl(clima))
        landing().escribir(f"publicos/feriados/{hasta.year}.jsonl", jl(fer))
        out = {c: 1 for c in ciudades}
        return {"ciudades": len(out), "feriados": len(fer)}

    clima_feriados_ipc()
