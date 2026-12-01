"""Integration checks on the dbt marts (run after `python run_all.py`)."""
from analysis.common import q
from sql.run_sql import main as run_sql


def test_reconciliation_matches_injected_errors(warehouse):
    r = q("select recon_status, count(*) n from marts.fct_sales group by 1").set_index("recon_status").n
    assert r["Shipped, not invoiced"] == 37 and r["Invoiced, no packing scan"] == 12


def test_star_schema_keys_resolve(warehouse):
    orphans = q("""select count(*) from marts.fct_sales s left join marts.dim_item i using (item)
                   left join marts.dim_customer c on c.customer = s.customer
                   where i.item is null or c.customer is null""").iloc[0, 0]
    assert orphans == 0


def test_oee_components_in_range(warehouse):
    df = q("select * from marts.mart_oee_monthly")
    for c in ["availability", "performance", "quality", "oee"]:
        assert df[c].between(0, 1).all()
    assert (df.oee - df.availability * df.performance * df.quality).abs().max() < 1e-9


def test_fur2_beats_fur1(warehouse):
    o = q("select machine, avg(oee) o from marts.mart_oee_monthly group by 1").set_index("machine").o
    assert o["FUR-2"] > o["FUR-1"]


def test_sql_file_runs(warehouse):
    res = run_sql()
    assert len(res["monthly_revenue_mom"]) == 12
    rk = res["oee_by_machine_month"]
    assert set(rk.oee_rank) == {1, 2}
    assert res["customer_revenue_rank"].cumulative_pct.iloc[-1] == 100.0
