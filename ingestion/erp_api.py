"""Mock ERP REST API (FastAPI) - stands in for a Plex / SAP-style ERP endpoint.

The warehouse never reads ERP files directly: the extractor pulls them over HTTP, like it would from a
real ERP. Features a real integration has to deal with:
  * API-key auth (header X-API-Key)            -> 401 without it
  * cursor/offset pagination (limit <= 5000)   -> client must loop over pages
  * incremental extraction (?updated_since=)   -> only rows changed after the watermark
  * rate limiting (simulated 429 every Nth call when PLANTLEDGER_API_FLAKY=1) -> client must retry

Run standalone:  uvicorn ingestion.erp_api:app --port 8000
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import polars as pl
from fastapi import FastAPI, Header, HTTPException, Query

ROOT = Path(__file__).resolve().parents[1]
ERP_DIR = ROOT / "data" / "landing" / "erp"
API_KEY = os.getenv("PLANTLEDGER_API_KEY", "dev-key-not-secret")
MAX_LIMIT = 5000

# column that drives incremental extraction for each resource (None = full refresh only)
RESOURCES = {
    "items": ("erp_items", None),
    "materials": ("erp_materials", None),
    "bom": ("erp_bom", None),
    "budget": ("erp_budget", None),
    "material-issues": ("erp_material_issues", None),
    "purchase-orders": ("erp_purchase_orders", "receipt_date"),
    "labor": ("erp_labor", "work_date"),
    "invoices": ("erp_invoices", "ship_date"),
}

app = FastAPI(title="PlantLedger mock ERP API", version="1.0")
_calls = {"n": 0}


@lru_cache(maxsize=None)
def _frame(table: str) -> pl.DataFrame:
    return pl.read_parquet(ERP_DIR / f"{table}.parquet")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/{resource}")
def list_resource(resource: str,
                  offset: int = Query(0, ge=0),
                  limit: int = Query(1000, ge=1, le=MAX_LIMIT),
                  updated_since: str | None = None,
                  x_api_key: str | None = Header(default=None)):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid or missing API key")
    if resource not in RESOURCES:
        raise HTTPException(status_code=404, detail=f"unknown resource '{resource}'")
    _calls["n"] += 1
    if os.getenv("PLANTLEDGER_API_FLAKY") == "1" and _calls["n"] % 7 == 0:
        raise HTTPException(status_code=429, detail="rate limited, retry later")

    table, cursor_col = RESOURCES[resource]
    df = _frame(table)
    if updated_since and cursor_col:
        df = df.filter(pl.col(cursor_col) > updated_since)
    total = df.height
    page = df.slice(offset, limit)
    nxt = offset + limit if offset + limit < total else None
    return {"resource": resource, "total": total, "offset": offset, "next_offset": nxt,
            "cursor_column": cursor_col, "data": page.to_dicts()}
