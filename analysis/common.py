"""Shared helpers: read dbt marts from the warehouse and save results."""
from __future__ import annotations

import json
import os
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = Path(os.getenv("PLANTLEDGER_DUCKDB", ROOT / "data" / "warehouse.duckdb"))
OUT = ROOT / "output"


def q(sql: str, **params) -> pd.DataFrame:
    with duckdb.connect(str(WAREHOUSE), read_only=True) as con:
        return con.execute(sql, params or None).df()


def save(name: str, obj) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    if isinstance(obj, pd.DataFrame):
        path = OUT / f"{name}.csv"
        obj.to_csv(path, index=False)
    else:
        path = OUT / f"{name}.json"
        path.write_text(json.dumps(obj, indent=2, default=_jsonable))
    return path


def _jsonable(o):
    if hasattr(o, "item"):
        return o.item()
    if isinstance(o, (pd.Timestamp,)):
        return o.isoformat()
    return str(o)
