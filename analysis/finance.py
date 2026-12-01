"""Cost accounting, inventory and decision analytics.

1. Standard-cost variance analysis - material price / usage, labor rate / efficiency, sales price / volume
2. FIFO inventory valuation and COGS for float glass vs standard cost
3. Gross margin by item and customer (barcode-level revenue x standard cost)
4. Inventory policy - EOQ, safety stock, reorder point, ABC (spend) x XYZ (demand variability),
   holding + ordering cost of current policy vs EOQ
5. Production-mix LP (scipy HiGHS) - max contribution s.t. furnace minutes, labor hours, demand caps and OEM
   contract minimums; shadow prices show the binding constraint
6. Investment cases - (a) PM program valued from the DiD estimate, (b) FUR-1 rebuild NPV / IRR / payback with
   Monte Carlo. Capex, uplift ranges and the discount rate are ASSUMPTIONS (see ASSUMPTIONS below).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq, linprog

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis.common import OUT, q, save  # noqa: E402

STD_LABOR_RATE = 25.50
ASSUMPTIONS = {
    "discount_rate": 0.10,
    "rebuild_capex_usd": [1_800_000, 2_600_000],          # uniform range
    "rebuild_life_years": 7,
    "rebuild_oee_gap_closed": [0.40, 0.80],               # share of the FUR-1 vs FUR-2 OEE gap recovered
    "pm_program_annual_cost_usd": 120_000,
    "service_level_z": 1.65,                              # ~95% cycle service level
}


# ----------------------------------------------------------------------------- 1. variances
def variances() -> pd.DataFrame:
    mat = q("""select p.month, sum(p.price_variance) as material_price_var from marts.fct_purchases p group by 1""")
    use = q("""select i.month, sum((i.qty_issued - i.qty_standard) * m.std_cost) as material_usage_var
               from staging.stg_erp__material_issues i join marts.dim_material m using (material) group by 1""")
    lab = q("""with std as (
                   select s.month, sum(d.std_labor_hr) as std_hours
                   from marts.fct_sales s join marts.dim_item d using (item)
                   where s.ship_date is not null group by 1),
               act as (select month, sum(labor_hours) as hrs, sum(labor_cost) as cost
                       from marts.fct_production_shift group by 1)
               select a.month, a.cost - a.hrs * $r as labor_rate_var,
                      (a.hrs - s.std_hours) * $r as labor_efficiency_var
               from act a join std s using (month)""", r=STD_LABOR_RATE)
    sales = q("""with a as (select s.month, s.item, count(*) as units, avg(s.unit_price) as price
                            from marts.fct_sales s where recon_status = 'Matched' group by 1, 2)
                 select a.month, sum((a.price - d.list_price) * a.units) as sales_price_var
                 from a join marts.dim_item d using (item) group by 1""")
    bva = q("""select month, actual - budget as sales_volume_var_units from marts.mart_budget_vs_actual
               where account = 'Units'""")
    out = mat.merge(use, on="month", how="outer").merge(lab, on="month", how="outer") \
             .merge(sales, on="month", how="outer").merge(bva, on="month", how="outer").sort_values("month")
    # sign convention: positive cost variance = unfavourable
    return out.reset_index(drop=True)


# ----------------------------------------------------------------------------- 2. FIFO
def fifo_float_glass() -> tuple[pd.DataFrame, dict]:
    po = q("""select receipt_date, month, qty, unit_price from marts.fct_purchases
              where material = 'Float Glass' order by receipt_date""")
    iss = q("""select month, qty_issued from staging.stg_erp__material_issues
               where material = 'Float Glass' order by month""")
    std = q("select std_cost from marts.dim_material where material='Float Glass'").iloc[0, 0]
    layers, rows = [], []                                  # each layer: [qty, unit_cost]
    for month in sorted(set(po.month) | set(iss.month)):
        for r in po[po.month == month].itertuples():
            layers.append([r.qty, r.unit_price])
        need = float(iss.loc[iss.month == month, "qty_issued"].sum())
        cogs, used = 0.0, need
        while need > 1e-9 and layers:
            take = min(need, layers[0][0])
            cogs += take * layers[0][1]
            layers[0][0] -= take
            need -= take
            if layers[0][0] <= 1e-9:
                layers.pop(0)
        end_qty = sum(lq for lq, _ in layers)
        rows.append({"month": month, "issued_qty": used, "fifo_cogs": cogs, "std_cogs": used * std,
                     "fifo_minus_std": cogs - used * std, "stockout_qty": need,
                     "ending_qty": end_qty, "ending_value_fifo": sum(lq * c for lq, c in layers)})
    df = pd.DataFrame(rows)
    return df, {"fifo_cogs": df.fifo_cogs.sum(), "std_cogs": df.std_cogs.sum(),
                "ending_inventory_value": df.ending_value_fifo.iloc[-1], "stockout_qty": df.stockout_qty.sum()}


# ----------------------------------------------------------------------------- 3. margin
def margins() -> pd.DataFrame:
    return q("""select s.channel, s.customer, s.item, count(*) as units, sum(s.unit_price) as revenue,
                       sum(s.std_unit_cost) as std_cogs, sum(s.unit_price - s.std_unit_cost) as gross_margin,
                       sum(s.unit_price - s.std_unit_cost) / sum(s.unit_price) as gm_pct
                from marts.fct_sales s where recon_status = 'Matched'
                group by 1, 2, 3 order by gross_margin desc""")


# ----------------------------------------------------------------------------- 4. inventory
def inventory() -> pd.DataFrame:
    m = q("select * from marts.dim_material")
    use = q("""select material, month, qty_issued from staging.stg_erp__material_issues""")
    po = q("""select material, count(*) as orders, avg(qty) as avg_order_qty from marts.fct_purchases group by 1""")
    rows = []
    for r in m.itertuples():
        u = use[use.material == r.material].qty_issued
        annual, h = u.sum(), r.std_cost * r.holding_rate
        eoq = np.sqrt(2 * annual * r.order_cost / h)
        daily_sd = u.std() / np.sqrt(30.4)                 # monthly variability scaled to days
        ss = ASSUMPTIONS["service_level_z"] * daily_sd * np.sqrt(r.lead_time_days)
        cur = po[po.material == r.material].iloc[0]
        cur_cost = cur.orders * r.order_cost + annual / cur.orders / 2 * h      # avg cycle stock
        eoq_cost = annual / eoq * r.order_cost + eoq / 2 * h
        rows.append({"material": r.material, "annual_usage": annual, "annual_spend": annual * r.std_cost,
                     "cv_monthly": u.std() / u.mean(), "eoq": eoq, "orders_per_year_eoq": annual / eoq,
                     "current_orders_per_year": cur.orders, "safety_stock": ss,
                     "reorder_point": annual / 365 * r.lead_time_days + ss,
                     "current_policy_cost": cur_cost, "eoq_policy_cost": eoq_cost,
                     "annual_savings": cur_cost - eoq_cost})
    df = pd.DataFrame(rows).sort_values("annual_spend", ascending=False)
    share = df.annual_spend.cumsum() / df.annual_spend.sum()
    df["abc"] = np.where(share <= 0.80, "A", np.where(share <= 0.95, "B", "C"))
    df.loc[df.index[0], "abc"] = "A"
    df["xyz"] = pd.cut(df.cv_monthly, [-1, 0.10, 0.25, 99], labels=["X", "Y", "Z"]).astype(str)
    return df.reset_index(drop=True)


# ----------------------------------------------------------------------------- 5. LP
def production_mix() -> tuple[pd.DataFrame, dict]:
    it = q("select item, channel, list_price, std_material_cost, std_labor_hr, std_furnace_min from marts.dim_item")
    dem = q("""select item, count(*) / 12.0 * 1.15 as demand_cap from marts.fct_sales
               where ship_date is not null group by 1""")
    cap = q("""select sum(run_min) / 12.0 as furnace_min, sum(labor_hours) / 12.0 as labor_hr
               from marts.fct_production_shift""").iloc[0]
    it = it.merge(dem, on="item")
    contrib = (it.list_price - it.std_material_cost - it.std_labor_hr * STD_LABOR_RATE).to_numpy()
    A = [it.std_furnace_min.to_numpy(), it.std_labor_hr.to_numpy()]
    b = [cap.furnace_min, cap.labor_hr]
    oem = (it.channel == "OEM").to_numpy()
    lo = np.where(oem, 0.80 * it.demand_cap, 0.0)       # OEM contracts: ship at least 80% of call-offs
    res = linprog(-contrib, A_ub=A, b_ub=b, bounds=list(zip(lo, it.demand_cap)), method="highs")
    it["optimal_units"] = res.x
    it["contribution_per_unit"] = contrib
    it["contribution_per_furnace_min"] = contrib / it.std_furnace_min
    it["contribution"] = res.x * contrib
    duals = res.ineqlin.marginals
    return it, {"status": res.message, "monthly_contribution": -res.fun,
                "furnace_min_used_pct": float(A[0] @ res.x / b[0]), "labor_hr_used_pct": float(A[1] @ res.x / b[1]),
                "shadow_price_per_furnace_min": -duals[0], "shadow_price_per_labor_hr": -duals[1]}


# ----------------------------------------------------------------------------- 6. investments
def npv(rate, cfs):
    return sum(cf / (1 + rate) ** t for t, cf in enumerate(cfs))


def irr(cfs):
    try:
        return brentq(lambda r: npv(r, cfs), -0.9, 5.0)
    except ValueError:
        return float("nan")


def investments(n_sims: int = 5000, seed: int = 3) -> tuple[dict, pd.DataFrame]:
    exp = json.loads((OUT / "experiments.json").read_text())["difference_in_differences"]
    unit = q("""select sum(unit_price - std_material_cost) / count(*) as cm from marts.fct_sales
                where recon_status='Matched'""").iloc[0, 0]
    f1 = q("""select count(*) as shifts, sum(good_count) / sum(run_min) as good_per_run_min
              from marts.fct_production_shift where machine = 'FUR-1'""").iloc[0]
    oee = q("select machine, avg(oee) as oee from marts.mart_oee_monthly group by 1").set_index("machine").oee

    # (a) PM program: minutes saved/shift (DiD, with CI) -> extra good lites -> contribution
    def pm_value(mins):
        return -mins * f1.shifts * f1.good_per_run_min * unit - ASSUMPTIONS["pm_program_annual_cost_usd"]
    pm = {"did_min_saved_per_shift": -exp["did_estimate"], "unit_contribution": unit,
          "annual_net_value": pm_value(exp["did_estimate"]),
          "annual_net_value_ci95": [pm_value(exp["did_ci95"][1]), pm_value(exp["did_ci95"][0])],
          "annual_cost_assumed": ASSUMPTIONS["pm_program_annual_cost_usd"]}

    # (b) FUR-1 rebuild: recover part of the OEE gap -> more good output -> annual cash flow
    rng = np.random.default_rng(seed)
    gap = oee["FUR-2"] - oee["FUR-1"]
    base_good = q("select sum(good_count) from marts.fct_production_shift where machine='FUR-1'").iloc[0, 0]
    capex = rng.uniform(*ASSUMPTIONS["rebuild_capex_usd"], n_sims)
    closed = rng.uniform(*ASSUMPTIONS["rebuild_oee_gap_closed"], n_sims)
    cm = rng.normal(unit, unit * 0.08, n_sims)
    sell_through = rng.uniform(0.6, 1.0, n_sims)          # share of extra output the market absorbs
    annual = base_good * (gap * closed / oee["FUR-1"]) * sell_through * cm
    life, r = ASSUMPTIONS["rebuild_life_years"], ASSUMPTIONS["discount_rate"]
    sims = pd.DataFrame({"capex": capex, "gap_closed": closed, "annual_cash": annual})
    sims["npv"] = [npv(r, [-c] + [a] * life) for c, a in zip(capex, annual)]
    sims["irr"] = [irr([-c] + [a] * life) for c, a in zip(capex, annual)]
    sims["payback_years"] = sims.capex / sims.annual_cash
    mid = [-np.mean(ASSUMPTIONS["rebuild_capex_usd"])] + [base_good * gap * 0.6 / oee["FUR-1"] * 0.8 * unit] * life
    rebuild = {"oee_fur1": oee["FUR-1"], "oee_fur2": oee["FUR-2"], "base_case_npv": npv(r, mid),
               "base_case_irr": irr(mid), "npv_p10": sims.npv.quantile(0.10), "npv_p50": sims.npv.median(),
               "npv_p90": sims.npv.quantile(0.90), "prob_npv_positive": (sims.npv > 0).mean(),
               "payback_p50_years": sims.payback_years.median(), "assumptions": ASSUMPTIONS}
    return {"pm_program": pm, "fur1_rebuild": rebuild}, sims


def main():
    v = variances()
    fifo, fifo_sum = fifo_float_glass()
    mg = margins()
    inv = inventory()
    lp, lp_sum = production_mix()
    inv_cases, sims = investments()
    for name, df in [("variances_monthly", v), ("fifo_float_glass", fifo), ("margin_by_item_customer", mg),
                     ("inventory_policy", inv), ("production_mix_lp", lp), ("rebuild_monte_carlo", sims)]:
        save(name, df)
    save("finance_summary", {"variances_total": v.drop(columns="month").sum().to_dict(), "fifo": fifo_sum,
                             "gross_margin_pct": mg.gross_margin.sum() / mg.revenue.sum(),
                             "inventory_savings_total": inv.annual_savings.sum(), "lp": lp_sum, **inv_cases})
    t = v.drop(columns="month").sum()
    print("Variances (+ = unfavourable cost):", {k: round(x) for k, x in t.items()})
    print(f"FIFO float-glass COGS ${fifo_sum['fifo_cogs']:,.0f} vs standard ${fifo_sum['std_cogs']:,.0f}; "
          f"ending inv ${fifo_sum['ending_inventory_value']:,.0f}; stockout qty {fifo_sum['stockout_qty']:,.0f}")
    print(f"Gross margin {mg.gross_margin.sum()/mg.revenue.sum():.1%}")
    print(inv[["material", "abc", "xyz", "eoq", "current_orders_per_year", "orders_per_year_eoq", "annual_savings"]]
          .round(1).to_string(index=False))
    print(f"LP: ${lp_sum['monthly_contribution']:,.0f}/mo, furnace {lp_sum['furnace_min_used_pct']:.0%}, "
          f"labor {lp_sum['labor_hr_used_pct']:.0%}, shadow ${lp_sum['shadow_price_per_furnace_min']:.2f}/furnace-min, "
          f"${lp_sum['shadow_price_per_labor_hr']:.2f}/labor-hr")
    print(lp[["item", "demand_cap", "optimal_units", "contribution_per_furnace_min"]].round(1).to_string(index=False))
    pm, rb = inv_cases["pm_program"], inv_cases["fur1_rebuild"]
    print(f"PM program: {pm['did_min_saved_per_shift']:.1f} min/shift -> ${pm['annual_net_value']:,.0f}/yr net "
          f"(CI ${pm['annual_net_value_ci95'][0]:,.0f}..${pm['annual_net_value_ci95'][1]:,.0f})")
    print(f"Rebuild: NPV p10/p50/p90 ${rb['npv_p10']:,.0f}/${rb['npv_p50']:,.0f}/${rb['npv_p90']:,.0f}, "
          f"P(NPV>0) {rb['prob_npv_positive']:.0%}, base IRR {rb['base_case_irr']:.1%}, payback p50 "
          f"{rb['payback_p50_years']:.1f} yr")


if __name__ == "__main__":
    main()
