"""Run every named query in sql/analysis.sql against the warehouse; save results to output/sql/<name>.csv.

python sql/run_sql.py                  # DuckDB
python sql/run_sql.py --target postgres
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def queries():
    text = (ROOT / "sql" / "analysis.sql").read_text()
    for block in re.split(r"^-- name: ", text, flags=re.M)[1:]:
        name, body = block.split("\n", 1)
        yield name.strip(), body.strip().rstrip(";")


def runner(target: str):
    if target == "postgres":
        import psycopg
        con = psycopg.connect(host=os.getenv("PGHOST", "localhost"), user=os.getenv("PGUSER", "postgres"),
                              password=os.getenv("PGPASSWORD", ""), dbname=os.getenv("PGDATABASE", "plantledger"))
        def run(sql):
            cur = con.execute(sql)
            return pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
        return run
    from analysis.common import q
    return q


def main(target="duckdb") -> dict:
    out = ROOT / "output" / "sql"
    out.mkdir(parents=True, exist_ok=True)
    run, res = runner(target), {}
    for name, sql in queries():
        df = run(sql)
        df.to_csv(out / f"{name}.csv", index=False)
        res[name] = df
        print(f"{name:28s} {len(df):>5} rows")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="duckdb", choices=["duckdb", "postgres"])
    main(ap.parse_args().target)
