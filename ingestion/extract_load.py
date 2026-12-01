"""Extract + Load (the "EL" of ELT).

* ERP data      -> pulled from the REST API with pagination, retries (exponential backoff on 429/5xx)
                   and an incremental watermark per resource (stored in raw._load_state)
* MES, sensors, barcode scans -> read from landing Parquet with Polars (lazy scan)
* Everything lands untransformed in the DuckDB `raw` schema with load metadata (_batch_id, _loaded_at);
  dbt does all modelling from there.

Run:
  python ingestion/extract_load.py              # in-process API client (no server needed)
  python ingestion/extract_load.py --api-url http://localhost:8000   # against a running API
  python ingestion/extract_load.py --full-refresh
  python ingestion/extract_load.py --target postgres   # load raw into PostgreSQL (PG* env vars)
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import httpx
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ingestion.erp_api import API_KEY, RESOURCES  # noqa: E402

WAREHOUSE = Path(os.getenv("PLANTLEDGER_DUCKDB", ROOT / "data" / "warehouse.duckdb"))
LANDING = ROOT / "data" / "landing"
FILE_SOURCES = {"mes": ["mes_machines", "mes_production", "mes_downtime"],
                "sensors": ["sensor_furnace"], "barcode": ["inv_shipments"]}


def make_client(api_url: str | None) -> httpx.Client:
    headers = {"X-API-Key": API_KEY}
    if api_url:
        return httpx.Client(base_url=api_url, headers=headers, timeout=30)
    from fastapi.testclient import TestClient
    from ingestion.erp_api import app
    return TestClient(app, headers=headers)


def get_with_retry(client, path: str, params: dict, max_tries: int = 5) -> dict:
    for attempt in range(1, max_tries + 1):
        r = client.get(path, params=params)
        if r.status_code == 200:
            return r.json()
        if r.status_code in (429, 500, 502, 503, 504) and attempt < max_tries:
            time.sleep(min(0.05 * 2 ** attempt, 2.0))
            continue
        r.raise_for_status()
    raise RuntimeError(f"gave up on {path}")


def fetch_all(client, resource: str, updated_since: str | None, page_size: int = 5000) -> pl.DataFrame:
    offset, pages = 0, []
    while offset is not None:
        params = {"offset": offset, "limit": page_size}
        if updated_since:
            params["updated_since"] = updated_since
        body = get_with_retry(client, f"/api/v1/{resource}", params)
        if body["data"]:
            pages.append(pl.DataFrame(body["data"], infer_schema_length=None))
        offset = body["next_offset"]
    return pl.concat(pages, how="vertical_relaxed") if pages else pl.DataFrame()


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DuckDBSink:
    def __init__(self):
        WAREHOUSE.parent.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(str(WAREHOUSE))
        self.con.execute("create schema if not exists raw")

    def init_state(self, full_refresh):
        if full_refresh:
            self.con.execute("drop table if exists raw._load_state")
        self.con.execute("create table if not exists raw._load_state(source varchar primary key, "
                         "watermark varchar, rows_last_batch bigint, batch_id varchar, loaded_at timestamp)")

    def watermark(self, source):
        row = self.con.execute("select watermark from raw._load_state where source = ?", [source]).fetchone()
        return row[0] if row else None

    def set_state(self, source, wm, n, batch):
        self.con.execute("insert or replace into raw._load_state values (?,?,?,?,?)", [source, wm, n, batch, _now()])

    def write(self, name, df, append):
        self.con.register("incoming", df.to_arrow())
        exists = self.con.execute("select count(*) from information_schema.tables where table_schema='raw' "
                                  "and table_name=?", [name]).fetchone()[0]
        if append and exists:
            self.con.execute(f"insert into raw.{name} by name select * from incoming")
        else:
            self.con.execute(f"create or replace table raw.{name} as select * from incoming")
        self.con.unregister("incoming")

    def close(self):
        self.con.close()


class PostgresSink:
    """Bulk-loads with COPY (much faster than row INSERTs for 670k-row tables)."""
    PG_TYPES = {pl.Int64: "bigint", pl.Int32: "integer", pl.Float64: "double precision",
                pl.Boolean: "boolean", pl.Datetime: "timestamp"}

    def __init__(self):
        import psycopg
        self.con = psycopg.connect(host=os.getenv("PGHOST", "localhost"), port=os.getenv("PGPORT", "5432"),
                                   user=os.getenv("PGUSER", "postgres"), password=os.getenv("PGPASSWORD", ""),
                                   dbname=os.getenv("PGDATABASE", "plantledger"), autocommit=True)
        self.con.execute("create schema if not exists raw")

    def init_state(self, full_refresh):
        if full_refresh:
            self.con.execute("drop table if exists raw._load_state")
        self.con.execute("create table if not exists raw._load_state(source text primary key, watermark text, "
                         "rows_last_batch bigint, batch_id text, loaded_at timestamp)")

    def watermark(self, source):
        row = self.con.execute("select watermark from raw._load_state where source = %s", [source]).fetchone()
        return row[0] if row else None

    def set_state(self, source, wm, n, batch):
        self.con.execute("insert into raw._load_state values (%s,%s,%s,%s,%s) on conflict (source) do update set "
                         "watermark=excluded.watermark, rows_last_batch=excluded.rows_last_batch, "
                         "batch_id=excluded.batch_id, loaded_at=excluded.loaded_at", [source, wm, n, batch, _now()])

    def write(self, name, df, append):
        cols = ", ".join(f'"{c}" {self.PG_TYPES.get(t.base_type(), "text")}' for c, t in df.schema.items())
        if not append:
            self.con.execute(f"drop table if exists raw.{name} cascade")
        self.con.execute(f"create table if not exists raw.{name} ({cols})")
        collist = ", ".join(f'"{c}"' for c in df.columns)
        with self.con.cursor().copy(f"copy raw.{name} ({collist}) from stdin with (format csv)") as cp:
            cp.write(df.write_csv(include_header=False))

    def close(self):
        self.con.close()


def run(api_url: str | None = None, full_refresh: bool = False, target: str = "duckdb") -> dict:
    sink = PostgresSink() if target == "postgres" else DuckDBSink()
    sink.init_state(full_refresh)
    batch = uuid.uuid4().hex[:12]
    summary = {}

    with make_client(api_url) as client:
        for resource, (table, cursor_col) in RESOURCES.items():
            wm = None if full_refresh or not cursor_col else sink.watermark(table)
            df = fetch_all(client, resource, wm)
            if df.height:
                sink.write(table, _meta(df, batch), append=bool(wm))
            new_wm = df[cursor_col].max() if (cursor_col and df.height) else wm
            sink.set_state(table, new_wm, df.height, batch)
            summary[table] = df.height

    for system, tables in FILE_SOURCES.items():
        for table in tables:
            df = pl.scan_parquet(LANDING / system / f"{table}.parquet").collect()
            sink.write(table, _meta(df, batch), append=False)
            summary[table] = df.height
    sink.close()
    return summary


def _meta(df: pl.DataFrame, batch: str) -> pl.DataFrame:
    return df.with_columns(pl.lit(batch).alias("_batch_id"), pl.lit(_now()).alias("_loaded_at"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--api-url")
    ap.add_argument("--full-refresh", action="store_true")
    ap.add_argument("--target", choices=["duckdb", "postgres"], default=os.getenv("DBT_TARGET", "duckdb"))
    a = ap.parse_args()
    t = time.time()
    for k, v in run(a.api_url, a.full_refresh, a.target).items():
        print(f"raw.{k:22s} {v:>9,} rows loaded")
    print(f"done in {time.time()-t:.1f}s -> {a.target}")
