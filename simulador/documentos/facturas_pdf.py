"""Facturas de transportistas en PDF: resumen por zona y peso + anexo con el detalle de reentregas facturadas.

- Los transportistas que mandan por SFTP o API emiten un PDF "digital" (texto seleccionable).
- Los que mandan por mail (FC, ED) mandan una factura ESCANEADA: imagen torcida, con ruido, sello y firma: el texto solo
  se recupera con OCR (ai_parse_document).
Montos en formato argentino ("$ 1.234.567,89"). La factura del mes en curso todavía no existe.
"""

from __future__ import annotations

import hashlib
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from rutas_del_sur.montos import fmt_ars
from simulador import config as C

ESCANEADAS = {"FC", "ED"}
BANDA_TXT = ["hasta 5 kg", "5 a 20 kg", "más de 20 kg"]


def _filas(f: dict, lineas: list[dict]) -> tuple[list, list]:
    resumen = [["Ciudad", "Zona", "Peso", "Cantidad", "Tarifa unitaria", "Subtotal"]]
    for r in f["resumen"]:
        resumen.append([r["ciudad"], r["tier"], BANDA_TXT[r["banda_peso"]], f"{r['cantidad']:,}".replace(",", "."),
                        fmt_ars(r["tarifa"]), fmt_ars(r["cantidad"] * r["tarifa"])])
    tot_re = sum(ln["monto"] for ln in lineas)
    if lineas:
        resumen.append(["Reentregas (ver anexo)", "", "", str(len(lineas)), "", fmt_ars(tot_re)])
    anexo = [["Guía", "Fecha", "Zona", "Concepto", "Importe"]]
    for ln in sorted(lineas, key=lambda x: (x["fecha"], x["guia"])):
        anexo.append([ln["guia"], ln["fecha"].strftime("%d/%m/%Y"), ln["zona"], ln["concepto"], fmt_ars(ln["monto"])])
    return resumen, anexo


def digital(f: dict, lineas: list[dict], p: Path) -> None:
    ss = getSampleStyleSheet()
    resumen, anexo = _filas(f, lineas)
    sty = TableStyle([("GRID", (0, 0), (-1, -1), 0.3, "#777"), ("BACKGROUND", (0, 0), (-1, 0), "#ddd"),
                      ("FONTSIZE", (0, 0), (-1, -1), 8), ("ALIGN", (3, 1), (-1, -1), "RIGHT")])
    story = [
        Paragraph(f"<b>{f['razon_social']}</b> — CUIT {f['cuit']} — IVA Responsable Inscripto", ss["Normal"]),
        Paragraph(f"<b>FACTURA A</b> N° {f['numero']} &nbsp;&nbsp; Fecha de emisión: {f['emision']:%d/%m/%Y}", ss["Heading2"]),
        Paragraph("Cliente: RUTAS DEL SUR S.A. — CUIT 30-71000111-8 — Av. Corrientes 1234, CABA", ss["Normal"]),
        Paragraph(f"Período de servicio: {f['mes_servicio'][5:]}/{f['mes_servicio'][:4]} — Contrato {f['contrato']}", ss["Normal"]),
        Spacer(1, 8), Table(resumen, style=sty, repeatRows=1), Spacer(1, 8),
        Table([["Importe neto gravado", fmt_ars(f["neto"])], ["IVA 21 %", fmt_ars(f["iva"])], ["TOTAL", fmt_ars(f["total"])]],
              style=TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("FONTNAME", (0, 2), (-1, 2), "Helvetica-Bold"),
                                ("ALIGN", (1, 0), (1, -1), "RIGHT")]), hAlign="RIGHT"),
        Spacer(1, 6), Paragraph(f"CAE N° 7{int(hashlib.md5(f['numero'].encode()).hexdigest(), 16) % 10**13:013d} — Vto. CAE: 10 días", ss["Normal"]),
    ]
    if len(anexo) > 1:
        story += [Spacer(1, 14), Paragraph("ANEXO — Detalle de reentregas facturadas", ss["Heading3"]),
                  Table(anexo, style=sty, repeatRows=1)]
    SimpleDocTemplate(str(p), pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm, title=f"Factura {f['numero']}").build(story)


