-- Bronze de lo que trae Airflow a la landing (portales de transportistas ya normalizados a JSONL, reclamos, datos
-- públicos) y maestros. Auto Loader: cada archivo se lee una sola vez; lo que no encaja va a _rescued_data.

CREATE OR REFRESH STREAMING TABLE ${cat_operaciones}.bronze.portal_estados
COMMENT 'Estados de entrega reportados por los 8 transportistas (normalizados por Airflow, texto original)'
CLUSTER BY (transportista)
AS SELECT *, _metadata.file_path AS _archivo_landing, current_timestamp() AS _ingestado
FROM STREAM read_files('${landing}/portales_norm/', format => 'json',
  schema => 'transportista STRING, guia STRING, ts_texto STRING, tz STRING, estado_original STRING, intento INT, chofer_id STRING, _archivo STRING, _fila INT',
  rescuedDataColumn => '_rescued_data');

CREATE OR REFRESH STREAMING TABLE ${cat_operaciones}.bronze.reclamos_mensajes
COMMENT 'Mensajes de clientes (WhatsApp, mail, audios transcriptos) desde la API de mensajería'
AS SELECT *, _metadata.file_path AS _archivo_landing, current_timestamp() AS _ingestado
FROM STREAM read_files('${landing}/reclamos/', format => 'json',
  schema => 'reclamo_id STRING, ts_utc TIMESTAMP, canal STRING, cliente_id STRING, texto STRING');

CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.bronze.choferes
COMMENT 'Maestro de choferes por transportista'
AS SELECT * FROM read_files('${landing}/sistemas/maestros/', format => 'parquet');

CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.bronze.clima
COMMENT 'Clima diario REAL por ciudad (Open-Meteo / ERA5)'
AS SELECT *, _metadata.file_path AS _archivo FROM read_files('${landing}/publicos/clima/', format => 'json',
  schema => 'ciudad STRING, fecha DATE, lluvia_mm DOUBLE, rafaga_kmh DOUBLE');

CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.bronze.feriados
COMMENT 'Feriados nacionales (Boletín Oficial vía argentinadatos)'
AS SELECT * FROM read_files('${landing}/publicos/feriados/', format => 'json', schema => 'fecha DATE, nombre STRING, tipo STRING');

CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.bronze.indices
COMMENT 'IPC nacional (INDEC) y gasoil por provincia (Secretaría de Energía o aproximación declarada)'
AS SELECT * FROM read_files('${landing}/publicos/indices/', format => 'json',
  schema => 'mes STRING, serie STRING, provincia STRING, valor DOUBLE, fuente STRING');
