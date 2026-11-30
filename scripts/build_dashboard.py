"""Genera el dashboard AI/BI del directorio (src/dashboards/directorio_<target>.lvdash.json) sobre las Metric Views.

    python scripts/build_dashboard.py               # genera dev, prod y demo
    python scripts/build_dashboard.py --probar demo # además ejecuta cada consulta contra el warehouse
Las métricas salen de las Metric Views (mv_sla, mv_costo): el dashboard, Genie y el agente dan el MISMO número.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "dashboards"


def datasets(op: str, fin: str) -> dict[str, str]:
    return {
        "ds_sla": f"SELECT `Mes` AS mes, MEASURE(`Porcentaje tarde`) * 100 AS pct_tarde, MEASURE(`Porcentaje fuera de SLA`) * 100 AS pct_fuera_sla, "
                  f"MEASURE(`Entregas`) AS entregas FROM {op}.gold.mv_sla GROUP BY ALL ORDER BY mes",
        "ds_costo": f"SELECT `Mes` AS mes, MEASURE(`Costo por entrega`) AS costo_por_entrega, MEASURE(`Costo esperado por entrega`) AS costo_esperado, "
                    f"MEASURE(`Sobrefacturación`) AS sobrefacturacion FROM {fin}.gold.mv_costo GROUP BY ALL ORDER BY mes",
        "ds_causas": f"SELECT `Mes` AS mes, `Causa de la demora` AS causa, MEASURE(`Entregas tarde (cliente)`) AS entregas_tarde "
                     f"FROM {op}.gold.mv_sla WHERE `Causa de la demora` IS NOT NULL GROUP BY ALL ORDER BY mes",
        "ds_transportistas": f"SELECT s.transportista, t.razon_social, s.mes_servicio AS mes, sum(s.entregas) AS entregas, "
                             f"round(100 * sum(s.tarde_sla) / sum(s.entregas), 2) AS pct_fuera_sla, sum(s.ausentes_sin_visita) AS ausentes_sin_visita "
                             f"FROM {op}.gold.agg_sla_mensual s JOIN {fin}.gold.dim_transportista t USING (transportista) GROUP BY ALL",
        "ds_penalidades": f"SELECT p.transportista, t.razon_social, p.mes, cast(p.monto AS DOUBLE) AS monto, p.clausula, p.documento, p.tope_aplicado "
                          f"FROM {fin}.gold.penalidades_mensuales p JOIN {fin}.gold.dim_transportista t USING (transportista) "
                          f"WHERE p.mes IN (SELECT DISTINCT mes_servicio FROM {fin}.gold.conciliacion_facturas)",
        "ds_conciliacion": f"SELECT factura_id, transportista, numero, mes_servicio AS mes, cast(neto_facturado AS DOUBLE) AS neto_facturado, "
                           f"cast(neto_esperado AS DOUBLE) AS neto_esperado, cast(diferencia AS DOUBLE) AS diferencia, "
                           f"cast(reentregas_fantasma AS DOUBLE) AS reentregas_fantasma, cast(efecto_tarifa AS DOUBLE) AS efecto_tarifa, estado "
                           f"FROM {fin}.gold.conciliacion_facturas ORDER BY abs(diferencia) DESC",
    }


def campo(nombre: str, expr: str | None = None) -> dict:
    return {"name": nombre, "expression": expr or f"`{nombre}`"}


def widget(nombre, ds, fields, spec, x, y, w, h):
    return {"widget": {"name": nombre, "queries": [{"name": "main_query", "query": {"datasetName": ds, "fields": fields, "disaggregated": False}}],
                       "spec": spec}, "position": {"x": x, "y": y, "width": w, "height": h}}


def linea(nombre, ds, x_col, ys, titulo, x, y, w=6, h=6):
    fields = [campo(x_col)] + [campo(f"sum({c})", f"SUM(`{c}`)") for c, _ in ys]
    return widget(nombre, ds, fields, {
        "version": 3, "widgetType": "line",
        "encodings": {"x": {"fieldName": x_col, "scale": {"type": "categorical"}, "displayName": "Mes"},
                      "y": {"scale": {"type": "quantitative"}, "fields": [{"fieldName": f"sum({c})", "displayName": d} for c, d in ys]}},
        "frame": {"title": titulo, "showTitle": True}}, x, y, w, h)


def dashboard(target: str) -> dict:
    op, fin = f"rds_operaciones_{target}", f"rds_finanzas_{target}"
    ds = [{"name": k, "displayName": k.replace("ds_", "").replace("_", " "), "queryLines": [v]} for k, v in datasets(op, fin).items()]
    texto = {"widget": {"name": "titulo", "multilineTextboxSpec": {"lines": [
        "# Rutas del Sur — costo y cumplimiento de entregas\n",
        "Las tres preguntas del directorio: **¿por qué subió el costo por entrega?**, **¿de quién es la culpa de las entregas tarde?** "
        "y **¿cuánto le podemos reclamar a cada transportista según su contrato?** Todas las métricas salen de las Metric Views "
        "(las mismas que usan Genie y el agente de reclamos). Horas hábiles; noviembre está incompleto y sin facturar."]}},
        "position": {"x": 0, "y": 0, "width": 12, "height": 3}}
    layout = [
        texto,
        linea("costo", "ds_costo", "mes", [("costo_por_entrega", "Facturado por entrega"), ("costo_esperado", "Lo que correspondía")],
              "Costo por entrega (ARS): facturado vs. contrato", 0, 3),
        linea("tarde", "ds_sla", "mes", [("pct_tarde", "% tarde (promesa al cliente)"), ("pct_fuera_sla", "% fuera de SLA (transportista)")],
              "Entregas tarde (%)", 6, 3),
        widget("causas", "ds_causas", [campo("mes"), campo("causa"), campo("sum(entregas_tarde)", "SUM(`entregas_tarde`)")], {
            "version": 3, "widgetType": "bar",
            "encodings": {"x": {"fieldName": "mes", "scale": {"type": "categorical"}, "displayName": "Mes"},
                          "y": {"fieldName": "sum(entregas_tarde)", "scale": {"type": "quantitative"}, "displayName": "Entregas tarde"},
                          "color": {"fieldName": "causa", "scale": {"type": "categorical"}, "displayName": "Causa"}},
            "frame": {"title": "¿De quién es la culpa? Entregas tarde por causa", "showTitle": True}}, 0, 9, 6, 7),
        widget("penalidades", "ds_penalidades", [campo("razon_social"), campo("sum(monto)", "SUM(`monto`)")], {
            "version": 3, "widgetType": "bar",
            "encodings": {"x": {"fieldName": "razon_social", "scale": {"type": "categorical"}, "displayName": "Transportista"},
                          "y": {"fieldName": "sum(monto)", "scale": {"type": "quantitative"}, "displayName": "Penalidad (ARS)"}},
            "frame": {"title": "Penalidades que corresponden según contrato (ene-oct)", "showTitle": True}}, 6, 9, 6, 7),
        widget("transportistas", "ds_transportistas", [campo("razon_social"), campo("mes"), campo("sum(pct_fuera_sla)", "SUM(`pct_fuera_sla`)")], {
            "version": 3, "widgetType": "line",
            "encodings": {"x": {"fieldName": "mes", "scale": {"type": "categorical"}, "displayName": "Mes"},
                          "y": {"fieldName": "sum(pct_fuera_sla)", "scale": {"type": "quantitative"}, "displayName": "% fuera de SLA"},
                          "color": {"fieldName": "razon_social", "scale": {"type": "categorical"}, "displayName": "Transportista"}},
            "frame": {"title": "Cumplimiento del SLA por transportista", "showTitle": True}}, 0, 16, 12, 7),
        widget("conciliacion", "ds_conciliacion", [campo(c) for c in ["numero", "transportista", "mes", "neto_facturado", "neto_esperado",
                                                                       "diferencia", "reentregas_fantasma", "efecto_tarifa", "estado"]], {
            "version": 2, "widgetType": "table",
            "encodings": {"columns": [{"fieldName": c, "displayName": d} for c, d in [
                ("numero", "Factura"), ("transportista", "Transp."), ("mes", "Mes"), ("neto_facturado", "Facturado"),
                ("neto_esperado", "Esperado"), ("diferencia", "Diferencia"), ("reentregas_fantasma", "Reentregas sin intento"),
                ("efecto_tarifa", "Efecto tarifa"), ("estado", "Estado")]]},
            "frame": {"title": "Conciliación de facturas PDF (leídas con IA) contra entregas reales", "showTitle": True}}, 0, 23, 12, 8),
    ]
    return {"datasets": ds, "pages": [{"name": "directorio", "displayName": "Directorio", "layout": layout,
                                        "pageType": "PAGE_TYPE_CANVAS"}]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probar", metavar="TARGET")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for t in ["dev", "prod", "demo"]:
        (OUT / f"directorio_{t}.lvdash.json").write_text(json.dumps(dashboard(t), indent=1, ensure_ascii=False))
    if a.probar:
        sys.path.insert(0, str(ROOT))
        from databricks.sdk import WorkspaceClient

        from agentes.comun import sql
        w = WorkspaceClient()
        for k, q in datasets(f"rds_operaciones_{a.probar}", f"rds_finanzas_{a.probar}").items():
            filas = sql(w, q)
            print(f"{k}: {len(filas)} filas · {filas[0] if filas else '—'}")


if __name__ == "__main__":
    main()
