"""Export the dbt star schema to Parquet for Power BI / Tableau, plus expected_values.csv: the value each
DAX measure should show for a few filter contexts, computed in SQL so the BI model can be checked."""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.common import WAREHOUSE  # noqa: E402

TABLES = ["dim_date", "dim_item", "dim_customer", "dim_machine", "dim_material", "dim_user_access",
          "fct_sales", "fct_production_shift", "fct_downtime", "fct_purchases", "mart_budget_vs_actual",
          "mart_oee_monthly"]
EXPECTED = {
    "Revenue (all)": "select sum(unit_price) from marts.fct_sales where recon_status='Matched'",
    "Revenue (ARG only, RLS sales_arg)": "select sum(unit_price) from marts.fct_sales where recon_status='Matched' and channel='ARG'",
    "Gross Margin % (all)": "select 1 - sum(std_unit_cost)/sum(unit_price) from marts.fct_sales where recon_status='Matched'",
    "Units Shipped (2026-11)": "select count(*) from marts.fct_sales where ship_date is not null and month='2026-11'",
    "Unreconciled Lites": "select count(*) from marts.fct_sales where recon_status <> 'Matched'",
    "OEE (FUR-1, all time)": "select sum(run_min)/sum(planned_min) * sum(ideal_output_min)/sum(run_min) * sum(good_count)/sum(total_count) from marts.fct_production_shift where machine='FUR-1'",
    "OEE (FUR-2, all time)": "select sum(run_min)/sum(planned_min) * sum(ideal_output_min)/sum(run_min) * sum(good_count)/sum(total_count) from marts.fct_production_shift where machine='FUR-2'",
    "Scrap Rate (all)": "select sum(scrap_count)*1.0/sum(total_count) from marts.fct_production_shift",
}


def main():
    out = ROOT / "bi" / "export"
    out.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(WAREHOUSE), read_only=True) as con:
        for t in TABLES:
            con.execute(f"copy marts.{t} to '{out / (t + '.parquet')}' (format parquet)")
        rows = [(k, con.execute(v).fetchone()[0]) for k, v in EXPECTED.items()]
    with open(ROOT / "bi" / "expected_values.csv", "w") as f:
        f.write("measure_and_filter,expected_value\n")
        for k, v in rows:
            f.write(f"\"{k}\",{v:.6f}\n")
    print(f"exported {len(TABLES)} tables to {out}")
    for k, v in rows:
        print(f"  {k:38s} {v:,.4f}")


if __name__ == "__main__":
    main()
