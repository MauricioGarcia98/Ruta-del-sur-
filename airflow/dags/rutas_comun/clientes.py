"""Clientes HTTP de las APIs de transportistas, cada uno con su forma de autenticar, paginar y fallar."""

from __future__ import annotations

import json
import time

import httpx

REINTENTOS_5XX = 4


def _get(c: httpx.Client, url: str, **kw) -> httpx.Response:
    for i in range(REINTENTOS_5XX + 1):
        r = c.get(url, **kw)
        if r.status_code == 429:  # rate limit: respetar Retry-After
            time.sleep(float(r.headers.get("Retry-After", "1")))
            continue
        if r.status_code >= 500 and i < REINTENTOS_5XX:  # transitorio: backoff exponencial
            time.sleep(min(8, 0.5 * 2**i))
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"demasiados reintentos: {url}")


def extraer(tid: str, fecha: str, base: str, cred: dict, client: httpx.Client | None = None) -> bytes:
    """Devuelve TODOS los eventos del día como JSON (lista), recorriendo el paginado propio de cada API."""
    c = client or httpx.Client(base_url=base, timeout=60)
    items: list[dict] = []
    if tid == "LA":
        tok = c.post("/la/oauth/token", data={"grant_type": "client_credentials", "client_id": cred["client_id"],
                                              "client_secret": cred["secret"]}).raise_for_status().json()["access_token"]
        page = 1
        while True:
            r = _get(c, "/la/v2/shipments/events", params={"date": fecha, "page": page, "size": 500},
                     headers={"Authorization": f"Bearer {tok}"}).json()
            items += r["items"]
            if page * r["size"] >= r["total"]:
                break
            page += 1
    elif tid == "RS":
        cursor = None
        while True:
            params = {"fecha": fecha} | ({"cursor": cursor} if cursor else {})
            r = _get(c, "/rs/api/tracking", params=params, headers={"x-api-key": cred["api_key"]}).json()
            items += r["data"]
            cursor = r["next_cursor"]
            if not cursor:
                break
    elif tid == "MY":
        off = 0
        while True:
            r = _get(c, "/my/entregas", params={"dia": fecha, "api_key": cred["api_key"], "offset": off, "limit": 100}).json()
            items += r["results"]
            off += 100
            if off >= r["count"]:
                break
    else:
        raise ValueError(tid)
    return json.dumps(items, ensure_ascii=False).encode()
