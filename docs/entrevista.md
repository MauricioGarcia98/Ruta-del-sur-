# Guía de entrevista: 120 preguntas con respuesta

Respuestas cortas, con los números reales del proyecto.


## El proyecto en general

**1. Contame el proyecto en dos minutos.**  
Un operador logístico con 8 transportistas tercerizados pagaba de más y no sabía por qué entregaba tarde. Armé la plataforma: CDC de OMS y WMS con Lakeflow Connect, GPS en streaming, Airflow para portales de transportistas (SFTP, APIs, mail), silver en Lakeflow, gold en dbt con tests y contratos. La IA lee las facturas PDF y las concilia contra entregas reales, y un agente prepara reclamos de penalidades con la cláusula como evidencia, que una persona aprueba en una Databricks App; las decisiones quedan en Lakebase y alimentan la evaluación en MLflow.

**2. ¿Por qué una empresa simulada?**  
Porque necesito defectos reales (archivos que cambian, horas sin zona, facturas duplicadas) y una verdad contra la cual medir. El simulador genera lo reportado y la verdad por separado; la lluvia y el IPC son reales.

**3. ¿Cómo sabés que tus conclusiones no están arregladas?**  
El escenario se sorteó en secreto y se publicó solo el hash. El análisis se commiteó antes de revelar. Además documenté que dos causas se filtraron por un script de verificación y cambié la herramienta.

**4. ¿Qué fue lo más difícil?**  
Que los números de la plataforma coincidieran exactamente con la verdad: aparecieron un bug de redondeo en el simulador y una regla de GPS mal particionada. Y la deprecación de Knowledge Assistant y Supervisor a mitad del proyecto.

**5. ¿Qué harías distinto?**  
Instrumentar la verificación contra la verdad desde el día uno con salida ciega por defecto, y diseñar los agentes sobre Genie desde el principio, dado el rumbo de la plataforma.

**6. ¿Cuánto cuesta correrlo?**  
Azure USD 6-10 por día prendido; un ciclo up→capturas→down ronda USD 5-10. Databricks serverless por uso, medido con system.billing y tags por dominio.

**7. ¿Cuál es el resultado de negocio?**  
Detecta el 100 % de la sobrefacturación sorteada, calcula penalidades con 0,09 % de error y propone reclamos (octubre: $2,13 millones en 7 borradores) con la cláusula vigente, aprobados por una persona.

**8. ¿Qué es lo distintivo frente a otros portfolios?**  
El ciclo completo: datos → agente → acción con plata → aprobación humana → evaluación, más un análisis ciego verificable.


## Ingesta y Airflow

**9. ¿Por qué Airflow y no Lakeflow Jobs?**  
La mitad del trabajo está fuera de Databricks: SFTP, APIs con OAuth/429/500, mails, horarios por proveedor. Un DAG por transportista aísla fallas. Databricks queda como motor.

**10. ¿Por qué un DAG por transportista?**  
Cada proveedor falla distinto y a distinta hora; si uno está caído, los demás siguen y los reintentos son por proveedor.

**11. ¿Qué hace Airflow con los archivos?**  
Normaliza formato (Excel con celdas combinadas, Latin-1, JSON paginado) a JSONL, guarda el crudo, valida el contrato de datos y escribe con nombre por hash. No interpreta estados: eso está en silver.

**12. ¿Cómo garantizás idempotencia?**  
El nombre del archivo en la landing depende del contenido (sha256): un reintento sobrescribe. Silver además deduplica por transportista, guía e intento.

**13. ¿Qué pasa si un transportista cambia el formato?**  
El contrato de datos falla en Airflow: el archivo va a cuarentena con el error y el DAG queda en rojo. Es el incidente 2.

**14. ¿Cómo se autentica Airflow en Databricks?**  
Workload identity en AKS: el pod obtiene un token de Entra ID; la conexión usa use_default_azure_credential. Sin PAT.

**15. ¿Cómo corre dbt desde Airflow?**  
Cosmos con DBT_RUNNER renderiza un task por modelo y test desde el manifest; el token se inyecta en pre_execute.

**16. ¿Cómo manejás el 429 de Rápido Sur?**  
Respetando Retry-After; los 500 de MotoYa con backoff exponencial y tope de reintentos.

