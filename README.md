# Rutas del Sur: plataforma de datos e IA de un operador logístico

**Azure · Databricks (Unity Catalog, Lakeflow Connect + Declarative Pipelines, Metric Views, Genie Agents, AI Functions, Vector Search, Lakebase, Apps, MLflow 3) · dbt · Airflow 3 · Terraform · GitHub Actions con OIDC**

> Proyecto de portfolio de **Mauricio Nahuel García** ([MauricioGarcia98](https://github.com/MauricioGarcia98)), segundo
> después de [AndesCrédito](https://github.com/MauricioGarcia98/Andes-credito). La empresa es inventada. Los problemas,
> las fuentes, los defectos de los datos y las fallas son los que pasan en producción.

![Genie de contratos en Azure Databricks citando la cláusula vigente de una adenda (captura real)](docs/capturas/azure/48-ui-genie_contratos.png)

📖 [Tutorial "construilo desde cero"](docs/tutorial/) · 🧭 [Guía paso a paso](docs/guia-paso-a-paso.md) · ☁️ [Levantar / borrar con un botón](docs/plataforma.md) ·
🧩 [Casos y análisis ciego](docs/casos/) · 🧠 [Evaluación de la IA](docs/evaluacion-ia.md) · 📐 [Decisiones técnicas (ADRs)](docs/decisiones-tecnicas.md) ·
🧯 [Postmortems](docs/postmortems/) · 🛠 [Runbooks](docs/runbooks/) · 📸 [Capturas](docs/capturas/) · 🎤 [Entrevista: 120 preguntas](docs/entrevista.md)

---

## El problema de negocio

Rutas del Sur entrega paquetes de e-commerce en AMBA, Córdoba, Rosario y Mendoza con **8 transportistas tercerizados**,
cada uno con su contrato: tarifas por zona y peso, ajuste por IPC o por fórmula polinómica con gasoil, SLA en horas hábiles,
penalidades (porcentaje de la tarifa, monto fijo o escalonada por cumplimiento), topes, exclusiones por lluvia y adendas.

El directorio tiene tres preguntas que nadie podía contestar:

1. **¿Por qué subió el costo por entrega?** ¿tarifas, mezcla de zonas, combustible, reentregas, o nos facturan de más?
2. **¿De quién es la culpa de las entregas tarde?** ¿transportista, depósito, clima o promesas comerciales?
3. **¿Cuánto le podemos reclamar a cada transportista según su contrato?** Hoy se hace a mano y se reclama poco.

## Qué hace la plataforma

![Arquitectura general](docs/arquitectura/img/01-general.png)

```mermaid
flowchart LR
  subgraph Fuentes["Sistemas de Rutas del Sur (simulados, con defectos reales)"]
    OMS[(OMS · Postgres)] -- CDC por WAL --> LFC[Lakeflow Connect]
    WMS[(WMS · SQL Server<br/>hora local sin zona)] -- CDC --> LFC
    GPS[App de choferes] --> EH[[Event Hubs · Kafka]]
    SFTP[SFTP: CSV, Latin-1, Excel] --> AF
    API[APIs: OAuth, cursor, 429, 500] --> AF
    MAIL[Mail + Excel adjunto] --> AF
    PDF[Facturas y contratos PDF<br/>algunos escaneados]
  end
  AF[Airflow 3 · Container Apps<br/>contrato de datos · idempotencia] --> LND[(Volume landing)]
  subgraph DBX["Azure Databricks · Unity Catalog (operaciones · finanzas · comercial)"]
    LFC --> B[bronze]
    EH --> B
    LND --> B
    B --> S[silver · Lakeflow<br/>TZ por depósito · GPS con watermark]
    PDF --> IA[ai_parse_document + ai_extract<br/>facturas y contratos por cláusula]
    S --> G[gold · dbt<br/>tests y contratos de modelo]
    IA --> G
    G --> MV{{Metric Views<br/>costo y SLA}}
    MV --> D[Dashboard AI/BI]
    MV --> GE[Genie: operaciones]
    G --> GC[Genie: contratos]
    G --> GR[Genie: agente de reclamos<br/>funciones de UC]
    GR --> APP[Databricks App<br/>aprobación humana]
    APP --> LB[(Lakebase)]
    LB --> EV[MLflow 3 · evaluación]
  end
```

| Pieza | Por qué esta herramienta |
|---|---|
| **Airflow** | La mitad del trabajo está fuera de Databricks: SFTP, APIs con sus mañas, mails, horarios distintos por proveedor. Databricks queda como motor ([ADR-002](docs/decisiones-tecnicas.md#adr-002)). |
| **Lakeflow Connect** | CDC real por log de Postgres y SQL Server, con `DELETE` y sin cargar las bases. |
| **Lakeflow Declarative Pipelines** | GPS en streaming (dedupe con watermark de 6 h, saltos de 50 km, lotes offline) y AUTO CDC. |
| **dbt** | La capa gold la mantienen analistas: SQL con tests, contratos de modelo, linaje y revisión por PR. Corre igual en Databricks y en DuckDB (CI). |
| **AI Functions** | Las facturas PDF (incluidas las escaneadas) pasan a filas sin sacar los datos de la plataforma. |
| **Genie Agents + funciones de UC** | El agente prepara el reclamo, pero el **monto lo calcula una función determinística** y la cláusula sale de los contratos partidos por cláusula. |
| **Databricks App + Lakebase** | Ningún reclamo sale sin que una persona lo apruebe. La decisión queda en Postgres y vuelve a la evaluación. |
| **MLflow 3** | Cada pieza de IA tiene métrica de negocio y evaluación automática contra respuestas conocidas. |
| **Terraform + GitHub Actions (OIDC)** | Todo Azure y la plataforma de Unity Catalog como código. `up` y `down` con un botón, sin contraseñas. |

## Resultados (corrida real en Databricks, escala 0,03 ≈ 450 entregas/día, 11 meses)

### ¿Cómo sé que las respuestas no están "arregladas"?

El simulador sorteó en secreto 2 a 4 causas de un catálogo de 6 y publicó solo el hash
(`6395f634…`). El análisis se escribió y se commiteó **antes** de revelar ([caso 1](docs/casos/01-analisis-ciego.md),
[revelación](docs/casos/02-revelacion.md)). La lluvia y la inflación son datos reales (Open-Meteo, INDEC).

| Causa sorteada | Real | Encontrada por el análisis |
|---|---|---|
| Mezcla de zonas (más entregas en periferia) | abril | abril: zona C 20 % → 35 %, +7,1 % de costo ✔ (ciego) |
| Depósito de Rosario despacha tarde | junio | junio: desaparece el turno noche, 8,0 → 13,7 h ✔ (ciego) |
| Sobrefacturación de reentregas | TN, septiembre | TN, septiembre, ~$630 mil/mes ✔ ¹ |
| Ajuste por gasoil mal aplicado | EP, mayo | EP, mayo (le cobra *de menos*) ✔ ¹ |
| Promesa 48 h en Córdoba / reemplazo de choferes | no estaban | descartadas ✔ |

¹ La existencia de estas dos causas se filtró al verificar la plataforma contra la verdad antes del análisis. Lo cuento en
el caso 1 y cambié la herramienta para que no vuelva a pasar.

### Las respuestas al directorio

- **Costo por entrega: +34 % entre enero y octubre.** Precio contractual (IPC y gasoil reales) +24,8 %, mezcla de zonas
  +7,1 %, sobrefacturación de TN en septiembre y octubre. La parte reclamable es la sobrefacturación más las penalidades.
- **Entregas tarde:** no hay una tendencia sostenida sino picos en Hot Sale y CyberMonday, cuando el volumen satura la
  capacidad de los transportistas. La mayor parte es del transportista. El depósito de Rosario suma demoras desde junio.
  Comercial no cambió la promesa.
- **Reclamos de octubre:** 7 borradores por $2,13 millones, cada uno con la cláusula vigente (adendas incluidas) y guías
  de evidencia, esperando aprobación en la app.

### La IA, medida

| Pieza | Métrica | Resultado |
|---|---|---|
| Lectura de facturas PDF (80, incl. escaneadas) | neto exacto / cantidad exacta / líneas del anexo | **100 % / 98,8 % / 99,3 %** |
| Conciliación factura vs. entregas | veredicto correcto (con o sin diferencias) | **100 %** de 80 |
| Sobrefacturación sorteada | detectada | **100 %** ($1.257.460) |
| Penalidades (dbt + función de UC) | error total contra la verdad | **0,09 %**, ningún mes > 2 % |
| Asistente de contratos (50 preguntas, incl. adendas) | cláusula correcta / valores correctos | **98 % / 100 %** |
| Agente de reclamos (16 casos) | monto con error < 2 % / cláusula correcta | **100 % / 100 %** |
| Reclamos de clientes (1.777) | motivo / guía / negativos detectados | **89 % / 100 % / 97 %** |
| Pronóstico de volumen (`ai_forecast`, backtest oct-nov) | error semanal / cobertura del intervalo 90 % | 17 % / 68–82 % (intervalo angosto: no ve los eventos) |

Detalle, incluido lo que salió mal: [docs/evaluacion-ia.md](docs/evaluacion-ia.md).

![La plataforma contra la verdad](docs/evidencias/api/07-verificacion-verdad.png)

## Corrida real en Azure (un botón)

El workflow `up` levantó todo desde cero en una suscripción de Azure con el **perfil económico**
([ADR-017](docs/decisiones-tecnicas.md#adr-017)): Terraform, carga de fuentes, Lakeflow, Airflow orquestando los 8
portales (31/31 corridas OK y el orquestador en `success`), bootstrap, 3 Genie Agents, evaluación y **45 capturas reales**
de la interfaz. Después, `down` dejó Azure en cero. Galería completa: [docs/capturas](docs/capturas/).

| | | |
|---|---|---|
| ![](docs/capturas/azure/10-portal-resource-group.png) | ![](docs/capturas/azure/71-airflow-orquestador.png) | ![](docs/capturas/azure/33-ui-pipeline-lakeflow.png) |
| Resource group creado por Terraform | Airflow: orquestador disparado por Assets | Pipeline de Lakeflow |
| ![](docs/capturas/azure/41-ui-linaje-penalidades.png) | ![](docs/capturas/azure/46-ui-dashboard.png) | ![](docs/capturas/azure/47-ui-genie.png) |
| Linaje en Unity Catalog | Dashboard AI/BI | Genie respondiendo en vivo |

Llegar ahí costó 12 corridas, y cada falla quedó documentada: cuota de VMs en 0 y Azure SQL bloqueado en la región
(perfil económico), el token OIDC de `az` que vence a los 5 minutos, la clave de Airflow que se coló en el log público
([postmortem 09](docs/postmortems/09-secreto-en-log-publico.md)), Airflow standalone cayéndose bajo carga
([postmortem 10](docs/postmortems/10-airflow-standalone-se-cae.md)) y la identidad de Airflow sin permisos en el
workspace, que encontró el diagnóstico automático de tareas.

**Lo que no quedó en Azure:** `ai_forecast` está en preview y deshabilitada en ese workspace (el pronóstico se midió en el
workspace demo); la app de aprobación y Lakebase no quedaron corriendo; Delta Sharing externo y los grupos de ABAC
necesitan un admin de cuenta.

## Lo que cambió en el camino (y está documentado)

- **El Knowledge Assistant y el Supervisor Agent de Agent Bricks pasaron a "legacy"** y no se pueden crear en cuentas
  nuevas. El plan B ya estaba previsto en el plan del proyecto: contratos partidos **por cláusula** + función
  `clausula_vigente` + Genie Agents en modo agente, más un índice de Vector Search para búsqueda libre
  ([ADR-014](docs/decisiones-tecnicas.md#adr-014)). Si la cuenta todavía los tiene, el despliegue los usa.
- **Delta Sharing externo** está deshabilitado en el metastore del workspace de demostración: el share y la vista filtrada
  por `current_recipient('transportista')` existen; los destinatarios requieren que un admin de cuenta lo habilite.
- 8 incidentes provocados (más 2 reales del despliegue) con su postmortem y runbook ([docs/postmortems](docs/postmortems/)).

## Cómo correrlo

| Qué | Cómo |
|---|---|
| Todo en Azure (un botón) | Actions → **plataforma** → `up` (o cambiar `infra/estado.yml`). `down` deja Azure en cero. Ver [docs/plataforma.md](docs/plataforma.md). |
| Workspace de Databricks existente, sin Azure | `scripts/plataforma/databricks_setup.py demo` + `scripts/upload_landing.py` + `databricks bundle deploy -t demo` ([guía](docs/guia-paso-a-paso.md#workspace-sin-azure)). |
| En tu máquina | `make install && make test` · `make dbt-ci` (dbt completo contra DuckDB) · `make airflow-test` |

```text
simulador/        la empresa: OMS, WMS, GPS, transportistas, facturas y contratos PDF, reclamos, escenario sellado
fuentes/          APIs simuladas (transportistas, mensajería, buzón) — Container Apps
src/rutas_del_sur biblioteca: montos argentinos, horas hábiles, contratos + adendas, penalidades (con guardrails)
airflow/          DAGs (SFTP, API, mail, reclamos, datos públicos, orquestador con Cosmos), Helm, tests
src/pipelines/    Lakeflow bronze/silver · src/jobs/ IA de documentos · src/sql/ funciones, Metric Views, gobierno
dbt/              gold: entregas, costo, conciliación, penalidades (tests, contratos de modelo)
agentes/          Genie Agents como código, propuesta de reclamos, evaluación MLflow
app/              Databricks App de aprobación + Lakebase
infra/            Terraform (Azure + Unity Catalog + Container Apps/Airflow; AKS opcional), OIDC, estado deseado (GitOps)
```
