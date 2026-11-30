-- =====================================================================================================================
-- Gobierno: tags de clasificación, ABAC (políticas por tag), compartir con transportistas (Delta Sharing con vista
-- dinámica por destinatario) y permisos de grupos. Sentencias marcadas @opcional dependen de features en preview o de
-- permisos de metastore admin: si no están, el job sigue y lo informa.
-- =====================================================================================================================

-- @opcional tags de PII (ABAC trabaja sobre estos tags, no columna por columna)
ALTER TABLE ${cat_operaciones}.gold.fct_entregas ALTER COLUMN orden_id SET TAGS ('pii' = 'indirecta');
-- @opcional
ALTER TABLE ${cat_comercial}.gold.fct_reclamos ALTER COLUMN cliente_id SET TAGS ('pii' = 'identificador');
-- @opcional
ALTER TABLE ${cat_comercial}.gold.fct_reclamos ALTER COLUMN texto SET TAGS ('pii' = 'texto_libre');
-- @opcional
ALTER TABLE ${cat_finanzas}.gold.contrato_terminos SET TAGS ('contrato_confidencial' = 'si');
-- @opcional
ALTER TABLE ${cat_finanzas}.gold.tarifas_base SET TAGS ('contrato_confidencial' = 'si');

-- Función de máscara reutilizable (la aplica la política ABAC a toda columna con tag pii)
CREATE OR REPLACE FUNCTION ${cat_comercial}.gold.mascara_pii(valor STRING)
RETURNS STRING
RETURN CASE WHEN is_account_group_member('pii_readers') THEN valor ELSE concat('***', right(sha2(coalesce(valor, ''), 256), 6)) END;

-- @opcional ABAC: una política por catálogo, por tag (no máscara por columna)
CREATE OR REPLACE POLICY pii_enmascarada ON CATALOG ${cat_comercial}
COMMENT 'Enmascara toda columna con tag pii salvo para pii_readers'
COLUMN MASK ${cat_comercial}.gold.mascara_pii
TO `account users` EXCEPT `pii_readers`
FOR TABLES
MATCH COLUMNS has_tag('pii') AS c ON COLUMN c;

-- Vista para compartir con cada transportista SOLO sus datos: el filtro usa la propiedad del destinatario de
-- Delta Sharing (current_recipient), así un único share sirve a los 8.
CREATE VIEW IF NOT EXISTS ${cat_operaciones}.gold.v_cumplimiento_transportista
COMMENT 'Cumplimiento mensual del SLA, filtrado al transportista que consulta (Delta Sharing)'
AS SELECT transportista FROM ${cat_operaciones}.gold.agg_sla_mensual WHERE false;

-- ALTER (no CREATE OR REPLACE): una vista que ya está en un share no se puede borrar y recrear
ALTER VIEW ${cat_operaciones}.gold.v_cumplimiento_transportista
AS SELECT transportista, ciudad, mes_servicio, entregas, tarde_sla, tarde_sla_segun_transportista, ausentes_sin_visita,
          cumplimiento_sla_pct
   FROM ${cat_operaciones}.gold.agg_sla_mensual
   WHERE transportista = current_recipient('transportista');

-- @opcional share y destinatarios (requiere Delta Sharing habilitado y permisos de metastore admin)
CREATE SHARE IF NOT EXISTS rutas_transportistas_${entorno} COMMENT 'Cumplimiento de SLA para cada transportista (solo lo suyo)';
-- @opcional
ALTER SHARE rutas_transportistas_${entorno} ADD VIEW ${cat_operaciones}.gold.v_cumplimiento_transportista;

-- @opcional destinatario TN: ve solo sus filas (propiedad transportista = TN)
CREATE RECIPIENT IF NOT EXISTS rds_tn_${entorno} COMMENT 'Transportista TN' PROPERTIES ('transportista' = 'TN');
-- @opcional
GRANT SELECT ON SHARE rutas_transportistas_${entorno} TO RECIPIENT rds_tn_${entorno};
-- @opcional destinatario LA: ve solo sus filas (propiedad transportista = LA)
CREATE RECIPIENT IF NOT EXISTS rds_la_${entorno} COMMENT 'Transportista LA' PROPERTIES ('transportista' = 'LA');
-- @opcional
GRANT SELECT ON SHARE rutas_transportistas_${entorno} TO RECIPIENT rds_la_${entorno};
-- @opcional destinatario RS: ve solo sus filas (propiedad transportista = RS)
CREATE RECIPIENT IF NOT EXISTS rds_rs_${entorno} COMMENT 'Transportista RS' PROPERTIES ('transportista' = 'RS');
-- @opcional
GRANT SELECT ON SHARE rutas_transportistas_${entorno} TO RECIPIENT rds_rs_${entorno};
-- @opcional destinatario EP: ve solo sus filas (propiedad transportista = EP)
CREATE RECIPIENT IF NOT EXISTS rds_ep_${entorno} COMMENT 'Transportista EP' PROPERTIES ('transportista' = 'EP');
-- @opcional
GRANT SELECT ON SHARE rutas_transportistas_${entorno} TO RECIPIENT rds_ep_${entorno};
-- @opcional destinatario CL: ve solo sus filas (propiedad transportista = CL)
CREATE RECIPIENT IF NOT EXISTS rds_cl_${entorno} COMMENT 'Transportista CL' PROPERTIES ('transportista' = 'CL');
-- @opcional
GRANT SELECT ON SHARE rutas_transportistas_${entorno} TO RECIPIENT rds_cl_${entorno};
-- @opcional destinatario FC: ve solo sus filas (propiedad transportista = FC)
CREATE RECIPIENT IF NOT EXISTS rds_fc_${entorno} COMMENT 'Transportista FC' PROPERTIES ('transportista' = 'FC');
-- @opcional
GRANT SELECT ON SHARE rutas_transportistas_${entorno} TO RECIPIENT rds_fc_${entorno};
-- @opcional destinatario ED: ve solo sus filas (propiedad transportista = ED)
CREATE RECIPIENT IF NOT EXISTS rds_ed_${entorno} COMMENT 'Transportista ED' PROPERTIES ('transportista' = 'ED');
-- @opcional
GRANT SELECT ON SHARE rutas_transportistas_${entorno} TO RECIPIENT rds_ed_${entorno};
-- @opcional destinatario MY: ve solo sus filas (propiedad transportista = MY)
CREATE RECIPIENT IF NOT EXISTS rds_my_${entorno} COMMENT 'Transportista MY' PROPERTIES ('transportista' = 'MY');
-- @opcional
GRANT SELECT ON SHARE rutas_transportistas_${entorno} TO RECIPIENT rds_my_${entorno};

-- Permisos por dominio (los grupos los crea Terraform)
-- @opcional
GRANT USE SCHEMA, SELECT ON SCHEMA ${cat_operaciones}.gold TO `operaciones_analistas`;
-- @opcional
GRANT USE SCHEMA, SELECT, EXECUTE ON SCHEMA ${cat_finanzas}.gold TO `finanzas_analistas`;
-- @opcional
GRANT USE SCHEMA, SELECT ON SCHEMA ${cat_comercial}.gold TO `comercial_analistas`;
-- @opcional
GRANT USE SCHEMA, SELECT, MODIFY ON SCHEMA ${cat_finanzas}.agentes TO `compras_aprobadores`;
