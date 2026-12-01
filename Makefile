.PHONY: all install pipeline test lint api app postgres docs
PY ?= python3

install:            ## install runtime + dev dependencies
	$(PY) -m pip install -r requirements-dev.txt

all: pipeline test  ## build everything and run the test suite

pipeline:           ## simulate -> extract/load -> dbt build -> analytics -> BI export -> Excel
	$(PY) run_all.py

test:
	$(PY) -m pytest -q

lint:
	ruff check .

api:                ## run the mock ERP REST API on :8000
	uvicorn ingestion.erp_api:app --port 8000

app:
	streamlit run app/app.py

postgres:           ## load raw + build the dbt project on PostgreSQL (PG* env vars), then show RLS
	$(PY) ingestion/extract_load.py --target postgres --full-refresh
	cd dbt && DBT_PROFILES_DIR=. DBT_TARGET=postgres dbt build
	psql -f sql/rls_demo.sql

docs:               ## dbt docs site (lineage graph + column docs)
	cd dbt && DBT_PROFILES_DIR=. dbt docs generate && DBT_PROFILES_DIR=. dbt docs serve
