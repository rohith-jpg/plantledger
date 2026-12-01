"""Build output/PlantLedger_Model.xlsx - a finance workbook with LIVE formulas (not pasted values):

  Assumptions    - editable inputs (discount rate, capex, standard labor rate...) in blue
  BudgetVsActual - monthly budget/actual by account, variance and variance % as formulas, SUMIFS totals
  Inventory_EOQ  - EOQ, safety stock, reorder point and savings computed with SQRT/NORM.S.INV formulas
  Rebuild_NPV    - FUR-1 rebuild cash flows with NPV(), IRR() and payback formulas driven by Assumptions
  ProductionMix  - LP optimum from analysis/finance.py with SUMPRODUCT capacity checks

Opens in Excel, LibreOffice Calc or Google Sheets.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.common import OUT, q  # noqa: E402

HEAD = PatternFill("solid", fgColor="1F3A5F")
INPUT = Font(color="1F4FD1", bold=True)
WHITE = Font(color="FFFFFF", bold=True)


def header(ws, row, cols):
    for i, c in enumerate(cols, 1):
        cell = ws.cell(row=row, column=i, value=c)
        cell.fill, cell.font = HEAD, WHITE
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = max(14, len(c) + 2)


def build() -> Path:
    fin = json.loads((OUT / "finance_summary.json").read_text())
    rb = fin["fur1_rebuild"]
    wb = Workbook()

    # ---- Assumptions
    a = wb.active
    a.title = "Assumptions"
    header(a, 1, ["Input", "Value", "Note"])
    rows = [("Discount rate", rb["assumptions"]["discount_rate"], "WACC assumption"),
            ("Rebuild capex", sum(rb["assumptions"]["rebuild_capex_usd"]) / 2, "mid-point of assumed range"),
            ("Rebuild life (years)", rb["assumptions"]["rebuild_life_years"], ""),
            ("Share of OEE gap closed", sum(rb["assumptions"]["rebuild_oee_gap_closed"]) / 2, "assumption"),
            ("Sell-through of extra output", 0.8, "assumption"),
            ("FUR-1 OEE", rb["oee_fur1"], "from warehouse"),
            ("FUR-2 OEE", rb["oee_fur2"], "from warehouse"),
            ("FUR-1 annual good lites", float(q("select sum(good_count) from marts.fct_production_shift "
                                                 "where machine='FUR-1'").iloc[0, 0]), "from warehouse"),
            ("Contribution per lite", fin["pm_program"]["unit_contribution"], "price - std material"),
            ("Service level z", None, "formula: NORM.S.INV(0.95)")]
    for i, (k, v, n) in enumerate(rows, 2):
        a.cell(row=i, column=1, value=k)
        c = a.cell(row=i, column=2, value=v)
        c.font = INPUT
        a.cell(row=i, column=3, value=n)
    a["B11"] = "=_xlfn.NORM.S.INV(0.95)"
    for r, fmt in [(2, "0.0%"), (3, "$#,##0"), (5, "0%"), (6, "0%"), (7, "0.0%"), (8, "0.0%"), (9, "#,##0"),
                   (10, "$#,##0.00"), (11, "0.000")]:
        a.cell(row=r, column=2).number_format = fmt
    a.column_dimensions["A"].width = 30

    # ---- Budget vs actual
    b = wb.create_sheet("BudgetVsActual")
    bva = q("select month, account, budget, actual from marts.mart_budget_vs_actual order by account, month")
    header(b, 1, ["Month", "Account", "Budget", "Actual", "Variance", "Variance %", "Favorable?"])
    for i, r in enumerate(bva.itertuples(), 2):
        b.cell(row=i, column=1, value=r.month)
        b.cell(row=i, column=2, value=r.account)
        b.cell(row=i, column=3, value=round(r.budget, 2))
        b.cell(row=i, column=4, value=None if pd.isna(r.actual) else round(r.actual, 2))
        b.cell(row=i, column=5, value=f"=D{i}-C{i}")
        b.cell(row=i, column=6, value=f"=IFERROR(E{i}/C{i},0)").number_format = "0.0%"
        b.cell(row=i, column=7, value=f'=IF(OR(B{i}="Units",B{i}="Revenue"),IF(E{i}>=0,"Yes","No"),'
                                      f'IF(E{i}<=0,"Yes","No"))')
    last = len(bva) + 1
    b.cell(row=last + 2, column=1, value="Totals by account").font = Font(bold=True)
    for j, acct in enumerate(sorted(bva.account.unique()), last + 3):
        b.cell(row=j, column=2, value=acct)
        b.cell(row=j, column=3, value=f'=SUMIFS($C$2:$C${last},$B$2:$B${last},B{j})')
        b.cell(row=j, column=4, value=f'=SUMIFS($D$2:$D${last},$B$2:$B${last},B{j})')
        b.cell(row=j, column=5, value=f"=D{j}-C{j}")
        b.cell(row=j, column=6, value=f"=IFERROR(E{j}/C{j},0)").number_format = "0.0%"
    for col in "CDE":
        for r in range(2, b.max_row + 1):
            b[f"{col}{r}"].number_format = "#,##0"

    # ---- Inventory EOQ
    e = wb.create_sheet("Inventory_EOQ")
    m = q("select material, std_cost, lead_time_days, order_cost, holding_rate from marts.dim_material")
    inv = pd.read_csv(OUT / "inventory_policy.csv")
    m = m.merge(inv[["material", "annual_usage", "cv_monthly", "current_orders_per_year", "abc", "xyz"]],
                on="material")
    header(e, 1, ["Material", "Annual usage", "Std cost", "Order cost", "Holding rate", "Lead time (d)",
                  "Monthly CV", "EOQ", "Orders/yr (EOQ)", "Safety stock", "Reorder point", "Current orders/yr",
                  "Current cost", "EOQ cost", "Savings", "ABC", "XYZ"])
    for i, r in enumerate(m.itertuples(), 2):
        vals = [r.material, r.annual_usage, r.std_cost, r.order_cost, r.holding_rate, r.lead_time_days,
                r.cv_monthly]
        for j, v in enumerate(vals, 1):
            e.cell(row=i, column=j, value=v)
        e[f"H{i}"] = f"=SQRT(2*B{i}*D{i}/(C{i}*E{i}))"
        e[f"I{i}"] = f"=B{i}/H{i}"
        e[f"J{i}"] = f"=Assumptions!$B$11*(G{i}*B{i}/12)/SQRT(30.4)*SQRT(F{i})"
        e[f"K{i}"] = f"=B{i}/365*F{i}+J{i}"
        e[f"L{i}"] = r.current_orders_per_year
        e[f"M{i}"] = f"=L{i}*D{i}+(B{i}/L{i})/2*C{i}*E{i}"
        e[f"N{i}"] = f"=I{i}*D{i}+H{i}/2*C{i}*E{i}"
        e[f"O{i}"] = f"=M{i}-N{i}"
        e[f"P{i}"], e[f"Q{i}"] = r.abc, r.xyz
        for col in "BHJKMNO":
            e[f"{col}{i}"].number_format = "#,##0"
    n = len(m) + 1
    e[f"N{n + 1}"], e[f"O{n + 1}"] = "Total", f"=SUM(O2:O{n})"

    # ---- Rebuild NPV
    v = wb.create_sheet("Rebuild_NPV")
    header(v, 1, ["Year", "Cash flow", "Discount factor", "PV", "Cumulative cash"])
    life = rb["assumptions"]["rebuild_life_years"]
    annual = ("=Assumptions!$B$9*((Assumptions!$B$8-Assumptions!$B$7)*Assumptions!$B$5/Assumptions!$B$7)"
              "*Assumptions!$B$6*Assumptions!$B$10")
    for t in range(life + 1):
        r = t + 2
        v[f"A{r}"] = t
        v[f"B{r}"] = "=-Assumptions!$B$3" if t == 0 else annual
        v[f"C{r}"] = f"=1/(1+Assumptions!$B$2)^A{r}"
        v[f"D{r}"] = f"=B{r}*C{r}"
        v[f"E{r}"] = f"=B{r}" if t == 0 else f"=E{r - 1}+B{r}"
        for col in "BDE":
            v[f"{col}{r}"].number_format = "$#,##0"
    end = life + 2
    v[f"A{end + 2}"], v[f"B{end + 2}"] = "NPV", f"=B2+NPV(Assumptions!$B$2,B3:B{end})"
    v[f"A{end + 3}"], v[f"B{end + 3}"] = "IRR", f"=IRR(B2:B{end})"
    v[f"A{end + 4}"], v[f"B{end + 4}"] = "Payback (years)", "=Assumptions!$B$3/B3"
    v[f"A{end + 5}"], v[f"B{end + 5}"] = "NPV check (sum of PV)", f"=SUM(D2:D{end})"
    v[f"B{end + 2}"].number_format = v[f"B{end + 5}"].number_format = "$#,##0"
    v[f"B{end + 3}"].number_format = "0.0%"
    v[f"B{end + 4}"].number_format = "0.00"

    # ---- Production mix
    p = wb.create_sheet("ProductionMix")
    lp = pd.read_csv(OUT / "production_mix_lp.csv")
    cap = q("select sum(run_min)/12.0 as fm, sum(labor_hours)/12.0 as lh from marts.fct_production_shift").iloc[0]
    header(p, 1, ["Item", "Channel", "Contribution/unit", "Furnace min/unit", "Labor hr/unit", "Demand cap",
                  "Optimal units", "Contribution"])
    for i, r in enumerate(lp.itertuples(), 2):
        for j, val in enumerate([r.item, r.channel, r.contribution_per_unit, r.std_furnace_min, r.std_labor_hr,
                                 r.demand_cap, r.optimal_units], 1):
            p.cell(row=i, column=j, value=val)
        p[f"H{i}"] = f"=C{i}*G{i}"
    k = len(lp) + 1
    p[f"A{k + 2}"], p[f"H{k + 2}"] = "Total monthly contribution", f"=SUM(H2:H{k})"
    p[f"A{k + 3}"], p[f"B{k + 3}"], p[f"C{k + 3}"] = "Furnace minutes used", f"=SUMPRODUCT(D2:D{k},G2:G{k})", cap.fm
    p[f"A{k + 4}"], p[f"B{k + 4}"], p[f"C{k + 4}"] = "Labor hours used", f"=SUMPRODUCT(E2:E{k},G2:G{k})", cap.lh
    p[f"D{k + 3}"], p[f"D{k + 4}"] = f"=B{k + 3}/C{k + 3}", f"=B{k + 4}/C{k + 4}"
    p[f"D{k + 3}"].number_format = p[f"D{k + 4}"].number_format = "0.0%"
    p[f"H{k + 2}"].number_format = "$#,##0"

    for ws in wb.worksheets:
        ws.freeze_panes = "A2"
    path = OUT / "PlantLedger_Model.xlsx"
    wb.save(path)
    return path


if __name__ == "__main__":
    print("saved", build())
