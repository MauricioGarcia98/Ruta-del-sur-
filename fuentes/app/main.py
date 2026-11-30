"""APIs simuladas de los sistemas externos de Rutas del Sur (se despliega en Azure Container Apps).

Cada transportista con API tiene sus mañas, como en la vida real:
  - LA (Logística Andina): OAuth2 client_credentials → bearer token de 15 min; paginado page/size.
  - RS (Rápido Sur): API key en header; paginado por cursor; rate limit (429 con Retry-After) a más de 5 req/s.
  - MY (MotoYa): API key en query string; offset/limit; ~3 % de 500 transitorios (hay que reintentar).
Además:
  - /mensajeria/mensajes: reclamos de WhatsApp/mail con cursor por timestamp.
  - /buzon/{tid}/...: buzón de correo estilo Microsoft Graph (mensajes + adjuntos) para FC y ED.
  - /admin/caos: activa incidentes (ej. 'duplicar' respuestas, 'columnas' renombradas).
Los datos salen de data/sim (los genera `python -m simulador.run seed`).
"""

from __future__ import annotations

import base64
import json
import os
import random
import secrets
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse

SALIDA = Path(os.getenv("RUTAS_SALIDA", "data/sim"))
API_KEYS = json.loads(os.getenv("CARRIER_API_KEYS", '{"RS": "rs-dev-key", "MY": "my-dev-key"}'))
OAUTH = json.loads(os.getenv("OAUTH_CLIENTS", '{"rutas-ingesta": "dev-secret"}'))
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "admin-dev")
FALLA_MY = float(os.getenv("MY_TASA_500", "0.03"))

app = FastAPI(title="Rutas del Sur — fuentes externas simuladas", version="1.0")
_tokens: dict[str, float] = {}
_ultimo: dict[str, list[float]] = {}
CAOS: dict[str, bool] = {"duplicar": False}


def _dia(tid: str, fecha: str) -> list[dict]:
    p = SALIDA / "portales" / tid / f"{tid}_{fecha.replace('-', '')}.json"
    if not p.exists():
        return []
    rows = json.loads(p.read_text(encoding="utf-8"))
    return rows + rows[: len(rows) // 10] if CAOS["duplicar"] else rows


@app.get("/health")
def health():
    return {"ok": True, "datos": SALIDA.exists()}


# ---------------------------------------------------------------- LA: OAuth2 + page/size
@app.post("/la/oauth/token")
async def la_token(request: Request):
    form = await request.form()
    if form.get("grant_type") != "client_credentials" or OAUTH.get(form.get("client_id")) != form.get("client_secret"):
        raise HTTPException(401, "invalid_client")
    tok = secrets.token_urlsafe(24)
    _tokens[tok] = time.time() + 900
    return {"access_token": tok, "token_type": "Bearer", "expires_in": 900}


def _bearer(authorization: str = Header("")):
    tok = authorization.removeprefix("Bearer ").strip()
    if _tokens.get(tok, 0) < time.time():
        raise HTTPException(401, "token expirado o inválido")


@app.get("/la/v2/shipments/events", dependencies=[Depends(_bearer)])
def la_events(date: str, page: int = 1, size: int = Query(200, le=500)):
    rows = _dia("LA", date)
    chunk = rows[(page - 1) * size: page * size]
    return {"page": page, "size": size, "total": len(rows), "items": chunk}


# ---------------------------------------------------------------- RS: API key + cursor + 429
@app.get("/rs/api/tracking")
def rs_tracking(fecha: str, cursor: str | None = None, x_api_key: str = Header("")):
    if x_api_key != API_KEYS.get("RS"):
        raise HTTPException(403, "api key inválida")
    now = time.time()
    hist = [t for t in _ultimo.get("RS", []) if now - t < 1] + [now]
    _ultimo["RS"] = hist
    if len(hist) > 5:
        return JSONResponse({"error": "rate_limited"}, status_code=429, headers={"Retry-After": "1"})
    rows = _dia("RS", fecha)
    start = int(base64.b64decode(cursor).decode()) if cursor else 0
    chunk = rows[start: start + 150]
    nxt = base64.b64encode(str(start + 150).encode()).decode() if start + 150 < len(rows) else None
    return {"data": chunk, "next_cursor": nxt}


# ---------------------------------------------------------------- MY: api_key en query + offset/limit + 500
@app.get("/my/entregas")
def my_entregas(dia: str, api_key: str, offset: int = 0, limit: int = 100):
    if api_key != API_KEYS.get("MY"):
        raise HTTPException(403)
    if random.random() < FALLA_MY:
        raise HTTPException(500, "Internal Server Error")
    rows = _dia("MY", dia)
    return {"offset": offset, "limit": limit, "count": len(rows), "results": rows[offset: offset + limit]}


# ---------------------------------------------------------------- mensajería (reclamos)
@app.get("/mensajeria/mensajes")
def mensajes(desde: str = "1970-01-01T00:00:00", limite: int = Query(500, le=1000)):
    import pandas as pd

    p = SALIDA / "sistemas/reclamos/mensajes.parquet"
    df = pd.read_parquet(p)
    df = df[df["ts_utc"] > pd.Timestamp(desde)].sort_values("ts_utc").head(limite)
    items = json.loads(df.to_json(orient="records", date_format="iso"))
    return {"items": items, "siguiente_desde": items[-1]["ts_utc"] if items else desde}


# ---------------------------------------------------------------- buzón (estilo Graph)
@app.get("/buzon/{tid}/mensajes")
def buzon(tid: str, recibidos_desde: str = "1970-01-01"):
    d = SALIDA / "buzon" / tid
    msgs = sorted((json.loads(p.read_text(encoding="utf-8")) for p in d.glob("*.json")), key=lambda m: m["received"])
    return {"value": [m for m in msgs if m["received"] >= recibidos_desde]}


@app.get("/buzon/{tid}/adjuntos/{nombre}")
def adjunto(tid: str, nombre: str):
    p = (SALIDA / "buzon" / tid / nombre).resolve()
    if not p.is_relative_to((SALIDA / "buzon" / tid).resolve()) or not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


@app.post("/admin/caos/{nombre}")
def caos(nombre: str, activo: bool = True, x_admin_token: str = Header("")):
    if x_admin_token != ADMIN_TOKEN or nombre not in CAOS:
        raise HTTPException(403)
    CAOS[nombre] = activo
    return CAOS
