"""Zonas horarias. Toda la plataforma guarda UTC; las fuentes no siempre.

El WMS (SQL Server) guarda `datetime` SIN zona horaria con la hora local del depósito. Argentina no tiene horario de
verano desde 2009 (UTC-3 fijo), pero el depósito de Mendoza usa un servidor configurado con la zona de Santiago de
Chile (America/Santiago), que SÍ cambia de horario: ese es el incidente 4.
"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

AR = ZoneInfo("America/Argentina/Buenos_Aires")
TZ_SERVIDOR_WMS = {"DEP-AMBA": "America/Argentina/Buenos_Aires", "DEP-COR": "America/Argentina/Cordoba",
                   "DEP-ROS": "America/Argentina/Buenos_Aires", "DEP-MZA": "America/Santiago"}


def local_naive_a_utc(ts: datetime, tz: str) -> datetime:
    """Interpreta un datetime sin zona como hora local de `tz` y lo pasa a UTC (naive)."""
    return ts.replace(tzinfo=ZoneInfo(tz)).astimezone(UTC).replace(tzinfo=None)


def utc_a_local_naive(ts: datetime, tz: str) -> datetime:
    return ts.replace(tzinfo=UTC).astimezone(ZoneInfo(tz)).replace(tzinfo=None)


def horas_habiles(desde_local: datetime, hasta_local: datetime, no_habiles: set) -> float:
    """Horas entre dos momentos SIN computar los días no hábiles intermedios (domingos y feriados nacionales).

    Es como los contratos definen el SLA ("dentro de las 24 horas desde el despacho, sin computar domingos ni feriados
    nacionales") y como Comercial define la promesa. Se descuentan 24 h por cada día no hábil estrictamente entre las
    dos fechas. dbt hace lo mismo con `dim_calendario` (macro `horas_habiles`).
    """
    from datetime import timedelta

    h = (hasta_local - desde_local).total_seconds() / 3600
    d = desde_local.date() + timedelta(days=1)
    while d < hasta_local.date():
        if d.weekday() == 6 or d in no_habiles:
            h -= 24
        d += timedelta(days=1)
    return h
