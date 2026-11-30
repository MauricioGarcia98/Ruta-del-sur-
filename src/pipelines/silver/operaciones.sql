-- Silver de operaciones: limpio, deduplicado, en UTC. Las reglas de negocio (qué es "tarde", cuánto se debía
-- facturar) NO están acá: están en dbt (gold), donde las mantienen analistas con tests y revisión por PR.

-- Órdenes vigentes (la historia completa queda en bronze.oms_ordenes, SCD 2). Las borradas (DELETE) no aparecen.
CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.silver.ordenes (
  CONSTRAINT orden_id_presente EXPECT (orden_id IS NOT NULL) ON VIOLATION DROP ROW,
  CONSTRAINT zona_valida EXPECT (zona_id RLIKE '^(AMBA|COR|ROS|MZA)-')
)
COMMENT 'Órdenes vigentes del OMS (última versión de cada orden; sin las borradas)'
CLUSTER BY (ciudad)
AS SELECT orden_id, cliente_id, CAST(creada_utc AS TIMESTAMP) AS creada_utc, ciudad, zona_id, lat, lon,
          CAST(peso_kg AS DOUBLE) AS peso_kg, CAST(promesa_h AS INT) AS promesa_h, guia, canal_venta, estado,
          __START_AT AS version_desde
FROM ${cat_operaciones}.bronze.oms_ordenes WHERE __END_AT IS NULL;

-- Cuántas veces cambió de dirección cada orden y si fue después del despacho (causa de "dirección errónea")
CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.silver.ordenes_cambios
COMMENT 'Cambios de dirección y cancelaciones por orden, desde la historia SCD 2 del OMS'
AS WITH h AS (
  SELECT orden_id, estado, lat, lon, __START_AT AS desde,
         LAG(lat) OVER (PARTITION BY orden_id ORDER BY __START_AT) AS lat_ant,
         LAG(estado) OVER (PARTITION BY orden_id ORDER BY __START_AT) AS estado_ant
  FROM ${cat_operaciones}.bronze.oms_ordenes)
SELECT orden_id,
       COUNT_IF(lat_ant IS NOT NULL AND lat <> lat_ant) AS cambios_direccion,
       MAX(CASE WHEN lat_ant IS NOT NULL AND lat <> lat_ant THEN desde END) AS ultimo_cambio_direccion,
       MAX(CASE WHEN estado = 'cancelada' AND estado_ant <> 'cancelada' THEN desde END) AS cancelada_en
FROM h GROUP BY orden_id;

-- Despachos en UTC. El WMS guarda hora LOCAL del servidor de cada depósito, y el de Mendoza está en hora de Chile
-- (incidente 4): la conversión es por depósito, nunca un "+3" fijo.
CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.silver.despachos (
  CONSTRAINT despacho_unico EXPECT (despacho_id IS NOT NULL) ON VIOLATION DROP ROW
)
COMMENT 'Despachos del depósito en UTC (zona horaria del servidor de cada depósito)'
AS SELECT d.despacho_id, d.orden_id, d.deposito, CAST(d.ola AS INT) AS ola, d.turno,
          CAST(d.fecha_hora_despacho AS TIMESTAMP) AS hora_local_servidor, tz.tz_servidor,
          to_utc_timestamp(CAST(d.fecha_hora_despacho AS TIMESTAMP), tz.tz_servidor) AS despachada_utc
FROM ${cat_operaciones}.bronze.wms_despachos d
JOIN VALUES ('DEP-AMBA', 'America/Argentina/Buenos_Aires'), ('DEP-COR', 'America/Argentina/Cordoba'),
            ('DEP-ROS', 'America/Argentina/Buenos_Aires'), ('DEP-MZA', 'America/Santiago') AS tz(deposito, tz_servidor)
  ON d.deposito = tz.deposito;

