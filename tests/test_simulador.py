import hashlib
import json
from datetime import date

import pytest

from rutas_del_sur import contratos as ctr
from rutas_del_sur import penalidades as P
from simulador import config as C
from simulador import escenario as E
from simulador.empresa import simular


@pytest.fixture(scope="module")
def ds():
    return simular(E.historia(), escala=0.004, hasta=date(2026, 8, 31))


def test_deterministico():
    a = simular(E.historia(), escala=0.002, hasta=date(2026, 2, 15))
    b = simular(E.historia(), escala=0.002, hasta=date(2026, 2, 15))
    h = lambda d: hashlib.md5(json.dumps(d.entregas, default=str).encode()).hexdigest()  # noqa: E731
    assert h(a) == h(b) and len(a.gps) == len(b.gps)


def test_sello_y_revelado(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "SECRETO", tmp_path / "s.json")
    monkeypatch.setattr(E, "SELLO", tmp_path / "sello.json")
    monkeypatch.setattr(E, "REVELADO", tmp_path / "rev.json")
    esc = E.sortear(123)
    assert 2 <= len(esc.eventos) <= 4 and all(e.tipo in E.CATALOGO for e in esc.eventos)
    h = E.sellar(esc)
    assert json.loads((tmp_path / "sello.json").read_text())["sha256"] == h
    assert E.revelar().sello() == h


def test_verdad_de_penalidades_reproducible(ds):
    """La verdad del simulador = la función determinística aplicada a las entregas reales."""
    t = ctr.cargar(C.DATA / "contratos.yml")
    p = next(x for x in ds.verdad_penalidades if x["transportista"] == "TN" and x["mes"] == "2026-07")
    ents = [e for e in ds.entregas if e["transportista"] == "TN" and e["mes_servicio"] == "2026-07"]
    tarde = [e for e in ents if e["tarde_sla_real"]]
    neto_ok = next(f for f in ds.verdad_facturacion if f["factura_id"] == "F-TN-2026-07")["neto_correcto"]
    pen = ctr.vigente(t["TN"], date(2026, 7, 1)).penalidad
    r = P.calcular(pen, len(ents), len(tarde), neto_ok, tarifa_tarde_total=sum(e["tarifa_correcta"] for e in tarde))
    assert r.monto == p["monto"] and "Adenda N° 1" in p["documento"]


def test_sobrefacturacion_del_escenario_deja_rastro(ds):
    fantasma = [f for f in ds.verdad_facturacion if f["reentregas_fantasma_monto"] > 0]
    assert fantasma and {f["transportista"] for f in fantasma} == {"ED"}
    assert all(f["mes_servicio"] >= "2026-06" for f in fantasma)


def test_ajuste_mal_aplicado_solo_en_el_transportista_sorteado(ds):
    mal = {(f["transportista"], f["mes_servicio"]) for f in ds.verdad_facturacion if f["ajuste_mal_aplicado"]}
    assert mal and all(t == "FC" and m >= "2026-05" for t, m in mal)


def test_gps_tiene_defectos_reales(ds):
    ids = [g[0] for g in ds.gps]
    assert len(ids) > len(set(ids))                                   # duplicados
    assert any(g[7] - g[6] > __import__("datetime").timedelta(hours=1) for g in ds.gps)  # lotes offline


def test_ausentes_falsos_sin_llegada_gps(ds):
    falso = next(i for i in ds.intentos if not i["visita_real"])
    tipos = {g[5] for g in ds.gps if g[4] == falso["guia"] and abs((g[6] - falso["ts_utc"]).total_seconds()) < 4 * 3600}
    assert "ausente" in tipos


def test_escenario_ciego_no_toca_lluvia():
    assert "lluvia" not in " ".join(E.CATALOGO)
