from datetime import date

import pytest

from rutas_del_sur import portales as P
from simulador.caos.inc02_columnas_renombradas import renombrar
from simulador.empresa import simular
from simulador.escenario import historia
from simulador.salida import portales


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    o = tmp_path_factory.mktemp("sim")
    portales(simular(historia(), escala=0.004, hasta=date(2026, 1, 12)), o)
    return o


@pytest.mark.parametrize("tid,glob", [("TN", "portales/TN/*.csv"), ("CL", "portales/CL/*.csv"), ("EP", "portales/EP/*.xlsx"),
                                      ("RS", "portales/RS/*.json"), ("FC", "buzon/FC/*.xlsx")])
def test_normaliza_cada_formato(out, tid, glob):
    f = sorted(out.glob(glob))[0]
    n = P.normalizar(tid, f.read_bytes(), f.name)
    assert n.filas and all(r["guia"].startswith("RDS") and r["intento"] >= 1 for r in n.filas)
    assert {r["tz"] for r in n.filas} == {"UTC" if tid == "RS" else "America/Argentina/Buenos_Aires"}


def test_latin1_se_lee_bien(out):
    f = sorted(out.glob("portales/CL/*.csv"))[0]
    estados = {r["estado_original"] for r in P.normalizar("CL", f.read_bytes(), f.name).filas}
    assert estados <= {"Entregado", "No se encontró destinatario", "Rechazado", "Domicilio inexistente"}


def test_incidente2_columnas_renombradas_rompen_el_contrato(out):
    f = renombrar(sorted(out.glob("portales/TN/*.csv"))[0])
    with pytest.raises(P.ContratoRoto, match="faltan columnas.*guia"):
        P.normalizar("TN", f.read_bytes(), f.name)


def test_nombre_landing_idempotente():
    a = P.nombre_landing("RS", "2026-01-02", "RS_20260102.json", b"[1]")
    b = P.nombre_landing("RS", "2026-01-02", "otro/RS_20260102.json", b"[1]")
    assert a == b and P.nombre_landing("RS", "2026-01-02", "RS_20260102.json", b"[2]") != a
