"""Los DAGs cargan, tienen reintentos y dueños, y las tareas hacen lo que dicen (contra las APIs simuladas)."""

import json
from datetime import date
from pathlib import Path

import pytest

DAGS = Path(__file__).resolve().parents[1] / "dags"


@pytest.fixture(scope="module")
def dagbag():
    from airflow.models.dagbag import DagBag
    return DagBag(dag_folder=str(DAGS), include_examples=False)


def test_sin_errores_de_importacion(dagbag):
    assert dagbag.import_errors == {}


def test_un_dag_por_transportista_y_orquestador(dagbag):
    esperados = {f"portal_{t}" for t in ["TN", "CL", "EP", "LA", "RS", "MY", "FC", "ED"]} | \
                {"reclamos_mensajeria", "datos_publicos", "orquestador"}
    assert esperados <= set(dagbag.dag_ids)


def test_reintentos_y_duenos(dagbag):
    for dag in dagbag.dags.values():
        for t in dag.tasks:
            assert t.retries >= 2, f"{dag.dag_id}.{t.task_id} sin reintentos"
            assert t.owner in {"operaciones", "data_engineers"}


def test_orquestador_dispara_jobs_en_orden(dagbag):
    d = dagbag.get_dag("orquestador")
    assert d.get_task("lakeflow_refresh").downstream_task_ids
    assert d.get_task("calidad").trigger_rule == "all_done"


# ---------------------------------------------------------------- tareas contra las fuentes simuladas
@pytest.fixture(scope="module")
def fuentes(tmp_path_factory):
    import importlib
    import os

    from simulador.empresa import simular
    from simulador.escenario import historia
    from simulador.salida import portales, sistemas

    out = tmp_path_factory.mktemp("sim")
    ds = simular(historia(), escala=0.004, hasta=date(2026, 1, 15))
    sistemas(ds, out)
    portales(ds, out)
    os.environ["RUTAS_SALIDA"] = str(out)
    os.environ["MY_TASA_500"] = "0.3"   # MotoYa falla mucho: el cliente tiene que reintentar
    from fastapi.testclient import TestClient

    import fuentes.app.main as m
    importlib.reload(m)
    return TestClient(m.app), out


@pytest.mark.parametrize("tid,cred", [("LA", {"client_id": "rutas-ingesta", "secret": "dev-secret"}),
                                      ("RS", {"api_key": "rs-dev-key"}), ("MY", {"api_key": "my-dev-key"})])
def test_clientes_recorren_todo_el_paginado(fuentes, tid, cred, monkeypatch):
    from rutas_comun import clientes
    monkeypatch.setattr(clientes.time, "sleep", lambda s: None)
    c, out = fuentes
    data = json.loads(clientes.extraer(tid, "2026-01-12", "", cred, client=c))
    esperado = json.loads((out / "portales" / tid / f"{tid}_20260112.json").read_text())
    assert len(data) == len(esperado) > 0


def test_guardar_portal_idempotente_y_cuarentena(fuentes, tmp_path, monkeypatch):
    from rutas_comun.landing import guardar_portal
    from rutas_del_sur.portales import ContratoRoto
    from simulador.caos.inc02_columnas_renombradas import renombrar

    monkeypatch.setenv("RUTAS_LANDING_LOCAL", str(tmp_path))
    _, out = fuentes
    f = sorted((out / "portales/TN").glob("*.csv"))[0]
    a = guardar_portal("TN", "2026-01-05", f.name, f.read_bytes())
    b = guardar_portal("TN", "2026-01-05", f.name + ".retry", f.read_bytes())   # incidente 7: reintento
    assert a["accion"] == "escrito" and b["accion"] == "ya_estaba"
    assert len(list(tmp_path.rglob("*.jsonl"))) == 1
    roto = renombrar(f)
    with pytest.raises(ContratoRoto):
        guardar_portal("TN", "2026-01-05", roto.name, roto.read_bytes())
    assert list((tmp_path / "cuarentena/TN").glob("*.error.txt"))


def test_dag_portal_RS_de_punta_a_punta(fuentes, dagbag, tmp_path, monkeypatch):
    """Equivalente a `airflow dags test portal_RS`: corre el DAG real y deja crudo + normalizado en la landing."""
    import portales as mod
    _, out = fuentes
    # la respuesta de la API = el archivo del día (el cliente HTTP ya se prueba arriba contra la API simulada)
    monkeypatch.setattr(mod.clientes, "extraer",
                        lambda tid, fecha, base, cred: (out / "portales" / tid / f"{tid}_{fecha.replace('-', '')}.json").read_bytes())
    monkeypatch.setenv("RUTAS_LANDING_LOCAL", str(tmp_path))
    monkeypatch.setenv("AIRFLOW_VAR_FUENTES_URL", "http://fuentes")
    monkeypatch.setenv("AIRFLOW_VAR_RS_API_KEY", "rs-dev-key")
    dr = mod.portal_RS.test(run_conf={"fecha": "2026-01-12"})
    assert dr.state == "success"
    assert list(tmp_path.glob("portales_norm/RS/fecha=2026-01-12/*.jsonl"))
