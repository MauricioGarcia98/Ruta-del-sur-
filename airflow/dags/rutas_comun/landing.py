"""Escritura idempotente en la landing (Volume de Unity Catalog) con manifiesto y cuarentena.

Layout:  /Volumes/<cat_operaciones>/raw/landing/
           portales/<TID>/fecha=YYYY-MM-DD/<sha16>__<archivo original>      ← crudo, tal cual llegó
           portales_norm/<TID>/fecha=YYYY-MM-DD/<sha16>.jsonl              ← normalizado (lo lee Auto Loader)
           cuarentena/<TID>/<sha16>__<archivo>  + .error.txt              ← no cumplió el contrato de datos
Idempotencia (incidente 7): el nombre depende del CONTENIDO; si ya existe, no se vuelve a escribir.
"""

from __future__ import annotations

import io
import os
from pathlib import Path

AZURE_DATABRICKS_SCOPE = "2ff814a6-3304-4ab8-85cb-cd0e6f879c1d/.default"  # resource ID fijo de Azure Databricks


class LandingLocal:
    def __init__(self, raiz: str):
        self.raiz = Path(raiz)

    def existe(self, rel: str) -> bool:
        return (self.raiz / rel).exists()

    def escribir(self, rel: str, data: bytes) -> str:
        p = self.raiz / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return str(p)


class LandingVolume:
    def __init__(self, catalogo: str):
        from databricks.sdk import WorkspaceClient

        host = os.environ.get("DATABRICKS_HOST") or _var("databricks_host")
        token = os.environ.get("DATABRICKS_TOKEN") or token_databricks()
        self.w = WorkspaceClient(host=host, token=token)
        self.base = f"/Volumes/{catalogo}/raw/landing"

    def existe(self, rel: str) -> bool:
        try:
            self.w.files.get_metadata(f"{self.base}/{rel}")
            return True
        except Exception:  # noqa: BLE001 - NotFound
            return False

    def escribir(self, rel: str, data: bytes) -> str:
        p = f"{self.base}/{rel}"
        self.w.files.upload(p, io.BytesIO(data), overwrite=True)
        return p


def _var(nombre: str) -> str:
    from airflow.sdk import Variable
    return Variable.get(nombre)


def token_databricks() -> str:
    """Token de Entra ID para Azure Databricks con la identidad del pod (workload identity). Sin PAT."""
    from azure.identity import DefaultAzureCredential
    return DefaultAzureCredential().get_token(AZURE_DATABRICKS_SCOPE).token


def landing():
    if os.getenv("RUTAS_LANDING_LOCAL"):
        return LandingLocal(os.environ["RUTAS_LANDING_LOCAL"])
    return LandingVolume(os.getenv("RUTAS_CAT_OPERACIONES", "rds_operaciones_dev"))


def guardar_portal(tid: str, fecha: str, original: str, data: bytes) -> dict:
    """Valida el contrato, guarda crudo + normalizado. Devuelve qué hizo (para los logs y el XCom)."""
    from rutas_del_sur import portales as P

    rel = P.nombre_landing(tid, fecha, original, data)
    h = P.sha(data)[:16]
    lnd = landing()
    norm_rel = f"portales_norm/{tid}/fecha={fecha}/{h}.jsonl"
    if lnd.existe(norm_rel):
        return {"accion": "ya_estaba", "archivo": original, "sha": h}
    contrato = os.getenv("RUTAS_CONTRATO_DATOS")
    try:
        norm = P.normalizar(tid, data, original, P.contrato(Path(contrato)) if contrato else None)
    except P.ContratoRoto as e:
        lnd.escribir(f"cuarentena/{tid}/{h}__{Path(original).name}", data)
        lnd.escribir(f"cuarentena/{tid}/{h}__{Path(original).name}.error.txt", str(e).encode())
        raise
    lnd.escribir(rel, data)
    lnd.escribir(norm_rel, norm.jsonl())
    return {"accion": "escrito", "archivo": original, "sha": h, "filas": len(norm.filas)}