**17. ¿Qué es un Asset en Airflow 3?**  
Un dato con nombre (rutas://landing/portales) que las tareas actualizan; el orquestador se agenda por Assets en vez de por hora.

**18. ¿Cómo testeás DAGs?**  
DagBag sin errores, reintentos y dueños, clientes contra las APIs simuladas con TestClient y dag.test() de punta a punta.

**19. ¿Por qué falló tu primer dag.test()?**  
La tarea fallaba (Variable con guion no resuelta) y quedaba esperando el reintento de 10 minutos; parecía colgado.

**20. ¿Lakeflow Connect para qué?**  
CDC por log de Postgres (WAL lógico) y SQL Server (CDC nativo): captura UPDATE y DELETE sin consultas pesadas.

**21. ¿Qué requisitos tiene el CDC de Postgres?**  
wal_level=logical, slots y senders suficientes, usuario con replicación, REPLICA IDENTITY FULL para que viajen las filas completas.

**22. ¿Cómo es la arquitectura de Lakeflow Connect para bases?**  
Un gateway (cómputo clásico, lee el log y escribe en un Volume de staging) y un pipeline de ingesta serverless que aplica los cambios.

**23. ¿Qué hacés si no hay Postgres real?**  
Modo archivos: el mismo log de CDC como Parquet y AUTO CDC en el pipeline, con historia SCD 2.


## Streaming y Lakeflow

**24. ¿Por qué watermark sobre la hora del dispositivo?**  
Porque un celular sin señal manda horas de eventos juntos; con la hora de recepción quedarían en la ventana equivocada.

**25. ¿Por qué 6 horas?**  
Mayor que el peor lote offline observado (3,5 h); más grande aumenta estado sin beneficio.

**26. ¿Cómo deduplicás el GPS?**  
dropDuplicatesWithinWatermark por event_id; bronze guarda todo para medir la calidad de la app.

**27. ¿Cómo detectás saltos de GPS?**  
Pico de ida y vuelta: velocidad de entrada y salida > 150 km/h, o alejarse > 30 km y volver, dentro del mismo viaje.

**28. ¿Por qué no alcanzaba con la velocidad?**  
Los pings están separados 1-2 horas: un salto de 50 km da 30 km/h.

**29. ¿Por qué por viaje y no por dispositivo?**  
Un dispositivo intercala eventos de varias guías; calcular velocidad entre guías inventa saltos y descarta llegadas reales.

**30. ¿Qué es un ausente sin visita?**  
Un intento reportado como ausente sin evento de llegada GPS en las 2 h previas; es la señal de 'no estaba' falsos.

**31. ¿Cómo resolviste el WMS sin zona horaria?**  
Convirtiendo con la zona del servidor de cada depósito; Mendoza está en hora de Chile y cambia de horario.

**32. ¿Cuántos despachos hubieran quedado mal?**  
7.031 en la demo con un '+3' fijo.

**33. ¿Qué error de timestamps tuviste?**  
Parquet con nanosegundos que Spark no lee, y luego TIMESTAMP_NTZ que exigía habilitar una feature; lo resolví con cast a TIMESTAMP en bronze sin mover el reloj.

**34. ¿Materialized view o streaming table?**  
Streaming para fuentes incrementales; MV para agregaciones o joins que tienen que recalcularse (órdenes vigentes desde SCD 2).

**35. ¿Cómo sabés qué tabla falló en un pipeline?**  
Con los eventos del pipeline: error.exceptions[0].message, no el mensaje del update.

**36. ¿Qué pasó con el update que no se podía iniciar?**  
Un update fallido se reintentaba solo; hubo que detenerlo y esperar IDLE.


## dbt y modelado

**37. ¿Por qué dbt para gold?**  
Lo mantienen analistas: SQL con tests, contratos de modelo, documentación y PR. Streaming y CDC quedan en Lakeflow.

**38. ¿Cómo corre dbt en la CI sin Databricks?**  
DuckDB con un silver de laboratorio generado con el mismo código; macros con adapter.dispatch para lo que cambia.

**39. ¿Cómo calculás horas hábiles en SQL?**  
Con el acumulado de días no hábiles de dim_calendario y dos joins por igualdad: horas − 24 × no hábiles intermedios.

**40. ¿Por qué no una subconsulta correlacionada?**  
Spark restringe correlaciones con desigualdades; el acumulado es más simple y rápido.

**41. ¿Qué es un contrato de modelo?**  
La garantía de columnas y tipos de un modelo; si cambia, el build falla. Lo usé en conciliación y penalidades.

**42. ¿Qué detecta el test relationships?**  
Entregas de un transportista que no está en el maestro (incidente 8): el test frena el build y el arreglo es el proceso de alta.

**43. ¿Cómo clasificás la causa de una demora?**  
Cambio de dirección post-despacho, transportista (con o sin lluvia), depósito (> 24 h hábiles), reentrega/ausencia o promesa imposible.

**44. ¿Cómo calculás la tarifa correcta?**  
Tarifa base × factor: IPC(m−1)/IPC(base), o polinómica (1−w)·IPC + w·Gasoil; trimestral usa el mes previo al trimestre.

**45. ¿Qué es la conciliación?**  
Cada factura leída del PDF contra el costo correcto de las entregas reales: efecto tarifa, reentregas sin intento, reentregas por ausentes sin visita.

**46. ¿Cómo elegís la versión vigente del contrato?**  
La versión con mayor vigencia_desde menor o igual al primer día del mes.

**47. ¿Qué problema tuviste con variables en dbt_project?**  
Las variables con default no se renderizan en la configuración del proyecto; hay que pasar el default en cada var().

**48. ¿Y con el job de dbt en Databricks?**  
Con profiles_directory usaba mi profiles.yml sin token; sin él, Databricks genera el perfil con la identidad del job.

**49. ¿Cómo validás dbt contra la realidad?**  
verificar_contra_verdad.py compara penalidades, conciliación y SLA con la verdad del simulador en cada PR.

**50. ¿Cuánto error tenías al principio?**  
1,31 % total y 21 % de meses fuera del 2 %; después 0,00 % en CI y 0,09 % en Databricks.


## IA de documentos

**51. ¿Por qué ai_parse_document y no un OCR externo?**  
Los datos no salen de la plataforma, no hay otro contrato ni servicio y queda gobernado en Unity Catalog.

**52. ¿Cómo convertís montos argentinos?**  
La IA los copia tal cual y una expresión SQL determinística los convierte; así un error de formato no depende del modelo.

**53. ¿Por qué extraer el anexo página por página?**  
En una sola llamada las listas largas se cortaban (96 % de líneas); por página: 99,3 %.

**54. ¿Cómo deduplicás facturas?**  
Semánticamente por CUIT + número, quedándome con la copia de mayor confianza; el hash del archivo no sirve con un re-escaneo.

**55. ¿Qué precisión lograste?**  
Neto 100 %, número 100 %, cantidad y subtotal 98,8 %, líneas 99,3 %, sobrefacturación 100 %.

**56. ¿Qué errores dio la IA?**  
Una fecha '02/2026' en lugar de dd/mm/aaaa, y un 1.644 leído donde decía 1.640 en una escaneada.

**57. ¿Cómo evitás reprocesar documentos?**  
LEFT ANTI JOIN contra lo ya parseado o extraído: cada documento se procesa una sola vez.

**58. ¿Por qué falló el MERGE?**  
Dos tareas en paralelo escribían la misma tabla con MERGE; las puse en serie.

**59. ¿Cómo partís los contratos?**  
Por cláusula (9.2., CLÁUSULA PRIMERA) con transportista, documento, vigencia y título: 659 fragmentos de 10 documentos.

**60. ¿Por qué por cláusula y no chunks genéricos?**  
La cita tiene que ser exacta y verificable, y una cláusula no debe mezclarse con otra.

**61. ¿Cómo clasificás reclamos?**  
ai_classify multietiqueta con descripciones, ai_analyze_sentiment; la guía sale por regex porque es un patrón fijo.

**62. ¿Cuándo no usarías IA?**  
Para patrones fijos (guías), conversiones de formato y cálculos de plata: reglas determinísticas.


## Agentes y evaluación

**63. ¿Cómo funciona el agente de reclamos?**  
Un Genie Agent en modo agente con tres funciones de UC: penalidad_transportista (monto), clausula_vigente (cita) y evidencia_entregas_tarde (guías). Termina con un JSON.

**64. ¿Por qué el modelo no calcula el monto?**  
Porque es plata: el monto sale de una función determinística probada; el modelo explica y cita.

**65. ¿Qué pasa si el agente devuelve otro monto?**  
proponer.py compara con la función, usa el de la función y marca el reclamo para revisión.

**66. ¿Qué pasó con el Knowledge Assistant?**  
Databricks lo pasó a legacy y no permite crear nuevos; el despliegue cae al plan B: Genie de contratos con cláusulas y función.

**67. ¿Y el Supervisor Agent?**  
También legacy; el agente de reclamos es un Genie Agent con funciones.

**68. ¿Cómo evitás citar una cláusula derogada?**  
clausula_vigente devuelve primero la adenda vigente ese mes que sustituye la cláusula.

**69. ¿Cómo evaluás el asistente de contratos?**  
50 preguntas con cláusula y valores esperados generados desde los términos reales; 98 % y 100 %.

**70. ¿Y el agente de reclamos?**  
16 casos contra la verdad del simulador: 100 % con error < 2 % y 100 % de cláusula correcta.

**71. ¿Por qué MLflow 3?**  
mlflow.genai.evaluate con scorers propios, trazas y comparación entre versiones; la evaluación es compuerta del deploy a prod.

**72. ¿Cómo entra la decisión humana en la evaluación?**  
La app escribe en Lakebase, registrado en Unity Catalog; la evaluación lee las decisiones con SQL.

**73. ¿Por qué no simulaste decisiones humanas?**  
Porque serían inventadas: la evaluación dice que no hay decisiones hasta que alguien use la app.

**74. ¿Cómo consultás un Genie en modo agente?**  
POST a /api/2.0/genie/agents/{id}/responses, que responde Server-Sent Events; el texto final está en response.completed.

**75. ¿Cómo descubriste el campo sql_functions?**  
Probando contra la API, que valida el esquema estrictamente.

**76. ¿Cómo garantizás que Genie y el dashboard dan igual?**  
Los dos usan las Metric Views; genie_eval.py lo verifica: 4/4.

**77. ¿Qué es una Metric View?**  
Una definición YAML gobernada de dimensiones y medidas; los ratios con MEASURE() se reagregan bien a cualquier nivel.


## App, Lakebase y gobierno

**78. ¿Por qué una Databricks App?**  
Un dashboard no permite acciones; una app externa duplicaría permisos. La app hereda identidad y recursos.

**79. ¿Por qué Lakebase?**  
La aprobación es transaccional (unicidad por reclamo, monto aprobado ≤ propuesto) y se registra en Unity Catalog para leerla con SQL.

**80. ¿Cómo se autentica la app en Lakebase?**  
Con un token OAuth del service principal generado por la API de credenciales de base de datos.

**81. ¿Qué permisos necesita la app?**  
SELECT sobre las propuestas (lo da databricks_setup.py permisos-app) y el recurso database del bundle.

**82. ¿Cómo sabés quién decidió?**  
Databricks Apps inyecta el header X-Forwarded-Email.

**83. ¿Por qué tres catálogos?**  
Un dominio por catálogo (operaciones, finanzas, comercial) con dueño, storage y permisos propios: mesh liviano.

**84. ¿Qué es ABAC?**  
Políticas por tag: toda columna con tag pii se enmascara salvo para pii_readers, sin máscara columna por columna.

**85. ¿Cómo comparte cada transportista solo lo suyo?**  
Una vista filtrada por current_recipient('transportista') en un único share con 8 destinatarios.

**86. ¿Qué no funcionó en el workspace de demo?**  
Delta Sharing externo deshabilitado en el metastore y grupos locales que no son principales de UC; quedó documentado.

**87. ¿Por qué no podés recrear la vista compartida?**  
Una vista en un share no se puede borrar; se usa CREATE VIEW IF NOT EXISTS + ALTER VIEW.

**88. ¿Cómo manejás sentencias que dependen de permisos?**  
Marcadas @opcional en el SQL: el ejecutor informa y sigue.

**89. ¿Qué bug tenía tu ejecutor de SQL?**  
Una línea en blanco hacía perder la marca @opcional; ahora hay un test.


## Infraestructura y CI/CD

**90. ¿Qué crea Terraform?**  
Todo Azure (Postgres, SQL, Event Hubs, ADLS con SFTP, Key Vault, Container Apps, AKS+Airflow, Databricks) y la plataforma de UC.

**91. ¿Por qué dos pasadas de apply?**  
Primero ACR, workspace y AKS para construir imágenes y configurar el provider de Databricks; después el resto.

**92. ¿Cómo es el login sin contraseñas?**  
OIDC: credencial federada solo para el environment azure del repo; Terraform y Databricks con la misma identidad.

**93. ¿Cómo funcionan up y down?**  
Un workflow con acción up/capturas/diagnóstico/down, también por GitOps con infra/estado.yml.

**94. ¿Qué valida la CI?**  
Lint, tests, dbt en DuckDB + verificación contra la verdad, Airflow con constraints oficiales, terraform validate, bundle validate.

**95. ¿Qué bloquea prod?**  
La evaluación de agentes y de Genie con --compuerta.

**96. ¿Por qué SFTP de Azure Storage y no una VM?**  
Es administrado, se habilita en la cuenta ADLS con usuarios locales por carpeta y se borra con el resource group.

**97. ¿Por qué Azure SQL serverless?**  
CDC requiere vCore (Basic no lo soporta) y serverless se pausa solo.

**98. ¿Por qué acceso público a las bases?**  
Para que el serverless llegue en la demo; en producción Private Link/NCC (ADR-011).

**99. ¿Cómo sacás capturas de la UI?**  
Con un usuario temporal de Entra ID y Playwright (con TOTP para el segundo factor), que down borra.

**100. ¿Por qué evidencias renderizadas en el workspace de demo?**  
La UI pide login interactivo; renderizo datos reales de la API y lo aclaro al pie de cada imagen.

**101. ¿Cómo versionás el dashboard?**  
Generado por script como JSON por target y desplegado por el bundle; cada consulta se prueba antes.


## Análisis y negocio

**102. ¿Por qué subió el costo por entrega?**  
+34 % ene→oct: precio contractual +24,8 % (IPC y gasoil reales), mezcla de zonas +7,1 %, sobrefacturación de TN en sep-oct.

**103. ¿Cómo separaste precio de mezcla?**  
Índice a mezcla constante de enero: costo por zona de cada mes ponderado con la mezcla de enero.

**104. ¿De quién es la culpa de las demoras?**  
Mayormente del transportista en picos de volumen; el depósito de Rosario suma desde junio; la promesa no cambió.

**105. ¿Cómo encontraste el problema de Rosario?**  
La ola de las 23 h desapareció en junio y las horas en depósito subieron de 8 a 13,7.

**106. ¿Cómo descartaste el reemplazo de choferes?**  
No hubo altas de choferes ni un salto sostenido de ausentes sin visita.

**107. ¿Qué falso positivo tuviste?**  
Un efecto tarifa en Logística Andina por un dígito mal leído; lo había marcado como 'verificar a mano'.

**108. ¿Por qué el ajuste mal aplicado cobra de menos?**  
Con los índices reales el componente de combustible creció más que el IPC general; aplicar IPC le baja la tarifa.

**109. ¿La narrativa del directorio se confirmó?**  
No del todo: no hay tendencia 8→14 % sino picos; el análisis lo dice en vez de forzar la historia.

**110. ¿Cuánto se puede reclamar?**  
Octubre: 7 reclamos por $2,13 millones más la sobrefacturación de TN (~$630 mil/mes).

**111. ¿Qué pasó con la filtración del escenario?**  
Un script imprimía detalles de la verdad; lo documenté como no ciego y el script ahora solo muestra ✔/✘.


## Escala y operación

**112. ¿Qué se rompe a 10x?**  
Las vistas materializadas del GPS y el EXISTS de validación; pasaría a estado por viaje en streaming y join por guía con clustering.

**113. ¿Cómo escala el costo de la IA?**  
Con transportistas × meses (reclamos) y páginas de factura, no con entregas.

**114. ¿Qué SLOs tenés?**  
Frescura de intentos ≤ 30 h, facturas conciliadas ≥ 95 %, latencia GPS p95 ≤ 10 min, cero entregas sin contrato.

**115. ¿Cómo te enterás de un problema?**  
Controles en ops.controles, notificaciones del pipeline, DAGs en rojo y tests de dbt.

**116. ¿Qué harías con datos reales de un cliente?**  
El simulador quedaría para tests de integración y caos; las reglas y la evaluación se mantienen.

**117. ¿Cómo documentaste los incidentes?**  
Postmortem sin culpables y runbook por incidente, con la consulta de diagnóstico.

**118. ¿Cómo te protegés de cambios de la plataforma?**  
Plan B documentado por pieza, y despliegue que detecta qué está disponible (KA/Supervisor o Genie).

**119. ¿Qué falta?**  
Sumar el calendario de eventos como regresor del pronóstico (el backtest da intervalos angostos en CyberMonday), decisiones humanas reales en la app y correr up en Azure para las capturas de la interfaz.

**120. ¿Cómo repetís exactamente la misma empresa?**  
Semilla fija, fecha de corte fija y el escenario revelado verificado contra el hash.

**121. ¿Qué aprendiste?**  
Que la verificación contra la verdad encuentra errores que ningún test unitario ve, y que los agentes son confiables cuando no hacen cuentas.