def _font(size: int):
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def escaneada(f: dict, lineas: list[dict], p: Path, torcida: float | None = None) -> None:
    """Dibuja la factura como imagen (150 dpi), la tuerce, le agrega ruido y un sello, y la guarda como PDF de imágenes."""
    rng = random.Random(f["factura_id"] + str(torcida))
    resumen, anexo = _filas(f, lineas)
    W, Hh = 1240, 1754
    filas = [("h", f"{f['razon_social']}  CUIT {f['cuit']}"), ("H", f"FACTURA A  N° {f['numero']}"),
             ("t", f"Fecha: {f['emision']:%d/%m/%Y}    Período: {f['mes_servicio'][5:]}/{f['mes_servicio'][:4]}"),
             ("t", "Cliente: RUTAS DEL SUR S.A.  CUIT 30-71000111-8"), ("t", "")]
    filas += [("r", r) for r in resumen]
    filas += [("t", ""), ("t", f"Neto gravado: {fmt_ars(f['neto'])}"), ("t", f"IVA 21%: {fmt_ars(f['iva'])}"),
              ("H", f"TOTAL: {fmt_ars(f['total'])}")]
    if len(anexo) > 1:
        filas += [("t", ""), ("h", "ANEXO - Detalle de reentregas facturadas")] + [("r", r) for r in anexo]
    pages, y, img = [], 0, None
    fh, fb, ft = _font(30), _font(24), _font(19)
    for kind, val in filas:
        if img is None or y > Hh - 120:
            img = Image.new("L", (W, Hh), 248)
            pages.append(img)
            y = 90
        d = ImageDraw.Draw(img)
        if kind == "r":
            cols = [90, 330, 470, 640, 800, 1000] if len(val) == 6 else [90, 360, 560, 760, 960]
            for x, v in zip(cols, val, strict=False):
                d.text((x, y), str(v), fill=25, font=ft)
            y += 30
        else:
            d.text((90, y), val, fill=10, font=fh if kind == "H" else fb if kind == "h" else ft)
            y += 46 if kind in "Hh" else 32
    out = []
    for i, im in enumerate(pages):
        d = ImageDraw.Draw(im)
        if i == 0:  # sello de recepción
            d.ellipse((820, 80, 1140, 260), outline=90, width=5)
            d.text((870, 140), "RECIBIDO", fill=90, font=_font(40))
            d.text((880, 195), f"{f['emision']:%d/%m/%Y}", fill=90, font=_font(26))
        ang = torcida if torcida is not None else rng.uniform(-1.8, 1.8)
        im = im.rotate(ang, expand=False, fillcolor=235, resample=Image.BICUBIC)
        px = im.load()
        for _ in range(9000):  # polvo del escáner
            px[rng.randrange(W), rng.randrange(Hh)] = rng.randint(80, 200)
        out.append(im.filter(ImageFilter.GaussianBlur(0.6)).convert("RGB"))
    out[0].save(p, "PDF", resolution=150, save_all=True, append_images=out[1:])


def generar_todas(ds, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    por_f: dict[str, list] = {}
    for ln in ds.facturas_lineas:
        por_f.setdefault(ln["factura_id"], []).append(ln)
    ps = []
    for f in ds.facturas:
        p = out / f"{f['transportista']}_{f['mes_servicio']}_{f['numero']}.pdf"
        (escaneada if f["transportista"] in ESCANEADAS else digital)(f, por_f.get(f["factura_id"], []), p)
        ps.append(p)
    return ps


if __name__ == "__main__":
    from simulador.empresa import simular
    from simulador.escenario import historia
    print(len(generar_todas(simular(historia(), escala=0.01), C.SALIDA / "documentos" / "facturas")))
