# Postmortem 02 — Transportes Norte renombra dos columnas del CSV sin avisar

**Severidad:** alta (estados de un transportista sin cargar) · **Estado:** resuelto · **Runbook:** [contrato-de-datos-roto](../runbooks/contrato-de-datos-roto.md)

## Cómo se provoca
`python -m simulador.caos 2`: `guia → nro_guia`, `estado → status`.

## Causa raíz
El proveedor cambió su sistema. Sin contrato de datos, Auto Loader habría mandado las columnas nuevas a `_rescued_data` y silver habría descartado las filas por `guia IS NULL` en silencio: el SLA de TN "mejora" porque faltan sus entregas.

## Solución
Contrato de datos `contratos/datos/transportistas.yml` validado por Airflow **antes** de subir: el archivo va a `cuarentena/TN/` con `.error.txt` ("faltan columnas ['guia', 'estado']; llegaron no pactadas ['nro_guia', 'status']") y el DAG falla con alerta.

## Detección
Test `tests/test_portales.py::test_incidente2_columnas_renombradas_rompen_el_contrato`; DAG en rojo; control de frescura de `silver.intentos`.

## Evidencia
```sql
-- archivos en cuarentena
LIST '/Volumes/<cat>/raw/landing/cuarentena/TN/';
```

## Qué aprendimos
- Los datos de proveedores fallan de formas previsibles: hay que decidir **antes** dónde se ataja cada una (borde, silver, gold o persona).
- Cada defensa tiene un test que la mantiene viva.
