# Decisiones técnicas (ADRs)

Formato: contexto → opciones → decisión → trade-offs → cuándo lo cambiaría. Al final, qué pasaría con 10 veces más volumen.

---

## ADR-001 — Simular la empresa con defectos reales y datos públicos reales {#adr-001}

**Contexto.** Un portfolio con datos "limpios" no demuestra nada. Tampoco se pueden usar datos reales de un operador.
**Opciones.** Datasets públicos de logística (sin contratos ni facturas), generador genérico (Faker), simulador propio.
**Decisión.** Simulador propio, determinístico por semilla, que genera *lo reportado* (lo que ven los sistemas) y *la
verdad* (lo que pasó), con lluvia, feriados e IPC reales y un escenario sellado por hash.
**Trade-offs.** Más trabajo inicial; el riesgo de que el simulador "sepa" las respuestas se controla con el escenario
ciego y con la verificación contra la verdad (que además encontró un bug en el propio simulador: redondeaba horas antes
de comparar contra el SLA).
**Cuándo lo cambiaría.** Con datos reales de un cliente, el simulador queda solo para tests de integración y caos.

## ADR-002 — Airflow para orquestar, Databricks como motor {#adr-002}

**Contexto.** 8 transportistas con canales distintos (SFTP, API, mail), horarios distintos y fallas distintas (429, 500,
tokens que vencen, archivos que no llegan). Después hay que correr Databricks y dbt en orden.
**Opciones.** Lakeflow Jobs para todo; Azure Data Factory; Airflow.
**Decisión.** Airflow 3 (Helm chart oficial en AKS; docker-compose en desarrollo). Un DAG por transportista (un proveedor
caído no frena a los demás), Assets para disparar el orquestador, Cosmos para ver el grafo de dbt.
**Trade-offs.** Un componente más para operar (AKS, Postgres de metadatos, upgrades). Se mitiga: Airflow solo existe
durante `up`, LocalExecutor en un nodo, imagen propia con DAGs y dbt adentro.
**Cuándo lo cambiaría.** Si las fuentes externas pasaran a ser conectores administrados (Lakeflow Connect para SaaS) o
eventos, Lakeflow Jobs alcanza (como en AndesCrédito) y Airflow sobra.

### Actualización del primer `up` real: Airflow en Container Apps

La suscripción de Azure respondió `ErrCode_InsufficientVCPUQuota: remaining 0 for family standardBsv2Family` (y la serie D
no estaba permitida): AKS no se podía crear. Airflow pasó a **Azure Container Apps** (`airflow standalone`, LocalExecutor,
metadatos en una base del mismo Postgres Flexible, identidad administrada para Key Vault y Databricks), que usa otra cuota y
cobra por uso. AKS + Helm queda como opción (`airflow_en_aks = true`) para suscripciones con cuota. El workflow opera Airflow
por su API REST (`scripts/plataforma/airflow_api.py`), probada contra la imagen real antes de subirla.
Por la misma cuota, si el gateway de Lakeflow Connect (cómputo clásico) no arranca, el setup pasa a `modo_fuentes=archivos`.

## ADR-003 — Airflow normaliza formato, no contenido {#adr-003}

**Decisión.** Airflow convierte Excel con celdas combinadas, CSV en Latin-1 y JSON paginado a un JSONL común, guarda el
archivo crudo tal cual, valida el contrato de datos y escribe con nombre por hash. El mapeo de estados ("NOT_HOME",
"AUS", "No se encontró destinatario" → `ausente`) está en silver, versionado.
**Por qué.** Spark lee mal Excel con celdas combinadas; pero si Airflow interpretara estados, la lógica de negocio quedaría
fuera del lakehouse y sin linaje.
**Trade-off.** Dos copias en la landing (cruda y normalizada). Son chicas y la cruda es la evidencia ante un reclamo.

## ADR-004 — Contratos de datos ejecutables con cuarentena {#adr-004}

`contratos/datos/transportistas.yml` declara columnas, encoding, zona horaria y garantía de entrega por transportista.
Airflow lo valida antes de subir; el archivo que no cumple va a `cuarentena/` con el error y el DAG falla (incidente 2).
Silver además deduplica por la clave de idempotencia declarada. **Cuándo cambiarlo:** con un esquema publicado por el
proveedor (OpenAPI, Avro) se valida contra ese esquema.

## ADR-005 — Lakeflow para bronze/silver, dbt para gold {#adr-005}

