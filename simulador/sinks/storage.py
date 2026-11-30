"""Sube archivos a Azure Storage, como los dejarían los sistemas externos:

  - contenedor `sftp`  (ADLS con SFTP habilitado): portales de TN, CL y EP — cada uno en su carpeta de usuario SFTP
  - contenedor `documentos` ("SharePoint" de Legales y Cuentas a pagar): contratos/, adendas y facturas/

    python -m simulador.sinks.storage portales|documentos|todo
Autenticación: DefaultAzureCredential (OIDC en GitHub Actions, `az login` en local). Sin claves.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from simulador import config as C

SFTP = {"TN": "transportes-norte", "CL": "correo-litoral", "EP": "expreso-pampa"}


def _svc():
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import BlobServiceClient
    return BlobServiceClient(f"https://{os.environ['STORAGE_ACCOUNT']}.blob.core.windows.net", DefaultAzureCredential())


def _subir(cont: str, base: Path, files, prefijo=lambda p: p) -> int:
    cc = _svc().get_container_client(cont)
    n = 0
    for f in files:
        cc.upload_blob(prefijo(f.relative_to(base).as_posix()), f.read_bytes(), overwrite=True)
        n += 1
    return n


def portales() -> None:
    for tid, usuario in SFTP.items():
        base = C.SALIDA / "portales" / tid
        n = _subir("sftp", base, sorted(base.iterdir()), lambda p, u=usuario: f"{u}/salida/{p}")
        print(f"SFTP {usuario}: {n} archivos")


def documentos() -> None:
    base = C.SALIDA / "documentos"
    n = _subir("documentos", base, sorted(x for x in base.rglob("*.pdf")))
    print(f"documentos: {n} PDF")


if __name__ == "__main__":
    a = sys.argv[1] if len(sys.argv) > 1 else "todo"
    if a in ("portales", "todo"):
        portales()
    if a in ("documentos", "todo"):
        documentos()
