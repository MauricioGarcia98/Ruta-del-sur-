# Diagramas de arquitectura

Editables en [excalidraw.com](https://excalidraw.com) (abrir el `.excalidraw`). Se regeneran con
`python scripts/diagrams/build.py && node scripts/render/render_excalidraw.js`.

| Diagrama | |
|---|---|
| [General](img/01-general.png) | de los sistemas al reclamo aprobado |
| [Agente de reclamos](img/02-agente-reclamos.png) | funciones de UC, guardrail, aprobación, evaluación |
| [Ingesta con Airflow](img/03-ingesta-airflow.png) | contrato de datos, landing por hash, orquestador |
| [Medallón](img/04-medallon.png) | dónde se ataja cada defecto |

![General](img/01-general.png)
![Agente](img/02-agente-reclamos.png)