**Contexto.** Streaming (GPS), CDC (OMS/WMS) y archivos incrementales necesitan estado; la lógica de negocio (qué es tarde,
cuánto corresponde facturar, penalidades) la tienen que poder cambiar analistas con revisión.
**Decisión.** Lakeflow Declarative Pipelines hasta silver; dbt para gold, con tests, contratos de modelo y docs.
**Trade-off.** Dos herramientas y dos linajes (se unen en Unity Catalog). Ganancia: el analista de Finanzas abre un PR a
`penalidades_mensuales.sql` sin tocar streaming.
**Cuándo lo cambiaría.** Si el equipo fuera solo de ingenieros, todo en Lakeflow con Materialized Views.

## ADR-006 — dbt corre igual en Databricks y en DuckDB {#adr-006}

La CI no tiene Databricks: `scripts/local_silver.py` arma en DuckDB las mismas tablas silver (con el mismo código de
normalización) y `dbt build --target ci` corre los 59 nodos. Macros con `adapter.dispatch` para lo que cambia (horas entre
timestamps, series de fechas). `verificar_contra_verdad.py` compara gold contra la verdad del simulador en cada PR.
**Trade-off.** Hay que mantener la equivalencia silver Lakeflow ↔ DuckDB; un desvío lo detecta la verificación.

## ADR-007 — Horas hábiles con acumulado de calendario {#adr-007}

Los contratos dicen "sin computar domingos ni feriados". En SQL se resuelve con `dim_calendario.no_habiles_acum` y dos
joins por igualdad (sin subconsultas correlacionadas, que Spark restringe). La misma regla está en Python
(`rutas_del_sur.tiempo.horas_habiles`) y los tests comparan ambas.

## ADR-008 — Zona horaria por depósito, nunca un "+3" fijo {#adr-008}

El WMS guarda hora local sin zona y el servidor de Mendoza está en hora de Chile (que cambia de horario). Silver convierte
con `to_utc_timestamp` y la zona del servidor de cada depósito (incidente 4: 7.031 despachos habrían quedado corridos).

## ADR-009 — El monto lo calcula una función, no el modelo {#adr-009}

**Contexto.** Un agente que propone reclamos con plata no puede "hacer cuentas".
**Decisión.** `rutas_del_sur.penalidades.calcular` (Python, con guardrails de unidades y tope) es la verdad; la misma
lógica está en dbt (`penalidades_mensuales`) y en una función de UC (`calcular_penalidad`); el agente llama a
`penalidad_transportista`. Si el monto del borrador difiere de la función, se usa el de la función y se marca.
**Resultado.** 100 % de los montos del agente dentro del 2 % de la verdad (son idénticos a la función).

## ADR-010 — Metric Views como única definición de métricas {#adr-010}

"% tarde" y "costo por entrega" se definen una vez (`mv_sla`, `mv_costo`) y los usan dashboard, Genie y agente. El
criterio del plan "dan igual en los tres" se cumple por construcción.

## ADR-011 — Acceso público a las bases simuladas durante la demo {#adr-011}

Postgres y Azure SQL tienen firewall abierto con TLS y claves fuertes de Key Vault, porque el serverless de Databricks
necesita llegar. **En producción:** Private Link / NCC desde serverless y sin reglas abiertas. Las bases viven solo
durante `up`.

## ADR-012 — Identidades sin secretos {#adr-012}

GitHub → Azure por OIDC (credencial federada solo para el environment `azure`); Terraform y Databricks con la misma
identidad; Airflow con workload identity (lee Key Vault y entra a Databricks con token de Entra ID, sin PAT); la app con
su service principal. Los únicos secretos son los de las fuentes simuladas, generados por Terraform y guardados en Key
Vault.

## ADR-013 — Tres catálogos por dominio {#adr-013}

`rds_operaciones_*`, `rds_finanzas_*`, `rds_comercial_*`: cada uno con su dueño, su storage y sus permisos (mesh liviano).
Contratos y tarifas tienen tag `contrato_confidencial`; PII con tag `pii` y una política ABAC por tag (no máscara por
columna).

## ADR-014 — Knowledge Assistant y Supervisor pasaron a legacy: Genie Agents + funciones + cláusulas {#adr-014}

**Contexto.** Al desplegar, Databricks respondió: *"Knowledge Assistant / Supervisor Agent is now a legacy feature. New
instances can no longer be created for this account. Please use Genie Agents instead."* El plan ya listaba este riesgo
("features nuevas cambian o no están") con plan B.
**Decisión.**
1. Los contratos se parten **por cláusula** al parsear (`contratos_clausulas`: transportista, documento, vigencia, número,
   título, texto). Es mejor que un RAG genérico para este caso: la cita es exacta y verificable.
