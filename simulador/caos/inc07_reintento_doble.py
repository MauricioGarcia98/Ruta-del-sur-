"""Incidente 7: Airflow reintenta la descarga de la API de Rápido Sur después de un timeout; el primer intento SÍ había
escrito el archivo. Quedan dos archivos con el mismo contenido y distinto nombre en la landing.

Defensa en dos capas: (1) el DAG escribe con nombre determinístico (transportista/fecha/hash del contenido) y registra
el hash en el manifiesto de la landing; (2) silver deduplica por (transportista, guia, intento, ts) aunque entre dos veces.
"""

import shutil

from simulador import config as C


def main() -> None:
    src = sorted((C.SALIDA / "portales/RS").glob("RS_*.json"))[-1]
    dst = src.with_name(src.stem + "_retry1.json")
    shutil.copy(src, dst)
    print(f"incidente 7: {dst.name} es copia de {src.name}")
