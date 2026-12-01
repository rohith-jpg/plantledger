# Metric definitions

One definition per metric, implemented the same way in dbt, SQL, LookML, DAX and Tableau.

| Metric | Definition | Grain / notes | Where |
|---|---|---|---|
| Availability | Σ run_min / Σ planned_min | planned = 450 min per shift | `macros/metrics.sql`, LookML, DAX |
| Performance | Σ (total_count × ideal_cycle_s / 60) / Σ run_min | ideal output minutes vs run minutes | same |
| Quality | Σ good_count / Σ total_count | first-pass good | same |
| OEE | Availability × Performance × Quality, **from totals** | never average shift-level OEE | same |
| Scrap rate | Σ scrap_count / Σ total_count | | same |
| Revenue | Σ unit_price where recon_status = Matched | barcode-level invoice lines | `fct_sales`, LookML, DAX |
| Std COGS | Σ std_unit_cost (BOM material + std labor + furnace overhead) | standard cost roll-up in `dim_item` | `dim_item` |
| Gross margin % | (Revenue − Std COGS) / Revenue | restricted to plant_manager role | LookML access_grant |
| Material price variance | Σ (actual PO price − std cost) × qty | + = unfavorable | `fct_purchases`, `analysis/finance.py` |
| Material usage variance | Σ (qty issued − BOM standard qty) × std cost | mostly scrap consumption | `analysis/finance.py` |
| Labor rate variance | Σ actual labor cost − hours × std rate ($25.50) | | `analysis/finance.py` |
| Labor efficiency variance | (actual hours − std hours for shipped mix) × std rate | | `analysis/finance.py` |
| Reconciliation status | barcode full outer join packing scans ⟷ invoice lines | Matched / Shipped, not invoiced / Invoiced, no packing scan | `int_sales_reconciled` |
| WAPE | Σ abs(actual − forecast) / Σ actual | forecast backtest | `analysis/forecasting.py` |

## Row-level security

`seeds/user_access.csv` → `marts.dim_user_access` is the single entitlement table:

| Layer | Mechanism |
|---|---|
| PostgreSQL | `create policy ... using (exists (select 1 from dim_user_access where user_email = current_setting('app.user_email') ...))` applied by a dbt post-hook (`macros/rls.sql`) |
| Power BI | dynamic role with `USERPRINCIPALNAME()` + `LOOKUPVALUE` (`bi/powerbi/rls_roles.tmdl`) |
| Looker | `access_filter` on user attributes `allowed_channel` / `allowed_machine`, `access_grant` for margin fields |
| Streamlit | `app/security.py` (DuckDB has no native RLS) - deny by default for unknown users |
