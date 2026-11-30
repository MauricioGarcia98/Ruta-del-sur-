# Capturas

| Carpeta | Qué hay | Cómo se generan |
|---|---|---|
| `databricks/` | Evidencias del workspace real (pipeline, jobs, dbt, facturas IA, Genie, reclamos, verificación, MLflow) | `scripts/render/evidencias.py` consulta las APIs y dibuja cada página. **No son capturas de la interfaz**: la UI pide un login interactivo que no se puede automatizar fuera de Azure. Cada imagen lo dice al pie. |
| `azure/` | Interfaz web de Azure Databricks, Airflow y recursos de Azure | El workflow `up` (`scripts/plataforma/capturas.py`) con un usuario temporal de Entra ID que `down` borra. Se llena al correr `up`. |
