import os

import pytest
from fastapi.testclient import TestClient

from simulador.empresa import simular
from simulador.escenario import historia
from simulador.salida import portales, sistemas


@pytest.fixture(scope="module")
def cliente(tmp_path_factory):
    out = tmp_path_factory.mktemp("sim")
    from datetime import date
    ds = simular(historia(), escala=0.004, hasta=date(2026, 1, 20))
    sistemas(ds, out)
    portales(ds, out)
    os.environ["RUTAS_SALIDA"] = str(out)
    os.environ["MY_TASA_500"] = "0"
    import importlib

    import fuentes.app.main as m
    importlib.reload(m)
    return TestClient(m.app)


def test_la_oauth_y_paginado(cliente):
    assert cliente.get("/la/v2/shipments/events", params={"date": "2026-01-10"}).status_code == 401
    tok = cliente.post("/la/oauth/token", data={"grant_type": "client_credentials", "client_id": "rutas-ingesta",
                                                "client_secret": "dev-secret"}).json()["access_token"]
    r = cliente.get("/la/v2/shipments/events", params={"date": "2026-01-10", "size": 2},
                    headers={"Authorization": f"Bearer {tok}"}).json()
    assert r["total"] > 2 and len(r["items"]) == 2


def test_rs_cursor_y_rate_limit(cliente):
    h = {"x-api-key": "rs-dev-key"}
    codigos = [cliente.get("/rs/api/tracking", params={"fecha": "2026-01-12"}, headers=h).status_code for _ in range(8)]
    assert 429 in codigos


def test_buzon_y_adjuntos(cliente):
    msgs = cliente.get("/buzon/FC/mensajes").json()["value"]
    assert msgs and cliente.get(f"/buzon/FC/adjuntos/{msgs[0]['attachments'][0]}").status_code == 200
    assert cliente.get("/buzon/FC/adjuntos/..%2F..%2Fverdad%2Fentregas.parquet").status_code == 404


def test_mensajeria_cursor(cliente):
    r = cliente.get("/mensajeria/mensajes", params={"limite": 3}).json()
    assert len(r["items"]) <= 3
