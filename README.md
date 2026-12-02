<p align="center"><img src="assets/banner.svg" alt="PlantLedger" width="100%"></p>

<p align="center">
  <a href="https://plantledger.streamlit.app"><img src="https://static.streamlit.io/badges/streamlit_badge_black_white.svg" alt="Open the live app"></a>
</p>

<p align="center">
  <a href="https://github.com/rohith-jpg/plantledger/actions/workflows/ci.yml"><img src="https://github.com/rohith-jpg/plantledger/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/dbt-star%20schema-FF694B?logo=dbt&logoColor=white" alt="dbt">
  <img src="https://img.shields.io/badge/DuckDB%20%7C%20PostgreSQL-warehouse-4169E1?logo=postgresql&logoColor=white" alt="DuckDB or PostgreSQL">
  <img src="https://img.shields.io/badge/Airflow-3.x-017CEE?logo=apacheairflow&logoColor=white" alt="Airflow">
  <img src="https://img.shields.io/badge/Polars%20%2B%20pandas-data-CD792C?logo=polars&logoColor=white" alt="Polars">
  <img src="https://img.shields.io/badge/LookML%20%7C%20DAX%20%7C%20Tableau%20LOD-BI-F2C811?logo=powerbi&logoColor=black" alt="BI">
  <img src="https://img.shields.io/badge/Streamlit-dashboard-FF4B4B?logo=streamlit&logoColor=white" alt="Streamlit">
</p>

**PlantLedger** is an analytics platform for a two-furnace automotive-glass plant. It pulls data from four
source systems (ERP over a REST API, MES, furnace sensors and barcode scans), models it in **dbt** into a
tested **star schema** on DuckDB or PostgreSQL, and orchestrates the nightly run with **Airflow**. On top it
puts a governed BI layer (**LookML, Power BI DAX, Tableau LOD, row-level security**) and the analysis a plant
and its finance team actually ask for: OEE, standard-cost variances, COGS, inventory policy, a production-mix
optimisation, an **A/B test with power analysis**, **Difference-in-Differences**, **Propensity Score Matching**,
demand forecasting and a cash-flow forecast.

> **Data note.** Every record is **simulated** by `src/simulate.py` (12 months, about 672,000 barcoded lites).
> The simulation injects known problems (missing invoices, ghost invoices, a price increase, a confounded
> training program, a heat wave) and known **true effects**, so each method's answer can be checked against
> the truth. No real company data is used.

---

