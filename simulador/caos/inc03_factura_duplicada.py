"""Incidente 3: la misma factura llega dos veces — la segunda escaneada torcida, con otro nombre de archivo.

El hash del archivo es distinto (no sirve como clave). El dedupe tiene que ser semántico: CUIT + número de factura
extraídos por ai_extract (y, si el número no se lee, CUIT + período + total).
"""

import json

from simulador import config as C


def main() -> None:
    import pandas as pd

    from simulador.documentos.facturas_pdf import escaneada

    cab = pd.read_parquet(C.SALIDA / "verdad/facturas_cabecera.parquet")
    f = cab[cab.transportista == "TN"].sort_values("mes_servicio").iloc[-1].to_dict()
    res = json.loads((C.SALIDA / "verdad/facturacion.json").read_text())
    f["resumen"] = []
    f["emision"] = pd.Timestamp(f["emision"]).date()
    lineas = []
    out = C.SALIDA / "documentos/facturas" / f"scan_{f['numero'].replace('-', '')}_reenvio.pdf"
    escaneada(f, lineas, out, torcida=4.5)
    print(f"incidente 3: factura {f['numero']} reenviada escaneada → {out} ({len(res)} facturas en la verdad)")
