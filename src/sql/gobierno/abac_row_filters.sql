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
CREATE OR REPLACE VIEW ${cat_operaciones}.gold.v_cumplimiento_transportista
COMMENT 'Cumplimiento mensual del SLA, filtrado al transportista que consulta (Delta Sharing)'
AS SELECT transportista, ciudad, mes_servicio, entregas, tarde_sla, tarde_sla_segun_transportista, ausentes_sin_visita,
          cumplimiento_sla_pct
   FROM ${cat_operaciones}.gold.agg_sla_mensual
   WHERE transportista = current_recipient('transportista');

-- @opcional share y destinatarios (requiere Delta Sharing habilitado y permisos de metastore admin)
CREATE SHARE IF NOT EXISTS rutas_transportistas_${entorno} COMMENT 'Cumplimiento de SLA para cada transportista (solo lo suyo)';
-- @opcional
ALTER SHARE rutas_transportistas_${entorno} ADD VIEW ${cat_operaciones}.gold.v_cumplimiento_transportista;

-- Permisos por dominio (los grupos los crea Terraform)
-- @opcional
GRANT USE SCHEMA, SELECT ON SCHEMA ${cat_operaciones}.gold TO `operaciones_analistas`;
-- @opcional
GRANT USE SCHEMA, SELECT, EXECUTE ON SCHEMA ${cat_finanzas}.gold TO `finanzas_analistas`;
-- @opcional
GRANT USE SCHEMA, SELECT ON SCHEMA ${cat_comercial}.gold TO `comercial_analistas`;
-- @opcional
GRANT USE SCHEMA, SELECT, MODIFY ON SCHEMA ${cat_finanzas}.agentes TO `compras_aprobadores`;
