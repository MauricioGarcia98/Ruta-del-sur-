import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "jobs"))
from run_sql import sentencias  # noqa: E402


def test_marca_opcional_se_conserva_y_variables_se_reemplazan():
    sql = "CREATE TABLE ${c}.t (a INT);\n\n-- comentario suelto\n-- @opcional\nGRANT SELECT ON ${c}.t TO `x`;\n"
    s = sentencias(sql, {"c": "cat"})
    assert s[0] == "CREATE TABLE cat.t (a INT)"
    assert s[1].startswith("-- @opcional") and "GRANT SELECT ON cat.t" in s[1]


def test_archivos_sql_del_repo_tienen_todas_las_variables():
    root = Path(__file__).resolve().parents[1] / "src" / "sql"
    v = {"cat_operaciones": "a", "cat_finanzas": "b", "cat_comercial": "c", "entorno": "d"}
    for f in root.rglob("*.sql"):
        assert sentencias(f.read_text(encoding="utf-8"), v), f
