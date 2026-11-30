"""Cálculo determinístico de la penalidad mensual por incumplimiento de SLA de un transportista.

Es la función que el agente de reclamos invoca (vía la función de Unity Catalog `finanzas.calcular_penalidad`, que
implementa la misma lógica en SQL/Python) y la que usa el simulador para generar la "verdad". El agente NO hace
cuentas: trae los datos (Genie) y la cláusula (Knowledge Assistant) y esta función devuelve el monto.

Guardrails (incidente 6): el resultado nunca supera el tope contractual y se valida que los parámetros estén en
rango (un porcentaje de 2000 % o un monto fijo en centavos son errores de unidades, no penalidades).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from rutas_del_sur.montos import redondear


class ParametrosInvalidos(ValueError):
    pass


@dataclass
class ResultadoPenalidad:
    tipo: str
    entregas: int
    tarde_computables: int
    excluidas_fuerza_mayor: int
    cumplimiento_pct: float
    tolerancia_entregas: int
    excedentes: int
    monto_bruto: float
    tope: float
    monto: float
    tope_aplicado: bool
    detalle: str

    def dict(self) -> dict:
        return asdict(self)


def validar(pen: dict) -> None:
    t = pen.get("tipo")
    if t not in {"porcentaje", "monto_fijo", "escalonada"}:
        raise ParametrosInvalidos(f"tipo de penalidad desconocido: {t!r}")
    if not 0 < float(pen.get("tope_pct_factura", 0)) <= 30:
        raise ParametrosInvalidos("tope_pct_factura fuera de rango (0-30 %)")
    if t == "porcentaje" and not 0 < float(pen["valor"]) <= 100:
        raise ParametrosInvalidos("porcentaje por entrega fuera de rango (0-100 %): ¿unidades?")
    if t == "monto_fijo" and not 100 <= float(pen["valor"]) <= 100_000:
        raise ParametrosInvalidos("monto fijo por entrega fuera de rango (100-100.000 ARS): ¿unidades?")
    if not 0 <= float(pen.get("tolerancia_pct", 0)) <= 20:
        raise ParametrosInvalidos("tolerancia fuera de rango (0-20 %)")


def calcular(pen: dict, entregas: int, tarde: int, total_facturado: float, tarifa_tarde_total: float = 0.0,
             excluidas_fuerza_mayor: int = 0, factor_ipc: float = 1.0) -> ResultadoPenalidad:
    """Penalidad de un transportista en un mes.

    entregas: entregas computables del mes (ya sin las excluidas por fuerza mayor)
    tarde: entregas computables fuera de SLA
    total_facturado: total facturado del mes (base del tope y de la escalonada)
    tarifa_tarde_total: suma de la tarifa de las entregas tarde (para `porcentaje`)
    factor_ipc: IPC(mes anterior) / IPC(base) para montos fijos que ajustan
    """
    validar(pen)
    if entregas < 0 or tarde < 0 or tarde > entregas or total_facturado < 0:
        raise ParametrosInvalidos("conteos o montos negativos / tarde > entregas")
    tipo = pen["tipo"]
    cumplimiento = 100.0 * (1 - tarde / entregas) if entregas else 100.0
    tol = int(entregas * float(pen.get("tolerancia_pct", 0)) / 100)  # se trunca: la tolerancia es "hasta el X %"
    exced = max(0, tarde - tol)
    if tipo == "porcentaje":
        tarifa_media = tarifa_tarde_total / tarde if tarde else 0.0
        bruto = exced * tarifa_media * float(pen["valor"]) / 100
        det = f"{exced} entregas excedentes × tarifa media {tarifa_media:,.2f} × {pen['valor']} %"
    elif tipo == "monto_fijo":
        unit = float(pen["valor"]) * (factor_ipc if pen.get("ajusta_ipc") else 1.0)
        bruto = exced * unit
        det = f"{exced} entregas excedentes × ARS {unit:,.2f}"
    else:
        pct = 0.0
        for tr in sorted(pen["tramos"], key=lambda x: x["cumplimiento_menor_a"]):
            if cumplimiento < tr["cumplimiento_menor_a"]:
                pct = float(tr["pct_factura"])
                break
        bruto = total_facturado * pct / 100
        exced, tol = tarde, 0
        det = f"cumplimiento {cumplimiento:.2f} % → {pct} % de la factura"
    tope = total_facturado * float(pen["tope_pct_factura"]) / 100
    monto = min(bruto, tope)
    return ResultadoPenalidad(tipo, entregas, tarde, excluidas_fuerza_mayor, round(cumplimiento, 2), tol, exced,
                              float(redondear(bruto)), float(redondear(tope)), float(redondear(monto)),
                              bruto > tope, det)
