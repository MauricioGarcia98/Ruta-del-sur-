"""IA de documentos de Rutas del Sur (job `rutas_ia_documentos`, lo dispara Airflow después del pipeline).

  facturas     PDF nuevos → ai_parse_document → ai_extract (cabecera, resumen, anexo de reentregas) → montos con regla
               determinística (formato argentino) → dedupe semántico CUIT + número (incidente 3)
  contratos    contratos y adendas → ai_parse_document → ai_extract de los términos clave (para que Compras los valide)
  reclamos     reclamos nuevos → ai_classify (motivo, multietiqueta) + ai_analyze_sentiment; la guía sale por regex

Cada llamada a un modelo se hace UNA vez por documento/fila y se persiste (incremental): re-correr no vuelve a gastar.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

from pyspark.sql import SparkSession

SEEDS = Path("dbt/seeds")  # lo reemplaza --seeds (en un job serverless no hay __file__)

MONTO = "cast(replace(replace(regexp_replace({x}, '[^0-9,.-]', ''), '.', ''), ',', '.') as decimal(18,2))"

ESQUEMA_FACTURA = {
    "cuit_emisor": {"type": "string", "description": "CUIT del transportista que emite (formato 30-12345678-9)"},
    "numero": {"type": "string", "description": "Número de factura, ej. A-0003-00026010"},
    "fecha_emision": {"type": "string", "description": "dd/mm/aaaa"},
    "periodo": {"type": "string", "description": "Período de servicio mm/aaaa"},
    "neto": {"type": "string", "description": "Importe neto gravado tal cual figura (formato argentino)"},
    "iva": {"type": "string"},
    "total": {"type": "string"},
    "resumen": {"type": "array", "description": "Filas de la tabla de entregas (no incluir la fila de reentregas)",
                "items": {"type": "object", "properties": {
                    "ciudad": {"type": "string"}, "zona": {"type": "string"}, "peso": {"type": "string"},
                    "cantidad": {"type": "integer"}, "tarifa_unitaria": {"type": "string"}, "subtotal": {"type": "string"}}}},
    "reentregas": {"type": "array", "description": "Filas del ANEXO de reentregas facturadas",
                   "items": {"type": "object", "properties": {
                       "guia": {"type": "string"}, "fecha": {"type": "string"}, "zona": {"type": "string"},
                       "importe": {"type": "string"}}}},
}
INSTR_FACTURA = ("Facturas de transportistas argentinos a Rutas del Sur. Los montos usan punto para miles y coma para "
                 "decimales ($ 1.234.567,89): copiarlos EXACTAMENTE como aparecen, sin convertir. Las guías empiezan con RDS.")

ESQUEMA_CONTRATO = {
    "tipo_documento": {"type": "enum", "labels": ["contrato", "adenda"]},
    "numero_contrato": {"type": "string"},
    "cuit_transportista": {"type": "string"},
    "vigencia_desde": {"type": "string", "description": "Fecha desde la que rige (aaaa-mm-dd)"},
    "sla_horas": {"type": "integer", "description": "Horas para el primer intento de entrega desde el despacho"},
    "clausula_sla": {"type": "string", "description": "Número de cláusula del plazo de entrega, ej. 8.1"},
    "clausula_penalidad": {"type": "string", "description": "Número de la cláusula de penalidades por entrega tarde"},
    "penalidad_tipo": {"type": "enum", "labels": ["porcentaje", "monto_fijo", "escalonada"]},
    "penalidad_valor": {"type": "number", "description": "Porcentaje por envío o monto fijo en pesos (no aplica a escalonada)"},
    "tolerancia_pct": {"type": "number", "description": "% de envíos tarde sin penalidad (0 si no hay)"},
    "tope_pct_factura": {"type": "number"},
    "fuerza_mayor_lluvia_mm": {"type": "number", "description": "mm de lluvia que excluyen envíos; vacío si no existe"},
    "ajusta_ipc": {"type": "boolean", "description": "si el monto fijo se actualiza por IPC"},
    "modifica_clausula": {"type": "string", "description": "solo adendas: cláusula que sustituye"},
}

LABELS_RECLAMO = json.dumps({
    "demora": "El paquete no llegó a tiempo o sigue en camino",
    "no_entregado": "Lo marcaron ausente/entregado sin estar, o lo devolvieron",
    "danio": "Llegó roto, mojado, aplastado",
    "chofer": "Conducta del repartidor",
    "cobro": "Cobros de envío incorrectos o reclamos de dinero",
    "otro": "Consultas que no son reclamos",
}, ensure_ascii=False)


def transportistas() -> dict[str, str]:
    with (SEEDS / "dim_transportista.csv").open(encoding="utf-8") as f:
        return {r["cuit"]: r["transportista"] for r in csv.DictReader(f)}


def parsear(spark, carpeta: str, tabla: str, tipo: str) -> int:
    spark.sql(f"""CREATE TABLE IF NOT EXISTS {tabla} (path STRING, tipo STRING, sha256 STRING, parsed VARIANT, texto STRING,
                  paginas INT, confianza DOUBLE, error STRING, parseado_en TIMESTAMP)""")
    spark.sql(f"""
      MERGE INTO {tabla} t
      USING (
        SELECT path, '{tipo}' AS tipo, sha2(content, 256) AS sha256, parsed,
               concat_ws('\\n', transform(cast(parsed:document:elements AS ARRAY<VARIANT>), e -> e:content::STRING)) AS texto,
               size(cast(parsed:document:pages AS ARRAY<VARIANT>)) AS paginas,
               aggregate(transform(cast(parsed:document:elements AS ARRAY<VARIANT>), e -> coalesce(e:confidence::DOUBLE, 1.0)),
                         0D, (a, x) -> a + x) / greatest(size(cast(parsed:document:elements AS ARRAY<VARIANT>)), 1) AS confianza,
               cast(parsed:error_status AS STRING) AS error, current_timestamp() AS parseado_en
        FROM (SELECT f.path, f.content, ai_parse_document(f.content, map('version', '2.0', 'descriptionElementTypes', '')) AS parsed
              FROM read_files('{carpeta}', format => 'binaryFile') f
              LEFT ANTI JOIN {tabla} p ON p.path = f.path)
      ) s ON t.path = s.path
      WHEN NOT MATCHED THEN INSERT *""")
    return spark.table(tabla).where(f"tipo = '{tipo}'").count()


def facturas(spark, a) -> None:
    cf = a.cat_finanzas
    docs = f"{cf}.silver.documentos_parseados"
    n = parsear(spark, f"/Volumes/{cf}/raw/documentos/facturas/", docs, "factura")
    print(f"facturas parseadas: {n}")
    ext = f"{cf}.silver.facturas_extraccion"
    spark.sql(f"CREATE TABLE IF NOT EXISTS {ext} (path STRING, sha256 STRING, extraccion VARIANT, extraido_en TIMESTAMP)")
    spark.sql(f"""
      INSERT INTO {ext}
      SELECT d.path, d.sha256,
             ai_extract(d.texto, '{json.dumps(ESQUEMA_FACTURA, ensure_ascii=False)}',
                        map('version', '2.0', 'instructions', '{INSTR_FACTURA}')),
             current_timestamp()
      FROM {docs} d LEFT ANTI JOIN {ext} e ON e.path = d.path
      WHERE d.tipo = 'factura' AND d.texto IS NOT NULL AND length(d.texto) > 50""")
    cuits = ", ".join(f"('{c}', '{t}')" for c, t in transportistas().items())
    r = "e.extraccion:response"
    spark.sql(f"""
      CREATE OR REPLACE TABLE {cf}.silver.facturas_extraidas
      COMMENT 'Cabecera de cada factura (ai_extract), una por CUIT + número: la copia con mejor confianza gana (incidente 3)'
      AS WITH x AS (
        SELECT e.path, d.confianza AS confianza_extraccion, {r}:cuit_emisor::STRING AS cuit, {r}:numero::STRING AS numero,
               coalesce(try_to_date({r}:fecha_emision::STRING, 'dd/MM/yyyy'), try_to_date({r}:fecha_emision::STRING, 'yyyy-MM-dd'))
                 AS emision,
               concat(regexp_extract({r}:periodo::STRING, '(20[0-9]{{2}})', 1), '-',
                      lpad(regexp_extract({r}:periodo::STRING, '^\\s*([0-9]{{1,2}})', 1), 2, '0')) AS mes_servicio,
               {MONTO.format(x=f"{r}:neto::STRING")} AS neto, {MONTO.format(x=f"{r}:iva::STRING")} AS iva,
               {MONTO.format(x=f"{r}:total::STRING")} AS total,
               aggregate(cast({r}:resumen AS ARRAY<VARIANT>), 0L, (acc, f) -> acc + coalesce(f:cantidad::BIGINT, 0)) AS cantidad_entregas,
               cast(aggregate(cast({r}:resumen AS ARRAY<VARIANT>), 0D,
                              (acc, f) -> acc + coalesce(cast({MONTO.format(x='f:subtotal::STRING')} AS DOUBLE), 0D)) AS decimal(18,2)) AS subtotal_entregas,
               e.extraccion:error_message::STRING AS error_extraccion
        FROM {ext} e JOIN {docs} d ON d.path = e.path),
      y AS (SELECT x.*, m.transportista,
                   count(*) OVER (PARTITION BY x.cuit, x.numero) AS copias_recibidas,
                   row_number() OVER (PARTITION BY x.cuit, x.numero ORDER BY x.confianza_extraccion DESC, x.path) AS rn
            FROM x LEFT JOIN VALUES {cuits} AS m(cuit, transportista) ON m.cuit = x.cuit)
      SELECT concat('F-', transportista, '-', mes_servicio) AS factura_id, * EXCEPT (rn) FROM y WHERE rn = 1""")
    # Anexo de reentregas PÁGINA POR PÁGINA: en una factura larga, una sola extracción corta la lista (medido: 96 % de
    # las líneas). Por página la lista es corta y se recupera completa.
    pag = f"{cf}.silver.facturas_paginas_extraccion"
    spark.sql(f"CREATE TABLE IF NOT EXISTS {pag} (path STRING, pagina INT, extraccion VARIANT, extraido_en TIMESTAMP)")
    spark.sql(f"""
      INSERT INTO {pag}
      WITH el AS (
        SELECT d.path, e:bbox[0]:page_id::INT AS pagina, e:content::STRING AS contenido, pos
        FROM {docs} d LATERAL VIEW posexplode(cast(d.parsed:document:elements AS ARRAY<VARIANT>)) t AS pos, e
        WHERE d.tipo = 'factura'),
      pg AS (SELECT path, pagina, concat_ws('\\n', transform(array_sort(collect_list(struct(pos, contenido))), x -> x.contenido)) AS texto
             FROM el GROUP BY path, pagina)
      SELECT pg.path, pg.pagina,
             ai_extract(pg.texto, '{json.dumps({"reentregas": ESQUEMA_FACTURA["reentregas"]}, ensure_ascii=False)}',
                        map('version', '2.0', 'instructions', '{INSTR_FACTURA} Extraer TODAS las filas del anexo de reentregas de esta página; si no hay, devolver lista vacía.')),
             current_timestamp()
      FROM pg LEFT ANTI JOIN {pag} x ON x.path = pg.path AND x.pagina = pg.pagina
      WHERE pg.texto RLIKE 'RDS[0-9A-F]{{6}}'""")
    spark.sql(f"""
      CREATE OR REPLACE TABLE {cf}.silver.facturas_lineas_extraidas
      COMMENT 'Anexo de reentregas facturadas (una fila por guía facturada), extraído página por página'
      AS SELECT DISTINCT f.factura_id, f.transportista, upper(trim(l:guia::STRING)) AS guia,
                coalesce(try_to_date(l:fecha::STRING, 'dd/MM/yyyy'), try_to_date(l:fecha::STRING, 'yyyy-MM-dd')) AS fecha,
                l:zona::STRING AS zona, 'Reentrega' AS concepto, {MONTO.format(x='l:importe::STRING')} AS monto
      FROM {cf}.silver.facturas_extraidas f JOIN {pag} p ON p.path = f.path
      LATERAL VIEW explode(cast(p.extraccion:response:reentregas AS ARRAY<VARIANT>)) t AS l
      WHERE l:guia::STRING RLIKE '^\\s*RDS'""")
    print(spark.sql(f"SELECT count(*) n, sum(copias_recibidas - 1) duplicadas FROM {cf}.silver.facturas_extraidas").collect())


def contratos(spark, a) -> None:
    cf = a.cat_finanzas
    docs = f"{cf}.silver.documentos_parseados"
    parsear(spark, f"/Volumes/{cf}/raw/documentos/contratos/", docs, "contrato")
    cuits = ", ".join(f"('{c}', '{t}')" for c, t in transportistas().items())
    spark.sql(f"""
      CREATE TABLE IF NOT EXISTS {cf}.silver.contratos_terminos_extraidos (path STRING, extraccion VARIANT, extraido_en TIMESTAMP)""")
    spark.sql(f"""
      INSERT INTO {cf}.silver.contratos_terminos_extraidos
      SELECT d.path, ai_extract(d.texto, '{json.dumps(ESQUEMA_CONTRATO, ensure_ascii=False)}',
                                map('version', '2.0', 'instructions', 'Contratos de transporte argentinos y sus adendas. Si es una adenda, extraer los términos de la cláusula que sustituye.')),
             current_timestamp()
      FROM {docs} d LEFT ANTI JOIN {cf}.silver.contratos_terminos_extraidos e ON e.path = d.path
      WHERE d.tipo = 'contrato'""")
    spark.sql(f"""
      CREATE OR REPLACE TABLE {cf}.silver.contratos_terminos AS
      SELECT e.path, m.transportista, r:tipo_documento::STRING AS tipo_documento, r:numero_contrato::STRING AS numero_contrato,
             r:vigencia_desde::STRING AS vigencia_desde, r:sla_horas::INT AS sla_horas, r:clausula_sla::STRING AS clausula_sla,
             r:clausula_penalidad::STRING AS clausula_penalidad, r:penalidad_tipo::STRING AS penalidad_tipo,
             r:penalidad_valor::DOUBLE AS penalidad_valor, r:tolerancia_pct::DOUBLE AS tolerancia_pct,
             r:tope_pct_factura::DOUBLE AS tope_pct_factura, r:fuerza_mayor_lluvia_mm::DOUBLE AS fuerza_mayor_lluvia_mm,
             r:ajusta_ipc::BOOLEAN AS ajusta_ipc, r:modifica_clausula::STRING AS modifica_clausula, e.extraido_en
      FROM (SELECT path, extraido_en, extraccion:response AS r FROM {cf}.silver.contratos_terminos_extraidos) e
      LEFT JOIN VALUES {cuits} AS m(cuit, transportista) ON m.cuit = e.r:cuit_transportista::STRING""".replace("e.r:", "r:"))
    clausulas(spark, cf)


RE_SUB = re.compile(r"(?m)^\s*(\d{1,2}\.\d{1,2})\.\s+")
RE_SEC = re.compile(r"CLÁUSULA (\d{1,2})\. ([A-ZÁÉÍÓÚÑ ,]+)")
RE_ADENDA = re.compile(r"CLÁUSULA (PRIMERA|SEGUNDA|TERCERA|CUARTA)")


def partir_clausulas(texto: str) -> list[tuple[str, str, str]]:
    """Divide un contrato/adenda en (número de cláusula, título de la sección, texto). Una cláusula por fragmento:
    así la cita es exacta y el índice no mezcla la penalidad de un contrato con el tope de otro."""
    out = []
    if RE_ADENDA.search(texto):
        partes = RE_ADENDA.split(texto)
        for i in range(1, len(partes) - 1, 2):
            out.append((partes[i].capitalize(), "Adenda", partes[i + 1].strip()))
        return out
    secciones = {m.start(): (m.group(1), m.group(2).strip()) for m in RE_SEC.finditer(texto)}
    pos = sorted(secciones)
    marcas = list(RE_SUB.finditer(texto))
    for k, m in enumerate(marcas):
        fin = marcas[k + 1].start() if k + 1 < len(marcas) else len(texto)
        sec = [secciones[p] for p in pos if p < m.start()]
        titulo = sec[-1][1] if sec else ""
        cuerpo = RE_SEC.sub("", texto[m.end():fin]).strip()
        out.append((m.group(1), titulo, cuerpo))
    anexo = texto.find("ANEXO I")
    if anexo >= 0:
        out.append(("Anexo I", "TARIFAS", texto[anexo:anexo + 3000]))
    return out


def clausulas(spark, cf: str) -> None:
    import pandas as pd

    nombres = {}
    with (SEEDS / "dim_transportista.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            nombres[r["cuit"]] = (r["transportista"], r["razon_social"])
    filas = []
    for path, texto in spark.sql(f"SELECT path, texto FROM {cf}.silver.documentos_parseados WHERE tipo = 'contrato'").collect():
        cuit = next((c for c in nombres if c in texto), None)
        tid, razon = nombres.get(cuit, (None, None))
        num = re.search(r"RS-\d{4}-\d{3}", texto)
        ad = re.search(r"ADENDA N° (\d+)", texto)
        doc = (f"Adenda N° {ad.group(1)} al contrato {num.group(0)}" if ad else f"Contrato {num.group(0)}") if num else path
        vig = re.search(r"(?:vigencia a partir del|a partir del) (\d{4}-\d{2}-\d{2})", texto)
        for n, titulo, cuerpo in partir_clausulas(texto):
            filas.append({"chunk_id": f"{Path(path).stem}#{n}", "path": path, "transportista": tid, "razon_social": razon,
                          "documento": doc, "es_adenda": bool(ad), "vigencia_desde": vig.group(1) if vig else None,
                          "clausula": n, "titulo": titulo, "texto": cuerpo[:6000],
                          "texto_embed": f"{razon} · {doc} · cláusula {n} {titulo}: {cuerpo[:4000]}"})
    df = spark.createDataFrame(pd.DataFrame(filas))
    df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{cf}.silver.contratos_clausulas")
    spark.sql(f"ALTER TABLE {cf}.silver.contratos_clausulas SET TBLPROPERTIES (delta.enableChangeDataFeed = true)")
    print(f"cláusulas: {len(filas)} fragmentos de {len({f['path'] for f in filas})} documentos")


def reclamos(spark, a) -> None:
    cc, co = a.cat_comercial, a.cat_operaciones
    t = f"{cc}.silver.reclamos_clasificados"
    spark.sql(f"""CREATE TABLE IF NOT EXISTS {t} (reclamo_id STRING, motivo STRING, motivos ARRAY<STRING>, guia_mencionada STRING,
                  sentimiento STRING, sarcasmo BOOLEAN, clasificado_en TIMESTAMP)""")
    spark.sql(f"""
      INSERT INTO {t}
      SELECT reclamo_id, motivos[0] AS motivo, motivos,
             nullif(upper(regexp_extract(texto, '(?i)(RDS[0-9A-F]{{10}})', 1)), '') AS guia_mencionada,  -- los audios transcriptos llegan en minúsculas
             ai_analyze_sentiment(texto) AS sentimiento,
             ai_classify(texto, '["sarcastico", "literal"]', map('version', '2.0'))::STRING LIKE '%sarcastico%' AS sarcasmo,
             current_timestamp()
      FROM (SELECT r.reclamo_id, r.texto,
                   cast(ai_classify(r.texto, '{LABELS_RECLAMO}', map('version', '2.0', 'multilabel', 'true',
                        'instructions', 'Mensajes de clientes argentinos de una empresa de envíos; pueden ser sarcásticos o audios transcriptos.')):response
                        AS ARRAY<STRING>) AS motivos
            FROM {co}.silver.reclamos r LEFT ANTI JOIN {t} k ON k.reclamo_id = r.reclamo_id)""")
    print(spark.sql(f"SELECT motivo, count(*) FROM {t} GROUP BY 1 ORDER BY 2 DESC").collect())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--paso", choices=["facturas", "contratos", "reclamos", "todo"], default="todo")
    ap.add_argument("--cat-operaciones", required=True)
    ap.add_argument("--cat-finanzas", required=True)
    ap.add_argument("--cat-comercial", required=True)
    ap.add_argument("--seeds", default="dbt/seeds", help="carpeta de seeds de dbt (maestro de transportistas)")
    a = ap.parse_args()
    global SEEDS
    SEEDS = Path(a.seeds)
    spark = SparkSession.builder.getOrCreate()
    for paso in (["facturas", "contratos", "reclamos"] if a.paso == "todo" else [a.paso]):
        {"facturas": facturas, "contratos": contratos, "reclamos": reclamos}[paso](spark, a)


if __name__ == "__main__":
    main()