-- Mapeo versionado del texto de cada transportista a un resultado canónico.
CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.silver.mapeo_estados
COMMENT 'Texto de estado de cada transportista → resultado canónico (entregado/ausente/rechazado/direccion_erronea)'
AS SELECT * FROM VALUES
  ('TN','ENTREGADO','entregado'),('TN','AUSENTE','ausente'),('TN','RECHAZADO','rechazado'),('TN','DIR_INCORRECTA','direccion_erronea'),
  ('CL','Entregado','entregado'),('CL','No se encontró destinatario','ausente'),('CL','Rechazado','rechazado'),('CL','Domicilio inexistente','direccion_erronea'),
  ('EP','OK','entregado'),('EP','AUS','ausente'),('EP','RECH','rechazado'),('EP','DIR','direccion_erronea'),
  ('LA','delivered','entregado'),('LA','recipient_absent','ausente'),('LA','refused','rechazado'),('LA','bad_address','direccion_erronea'),
  ('RS','DELIVERED','entregado'),('RS','NOT_HOME','ausente'),('RS','REJECTED','rechazado'),('RS','WRONG_ADDRESS','direccion_erronea'),
  ('MY','entregado','entregado'),('MY','ausente','ausente'),('MY','rechazado','rechazado'),('MY','direccion','direccion_erronea'),
  ('FC','Entregado','entregado'),('FC','Ausente','ausente'),('FC','Rechazado','rechazado'),('FC','Dirección errónea','direccion_erronea'),
  ('ED','ENTREGADA','entregado'),('ED','AUSENTE','ausente'),('ED','RECHAZADA','rechazado'),('ED','DIRECCION ERRONEA','direccion_erronea')
  AS t(transportista, estado_original, resultado);

-- Intentos de entrega reportados, en UTC, deduplicados (entrega "al menos una vez" + reintentos de Airflow).
CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.silver.intentos (
  CONSTRAINT resultado_mapeado EXPECT (resultado IS NOT NULL),
  CONSTRAINT guia_valida EXPECT (guia RLIKE '^RDS') ON VIOLATION DROP ROW
)
COMMENT 'Un registro por intento de entrega reportado por el transportista (UTC, sin duplicados)'
CLUSTER BY (transportista)
AS WITH x AS (
  SELECT e.transportista, e.guia, e.intento, e.chofer_id, e.estado_original, m.resultado,
         CASE WHEN e.tz = 'UTC' THEN to_timestamp(e.ts_texto) ELSE to_utc_timestamp(to_timestamp(e.ts_texto), e.tz) END AS ts_utc,
         e._archivo, e._ingestado,
         ROW_NUMBER() OVER (PARTITION BY e.transportista, e.guia, e.intento ORDER BY e._ingestado DESC) AS rn,
         COUNT(*) OVER (PARTITION BY e.transportista, e.guia, e.intento) AS veces_recibido
  FROM ${cat_operaciones}.bronze.portal_estados e
  LEFT JOIN ${cat_operaciones}.silver.mapeo_estados m USING (transportista, estado_original))
SELECT * EXCEPT (rn) FROM x WHERE rn = 1;

-- Validación con GPS: ¿el chofer estuvo en el domicilio? Un "ausente" sin evento de llegada cerca de la hora del
-- intento es un ausente sin visita (incidente/causa "reemplazo de choferes"). Los contratos exigen el registro GPS.
CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.silver.intentos_validados
COMMENT 'Intentos con verificación GPS: visita_verificada = hubo llegada al domicilio en las 2 h previas al intento'
CLUSTER BY (transportista)
AS SELECT i.*,
          EXISTS (SELECT 1 FROM ${cat_operaciones}.silver.gps_eventos g
                  WHERE g.guia = i.guia AND g.tipo = 'llegada' AND NOT g.salto_sospechoso
                    AND g.ts_dispositivo BETWEEN i.ts_utc - INTERVAL 2 HOURS AND i.ts_utc + INTERVAL 10 MINUTES) AS visita_verificada
FROM ${cat_operaciones}.silver.intentos i;

CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.silver.reclamos
COMMENT 'Reclamos de clientes deduplicados (la clasificación con IA está en comercial.silver.reclamos_clasificados)'
AS SELECT reclamo_id, MAX(ts_utc) AS ts_utc, MAX(canal) AS canal, MAX(cliente_id) AS cliente_id, MAX(texto) AS texto,
          COUNT(*) AS veces_recibido
FROM ${cat_operaciones}.bronze.reclamos_mensajes GROUP BY reclamo_id;

CREATE OR REFRESH MATERIALIZED VIEW ${cat_operaciones}.silver.clima_diario
COMMENT 'Lluvia y ráfagas por ciudad y día (último refresco gana)'
AS SELECT ciudad, fecha, MAX_BY(lluvia_mm, _archivo) AS lluvia_mm, MAX_BY(rafaga_kmh, _archivo) AS rafaga_kmh
FROM ${cat_operaciones}.bronze.clima GROUP BY ciudad, fecha;
