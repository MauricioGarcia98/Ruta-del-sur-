from decimal import Decimal

import pytest

from rutas_del_sur.montos import fmt_ars, parse_monto


@pytest.mark.parametrize("txt,esperado", [
    ("$ 1.234.567,89", "1234567.89"), ("1,234,567.89", "1234567.89"), ("12,5", "12.5"), ("12,500", "12500"),
    ("1.234", "1234"), ("12.5", "12.5"), ("(1.234,50)", "-1234.50"), ("-$ 99,90", "-99.90"), ("ARS 3.600", "3600"),
    ("$3.600,00", "3600.00"), ("4.140,81", "4140.81"),
])
def test_parse_monto(txt, esperado):
    assert parse_monto(txt) == Decimal(esperado)


@pytest.mark.parametrize("txt", [None, "", "-", "abc"])
def test_parse_monto_vacios(txt):
    assert parse_monto(txt) is None


def test_fmt_ars_ida_y_vuelta():
    for v in (0, 1, 999.999, 1234567.891, -45.5):
        assert parse_monto(fmt_ars(v)) == Decimal(str(round(v + 0.0, 2))).quantize(Decimal("0.01"))
    assert fmt_ars(1234567.891) == "$ 1.234.567,89"
