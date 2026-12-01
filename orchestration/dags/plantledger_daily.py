"""PlantLedger nightly ELT + analytics DAG (Airflow 3.x).

extract_load (REST API + Parquet -> raw) -> dbt source freshness -> dbt build (models + tests + snapshot)
 -> analytics (experiments -> finance, forecasting in parallel) -> BI export + LookML validation -> excel model

Each task is an idempotent CLI call, so the same commands run locally via `make all` and in CI.
dbt test failures fail the run before any analytics or BI refresh happens (bad data never reaches dashboards).
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

REPO = os.getenv("PLANTLEDGER_HOME", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
PY = os.getenv("PLANTLEDGER_PYTHON", "python3")
DBT = os.getenv("PLANTLEDGER_DBT", "dbt")
ENV = {"DBT_PROFILES_DIR": f"{REPO}/dbt", "PATH": os.environ.get("PATH", "/usr/bin:/bin")}

default_args = {"owner": "analytics", "retries": 2, "retry_delay": timedelta(minutes=5),
                "retry_exponential_backoff": True, "execution_timeout": timedelta(minutes=30)}

with DAG(
    dag_id="plantledger_daily",
    description="ERP/MES/sensor/barcode ELT, dbt star schema, analytics and BI refresh",
    schedule="0 5 * * *",                      # 05:00 after third shift closes
    start_date=datetime(2026, 11, 1),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["plantledger", "elt", "dbt"],
) as dag:
    bash = lambda task_id, cmd, **kw: BashOperator(task_id=task_id, bash_command=f"cd {REPO} && {cmd}",  # noqa: E731
                                                   env=ENV, append_env=True, **kw)

    extract_load = bash("extract_load", f"{PY} ingestion/extract_load.py")
    freshness = bash("dbt_source_freshness", f"cd dbt && {DBT} source freshness")
    dbt_build = bash("dbt_build", f"cd dbt && {DBT} build")
    experiments = bash("experiments", f"{PY} analysis/experiments.py")
    finance = bash("finance", f"{PY} analysis/finance.py")
    forecasting = bash("forecasting", f"{PY} analysis/forecasting.py")
    bi_export = bash("bi_export", f"{PY} bi/export_model.py")
    lookml = bash("validate_lookml", f"{PY} semantic/validate_lookml.py")
    excel = bash("excel_model", f"{PY} reports/excel_model.py")
    sql_analysis = bash("sql_analysis", f"{PY} sql/run_sql.py")
    dbt_docs = bash("dbt_docs", f"cd dbt && {DBT} docs generate")

    extract_load >> freshness >> dbt_build
    dbt_build >> [experiments, forecasting, bi_export, lookml, dbt_docs, sql_analysis]
    experiments >> finance >> excel
    forecasting >> excel
