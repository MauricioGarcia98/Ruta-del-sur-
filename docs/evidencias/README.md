# Evidencias desde la API (no son capturas de pantalla)

Las imágenes de `api/` son **reportes armados por `scripts/render/evidencias.py`**: los datos son reales (consultas a las
tablas, corridas de jobs y respuestas de Genie del workspace), pero la página es un HTML propio fotografiado con
Playwright. **No son la interfaz de Databricks ni la de Azure.**

Las capturas de pantalla reales de la interfaz (Databricks, portal de Azure, Airflow) están en
[`docs/capturas/azure/`](../capturas/azure/). Las saca el workflow `up` con un navegador logueado con un usuario temporal
de Entra ID que `down` borra.
