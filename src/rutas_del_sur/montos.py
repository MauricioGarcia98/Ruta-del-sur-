"""Montos y números en formato argentino ("$ 1.234.567,89"), como llegan en facturas PDF, Excel y CSV de transportistas."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_LIMPIAR = re.compile(r"[^\d,.\-()]")


def parse_monto(texto: str | float | int | None) -> Decimal | None:
    """Convierte un monto escrito "a la argentina" (o con formato mezclado) en Decimal.

    Reglas, en orden:
      - None / vacío / "-" → None.
      - Paréntesis = negativo (notas de crédito): "(1.234,50)" → -1234.50.
      - Si tiene coma y punto, el último que aparece es el separador decimal ("1.234,5" y "1,234.5").
      - Si tiene solo coma: es decimal si hay 1-2 dígitos después ("12,5"); si hay 3, es separador de miles ("12,500").
      - Si tiene solo puntos: más de uno → miles ("1.234.567"); uno con exactamente 3 dígitos después → miles
        ("1.234"), si no → decimal ("12.5").
    """
    if texto is None:
        return None
    if isinstance(texto, int | float):
        return Decimal(str(texto))
    s = str(texto).strip()
    if s in {"", "-", "—"}:
        return None
    negativo = (s.startswith("(") and s.endswith(")")) or bool(re.match(r"^[^\d]*-", s)) or s.endswith("-")
    s = _LIMPIAR.sub("", s).strip("()-")
    if not s:
        return None
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        miles = "." if dec == "," else ","
        s = s.replace(miles, "").replace(dec, ".")
    elif "," in s:
        ent, _, frac = s.rpartition(",")
        s = s.replace(",", "") if len(frac) == 3 and s.count(",") >= 1 and ent else s.replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    elif "." in s:
        ent, _, frac = s.partition(".")
        if len(frac) == 3 and ent:
            s = ent + frac
    try:
        v = Decimal(s)
    except InvalidOperation:
        return None
    return -v if negativo else v


def fmt_ars(v: float | Decimal, decimales: int = 2) -> str:
    """1234567.891 → '$ 1.234.567,89' (como se imprime en las facturas)."""
    q = Decimal(str(v)).quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)
    ent, _, frac = f"{abs(q):,.{decimales}f}".partition(".")
    s = ent.replace(",", ".") + ("," + frac if decimales else "")
    return f"$ {'-' if q < 0 else ''}{s}"


def redondear(v: float | Decimal) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