## Contents
[The problem](#the-problem) · [Screenshots](#screenshots) · [Architecture](#architecture) ·
[What it does](#what-it-does) · [Results](#results-simulated-data) · [Tech stack](#tech-stack) ·
[Run it](#run-it) · [Repository layout](#repository-layout) · [Status and limitations](#status-and-limitations)

## The problem

A plant's numbers live in separate systems that do not agree. ERP has invoices and costs, MES has counts and
downtime, the historian has furnace temperatures and the packing line has barcode scans. Typical questions:

- *Did every lite we shipped get invoiced?* Barcode-level 3-way match between packing scans and invoice lines.
- *Why is FUR-1 worse than FUR-2, and is the new maintenance program working?* OEE losses, then DiD.
- *Should we roll out quench recipe B?* A randomised trial, sized with a power analysis.
- *Does SPC training reduce scrap, or do trained crews just work the easy shifts?* PSM on observational data.
- *Where did the margin go against budget?* Price, usage, rate and efficiency variances, FIFO vs standard COGS.
- *What should we make next month, and what cash comes in over the next 13 weeks?* LP and forecasting.

**Example.** A sales manager for the ARG (aftermarket) channel opens the dashboard. Row-level security shows
only ARG customers ($44.8M of the $76.3M revenue) and hides margin fields. The plant manager sees everything,
including the $1.19M unfavorable material price variance that started when float-glass prices rose 11% in May.

## Screenshots

Real captures of the app on the simulated data. Live version: **https://plantledger.streamlit.app**
(the first visit after the app sleeps rebuilds the warehouse, which takes a few minutes).

| Overview | Experiments & causal inference |
|---|---|
| <img src="assets/screenshots/overview.png" alt="Overview tab"> | <img src="assets/screenshots/experiments.png" alt="Experiments tab"> |
| **Operations (OEE, downtime Pareto, scrap by shift)** | **Finance (budget vs actual, variances, FIFO)** |
| <img src="assets/screenshots/operations.png" alt="Operations tab"> | <img src="assets/screenshots/finance.png" alt="Finance tab"> |
| **Forecast & 13-week cash** | **Inventory, LP and NPV Monte Carlo** |
| <img src="assets/screenshots/forecast.png" alt="Forecast tab"> | <img src="assets/screenshots/inventory.png" alt="Inventory tab"> |

## Architecture

```mermaid
flowchart LR
  subgraph Sources[Source systems - simulated]
    ERP[ERP<br/>FastAPI REST API<br/>auth · paging · 429s]
    MES[MES<br/>Parquet]
    SEN[Furnace sensors<br/>Parquet]
    BAR[Barcode scans<br/>Parquet]
  end
  subgraph EL[Extract + load - Python, Polars]
    X[extract_load.py<br/>retries · incremental watermarks · COPY]
  end
  subgraph WH[Warehouse - DuckDB or PostgreSQL]
    RAW[(raw)] --> STG[dbt staging<br/>13 views]
    STG --> INT[dbt intermediate<br/>shift grain · 3-way match]
    INT --> MART[(dbt marts<br/>star schema + SCD2 snapshot<br/>55 tests)]
  end
  subgraph Use[Consumption]
    PY[Python analytics<br/>A/B · DiD · PSM · forecast · LP · NPV]
    SEM[Semantic layer<br/>LookML · DAX · Tableau LOD]
    RLS{{Row-level security<br/>one entitlement table}}
    APP[Streamlit dashboard]
    XL[Excel model<br/>live formulas]
  end
  ERP --> X
  MES --> X
  SEN --> X
  BAR --> X
  X --> RAW
  MART --> PY --> APP
  PY --> XL
  MART --> SEM
  RLS -.-> SEM
  RLS -.-> APP
  AF[[Airflow DAG<br/>daily 05:00]] -. orchestrates .-> X
  AF -. orchestrates .-> MART
  AF -. orchestrates .-> PY
```

**Star schema** (`dbt/models/marts`): `dim_date`, `dim_item` (BOM standard cost roll-up), `dim_customer`,
`dim_machine`, `dim_material`, `dim_user_access` → `fct_sales` (barcode grain, **incremental**),
`fct_production_shift` (machine-shift grain), `fct_downtime`, `fct_purchases`, plus `mart_oee_monthly` and
`mart_budget_vs_actual`. `snap_material_standard_cost` keeps SCD Type 2 history of standard costs.

## What it does

| Area | What is implemented | Where |
|---|---|---|
| **REST API integration** | Mock ERP API (FastAPI) with API-key auth, offset pagination, `updated_since` incremental filter and simulated 429 rate limits; client with exponential-backoff retries | `ingestion/erp_api.py`, `ingestion/extract_load.py` |
| **Large-scale data handling** | Polars lazy scans of Parquet, Arrow hand-off to DuckDB, Postgres bulk load with `COPY` (672k-row tables load in seconds) | `ingestion/extract_load.py` |
| **Incremental loads** | Per-source watermarks in `raw._load_state`; dedupe on replay in staging (`row_number()`); incremental `fct_sales` | ingestion + `dbt/models` |
| **dbt** | 27 models (staging → intermediate → marts), seeds, snapshot, macros (`safe_divide`, `oee`, cross-database date logic), 55 tests (unique, not_null, relationships, accepted_values, custom generic + singular tests), source freshness, docs | `dbt/` |
| **Cross-database SQL** | Same dbt project builds on DuckDB and PostgreSQL; results checked equal on both | `dbt/profiles.yml`, CI |
| **Advanced SQL** | CTEs and window functions: `LAG` MoM growth, running totals, `RANK` / `PARTITION BY`, 3-month moving average, Pareto cumulative share | `sql/analysis.sql` |
| **Orchestration** | Airflow 3 DAG (11 tasks, retries with backoff, timeouts, `max_active_runs=1`); dbt tests gate analytics and BI | `orchestration/dags/plantledger_daily.py` |
| **Row-level security** | Postgres policies created by a dbt post-hook from `dim_user_access`; Power BI dynamic role; LookML `access_filter` + `access_grant`; dashboard filter. Deny by default | `dbt/macros/rls.sql`, `bi/`, `semantic/`, `app/security.py` |
| **Semantic layer** | LookML model, 6 views, 2 explores, datagroup; offline validator that resolves every field reference against the warehouse | `semantic/lookml`, `semantic/validate_lookml.py` |
| **DAX / LOD** | Time intelligence (`TOTALYTD`, `DATEADD`, `DATESINPERIOD`), `RANKX` over `ALLSELECTED`, Pareto, OEE from totals; Tableau `FIXED` / `INCLUDE` / `EXCLUDE` | `bi/powerbi/measures.dax`, `bi/tableau/lod_calculations.md` |
| **A/B testing** | Pre-trial power analysis (MDE, n per arm, achieved power), Welch t-test, two-proportion z-test, ANCOVA variance reduction, guard-rail metric, ship decision | `analysis/experiments.py` |
| **Causal inference** | Difference-in-Differences with week-clustered SEs, parallel-trends test, event study, Monte Carlo check of the estimator; Propensity Score Matching (logit, 1:1 caliper matching, SMD balance, bootstrap CI) | `analysis/experiments.py` |
| **Forecasting** | Seasonal-naive, Holt-Winters, SARIMA; rolling-origin backtest (MAPE, WAPE, bias); 90-day forecast with 80% intervals → 13-week cash flow with payment terms | `analysis/forecasting.py` |
| **Cost accounting** | Standard costing, material price/usage and labor rate/efficiency variances, budget vs actual, FIFO COGS vs standard, gross margin by customer | `analysis/finance.py`, `mart_budget_vs_actual` |
| **Operations research** | EOQ, safety stock, reorder point, ABC/XYZ; production-mix LP (HiGHS) with shadow prices | `analysis/finance.py` |
| **Investment analysis** | PM program valued from the DiD estimate; FUR-1 rebuild NPV, IRR, payback with 5,000-run Monte Carlo | `analysis/finance.py` |
| **Excel** | Workbook with live formulas (`NPV`, `IRR`, `SUMIFS`, `SUMPRODUCT`, `SQRT`, `NORM.S.INV`) driven by an Assumptions sheet; recalculated in LibreOffice with 0 errors and matching the Python results | `reports/excel_model.py` |
| **Testing and CI** | 25 pytest tests; GitHub Actions jobs for DuckDB pipeline + tests, Postgres build + RLS assertions, Airflow DAG integrity | `tests/`, `.github/workflows/ci.yml` |

## Results (simulated data)

All figures come from running `python run_all.py` on the simulated data. Methods with a known true effect show
it next to the estimate.

**Data quality and reconciliation**
- dbt build: **27 models, 55 data tests, 1 seed, 1 snapshot, all passing** on DuckDB and on PostgreSQL.
- 3-way match found exactly the injected errors: **37 shipped-not-invoiced** lites and **12 invoices with no
  packing scan** out of 672,014 barcodes.

**Operations**
- OEE: **FUR-1 76.3%** vs **FUR-2 83.3%**. Mechanical stops are 45% of FUR-1 downtime; changeovers lead on FUR-2 (58%).
- Third shift scrap runs about 0.5 points above each furnace's average.

**Experiments and causal inference**

| Question | Naive answer | Method | Estimate (95% CI) | True effect |
|---|---|---|---|---|
| Recipe B vs A scrap rate | — | Randomised A/B, Welch t-test | **−0.43 pts** (−0.78 to −0.08), p = 0.016 | −0.40 pts |
| PM program, mechanical downtime/shift | −11.4 min | Difference-in-Differences | **−14.1 min** (−18.0 to −10.3) | −9.2 min (expected) |
| SPC-trained crews, scrap rate | −0.66 pts | Propensity Score Matching | **−0.23 pts** (−0.35 to −0.11) | −0.30 pts |

- Power analysis: detecting a 0.40-point drop at 80% power needs **107 shifts per arm**. The trial had 83 / 76,
  so it was **underpowered (67%)** but significant. ANCOVA on furnace temperature and shift cut variance by **52%**.
- DiD: pre-trend test p = 0.79. This sample's estimate is larger than the expected −9.2 min because FUR-1 happened
  to log mechanical stops on fewer shifts after June (48% vs 56% before). Across **500 re-simulations** the DiD
  estimator has bias −0.09 min and **95% CI coverage**, while the naive before/after is biased by +1.5 min (heat wave).
- PSM: max |SMD| falls from **0.61 to 0.05** after matching. The naive comparison overstates the effect about 2x.

**Finance and planning**
- Material price variance **$1.19M unfavorable** for the year; FIFO float-glass COGS $17.88M vs $16.85M at standard.
- Gross margin at standard cost **55.3%**.
- Forecast: Holt-Winters wins the backtest (WAPE **3.4%** vs 4.3–4.5% for seasonal naive) for both channels.
- LP: **labor hours bind** (shadow price $429/hour) while furnaces run at 88%, so adding crew hours is worth more
  than adding furnace time. The plan cuts S-SED (lowest contribution per labor hour) to its OEM contract
  minimum and makes W-SED the swing item.
- EOQ ordering instead of a fixed 4 orders/month saves about **$13.8K/year** in ordering + holding cost.
- FUR-1 rebuild NPV p10 / p50 / p90 = $1.0M / $2.5M / $4.4M. This rests on **assumed** capex and uplift ranges,
  which are listed in `analysis/finance.py` and editable in the Excel model.

## Tech stack

| Layer | Tools | Why |
|---|---|---|
| Ingestion | Python, FastAPI, httpx, Polars, PyArrow | API extraction with retries; fast columnar loads |
| Warehouse | DuckDB (local, default), PostgreSQL 16 | zero-setup local runs; Postgres for RLS and production parity |
| Transformation | dbt-core, dbt-duckdb, dbt-postgres | version-controlled, tested, documented models |
| Orchestration | Apache Airflow 3 | scheduled, retried, dependency-aware runs |
| Analytics | pandas, statsmodels, SciPy, scikit-learn | tests, regression, time series, LP, matching |
| BI / semantic | LookML, Power BI DAX + TMDL roles, Tableau LOD | governed metrics and security in the BI tool |
| Delivery | Streamlit + Altair, openpyxl | interactive dashboard; Excel model for finance |
| Quality | pytest, ruff, GitHub Actions | CI on every push |

**Why these choices.** DuckDB keeps a clone-and-run setup under two minutes with no database server, and the
same dbt project runs unchanged on PostgreSQL, where native RLS lives. Polars was picked over PySpark because
the data (about 1.3M rows) fits on one machine; the extract and load code is written as lazy scans and Arrow
batches, so moving to Spark would mean swapping the I/O layer rather than rewriting the models.

| Option | Benefit | Trade-off |
|---|---|---|
| ELT in dbt (chosen) | SQL models are tested, documented, reviewable | needs a warehouse; Python steps still sit outside dbt |
| Python-only ETL scripts | one language | no lineage, tests or docs; logic drifts between reports |
| DuckDB default | no server, very fast | no row-level security, single writer |
| PostgreSQL target | RLS, concurrent readers | server to run; slower bulk analytics than DuckDB |

## Run it

```bash
git clone https://github.com/rohith-jpg/plantledger && cd plantledger
python -m pip install -r requirements-dev.txt
python run_all.py          # simulate -> extract/load -> dbt build -> SQL -> analytics -> BI export -> Excel (~1 min)
pytest -q                  # 25 tests
streamlit run app/app.py   # dashboard; use the sidebar "View as" box to try row-level security
```

Other entry points:

```bash
make api                                       # mock ERP API on :8000 (docs at /docs)
python ingestion/extract_load.py --api-url http://localhost:8000   # extract over real HTTP
cd dbt && DBT_PROFILES_DIR=. dbt docs generate && DBT_PROFILES_DIR=. dbt docs serve   # lineage graph
PGHOST=localhost PGUSER=postgres make postgres # build on PostgreSQL and show RLS for 4 users
airflow dags test plantledger_daily 2026-11-30 # with AIRFLOW__CORE__DAGS_FOLDER=orchestration/dags
python bi/export_model.py                      # star schema as Parquet for Power BI / Tableau + expected values
```

Configuration (all optional): `PLANTLEDGER_DUCKDB` (warehouse path), `DBT_TARGET` (`duckdb` or `postgres`),
`PG*` variables, `PLANTLEDGER_API_KEY` (defaults to a dev key; nothing secret is committed).

## Repository layout

```
src/simulate.py               source-system simulator (ERP, MES, sensors, barcode) with known true effects
ingestion/                    mock ERP REST API + extract/load (DuckDB or Postgres)
dbt/                          staging, intermediate, marts, seeds, snapshot, macros (incl. RLS), tests
sql/                          analysis.sql (CTEs, window functions), rls_demo.sql, runner
orchestration/dags/           Airflow DAG
analysis/                     experiments.py, forecasting.py, finance.py
semantic/lookml/              LookML model and views + offline validator
bi/                           Power BI measures + RLS roles, Tableau LOD calcs, model export
reports/excel_model.py        Excel workbook with live formulas
app/                          Streamlit dashboard + row-level security helper
docs/metric_definitions.md    one definition per metric, mapped to every layer
tests/                        pytest suite
```

## Status and limitations

**Run and verified here:** the full pipeline; `dbt build` on DuckDB and PostgreSQL (same results on both);
PostgreSQL RLS for four user types; the Airflow DAG executed end to end with `airflow dags test` (all tasks
succeeded); LookML validated offline against the warehouse; the Excel workbook recalculated in LibreOffice with
0 formula errors; 25 tests; ruff.

**Written but not executed in their native tool:** the DAX measures, TMDL roles and Tableau calculations have no
Power BI or Tableau instance here. `bi/expected_values.csv` lists the values they should return, computed in
SQL, so they can be checked after import. LookML has not been deployed to a Looker instance.

**Not included:** PySpark (not needed at this data size), a hosted Airflow or Postgres deployment, and real
plant data. The ERP is a local mock, not a vendor API.
