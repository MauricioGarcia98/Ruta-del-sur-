"""Ejecuta un archivo .sql del repo reemplazando ${variables} (catálogos) y sentencia por sentencia.

    run_sql.py --archivo ../sql/plataforma/funciones_metricas.sql --var cat_finanzas=rds_finanzas_dev ...
Las sentencias se separan por líneas que terminan en ';' (no se usan ';' dentro de strings en estos archivos).
"""

import argparse
import re
from pathlib import Path


def sentencias(texto: str, variables: dict[str, str]) -> list[str]:
    for k, v in variables.items():
        texto = texto.replace("${" + k + "}", v)
    faltan = set(re.findall(r"\$\{(\w+)\}", texto))
    if faltan:
        raise SystemExit(f"variables sin valor: {faltan}")
    partes, actual = [], []
    for linea in texto.splitlines():
        if not actual and (not linea.strip() or (linea.strip().startswith("--") and "@opcional" not in linea)):
            continue
        actual.append(linea)
        if linea.rstrip().endswith(";") and not linea.strip().startswith("--"):
            partes.append("\n".join(actual).strip().rstrip(";"))
            actual = []
    if "".join(actual).strip():
        partes.append("\n".join(actual).strip())
    return [p for p in partes if p and not all(x.strip().startswith("--") or not x.strip() for x in p.splitlines())]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--archivo", required=True)
    ap.add_argument("--var", action="append", default=[])
    a = ap.parse_args()
    variables = dict(v.split("=", 1) for v in a.var)
    p = Path(a.archivo)  # ruta absoluta en el workspace (${workspace.file_path}/src/sql/...): serverless no tiene __file__
    from pyspark.sql import SparkSession
    spark = SparkSession.builder.getOrCreate()
    errores = 0
    for i, s in enumerate(sentencias(p.read_text(encoding="utf-8"), variables), 1):
        cabecera = []
        for linea in s.splitlines():
            if not linea.strip().startswith("--"):
                break
            cabecera.append(linea)
        opcional = any("@opcional" in x for x in cabecera)
        print(f"-- [{i}] {s.splitlines()[0][:110]}")
        try:
            spark.sql(s)
        except Exception as e:  # noqa: BLE001
            if not opcional:
                raise
            errores += 1
            print(f"   (opcional, no aplicada: {str(e).splitlines()[0][:200]})")
    print(f"listo ({errores} sentencias opcionales no aplicadas)")


if __name__ == "__main__":
    main()
