"""Índice de Vector Search sobre los contratos, cláusula por cláusula (reemplazo del Knowledge Assistant).

Por qué: Databricks pasó el Knowledge Assistant a "legacy" y no permite crear nuevos (ADR-014). El plan B documentado en
el proyecto era Vector Search + el Supervisor. Se indexa `finanzas.silver.contratos_clausulas`: un fragmento por
cláusula con su número, documento, vigencia y si es adenda → la cita es exacta y la evaluación puede verificarla.

    python agentes/indice_contratos.py --target demo
Embeddings: databricks-qwen3-embedding-0-6b (multilingüe: los contratos están en español). Índice Delta Sync (TRIGGERED):
se re-sincroniza cuando el job de IA agrega documentos.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agentes.comun import catalogos, guardar_ids, leer_ids  # noqa: E402

ENDPOINT = "rutas-del-sur-vs"
MODELO = "databricks-qwen3-embedding-0-6b"


def asegurar_endpoint(w) -> None:
    from databricks.sdk.service.vectorsearch import EndpointType
    if not any(e.name == ENDPOINT for e in w.vector_search_endpoints.list_endpoints()):
        w.vector_search_endpoints.create_endpoint(name=ENDPOINT, endpoint_type=EndpointType.STANDARD)
    for _ in range(90):
        e = w.vector_search_endpoints.get_endpoint(ENDPOINT)
        if e.endpoint_status and e.endpoint_status.state.value == "ONLINE":
            return
        time.sleep(20)
    raise TimeoutError("el endpoint de Vector Search no quedó ONLINE")


def asegurar_indice(w, target: str) -> str:
    from databricks.sdk.service.vectorsearch import (
        DeltaSyncVectorIndexSpecRequest,
        EmbeddingSourceColumn,
        PipelineType,
        VectorIndexType,
    )
    c = catalogos(target)
    nombre = f"{c['finanzas']}.silver.contratos_clausulas_idx"
    try:
        w.vector_search_indexes.get_index(nombre)
        w.vector_search_indexes.sync_index(nombre)
    except Exception:  # noqa: BLE001 - no existe todavía
        w.vector_search_indexes.create_index(
            name=nombre, endpoint_name=ENDPOINT, primary_key="chunk_id", index_type=VectorIndexType.DELTA_SYNC,
            delta_sync_index_spec=DeltaSyncVectorIndexSpecRequest(
                source_table=f"{c['finanzas']}.silver.contratos_clausulas", pipeline_type=PipelineType.TRIGGERED,
                embedding_source_columns=[EmbeddingSourceColumn(name="texto_embed", embedding_model_endpoint_name=MODELO)],
                columns_to_sync=["chunk_id", "transportista", "razon_social", "documento", "es_adenda", "vigencia_desde",
                                 "clausula", "titulo", "texto", "texto_embed"]))
    for _ in range(90):
        st = w.vector_search_indexes.get_index(nombre).status
        if st and st.ready:
            return nombre
        time.sleep(20)
    raise TimeoutError(f"el índice {nombre} no quedó listo")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="dev")
    a = ap.parse_args()
    from databricks.sdk import WorkspaceClient
    w = WorkspaceClient()
    asegurar_endpoint(w)
    ids = leer_ids(a.target)
    ids["indice_contratos"] = asegurar_indice(w, a.target)
    guardar_ids(a.target, ids)
    print(f"índice listo: {ids['indice_contratos']}")


if __name__ == "__main__":
    main()
