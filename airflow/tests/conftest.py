import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "airflow" / "dags"), str(ROOT / "src"), str(ROOT)]
os.environ.setdefault("AIRFLOW_HOME", str(ROOT / "airflow" / ".airflow_test"))
os.environ.setdefault("AIRFLOW__CORE__LOAD_EXAMPLES", "False")
os.environ.setdefault("AIRFLOW__CORE__DAGS_FOLDER", str(ROOT / "airflow" / "dags"))
os.environ.setdefault("AIRFLOW__CORE__UNIT_TEST_MODE", "True")


def pytest_sessionstart(session):
    """Base de metadatos SQLite efímera (get_dag consulta la tabla `dag`)."""
    from airflow.utils import db
    db.resetdb()
