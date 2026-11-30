"""Imprime los errores reales de pipelines, jobs y Lakeflow Connect (los usa `up` cuando algo falla)."""

from __future__ import annotations

from databricks.sdk import WorkspaceClient


def main() -> None:
    w = WorkspaceClient()
    for p in w.pipelines.list_pipelines():
        if not (p.name or "").startswith(("rutas_", "rds_")):
            continue
        for e in w.pipelines.list_pipeline_events(p.pipeline_id, max_results=200):
            if e.level and e.level.value == "ERROR":
                exc = (e.error.exceptions[0].message if e.error and e.error.exceptions else "")[:600]
                print(f"[pipeline {p.name}] {e.message[:200]}\n    {exc}")
                break
    for j in w.jobs.list():
        if not j.settings.name.startswith("rutas_"):
            continue
        for r in w.jobs.list_runs(job_id=j.job_id, limit=1, expand_tasks=True):
            for t in r.tasks or []:
                if t.state and t.state.result_state and t.state.result_state.value not in ("SUCCESS",):
                    out = w.jobs.get_run_output(t.run_id)
                    print(f"[job {j.settings.name} · {t.task_key}] {t.state.result_state.value}: {(out.error or '')[:600]}")


if __name__ == "__main__":
    main()
