"""Decisiones humanas en Lakebase (Postgres administrado): la app escribe acá, de forma transaccional.

La base `reclamos` se registra en Unity Catalog como catálogo (bundle: database_catalogs) para que la evaluación del
agente la lea con SQL sin copiar datos. Autenticación: token OAuth del service principal de la app (sin contraseñas).
"""

from __future__ import annotations

import os
import uuid

DDL = """
CREATE SCHEMA IF NOT EXISTS reclamos;
CREATE TABLE IF NOT EXISTS reclamos.decisiones (
  decision_id uuid PRIMARY KEY, reclamo_id text NOT NULL, transportista text NOT NULL, mes text NOT NULL,
  monto_propuesto numeric(18,2) NOT NULL, monto_aprobado numeric(18,2), decision text NOT NULL CHECK (decision IN ('aprobado','rechazado')),
  motivo text, usuario text NOT NULL, decidido_en timestamptz NOT NULL DEFAULT now(),
  UNIQUE (reclamo_id)
);
"""


def conectar():
    import psycopg
    from databricks.sdk import WorkspaceClient

    w = WorkspaceClient()
    inst = os.environ.get("LAKEBASE_INSTANCE") or os.environ["PGINSTANCE"]
    cred = w.database.generate_database_credential(request_id=str(uuid.uuid4()), instance_names=[inst])
    host = os.environ.get("PGHOST") or w.database.get_database_instance(inst).read_write_dns
    user = os.environ.get("PGUSER") or w.current_user.me().user_name
    return psycopg.connect(host=host, dbname=os.environ.get("PGDATABASE", "reclamos"), user=user,
                           password=cred.token, sslmode="require", autocommit=True)


def preparar(conn) -> None:
    conn.execute(DDL)


def decidir(conn, reclamo: dict, decision: str, monto_aprobado: float | None, motivo: str, usuario: str) -> None:
    if decision == "aprobado" and (monto_aprobado is None or monto_aprobado < 0 or monto_aprobado > float(reclamo["monto"]) * 1.0001):
        raise ValueError("el monto aprobado no puede ser negativo ni superar el propuesto (que ya respeta el tope contractual)")
    conn.execute("""INSERT INTO reclamos.decisiones (decision_id, reclamo_id, transportista, mes, monto_propuesto, monto_aprobado,
                    decision, motivo, usuario) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (reclamo_id) DO UPDATE SET decision = EXCLUDED.decision, monto_aprobado = EXCLUDED.monto_aprobado,
                    motivo = EXCLUDED.motivo, usuario = EXCLUDED.usuario, decidido_en = now()""",
                 (uuid.uuid4(), reclamo["reclamo_id"], reclamo["transportista"], reclamo["mes"], reclamo["monto"],
                  monto_aprobado if decision == "aprobado" else None, decision, motivo, usuario))


def decisiones(conn) -> dict[str, dict]:
    cur = conn.execute("SELECT reclamo_id, decision, monto_aprobado, motivo, usuario, decidido_en FROM reclamos.decisiones")
    cols = [c.name for c in cur.description]
    return {r[0]: dict(zip(cols, r, strict=True)) for r in cur.fetchall()}
