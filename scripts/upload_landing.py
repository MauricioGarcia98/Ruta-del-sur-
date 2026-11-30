"""Carga inicial de la landing (Volume) y de los documentos SIN pasar por Airflow, con el mismo código de normalización.

Se usa (a) en el workspace de demostración sin Azure (modo_fuentes=archivos) y (b) para backfills masivos, donde
correr 330 días × 8 DAGs no tiene sentido. En operación normal, Airflow escribe exactamente las mismas rutas.

    python scripts/upload_landing.py --cat-operaciones rds_operaciones_demo --cat-finanzas rds_finanzas_demo [--solo gps,portales]
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "scripts")]

from publicos_a_landing import filas, jsonl  # noqa: E402

from rutas_del_sur import portales as P  # noqa: E402
from simulador import config as C  # noqa: E402


def archivos_landing(sim: Path) -> dict[str, bytes | Path]:
    """Mapa ruta-en-landing → contenido (bytes) o archivo local."""
    out: dict[str, bytes | Path] = {}
    for f in (sim / "sistemas/oms/cdc").glob("*.parquet"):
        out[f"sistemas/oms/cdc/{f.name}"] = f
    out["sistemas/wms/despachos.parquet"] = sim / "sistemas/wms/despachos.parquet"
    out["sistemas/maestros/choferes.parquet"] = sim / "sistemas/maestros/choferes.parquet"
    for f in (sim / "sistemas/gps").rglob("*.jsonl"):
        out[f"sistemas/gps/{f.relative_to(sim / 'sistemas/gps').as_posix()}"] = f
    # portales: normalizados con el código de Airflow, agrupados por transportista y mes (menos archivos chicos)
    por_mes: dict[tuple[str, str], list[dict]] = defaultdict(list)
    fuentes = [(tid, f) for tid in ["TN", "CL", "EP", "LA", "RS", "MY"] for f in sorted((sim / "portales" / tid).iterdir())]
    fuentes += [(tid, f) for tid in ["FC", "ED"] for f in sorted((sim / "buzon" / tid).glob("*.xlsx"))]
    for tid, f in fuentes:
        if f.suffix not in (".csv", ".xlsx", ".json") or "_v2" in f.name or "retry" in f.name:
            continue
        n = P.normalizar(tid, f.read_bytes(), f.name)
        for r in n.filas:
            por_mes[(tid, r["ts_texto"][:7])].append(r)
    for (tid, mes), rows in por_mes.items():
        out[f"portales_norm/{tid}/mes={mes}/carga_inicial.jsonl"] = jsonl(rows)
    import pandas as pd
    rec = pd.read_parquet(sim / "sistemas/reclamos/mensajes.parquet")
    out["reclamos/carga_inicial.jsonl"] = rec.to_json(orient="records", lines=True, date_format="iso", force_ascii=False).encode()
    for k, rows in filas().items():
        out[f"publicos/{k}/carga_inicial.jsonl"] = jsonl(rows)
    return out


def subir(w, base: str, items: dict[str, bytes | Path], hilos: int = 16) -> None:
    def put(kv):
        rel, v = kv
        data = v.read_bytes() if isinstance(v, Path) else v
        w.files.upload(f"{base}/{rel}", io.BytesIO(data), overwrite=True)
    with ThreadPoolExecutor(hilos) as ex:
        list(ex.map(put, items.items()))
    print(f"{len(items)} archivos → {base}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cat-operaciones", required=True)
    ap.add_argument("--cat-finanzas", required=True)
    ap.add_argument("--solo", default="")
    a = ap.parse_args()
    from databricks.sdk import WorkspaceClient
    w = WorkspaceClient()
    items = archivos_landing(C.SALIDA)
    if a.solo:
        items = {k: v for k, v in items.items() if any(k.startswith(p) or p in k for p in a.solo.split(","))}
    subir(w, f"/Volumes/{a.cat_operaciones}/raw/landing", items)
    docs = {p.relative_to(C.SALIDA / "documentos").as_posix(): p for p in (C.SALIDA / "documentos").rglob("*.pdf")}
    if not a.solo or "documentos" in a.solo:
        subir(w, f"/Volumes/{a.cat_finanzas}/raw/documentos", docs, hilos=8)
    (C.SALIDA / "landing_subida.json").write_text(json.dumps(sorted(items)[:50], indent=1))


if __name__ == "__main__":
    main()
