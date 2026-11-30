"""Escribe lo que generó el simulador con la forma y los defectos de cada sistema fuente.

data/sim/
  sistemas/oms/            snapshot + log de cambios (formato de Lakeflow Connect: _op, _commit_ts) — modo archivos
  sistemas/wms/            despachos con hora LOCAL sin zona (el servidor de Mendoza está en hora de Chile)
  sistemas/gps/            eventos JSON por día (duplicados, desordenados, saltos de 50 km, lotes offline)
  sistemas/erp/            export nocturno del asiento contable (CSV)
  sistemas/reclamos/       mensajes de WhatsApp / mail (JSON, sin etiquetas)
  portales/<TID>/          estados de entrega reportados por cada transportista, cada uno en su formato
  buzon/                   mails de los transportistas que reportan por correo (JSON + adjuntos)
  documentos/contratos/    PDF de contratos y adendas            (los escribe documentos/contratos_pdf.py)
  documentos/facturas/     PDF de facturas (algunas escaneadas)   (los escribe documentos/facturas_pdf.py)
  verdad/                  lo que la plataforma NO ve: entregas reales, penalidades y facturación correctas, etiquetas
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from rutas_del_sur.tiempo import TZ_SERVIDOR_WMS, utc_a_local_naive
from simulador.empresa import GPS_COLS, Dataset

ESTADO_TXT = {  # cómo llama cada transportista a cada resultado
    "TN": {"entregado": "ENTREGADO", "ausente": "AUSENTE", "rechazado": "RECHAZADO", "direccion_erronea": "DIR_INCORRECTA"},
    "CL": {"entregado": "Entregado", "ausente": "No se encontró destinatario", "rechazado": "Rechazado",
           "direccion_erronea": "Domicilio inexistente"},
    "EP": {"entregado": "OK", "ausente": "AUS", "rechazado": "RECH", "direccion_erronea": "DIR"},
    "LA": {"entregado": "delivered", "ausente": "recipient_absent", "rechazado": "refused", "direccion_erronea": "bad_address"},
    "RS": {"entregado": "DELIVERED", "ausente": "NOT_HOME", "rechazado": "REJECTED", "direccion_erronea": "WRONG_ADDRESS"},
    "MY": {"entregado": "entregado", "ausente": "ausente", "rechazado": "rechazado", "direccion_erronea": "direccion"},
    "FC": {"entregado": "Entregado", "ausente": "Ausente", "rechazado": "Rechazado", "direccion_erronea": "Dirección errónea"},
    "ED": {"entregado": "ENTREGADA", "ausente": "AUSENTE", "rechazado": "RECHAZADA", "direccion_erronea": "DIRECCION ERRONEA"},
}


def _json_default(o):
    if isinstance(o, datetime | date):
        return o.isoformat()
    raise TypeError(type(o))


def _parquet(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path, index=False, coerce_timestamps="us", allow_truncated_timestamps=True)


def oms(ds: Dataset, out: Path) -> None:
    """OMS: estado final + log de cambios estilo CDC (lo que Lakeflow Connect entrega: INSERT/UPDATE/DELETE)."""
    cols = ["orden_id", "cliente_id", "creada_utc", "ciudad", "zona_id", "lat", "lon", "peso_kg", "promesa_h", "guia",
            "canal_venta", "estado"]
    vivas = [{k: o[k] for k in cols} for o in ds.ordenes if not o["borrada"]]
    _parquet(vivas, out / "sistemas/oms/ordenes_snapshot.parquet")
    log = []
    for o in ds.ordenes:
        log.append({**{k: o[k] for k in cols}, "estado": "creada", "_op": "INSERT", "_commit_ts": o["creada_utc"]})
    estado_por = {o["orden_id"]: o for o in ds.ordenes}
    for ev in ds.ordenes_eventos:
        o = estado_por[ev["orden_id"]]
        row = {**{k: o[k] for k in cols}, "_commit_ts": ev["ts_utc"]}
        if ev["tipo"] == "delete":
            row.update(_op="DELETE")
        elif ev["tipo"] == "cancelacion":
            row.update(_op="UPDATE", estado="cancelada")
        else:  # cambio de dirección: se mueve unos cientos de metros
            row.update(_op="UPDATE", estado="creada", lat=round(o["lat"] + 0.004, 5), lon=round(o["lon"] - 0.003, 5))
        log.append(row)
    for o in ds.ordenes:
        if o["estado"] in ("entregado", "devuelto", "rechazado"):
            e_ts = o["creada_utc"] + timedelta(hours=72)
            log.append({**{k: o[k] for k in cols}, "_op": "UPDATE", "_commit_ts": e_ts})
    log.sort(key=lambda r: r["_commit_ts"])
    df = pd.DataFrame(log)
    df["_mes"] = df["_commit_ts"].dt.strftime("%Y-%m")
    for m, g in df.groupby("_mes"):
        _parquet(g.drop(columns="_mes").to_dict("records"), out / f"sistemas/oms/cdc/ordenes_{m}.parquet")
    _parquet(ds.ordenes_eventos, out / "sistemas/oms/ordenes_eventos.parquet")


def wms(ds: Dataset, out: Path) -> None:
    rows = []
    for d in ds.despachos:
        tz = TZ_SERVIDOR_WMS[d["deposito"]]
        rows.append({"despacho_id": d["despacho_id"], "orden_id": d["orden_id"], "deposito": d["deposito"],
                     "ola": d["ola"], "fecha_hora_despacho": utc_a_local_naive(d["desp_utc"], tz),  # SIN zona
                     "turno": "noche" if d["ola"] == 23 else "mañana" if d["ola"] < 13 else "tarde"})
    _parquet(rows, out / "sistemas/wms/despachos.parquet")


def gps(ds: Dataset, out: Path) -> None:
    por_dia = defaultdict(list)
    for ev in ds.gps:
        por_dia[ev[7].date()].append(dict(zip(GPS_COLS, ev, strict=True)))
    for d, evs in por_dia.items():
        evs.sort(key=lambda e: e["ts_recibido"])  # llegan en orden de RECEPCIÓN, no de ocurrencia
        p = out / f"sistemas/gps/{d:%Y/%m}/gps_{d:%Y%m%d}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8") as f:
            for e in evs:
                f.write(json.dumps(e, default=_json_default) + "\n")


def portales(ds: Dataset, out: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    por = defaultdict(list)
    for i in ds.intentos:
        por[(i["transportista"], (i["ts_utc"] - timedelta(hours=3)).date())].append(i)
    for (tid, d), ints in sorted(por.items()):
        st = ESTADO_TXT[tid]
        base = out / "portales" / tid
        base.mkdir(parents=True, exist_ok=True)
        if tid == "TN":  # CSV UTF-8 con coma
            with (base / f"TN_estados_{d:%Y%m%d}.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["guia", "fecha_hora", "estado", "nro_intento", "chofer"])
                for i in ints:
                    w.writerow([i["guia"], (i["ts_utc"] - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"),
                                st[i["resultado"]], i["n"], i["chofer_id"]])
        elif tid == "CL":  # CSV Latin-1 con punto y coma, fechas dd/mm/aaaa
            with (base / f"CL_{d:%d%m%Y}.csv").open("w", newline="", encoding="latin-1") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["Nº Guía", "Fecha", "Hora", "Situación", "Intento", "Repartidor"])
                for i in ints:
                    t = i["ts_utc"] - timedelta(hours=3)
                    w.writerow([i["guia"], t.strftime("%d/%m/%Y"), t.strftime("%H:%M"), st[i["resultado"]], i["n"],
                                i["chofer_id"]])
        elif tid == "EP":  # Excel con título y celdas combinadas
            wb = Workbook()
            ws = wb.active
            ws.title = "Estados"
            ws.merge_cells("A1:F1")
            ws["A1"] = f"EXPRESO PAMPA S.A. — Informe diario de entregas — {d:%d/%m/%Y}"
            ws["A1"].font = Font(bold=True, size=13)
            ws.merge_cells("A2:C2")
            ws["A2"] = "Cliente: RUTAS DEL SUR S.A."
            ws.merge_cells("D2:F2")
            ws["D2"] = "Uso interno"
            ws.append([])
            ws.append(["Guía", "Fecha", "Hora", "Estado", "Intento", "Chofer"])
            for i in ints:
                t = i["ts_utc"] - timedelta(hours=3)
                ws.append([i["guia"], t.date(), t.strftime("%H:%M"), st[i["resultado"]], i["n"], i["chofer_id"]])
            ws.merge_cells(start_row=ws.max_row + 2, start_column=1, end_row=ws.max_row + 2, end_column=6)
            ws.cell(ws.max_row, 1, f"Total de registros: {len(ints)}").alignment = Alignment(horizontal="right")
            wb.save(base / f"EP_informe_{d:%Y-%m-%d}.xlsx")
        elif tid in ("LA", "RS", "MY"):  # los sirve la API REST simulada (fuentes/), cada una con su paginado
            with (base / f"{tid}_{d:%Y%m%d}.json").open("w", encoding="utf-8") as f:
                json.dump([{"tracking": i["guia"], "event_time_utc": i["ts_utc"], "status": st[i["resultado"]],
                            "attempt": i["n"], "driver": i["chofer_id"]} for i in ints], f, default=_json_default)
        else:  # FC, ED: mail con Excel adjunto
            buz = out / "buzon" / tid
            buz.mkdir(parents=True, exist_ok=True)
            wb = Workbook()
            ws = wb.active
            ws.append(["GUIA", "FECHA Y HORA", "RESULTADO", "INTENTO", "CHOFER"])
            for i in ints:
                ws.append([i["guia"], (i["ts_utc"] - timedelta(hours=3)).strftime("%d/%m/%Y %H:%M"),
                           st[i["resultado"]], i["n"], i["chofer_id"]])
            adj = f"{tid}_entregas_{d:%Y%m%d}.xlsx"
            wb.save(buz / adj)
            (buz / f"{tid}_{d:%Y%m%d}.json").write_text(json.dumps({
                "message_id": f"<{tid}.{d:%Y%m%d}@{tid.lower()}.com.ar>", "from": f"operaciones@{tid.lower()}.com.ar",
                "subject": f"Informe de entregas {d:%d/%m/%Y}", "received": f"{d + timedelta(days=1)}T07:{len(ints) % 60:02d}:00Z",
                "attachments": [adj]}, ensure_ascii=False), encoding="utf-8")


def verdad(ds: Dataset, out: Path) -> None:
    v = out / "verdad"
    _parquet(ds.entregas, v / "entregas.parquet")
    _parquet([{**i} for i in ds.intentos], v / "intentos_con_visita_real.parquet")
    (v / "penalidades.json").write_text(json.dumps(ds.verdad_penalidades, indent=1, ensure_ascii=False, default=_json_default))
    (v / "facturacion.json").write_text(json.dumps(ds.verdad_facturacion, indent=1, ensure_ascii=False, default=_json_default))
    _parquet([{k: r[k] for k in r if k.startswith("etiqueta") or k in ("reclamo_id", "orden_id_real")} for r in ds.reclamos],
             v / "reclamos_etiquetas.parquet")
    lin = [{**ln} for ln in ds.facturas_lineas]
    _parquet(lin, v / "facturas_lineas_con_verdad.parquet")


def sistemas(ds: Dataset, out: Path) -> None:
    oms(ds, out)
    wms(ds, out)
    gps(ds, out)
    rec = [{k: r[k] for k in ("reclamo_id", "ts_utc", "canal", "cliente_id", "texto")} for r in ds.reclamos]
    _parquet(rec, out / "sistemas/reclamos/mensajes.parquet")
    erp = out / "sistemas/erp"
    erp.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(ds.erp).to_csv(erp / "asientos_fletes.csv", index=False, sep=";", decimal=",")
    _parquet(ds.choferes, out / "sistemas/maestros/choferes.parquet")
    fac = [{**{k: f[k] for k in f if k != "resumen"}, "cantidad_entregas": sum(r["cantidad"] for r in f["resumen"]),
            "subtotal_entregas": round(sum(r["cantidad"] * r["tarifa"] for r in f["resumen"]), 2)} for f in ds.facturas]
    _parquet(fac, out / "verdad/facturas_cabecera.parquet")


def escribir(ds: Dataset, out: Path, con_pdfs: bool = True) -> None:
    sistemas(ds, out)
    portales(ds, out)
    verdad(ds, out)
    if con_pdfs:
        from simulador.documentos import contratos_pdf, facturas_pdf
        contratos_pdf.generar_todos(out / "documentos" / "contratos")
        facturas_pdf.generar_todas(ds, out / "documentos" / "facturas")
