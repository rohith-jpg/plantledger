import polars as pl
import pytest
from fastapi.testclient import TestClient

from ingestion import extract_load
from ingestion.erp_api import API_KEY, app

client = TestClient(app, headers={"X-API-Key": API_KEY})


def test_requires_api_key():
    assert TestClient(app).get("/api/v1/items").status_code == 401


def test_unknown_resource_404():
    assert client.get("/api/v1/nope").status_code == 404


def test_pagination_returns_every_row_once():
    df = extract_load.fetch_all(client, "labor", None, page_size=700)
    src = pl.read_parquet(extract_load.ROOT / "data/landing/erp/erp_labor.parquet")
    assert df.height == src.height
    assert df.select(["work_date", "machine", "shift"]).is_duplicated().sum() == 0


def test_incremental_watermark_filters():
    body = client.get("/api/v1/labor", params={"updated_since": "2026-11-20", "limit": 5000}).json()
    assert body["total"] > 0 and all(r["work_date"] > "2026-11-20" for r in body["data"])


def test_retry_on_rate_limit(monkeypatch):
    monkeypatch.setenv("PLANTLEDGER_API_FLAKY", "1")
    df = extract_load.fetch_all(client, "purchase-orders", None, page_size=10)  # 29 pages -> hits 429s
    assert df.height == 288


def test_retry_gives_up_on_401():
    bad = TestClient(app)
    with pytest.raises(Exception, match="401"):  # noqa: B017 (httpx or httpx2 depending on Starlette)
        extract_load.get_with_retry(bad, "/api/v1/items", {})
