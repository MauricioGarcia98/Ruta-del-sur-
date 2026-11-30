from datetime import date, datetime

import pytest

from rutas_del_sur import contratos as ctr
from rutas_del_sur import penalidades as P
from rutas_del_sur.tiempo import horas_habiles, local_naive_a_utc
from simulador import config as C

CONTRATOS = ctr.cargar(C.DATA / "contratos.yml")


def test_porcentaje_con_tolerancia_y_tope():
    pen = {"tipo": "porcentaje", "valor": 20, "tolerancia_pct": 5, "tope_pct_factura": 8}
    r = P.calcular(pen, entregas=1000, tarde=80, total_facturado=5_000_000, tarifa_tarde_total=80 * 5000)
    assert r.tolerancia_entregas == 50 and r.excedentes == 30
    assert r.monto == pytest.approx(30 * 5000 * 0.20)
    r2 = P.calcular(pen, entregas=1000, tarde=900, total_facturado=1_000_000, tarifa_tarde_total=900 * 5000)
    assert r2.tope_aplicado and r2.monto == 80_000


def test_monto_fijo_ajusta_ipc():
    pen = {"tipo": "monto_fijo", "valor": 1800, "ajusta_ipc": True, "tolerancia_pct": 0, "tope_pct_factura": 10}
    r = P.calcular(pen, 500, 10, 10_000_000, factor_ipc=1.2)
    assert r.monto == pytest.approx(10 * 1800 * 1.2)


def test_escalonada_toma_tramo_mas_exigente():
    pen = CONTRATOS["LA"]["penalidad"]
    assert P.calcular(pen, 100, 4, 1_000_000).monto == 0              # 96 % cumple
    assert P.calcular(pen, 100, 6, 1_000_000).monto == 30_000         # 94 % → 3 %
    assert P.calcular(pen, 100, 12, 1_000_000).monto == 60_000        # 88 % → 6 %
    assert P.calcular(pen, 100, 30, 1_000_000).monto == 100_000       # 70 % → 10 % (= tope)


@pytest.mark.parametrize("pen", [
    {"tipo": "porcentaje", "valor": 2000, "tolerancia_pct": 5, "tope_pct_factura": 8},       # x100: unidades
    {"tipo": "monto_fijo", "valor": 18, "tolerancia_pct": 0, "tope_pct_factura": 10},          # en miles por error
    {"tipo": "porcentaje", "valor": 20, "tolerancia_pct": 5, "tope_pct_factura": 80},
    {"tipo": "otro", "tope_pct_factura": 5},
])
def test_guardrails_rechazan_parametros_absurdos(pen):
    with pytest.raises(P.ParametrosInvalidos):
        P.calcular(pen, 100, 10, 1000, tarifa_tarde_total=1000)


def test_adenda_reemplaza_clausula_desde_su_vigencia():
    tn = CONTRATOS["TN"]
    antes, despues = ctr.vigente(tn, date(2026, 6, 1)), ctr.vigente(tn, date(2026, 7, 1))
    assert antes.penalidad["valor"] == 20 and antes.adenda is None
    assert despues.penalidad["valor"] == 25 and despues.adenda == 1 and "Adenda N° 1" in despues.documento


def test_horas_habiles_no_cuenta_domingos_ni_feriados():
    sab = datetime(2026, 3, 21, 17)  # sábado
    lun = datetime(2026, 3, 23, 10)  # lunes 23/3 (feriado puente) → no se descuenta porque es el día de llegada
    assert horas_habiles(sab, lun, set()) == pytest.approx(41 - 24)
    mar = datetime(2026, 3, 24, 10)
    assert horas_habiles(sab, mar, {date(2026, 3, 23)}) == pytest.approx(65 - 48)


def test_wms_mendoza_en_hora_de_chile():
    # 10:00 en el servidor (America/Santiago, en invierno UTC-4) = 14:00 UTC, no 13:00
    assert local_naive_a_utc(datetime(2026, 7, 1, 10), "America/Santiago") == datetime(2026, 7, 1, 14)
    assert local_naive_a_utc(datetime(2026, 1, 15, 10), "America/Santiago") == datetime(2026, 1, 15, 13)
