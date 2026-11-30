# 12 — Verificar la plataforma contra la verdad

`scripts/local_silver.py` arma en DuckDB el mismo silver que Lakeflow (con el mismo código de normalización) y
`dbt build --target ci` corre los 59 nodos sin Databricks. Después:

```bash
python scripts/verificar_contra_verdad.py --detalle              # DuckDB (CI, escenario historia)
python scripts/verificar_contra_verdad.py --databricks demo      # el gold real (✔/✘ sin revelar)
```

La primera corrida dio error total de 1,31 % y 21 % de meses fuera del 2 %. El diagnóstico guía por guía encontró dos
causas: el **redondeo en la verdad del simulador** y la **regla de saltos de GPS por dispositivo**. Después: **0,00 %**
en la CI y **0,09 %** en Databricks. Sin esta verificación, los dos errores habrían quedado.