2. `clausula_vigente(transportista, mes, tema)` devuelve primero la adenda que sustituye la cláusula, si está vigente ese
   mes (incidente 5).
3. Tres Genie Agents como código: operaciones (Metric Views), contratos (cláusulas + función) y reclamos (penalidad,
   evidencia y cláusula como funciones de UC), consultados en modo agente.
4. Índice de Vector Search (`qwen3-embedding`, multilingüe) sobre las cláusulas, para búsquedas en lenguaje libre.
5. `agentes/desplegar.py` intenta primero KA/Supervisor y cae al plan B si la cuenta no los permite.
**Resultado.** Contratos: 98 % cláusula correcta y 100 % valores correctos en 50 preguntas; reclamos: 100 %/100 %.

## ADR-015 — Lakebase para las decisiones humanas {#adr-015}

La aprobación es transaccional (una decisión por reclamo, restricción de unicidad, monto aprobado ≤ propuesto). Lakebase
(Postgres administrado) se registra en Unity Catalog como catálogo, así la evaluación lee las decisiones con SQL sin
copiar datos.

## ADR-016 — Facturas: la IA lee, la regla convierte {#adr-016}

`ai_extract` copia los montos "tal cual" ($ 1.234.567,89) y la conversión es una expresión SQL determinística. El anexo
de reentregas se extrae página por página (en una sola llamada la lista se cortaba: 96 % → 99,3 % de líneas). Dedupe
semántico por CUIT + número, quedándose con la copia de mejor confianza (incidente 3).

## ADR-017 — Perfil económico por defecto (aprendido en el primer `up` real) {#adr-017}

**Contexto.** La suscripción de Azure del proyecto mostró, en 5 intentos y 2 diagnósticos de solo lectura: cuota de vCPU
0 para la serie B v2 y tamaños D restringidos (AKS imposible), Azure SQL con alta bloqueada en `eastus2` (y en 4 de 8
regiones), y Postgres Flexible sin el SKU barato. Storage, Key Vault, Event Hubs, Container Apps, ACR y Azure Databricks
se crearon sin problemas.
**Decisión.** Dos perfiles en Terraform (`perfil`):
- **economico** (por defecto): nada que necesite VMs o servidores de bases. OMS y WMS llegan como el mismo log de CDC en
  archivos y los aplica AUTO CDC (validado 100 % contra la verdad); Airflow en Container Apps con metadatos SQLite (vive
  solo durante `up`); Databricks solo serverless; sin endpoint de Vector Search; APIs que escalan a cero; app + Lakebase en
  un bundle aparte que no bloquea si no están disponibles.
- **completo**: agrega Postgres Flexible + Azure SQL (región configurable) y Lakeflow Connect con gateway.
**Trade-off.** El perfil económico no demuestra CDC por log contra bases reales en Azure (sí la semántica completa de CDC:
INSERT/UPDATE/DELETE, SCD 2). Ganancia: funciona en suscripciones de prueba y un ciclo cuesta ≈ USD 5–7.
**Cuándo lo cambiaría.** Con cuota de VMs y regiones habilitadas, `PERFIL=completo`.

---

## Análisis 10x (150.000 entregas/día)

| Pieza | Qué se rompe | Qué haría |
|---|---|---|
| GPS | ~9 M eventos/día; las MV con ventanas por dispositivo recalculan todo | `silver.gps_eventos` como streaming con estado por viaje (`applyInPandasWithState`) y vista materializada solo de llegadas |
| `intentos_validados` | `EXISTS` contra todo el GPS | join por guía con particionado/liquid clustering por `guia` y ventana de 2 h |
| Facturas | más páginas por factura | parseo solo de páginas de anexo (`pageRange`), lotes con `ai_query` en job dedicado |
| dbt | `fct_entregas` como tabla completa | modelos incrementales por `mes_servicio` (merge), tests sobre particiones nuevas |
| Airflow | 8 DAGs diarios no crecen | crece la landing: subir archivos grandes por SFTP→storage directo (sin pasar por el worker) |
| Agente | 8 reclamos/mes | sigue igual: el costo de IA escala con transportistas × meses, no con entregas |
| Costos | serverless por uso | `system.billing` por tag de dominio + presupuestos; warehouse con escalado |
