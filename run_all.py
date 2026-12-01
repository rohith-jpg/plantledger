"""Run the whole pipeline locally (same steps as the Airflow DAG, in order).

python run_all.py            # simulate -> extract/load -> dbt build -> analytics -> BI export -> Excel
python run_all.py --skip-simulate
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable


def dbt_cmd() -> list[str]:
    exe = Path(PY).with_name("dbt")
    return [str(exe)] if exe.exists() else ["dbt"]


def steps(skip_simulate: bool):
    s = [] if skip_simulate else [("simulate source systems", [PY, "src/simulate.py"], ROOT)]
    s += [("extract + load (REST API, Parquet)", [PY, "ingestion/extract_load.py", "--full-refresh"], ROOT),
          ("dbt build (models + tests + snapshot)", dbt_cmd() + ["build", "--quiet"], ROOT / "dbt"),
          ("SQL analysis (CTEs, window functions)", [PY, "sql/run_sql.py"], ROOT),
          ("experiments (A/B, DiD, PSM)", [PY, "analysis/experiments.py"], ROOT),
          ("forecasting + cash flow", [PY, "analysis/forecasting.py"], ROOT),
          ("finance (variances, FIFO, EOQ, LP, NPV)", [PY, "analysis/finance.py"], ROOT),
          ("BI export", [PY, "bi/export_model.py"], ROOT),
          ("LookML validation", [PY, "semantic/validate_lookml.py"], ROOT),
          ("Excel model", [PY, "reports/excel_model.py"], ROOT)]
    return s


def main(skip_simulate: bool = False, quiet: bool = False) -> None:
    env = {**os.environ, "DBT_PROFILES_DIR": str(ROOT / "dbt"), "DBT_TARGET": "duckdb"}
    for name, cmd, cwd in steps(skip_simulate):
        t = time.time()
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=quiet, text=True)
        if r.returncode:
            if quiet:
                print(r.stdout[-3000:], r.stderr[-3000:])
            raise SystemExit(f"step failed: {name}")
        print(f"[ok] {name} ({time.time() - t:.1f}s)", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-simulate", action="store_true")
    main(ap.parse_args().skip_simulate)
