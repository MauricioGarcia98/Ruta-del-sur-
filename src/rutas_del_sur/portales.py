"""Normalización de los reportes de estado de cada transportista a un formato común (JSONL), validando su contrato.

Regla: Airflow normaliza FORMATO (encoding, Excel, paginado, fechas a texto ISO) pero NO interpreta contenido: los
estados quedan con el texto original del transportista (el mapeo a un estado canónico vive en silver, versionado).
Cada fila conserva de dónde vino (_archivo, _fila) para poder auditarla.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONTRATO = ROOT / "contratos" / "datos" / "transportistas.yml"


class ContratoRoto(ValueError):
    """El archivo no cumple el contrato de datos (columnas faltantes / renombradas)."""


@dataclass
class Normalizado:
    transportista: str
    filas: list[dict]
    sha256: str
    archivo: str

    def jsonl(self) -> bytes:
        return "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in self.filas).encode()


def contrato(path: Path = CONTRATO) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["transportistas"]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def nombre_landing(tid: str, fecha: str, original: str, data: bytes) -> str:
    """Nombre determinístico: el mismo contenido → el mismo nombre (un reintento sobrescribe, no duplica)."""
    return f"portales/{tid}/fecha={fecha}/{sha(data)[:16]}__{Path(original).name}"


def _validar(tid: str, header: list[str], c: dict) -> None:
    faltan = [x for x in c["columnas"] if x not in header]
    if faltan:
        sobran = [x for x in header if x not in c["columnas"]]
        raise ContratoRoto(f"{tid}: faltan columnas {faltan}; llegaron columnas no pactadas {sobran}")


def _fila(tid, archivo, i, guia, ts, tz, estado, intento, chofer) -> dict:
    return {"transportista": tid, "guia": str(guia).strip(), "ts_texto": ts, "tz": tz, "estado_original": str(estado).strip(),
            "intento": int(intento), "chofer_id": str(chofer).strip(), "_archivo": archivo, "_fila": i}


def normalizar(tid: str, data: bytes, archivo: str, c: dict | None = None) -> Normalizado:
    c = (c or contrato())[tid]
    filas: list[dict] = []
    if c["formato"] == "csv":
        txt = data.decode(c["encoding"])
        rows = list(csv.reader(io.StringIO(txt), delimiter=c["separador"]))
        header, body = rows[0], rows[1:]
        _validar(tid, header, c)
        ix = {h: k for k, h in enumerate(header)}
        for i, r in enumerate(body, start=2):
            if tid == "TN":
                filas.append(_fila(tid, archivo, i, r[ix["guia"]], r[ix["fecha_hora"]], c["tz"], r[ix["estado"]],
                                   r[ix["nro_intento"]], r[ix["chofer"]]))
            else:  # CL: fecha dd/mm/aaaa + hora separada
                d = datetime.strptime(f"{r[ix['Fecha']]} {r[ix['Hora']]}", "%d/%m/%Y %H:%M")
                filas.append(_fila(tid, archivo, i, r[ix["Nº Guía"]], d.isoformat(sep=" "), c["tz"], r[ix["Situación"]],
                                   r[ix["Intento"]], r[ix["Repartidor"]]))
    elif c["formato"] == "xlsx":
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
        rows = list(ws.iter_rows(values_only=True))
        h = c["fila_encabezado"] - 1
        header = [str(x) if x is not None else "" for x in rows[h]]
        _validar(tid, header, c)
        ix = {x: k for k, x in enumerate(header)}
        for i, r in enumerate(rows[h + 1:], start=h + 2):
            if not r or r[0] is None or str(r[0]).startswith("Total"):
                continue  # filas vacías y el pie "Total de registros" de las celdas combinadas
            if tid == "EP":
                f = r[ix["Fecha"]]
                f = f.date().isoformat() if hasattr(f, "date") else str(f)[:10]
                filas.append(_fila(tid, archivo, i, r[ix["Guía"]], f"{f} {r[ix['Hora']]}:00", c["tz"], r[ix["Estado"]],
                                   r[ix["Intento"]], r[ix["Chofer"]]))
            else:
                d = datetime.strptime(str(r[ix["FECHA Y HORA"]]), "%d/%m/%Y %H:%M")
                filas.append(_fila(tid, archivo, i, r[ix["GUIA"]], d.isoformat(sep=" "), c["tz"], r[ix["RESULTADO"]],
                                   r[ix["INTENTO"]], r[ix["CHOFER"]]))
    else:  # json (APIs): lista de objetos
        items = json.loads(data)
        if items:
            _validar(tid, list(items[0].keys()), c)
        for i, r in enumerate(items, start=1):
            filas.append(_fila(tid, archivo, i, r["tracking"], r["event_time_utc"], c["tz"], r["status"], r["attempt"],
                               r["driver"]))
    return Normalizado(tid, filas, sha(data), archivo)
