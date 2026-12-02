"""PlantLedger dashboard - Streamlit.  Run: streamlit run app/app.py

Reads the dbt marts and the analytics outputs. If the warehouse does not exist yet (fresh clone or
Streamlit Cloud), it runs the full pipeline once (about 1 minute).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.common import OUT, WAREHOUSE, q  # noqa: E402
from app import security  # noqa: E402

st.set_page_config(page_title="PlantLedger", page_icon="📊", layout="wide")
NAVY, TEAL, AMBER, RED, GREY = "#1F4E79", "#2A9D8F", "#E9A23B", "#C8553D", "#8D99AE"
MACHINE_COLORS = alt.Scale(domain=["FUR-1", "FUR-2"], range=[AMBER, NAVY])

st.markdown("""
<style>
  .block-container {padding-top: 1.6rem; max-width: 1350px;}
  [data-testid="stMetricValue"] {font-size: 1.55rem;}
  .pl-hero {background: linear-gradient(90deg,#1F4E79,#2A9D8F); color: white; padding: 18px 24px;
            border-radius: 12px; margin-bottom: 12px;}
  .pl-hero h1 {color: white; margin: 0; font-size: 1.9rem;}
  .pl-hero p {margin: 4px 0 0 0; opacity: .92;}
  .pl-note {font-size: .85rem; color: #5c677d;}
</style>""", unsafe_allow_html=True)


# ----------------------------------------------------------------------------- data
def _ready() -> bool:
    return WAREHOUSE.exists() and (OUT / "PlantLedger_Model.xlsx").exists()


def ensure_pipeline():
    """Build once per container. A file lock stops several first visitors from building at the same time
    (DuckDB allows one writer)."""
    if _ready():
        return
    import fcntl
    lock = ROOT / "data" / ".bootstrap.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with st.spinner("First run: building the warehouse and analytics (a few minutes on a cold start)..."):
        with open(lock, "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)          # waits while another session builds
            try:
                if not _ready():
                    import run_all
                    run_all.main(quiet=True)
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)


@st.cache_data(show_spinner=False)
def load():
    d = {
        "users": q("select * from marts.dim_user_access"),
        "sales_m": q("""select month, channel, customer, item, count(*) filter (where ship_date is not null) as units,
                              sum(unit_price) filter (where recon_status='Matched') as revenue,
                              sum(std_unit_cost) filter (where recon_status='Matched') as std_cogs
                       from marts.fct_sales group by all"""),
        "oee": q("select * from marts.mart_oee_monthly order by month"),
        "prod": q("""select month, machine, shift, sum(scrap_count) as scrap, sum(total_count) as total,
                            sum(run_min) as run_min, sum(planned_min) as planned_min,
                            sum(ideal_output_min) as ideal_output_min, sum(good_count) as good
                     from marts.fct_production_shift group by all"""),
        "down": q("select machine, reason, sum(downtime_min) as minutes from marts.fct_downtime group by all"),
        "bva": q("select * from marts.mart_budget_vs_actual order by month"),
        "recon": q("""select recon_status, barcode, item, customer, channel, ship_date, invoice_id, unit_price
                      from marts.fct_sales where recon_status <> 'Matched'"""),
        "load_state": q("select * from raw._load_state order by source"),
    }
    for name in ["did_event_study", "psm_balance", "forecast_backtest", "forecast_daily", "demand_history",
                 "cash_flow_13wk", "inventory_policy", "production_mix_lp", "rebuild_monte_carlo",
                 "variances_monthly", "fifo_float_glass", "margin_by_item_customer"]:
        d[name] = pd.read_csv(OUT / f"{name}.csv")
    d["exp"] = json.loads((OUT / "experiments.json").read_text())
    d["fin"] = json.loads((OUT / "finance_summary.json").read_text())
    rr = ROOT / "dbt" / "target" / "run_results.json"
    d["dbt"] = json.loads(rr.read_text()) if rr.exists() else None
    return d


ensure_pipeline()
D = load()

# ----------------------------------------------------------------------------- header + RLS
st.markdown("""<div class="pl-hero"><h1>PlantLedger</h1>
<p>Manufacturing analytics for a two-furnace automotive glass plant: ERP, MES, sensor and barcode data modelled
in dbt, with OEE, cost, experiments, forecasting and planning on top.</p></div>""", unsafe_allow_html=True)

with st.sidebar:
    st.header("View as")
    email = st.selectbox("Signed-in user (row-level security)", D["users"].user_email.tolist(), index=0)
    ent = security.entitlement(D["users"], email)
    st.caption(f"Role **{ent['role']}** · channel **{ent['channel']}** · machine **{ent['machine']}**")
    st.caption("The same entitlement table drives the Postgres RLS policies, the Power BI roles and the LookML "
               "access filters.")
    st.divider()
    xlsx = OUT / "PlantLedger_Model.xlsx"
    if xlsx.exists():
        st.download_button("Download Excel model (live formulas)", xlsx.read_bytes(), "PlantLedger_Model.xlsx")
    st.caption("All data is simulated. Dec 2025 - Nov 2026.")

sales = security.apply(D["sales_m"], ent)
prod = security.apply(D["prod"], ent)
oee = security.apply(D["oee"], ent)
down = security.apply(D["down"], ent)
margin_ok = security.can_see_margin(ent)

tabs = st.tabs(["Overview", "Operations", "Finance", "Experiments & causal", "Forecast & cash",
                "Inventory & planning", "Pipeline & data quality"])


def fmt_money(x):
    return f"${x / 1e6:,.2f}M" if abs(x) >= 1e6 else f"${x:,.0f}"


# ----------------------------------------------------------------------------- Overview
with tabs[0]:
    c = st.columns(5)
    rev = sales.revenue.sum()
    c[0].metric("Revenue (matched)", fmt_money(rev))
    c[1].metric("Lites shipped", f"{sales.units.sum():,.0f}")
    c[2].metric("Gross margin %", f"{1 - sales.std_cogs.sum() / rev:.1%}" if margin_ok and rev else "restricted")
    o = prod.groupby("machine")[["run_min", "planned_min", "ideal_output_min", "good"]].sum()
    tot = prod[["total"]].sum().total if len(prod) else 0
    if len(o):
        oee_all = (o.run_min.sum() / o.planned_min.sum()) * (o.ideal_output_min.sum() / o.run_min.sum()) * \
                  (o.good.sum() / tot)
        c[3].metric("Plant OEE", f"{oee_all:.1%}")
        c[4].metric("Scrap rate", f"{prod.scrap.sum() / tot:.2%}")
    if ent["role"] == "none":
        st.warning("This user has no entitlement row, so row-level security returns no data.")
    left, right = st.columns([3, 2])
    with left:
        st.subheader("Monthly revenue vs budget")
        m = sales.groupby("month", as_index=False).revenue.sum()
        if ent["channel"] == "ALL":
            bud = D["bva"][D["bva"].account == "Revenue"][["month", "budget"]]
            m = m.merge(bud, on="month", how="left")
        bars = alt.Chart(m).mark_bar(color=NAVY, cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
            x=alt.X("month:N", title=None), y=alt.Y("revenue:Q", title="Revenue ($)"),
            tooltip=["month", alt.Tooltip("revenue:Q", format="$,.0f")])
        ch = bars
        if "budget" in m:
            ch = bars + alt.Chart(m).mark_line(color=AMBER, point=True, strokeDash=[5, 3]).encode(
                x="month:N", y="budget:Q", tooltip=[alt.Tooltip("budget:Q", format="$,.0f")])
        st.altair_chart(ch.properties(height=300), width="stretch")
        st.caption("Bars = actual matched revenue, dashed line = budget (shown for users who see all channels). "
                   "November is partial: shipments after the 30th are cut off.")
    with right:
        st.subheader("Revenue by customer")
        cu = sales.groupby(["customer", "channel"], as_index=False).revenue.sum().sort_values("revenue")
        st.altair_chart(alt.Chart(cu).mark_bar().encode(
            y=alt.Y("customer:N", sort="-x", title=None), x=alt.X("revenue:Q", title="Revenue ($)"),
            color=alt.Color("channel:N", scale=alt.Scale(range=[TEAL, NAVY])),
            tooltip=["customer", alt.Tooltip("revenue:Q", format="$,.0f")]).properties(height=300),
            width="stretch")
    e, f = D["exp"], D["fin"]
    st.subheader("What the analysis found")
    k = st.columns(4)
    k[0].metric("Recipe B scrap change (A/B)", f"{e['ab_test']['diff_b_minus_a'] * 100:+.2f} pts",
                f"p = {e['ab_test']['welch_p']:.3f}", delta_color="off")
    k[1].metric("PM program (DiD)", f"{e['difference_in_differences']['did_estimate']:+.1f} min/shift",
                "mechanical downtime", delta_color="off")
    k[2].metric("SPC training (PSM ATT)", f"{e['propensity_score_matching']['psm_att'] * 100:+.2f} pts",
                f"naive {e['propensity_score_matching']['naive_diff'] * 100:+.2f} pts", delta_color="off")
    k[3].metric("Labor-hour shadow price (LP)", f"${f['lp']['shadow_price_per_labor_hr']:,.0f}/hr",
                "binding constraint", delta_color="off")

# ----------------------------------------------------------------------------- Operations
with tabs[1]:
    st.subheader("OEE by machine and month")
    long = oee.melt(id_vars=["month", "machine"], value_vars=["oee", "availability", "performance", "quality"],
                    var_name="metric")
    metric = st.radio("Metric", ["oee", "availability", "performance", "quality"], horizontal=True)
    st.altair_chart(alt.Chart(long[long.metric == metric]).mark_line(point=True, strokeWidth=2.5).encode(
        x=alt.X("month:N", title=None), y=alt.Y("value:Q", title=metric.upper(), axis=alt.Axis(format="%"),
                                               scale=alt.Scale(zero=False)),
        color=alt.Color("machine:N", scale=MACHINE_COLORS),
        tooltip=["month", "machine", alt.Tooltip("value:Q", format=".1%")]).properties(height=300),
        width="stretch")
    st.caption("OEE = availability x performance x quality, built from summed minutes and counts (not an "
               "average of shift ratios).")
    a, b = st.columns(2)
    with a:
        st.subheader("Downtime Pareto")
        dd = down.groupby("reason", as_index=False).minutes.sum().sort_values("minutes", ascending=False)
        dd["cum_pct"] = dd.minutes.cumsum() / dd.minutes.sum()
        base = alt.Chart(dd).encode(x=alt.X("reason:N", sort="-y", title=None))
        st.altair_chart(alt.layer(base.mark_bar(color=NAVY).encode(y=alt.Y("minutes:Q", title="Minutes")),
                                  base.mark_line(color=RED, point=True).encode(
                                      y=alt.Y("cum_pct:Q", title="Cumulative %", axis=alt.Axis(format="%")))
                                  ).resolve_scale(y="independent").properties(height=300),
                        width="stretch")
    with b:
        st.subheader("Scrap rate by shift")
        sh = prod.groupby(["machine", "shift"], as_index=False)[["scrap", "total"]].sum()
        sh["scrap_rate"] = sh.scrap / sh.total
        st.altair_chart(alt.Chart(sh).mark_bar().encode(
            x=alt.X("shift:O", title="Shift"), xOffset="machine:N",
            y=alt.Y("scrap_rate:Q", axis=alt.Axis(format="%"), title="Scrap rate"),
            color=alt.Color("machine:N", scale=MACHINE_COLORS),
            tooltip=["machine", "shift", alt.Tooltip("scrap_rate:Q", format=".2%")]).properties(height=300),
            width="stretch")
        st.caption("Third shift runs about 0.5 points above each furnace's average.")

# ----------------------------------------------------------------------------- Finance
with tabs[2]:
    if ent["channel"] != "ALL" or ent["machine"] != "ALL":
        st.info("Plant-level P&L, variances and margin are visible to the plant manager role only.")
    else:
        st.subheader("Budget vs actual")
        bva = D["bva"].copy()
        acc = st.selectbox("Account", ["Revenue", "Units", "Material", "Labor", "Overhead"])
        sel = bva[bva.account == acc]
        st.altair_chart(alt.Chart(sel).mark_bar().encode(
            x=alt.X("month:N", title=None), y=alt.Y("variance:Q", title="Actual - budget"),
            color=alt.condition("datum.favorable", alt.value(TEAL), alt.value(RED)),
            tooltip=["month", alt.Tooltip("budget:Q", format=",.0f"), alt.Tooltip("actual:Q", format=",.0f"),
                     alt.Tooltip("variance_pct:Q", format=".1%")]).properties(height=260),
            width="stretch")
        st.caption("Green = favorable, red = unfavorable. Material actuals are purchases at actual price.")
        v = D["variances_monthly"]
        t = v.drop(columns="month").sum()
        st.subheader("Standard-cost variances (full year, + = unfavorable)")
        c = st.columns(4)
        c[0].metric("Material price", fmt_money(t.material_price_var))
        c[1].metric("Material usage", fmt_money(t.material_usage_var))
        c[2].metric("Labor rate", fmt_money(t.labor_rate_var))
        c[3].metric("Labor efficiency", fmt_money(t.labor_efficiency_var))
        vl = v.melt(id_vars="month", value_vars=["material_price_var", "material_usage_var", "labor_rate_var",
                                                 "labor_efficiency_var"], var_name="variance")
        st.altair_chart(alt.Chart(vl).mark_bar().encode(
            x=alt.X("month:N", title=None), y=alt.Y("sum(value):Q", title="$"),
            color=alt.Color("variance:N", scale=alt.Scale(range=[NAVY, TEAL, AMBER, GREY])),
            tooltip=["month", "variance", alt.Tooltip("value:Q", format="$,.0f")]).properties(height=260),
            width="stretch")
        st.caption("Material price variance grows after May 2026, when float-glass prices rose 11%.")
        a, b = st.columns(2)
        with a:
            st.subheader("Float glass: FIFO vs standard COGS")
            fifo = D["fifo_float_glass"].melt(id_vars="month", value_vars=["fifo_cogs", "std_cogs"])
            st.altair_chart(alt.Chart(fifo).mark_line(point=True).encode(
                x=alt.X("month:N", title=None), y=alt.Y("value:Q", title="$"), color="variable:N"
            ).properties(height=250), width="stretch")
        with b:
            st.subheader("Gross margin by customer")
            mg = D["margin_by_item_customer"].groupby("customer", as_index=False)[["revenue", "gross_margin"]].sum()
            mg["gm_pct"] = mg.gross_margin / mg.revenue
            st.dataframe(mg.sort_values("gross_margin", ascending=False), hide_index=True, width="stretch",
                         column_config={"revenue": st.column_config.NumberColumn(format="$%,.0f"),
                                        "gross_margin": st.column_config.NumberColumn(format="$%,.0f"),
                                        "gm_pct": st.column_config.NumberColumn(format="%.1f%%")})

# ----------------------------------------------------------------------------- Experiments
with tabs[3]:
    e = D["exp"]
    ab, did, psm = e["ab_test"], e["difference_in_differences"], e["propensity_score_matching"]
    st.caption("Simulated data with known true effects, so each method can be checked against the truth.")
    st.subheader("1 · A/B test: quench recipe B vs A (FUR-2, Sep-Oct 2026)")
    c = st.columns(5)
    c[0].metric("Scrap A", f"{ab['scrap_rate_a']:.2%}")
    c[1].metric("Scrap B", f"{ab['scrap_rate_b']:.2%}")
    c[2].metric("Difference", f"{ab['diff_b_minus_a'] * 100:+.2f} pts",
                f"95% CI {ab['ci95'][0] * 100:+.2f} to {ab['ci95'][1] * 100:+.2f}", delta_color="off")
    c[3].metric("Welch p-value", f"{ab['welch_p']:.4f}")
    c[4].metric("Achieved power", f"{ab['achieved_power']:.0%}",
                f"needed {ab['n_per_arm_needed_80pct_power']}/arm for 80%", delta_color="off")
    st.markdown(f"Pre-trial power analysis: detecting a 0.40-point drop at 80% power needs "
                f"**{ab['n_per_arm_needed_80pct_power']} shifts per arm**; the trial ran {ab['n_a']} / {ab['n_b']}, "
                f"so it was underpowered (**{ab['achieved_power']:.0%}**) but still significant. Adjusting for furnace "
                f"temperature and shift (ANCOVA) cut the variance by **{ab['variance_reduction_pct']:.0%}**. "
                f"Throughput guard-rail p = {ab['guardrail_performance_p']:.2f}. Decision: **{ab['decision']}**. "
                f"True simulated effect: {ab['true_effect'] * 100:+.2f} pts.")

    st.subheader("2 · Difference-in-Differences: FUR-1 preventive-maintenance program")
    c = st.columns(4)
    c[0].metric("Naive before/after", f"{did['naive_before_after']:+.1f} min")
    c[1].metric("DiD estimate", f"{did['did_estimate']:+.1f} min",
                f"95% CI {did['did_ci95'][0]:+.1f} to {did['did_ci95'][1]:+.1f}", delta_color="off")
    c[2].metric("Pre-trend test p", f"{did['parallel_trends_p']:.2f}", "parallel trends hold", delta_color="off")
    val = did["estimator_validation"]
    c[3].metric("Monte Carlo CI coverage", f"{val['did_ci95_coverage']:.0%}",
                f"bias {val['did_bias']:+.2f} min", delta_color="off")
    ev = D["did_event_study"].assign(lo=lambda x: x.effect - 1.96 * x.se, hi=lambda x: x.effect + 1.96 * x.se)
    base = alt.Chart(ev).encode(x=alt.X("month:N", title=None))
    st.altair_chart(alt.layer(
        base.mark_rule(color=GREY).encode(y="lo:Q", y2="hi:Q"),
        base.mark_point(filled=True, size=70).encode(y=alt.Y("effect:Q", title="FUR-1 minus FUR-2, min/shift"),
                                                     color=alt.Color("post:N", scale=alt.Scale(range=[GREY, NAVY]))),
        alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(strokeDash=[4, 4]).encode(y="y:Q"),
    ).properties(height=280), width="stretch")
    st.caption(f"Event study relative to May 2026. A Jun-Aug heat wave raised downtime on both furnaces, which "
               f"biases the naive comparison; DiD removes it. The expected effect is {did['true_effect']:+.1f} min. "
               f"This sample's estimate is larger because FUR-1 happened to log mechanical stops on fewer shifts "
               f"after June; across {val['replications']} re-simulations the DiD estimator is unbiased "
               f"(mean {val['did_mean']:+.2f}) while the naive one is off by {val['naive_bias']:+.2f}.")

    st.subheader("3 · Propensity Score Matching: SPC-trained crews (observational)")
    c = st.columns(4)
    c[0].metric("Naive difference", f"{psm['naive_diff'] * 100:+.2f} pts")
    c[1].metric("Matched ATT", f"{psm['psm_att'] * 100:+.2f} pts",
                f"95% CI {psm['psm_ci95_bootstrap'][0] * 100:+.2f} to {psm['psm_ci95_bootstrap'][1] * 100:+.2f}",
                delta_color="off")
    c[2].metric("Regression-adjusted", f"{psm['regression_adjusted'] * 100:+.2f} pts")
    c[3].metric("True effect", f"{psm['true_effect'] * 100:+.2f} pts")
    bal = D["psm_balance"].melt(id_vars="covariate", var_name="stage", value_name="smd")
    bal["abs_smd"] = bal.smd.abs()
    st.altair_chart(alt.layer(
        alt.Chart(bal).mark_point(filled=True, size=90).encode(
            y=alt.Y("covariate:N", title=None), x=alt.X("abs_smd:Q", title="|standardized mean difference|"),
            color=alt.Color("stage:N", scale=alt.Scale(range=[RED, TEAL]))),
        alt.Chart(pd.DataFrame({"x": [0.1]})).mark_rule(strokeDash=[4, 4]).encode(x="x:Q"),
    ).properties(height=220), width="stretch")
    st.caption("Trained crews work day shifts and FUR-2 more often, which already have lower scrap, so the naive "
               "gap more than doubles the real effect. After matching, every covariate sits under the 0.1 SMD line.")

# ----------------------------------------------------------------------------- Forecast
with tabs[4]:
    hist = D["demand_history"].melt(id_vars="date", var_name="channel", value_name="units")
    hist["date"] = pd.to_datetime(hist.date)
    fc = D["forecast_daily"].assign(date=lambda x: pd.to_datetime(x.date))
    if ent["channel"] != "ALL":
        hist, fc = hist[hist.channel == ent["channel"]], fc[fc.channel == ent["channel"]]
    hist = hist[hist.date >= hist.date.max() - pd.Timedelta(days=120)]
    st.subheader("Daily shipped lites: last 120 days and 90-day forecast")
    band = alt.Chart(fc).mark_area(opacity=0.25).encode(x="date:T", y="lo80:Q", y2="hi80:Q", color="channel:N")
    line = alt.Chart(fc).mark_line(strokeDash=[5, 3]).encode(x="date:T", y="forecast:Q", color="channel:N")
    h = alt.Chart(hist).mark_line().encode(x=alt.X("date:T", title=None), y=alt.Y("units:Q", title="Lites/day"),
                                          color=alt.Color("channel:N", scale=alt.Scale(range=[TEAL, NAVY])))
    st.altair_chart((band + h + line).properties(height=300), width="stretch")
    st.caption("Shaded band = 80% prediction interval. Sundays drop because the packing line is idle.")
    a, b = st.columns([2, 3])
    with a:
        st.subheader("Backtest (6 origins x 14 days)")
        st.dataframe(D["forecast_backtest"], hide_index=True, width="stretch",
                     column_config={k: st.column_config.NumberColumn(format="%.3f") for k in ["mape", "wape", "bias"]})
    with b:
        st.subheader("13-week cash-flow forecast")
        if ent["channel"] == "ALL":
            cf = D["cash_flow_13wk"]
            st.altair_chart(alt.layer(
                alt.Chart(cf).mark_bar(color=TEAL).encode(x=alt.X("week_start:N", title=None),
                                                          y=alt.Y("net_cash_flow:Q", title="Net cash ($)")),
                alt.Chart(cf).mark_line(color=NAVY, point=True).encode(x="week_start:N", y="cumulative:Q"),
            ).properties(height=260), width="stretch")
            st.caption("Receipts lag shipments by customer terms (ARG 45 days, OEM 60). Costs at standard.")
        else:
            st.info("Plant cash flow is visible to the plant manager role only.")

# ----------------------------------------------------------------------------- Inventory & planning
with tabs[5]:
    fin = D["fin"]
    st.subheader("Inventory policy: EOQ, safety stock, ABC/XYZ")
    st.dataframe(D["inventory_policy"][["material", "abc", "xyz", "annual_spend", "eoq", "current_orders_per_year",
                                        "orders_per_year_eoq", "safety_stock", "reorder_point", "annual_savings"]],
                 hide_index=True, width="stretch",
                 column_config={c: st.column_config.NumberColumn(format="%,.0f") for c in
                                ["annual_spend", "eoq", "safety_stock", "reorder_point", "annual_savings",
                                 "orders_per_year_eoq"]})
    st.caption(f"Moving from a fixed 4 orders/month to EOQ saves about ${fin['inventory_savings_total']:,.0f}/year "
               f"in ordering + holding cost (24% holding rate, 95% service level).")
    a, b = st.columns(2)
    with a:
        st.subheader("Production mix (linear program)")
        lp = D["production_mix_lp"]
        st.altair_chart(alt.Chart(lp).mark_bar().encode(
            y=alt.Y("item:N", title=None), x=alt.X("optimal_units:Q", title="Units / month"),
            color=alt.Color("channel:N", scale=alt.Scale(range=[TEAL, NAVY])),
            tooltip=["item", alt.Tooltip("demand_cap:Q", format=",.0f"), alt.Tooltip("optimal_units:Q", format=",.0f"),
                     alt.Tooltip("contribution_per_furnace_min:Q", format="$.1f")]).properties(height=230),
            width="stretch")
        st.caption(f"Labor hours bind first (shadow price ${fin['lp']['shadow_price_per_labor_hr']:,.0f}/hr); "
                   f"furnaces run at {fin['lp']['furnace_min_used_pct']:.0%}. The plan cuts S-SED (lowest contribution "
                   f"per labor hour) to its OEM contract minimum and makes W-SED the swing item.")
    with b:
        st.subheader("FUR-1 rebuild: NPV Monte Carlo")
        mc = D["rebuild_monte_carlo"]
        st.altair_chart(alt.Chart(mc).mark_bar(color=NAVY).encode(
            x=alt.X("npv:Q", bin=alt.Bin(maxbins=40), title="NPV ($)"), y=alt.Y("count()", title="Simulations")
        ).properties(height=230), width="stretch")
        rb = fin["fur1_rebuild"]
        st.caption(f"NPV p10 / p50 / p90: {fmt_money(rb['npv_p10'])} / {fmt_money(rb['npv_p50'])} / "
                   f"{fmt_money(rb['npv_p90'])}; base-case IRR {rb['base_case_irr']:.0%}. Capex, gap closed and "
                   f"sell-through are assumptions, editable in the Excel model.")
        pm = fin["pm_program"]
        st.caption(f"PM program valued from the DiD estimate: {fmt_money(pm['annual_net_value'])}/year net "
                   f"(CI {fmt_money(pm['annual_net_value_ci95'][0])} to {fmt_money(pm['annual_net_value_ci95'][1])}).")

# ----------------------------------------------------------------------------- Pipeline
with tabs[6]:
    st.subheader("How the data flows")
    st.graphviz_chart("""digraph {
      rankdir=LR; node [shape=box style="rounded,filled" fillcolor="#EEF3F8" color="#1F4E79" fontname="Helvetica"];
      erp [label="ERP\\n(REST API)"]; mes [label="MES"]; sen [label="Furnace\\nsensors"]; bar [label="Barcode\\nscans"];
      raw [label="raw schema\\n(DuckDB / Postgres)"]; stg [label="dbt staging"]; int [label="dbt intermediate"];
      mart [label="dbt marts\\nstar schema"]; ana [label="Python analytics\\nstats · forecast · LP"];
      bi [label="BI layer\\nLookML · DAX · RLS"]; app [label="This dashboard\\n+ Excel model"];
      erp -> raw; mes -> raw; sen -> raw; bar -> raw; raw -> stg -> int -> mart; mart -> ana -> app; mart -> bi;
      af [label="Airflow DAG\\nnightly 05:00" shape=note fillcolor="#FFF4E0" color="#E9A23B"]; af -> raw [style=dashed];
    }""")
    if D["dbt"]:
        res = pd.DataFrame(D["dbt"]["results"])
        res["type"] = res.unique_id.str.split(".").str[0]
        s = res.groupby(["type", "status"]).size().reset_index(name="count")
        c = st.columns(3)
        c[0].metric("dbt nodes built/tested", len(res))
        c[1].metric("Passed", int((res.status.isin(["pass", "success"])).sum()))
        c[2].metric("Failed", int((res.status.isin(["fail", "error"])).sum()))
        st.dataframe(s, hide_index=True)
    a, b = st.columns(2)
    with a:
        st.subheader("Barcode reconciliation exceptions")
        rc = security.apply(D["recon"], ent)
        st.dataframe(rc, hide_index=True, width="stretch", height=260)
        st.caption("Shipped lites with no invoice line are unbilled revenue; invoices with no packing scan need "
                   "a credit or a missed scan fixed.")
    with b:
        st.subheader("Load state (incremental watermarks)")
        st.dataframe(D["load_state"], hide_index=True, width="stretch", height=260)
