"""Generate 12 months of SIMULATED ERP + MES + sensor + inventory data for an automotive glass plant.

Systems modelled (each written to its own set of tables, then joined in src/integrate.py):
- ERP:  items, BOM, routings, standard costs, purchase orders, labor timecards, sales invoices, budget
- MES:  machine-shift production records, downtime events, scrap
- Sensors: furnace temperature per shift
- Barcode / inventory: packing scans and shipments by barcode (Plex-style traceability)

Built-in patterns for the analysis to find:
- FUR-1 (old tempering furnace) loses more time to mechanical downtime than FUR-2
- Scrap rises with furnace temperature deviation and on third shift
- Float glass market price rises mid-year (material price variance)
- A handful of shipped barcodes are not invoiced, and a few invoices have no packing scan
- A/B trial: Sep-Oct 2026, half of FUR-2 shifts (randomly assigned) run quench recipe "B",
  which lowers scrap by 0.4 points; all other shifts run recipe "A"
- Preventive-maintenance (PM) program on FUR-1 from 1 Jun 2026 cuts its mechanical downtime by 35%
  (true effect -9.24 min/shift); a summer heat wave (Jun-Aug) adds downtime to BOTH furnaces, so a
  naive before/after comparison is biased and Difference-in-Differences is needed
- SPC-trained crews (observational, not randomised): day shifts and FUR-2 are more likely to have a
  trained crew, and both also have lower scrap. True training effect is -0.30 points of scrap;
  a naive comparison overstates it, Propensity Score Matching corrects for the confounding

Output: Parquet "landing" files per source system under data/landing/ (ERP files are served by the
REST API in ingestion/erp_api.py, never read directly by the warehouse).

Run:  python src/simulate.py
"""
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import polars as pl  # noqa: E402

LANDING = ROOT / "data" / "landing"
TRUE_EFFECTS = {"pm_program_min_per_shift": -0.55 * 48.0 * 0.35, "spc_training_scrap_rate": -0.003,
                "recipe_b_scrap_rate": -0.004}

SEED = 7
START = date(2025, 12, 1)          # 12 months of actuals: Dec 2025 - Nov 2026
END = date(2026, 11, 30)

PRODUCTS = pd.DataFrame([
    # item, description, market, price ($/unit), std labor hours/unit, furnace minutes/unit
    ("W-SED", "Windshield – Sedan", "ARG", 118.0, 0.150, 1.10),
    ("W-SUV", "Windshield – SUV", "ARG", 142.0, 0.160, 1.25),
    ("W-TRK", "Windshield – Truck", "OEM", 156.0, 0.170, 1.35),
    ("S-SED", "Sidelite – Sedan", "OEM", 46.0, 0.090, 0.55),
    ("B-SUV", "Backlite – SUV", "OEM", 88.0, 0.120, 0.85),
], columns=["item", "description", "market", "price", "std_labor_hr", "furnace_min"])

MATERIALS = pd.DataFrame([
    # material, unit, standard cost, lead time (days), order cost ($/PO), annual holding rate
    ("Float Glass", "lite", 14.50, 10, 450.0, 0.24),
    ("PVB Interlayer", "m2", 6.80, 21, 600.0, 0.24),
    ("Ceramic Ink", "kg", 38.00, 7, 250.0, 0.24),
    ("Mirror Bracket", "ea", 2.40, 14, 200.0, 0.24),
    ("Molding", "ea", 5.10, 12, 300.0, 0.24),
    ("Packaging", "ea", 1.20, 5, 150.0, 0.24),
], columns=["material", "unit", "std_cost", "lead_time_days", "order_cost", "holding_rate"])

BOM = pd.DataFrame([
    ("W-SED", "Float Glass", 2.0), ("W-SED", "PVB Interlayer", 1.5), ("W-SED", "Ceramic Ink", 0.05),
    ("W-SED", "Mirror Bracket", 1), ("W-SED", "Molding", 1), ("W-SED", "Packaging", 1),
    ("W-SUV", "Float Glass", 2.0), ("W-SUV", "PVB Interlayer", 1.8), ("W-SUV", "Ceramic Ink", 0.06),
    ("W-SUV", "Mirror Bracket", 1), ("W-SUV", "Molding", 1), ("W-SUV", "Packaging", 1),
    ("W-TRK", "Float Glass", 2.0), ("W-TRK", "PVB Interlayer", 2.0), ("W-TRK", "Ceramic Ink", 0.07),
    ("W-TRK", "Mirror Bracket", 1), ("W-TRK", "Molding", 1), ("W-TRK", "Packaging", 1),
    ("S-SED", "Float Glass", 1.0), ("S-SED", "Ceramic Ink", 0.02), ("S-SED", "Packaging", 1),
    ("B-SUV", "Float Glass", 1.0), ("B-SUV", "Ceramic Ink", 0.04), ("B-SUV", "Molding", 1),
    ("B-SUV", "Packaging", 1),
], columns=["item", "material", "qty_per"])

MACHINES = pd.DataFrame([
    # machine, description, age (years), mean mechanical downtime min/shift, ideal cycle (s/unit)
    ("FUR-1", "Tempering furnace 1 (2009)", 17, 48.0, 62.0),
    ("FUR-2", "Tempering furnace 2 (2021)", 5, 14.0, 58.0),
], columns=["machine", "description", "age_years", "mech_down_mean", "ideal_cycle_s"])

LABOR_RATE = {1: 24.50, 2: 26.00, 3: 28.50}       # $/hour incl. shift premium
STD_LABOR_RATE = 25.50
OVERHEAD_PER_FURNACE_HR = 310.0                    # $ fixed + variable overhead per furnace hour
PLANNED_MIN = 450                                   # 8 h shift minus breaks
DOWNTIME_REASONS = ["Mechanical", "Changeover", "Material shortage", "Quality hold", "Electrical"]
CUSTOMERS = {"ARG": ["ARG Distributor East", "ARG Distributor West", "ARG Distributor Central"],
             "OEM": ["OEM Assembly Plant North", "OEM Assembly Plant South"]}


def month_start(d):
    return d.replace(day=1)


def build(rng):
    days = pd.date_range(START, END, freq="D")
    mix = np.array([0.30, 0.22, 0.18, 0.18, 0.12])                     # product mix
    mix_s = pd.Series(mix, index=PRODUCTS.item)
    season = {m: 1 + 0.08 * np.sin((m - 3) / 12 * 2 * np.pi) for m in range(1, 13)}

    prod, downtime, sensors, labor, scans = [], [], [], [], []
    serial = 500000
    for d in days:
        if d.weekday() == 6:            # no production on Sundays
            continue
        for m in MACHINES.itertuples():
            for shift in (1, 2, 3):
                # ---- downtime events
                events = []
                pm_on = m.machine == "FUR-1" and d >= pd.Timestamp("2026-06-01")
                mech = rng.gamma(2.0, m.mech_down_mean * (0.65 if pm_on else 1.0) / 2.0)
                if d.month in (6, 7, 8) and d.year == 2026:
                    mech += rng.gamma(2.0, 3.0)           # heat wave: +6 min mean on both furnaces
                if rng.random() < 0.55:
                    events.append(("Mechanical", mech))
                events.append(("Changeover", rng.normal(18, 4)))
                if rng.random() < 0.08:
                    events.append(("Material shortage", rng.uniform(15, 60)))
                if rng.random() < 0.05:
                    events.append(("Quality hold", rng.uniform(10, 45)))
                if rng.random() < (0.06 if m.machine == "FUR-1" else 0.02):
                    events.append(("Electrical", rng.uniform(20, 90)))
                down = min(sum(max(0, e[1]) for e in events), PLANNED_MIN - 120)
                for reason, minutes in events:
                    downtime.append((d.date().isoformat(), m.machine, shift, reason, round(max(0, minutes), 1)))
                run_min = PLANNED_MIN - down
                # ---- performance (speed loss) and sensor
                perf = np.clip(rng.normal(0.90 if m.machine == "FUR-1" else 0.94, 0.03), 0.7, 0.99)
                total = int(run_min * 60 / m.ideal_cycle_s * perf * season[d.month])
                total = int(total / season[d.month] * min(1.0, season[d.month]))  # cap at capacity
                trial = m.machine == "FUR-2" and d.month in (9, 10) and d.year == 2026
                recipe = ("B" if rng.random() < 0.5 else "A") if trial else "A"
                temp_dev = abs(rng.normal(0, 3.5 if m.machine == "FUR-1" else 2.2))
                temp = 640 + temp_dev * rng.choice([-1, 1])
                sensors.append((d.date().isoformat(), m.machine, shift, round(temp, 2),
                                round(rng.normal(12.0 if recipe == "A" else 12.6, 0.25), 3), recipe))
                # ---- quality: scrap depends on temperature deviation and night shift
                p_trained = {1: 0.60, 2: 0.45, 3: 0.20}[shift] + (0.15 if m.machine == "FUR-2" else 0.0)
                trained = rng.random() < p_trained
                p_scrap = (0.012 + 0.0045 * temp_dev + (0.008 if shift == 3 else 0.0)
                           - (0.004 if recipe == "B" else 0.0) - (0.003 if trained else 0.0))
                scrap = rng.binomial(total, min(p_scrap, 0.2))
                good = total - scrap
                prod.append((d.date().isoformat(), m.machine, shift, PLANNED_MIN, round(down, 1),
                             round(run_min, 1), m.ideal_cycle_s, total, good, scrap))
                # ---- labor: 6 operators per furnace shift, overtime when downtime high
                ot = 1.5 if down > 120 else 0.0
                hours = 6 * 8 + ot * 6
                labor.append((d.date().isoformat(), m.machine, shift, round(hours, 1), LABOR_RATE[shift],
                              round(ot * 6, 1), int(trained)))
                # ---- barcode packing scans for good units (product chosen by mix)
                items = rng.choice(PRODUCTS.item, size=good, p=mix)
                for it in items:
                    serial += 1
                    scans.append((f"PL{serial}", it, d.date().isoformat(), m.machine, shift))

    prod = pd.DataFrame(prod, columns=["prod_date", "machine", "shift", "planned_min", "downtime_min",
                                       "run_min", "ideal_cycle_s", "total_count", "good_count", "scrap_count"])
    downtime = pd.DataFrame(downtime, columns=["event_date", "machine", "shift", "reason", "minutes"])
    sensors = pd.DataFrame(sensors, columns=["reading_date", "machine", "shift", "furnace_temp_c",
                                             "quench_pressure_bar", "recipe"])
    labor = pd.DataFrame(labor, columns=["work_date", "machine", "shift", "hours", "rate", "overtime_hours",
                                         "crew_spc_trained"])
    scans = pd.DataFrame(scans, columns=["barcode", "item", "pack_date", "machine", "shift"])

    # ---- shipments + invoices (ERP) from packed barcodes
    scans["ship_date"] = (pd.to_datetime(scans.pack_date)
                          + pd.to_timedelta(rng.integers(1, 6, len(scans)), unit="D")).dt.date.astype(str)
    scans = scans[pd.to_datetime(scans.ship_date) <= pd.Timestamp(END)]
    item_mkt = PRODUCTS.set_index("item").market
    scans["customer"] = [rng.choice(CUSTOMERS[item_mkt[i]]) for i in scans.item]
    price = PRODUCTS.set_index("item").price
    invoices = scans[["barcode", "item", "customer", "ship_date"]].copy()
    invoices["unit_price"] = invoices.item.map(price) * rng.normal(1.0, 0.01, len(invoices)).round(3)
    invoices["invoice_id"] = "INV-" + pd.to_datetime(invoices.ship_date).dt.strftime("%y%m%d") + "-" + \
        invoices.customer.str.split().str[-1].str[:4].str.upper()
    # injected reconciliation issues
    missing_inv = invoices.sample(37, random_state=1).index
    invoices = invoices.drop(missing_inv)                                # shipped but not invoiced
    ghost = invoices.sample(12, random_state=2).copy()
    ghost["barcode"] = [f"PX{900000 + i}" for i in range(len(ghost))]    # invoiced, no packing scan
    invoices = pd.concat([invoices, ghost], ignore_index=True)
    shipments = scans.drop(columns=["machine", "shift"])

    # ---- purchase orders (ERP): monthly buys sized to usage, price follows a market index
    usage = shipments.groupby([pd.to_datetime(shipments.pack_date).dt.to_period("M"), "item"]).size() \
        .rename("units").reset_index().merge(BOM, on="item")
    usage["qty"] = usage.units * usage.qty_per
    monthly_need = usage.groupby(["pack_date", "material"]).qty.sum().reset_index()
    pos = []
    for r in monthly_need.itertuples():
        mat = MATERIALS.set_index("material").loc[r.material]
        m_idx = (r.pack_date.month - 12) % 12          # 0 = Dec 2025 ... 11 = Nov 2026
        market = 1.0
        if r.material == "Float Glass":
            market = 1.0 + (0.11 if m_idx >= 5 else 0.0)      # +11% from May 2026
        if r.material == "PVB Interlayer":
            market = 1.0 + 0.004 * m_idx
        n_po = 4
        for k in range(n_po):
            qty = r.qty * 1.03 / n_po                           # 3% buy-ahead
            pos.append((f"PO-{len(pos) + 1:05d}", r.material, str(r.pack_date.start_time.date()
                        + timedelta(days=7 * k)), round(qty, 1),
                        round(mat.std_cost * market * rng.normal(1.0, 0.015), 3), "Spot"))
    pos = pd.DataFrame(pos, columns=["po_id", "material", "receipt_date", "qty", "unit_price", "contract_type"])

    # ---- actual material issued (usage) with a usage inefficiency: scrap consumes glass too
    issues = usage.groupby(["pack_date", "material"]).qty.sum().reset_index()
    scrap_m = prod.assign(month=pd.to_datetime(prod.prod_date).dt.to_period("M")).groupby("month").scrap_count.sum()
    issues["qty_issued"] = [q + (scrap_m[m] * 2.0 * 0.6 if mt == "Float Glass" else
                                 scrap_m[m] * 1.6 * 0.6 if mt == "PVB Interlayer" else 0)
                            for q, m, mt in zip(issues.qty, issues.pack_date, issues.material)]
    issues = issues.rename(columns={"pack_date": "month", "qty": "qty_standard"})
    issues["month"] = issues.month.astype(str)

    # ---- monthly budget (ERP / finance)
    # budget is set from standards: planned units x standard price / material / labor, overhead fixed
    std_mat = BOM.merge(MATERIALS, on="material").assign(c=lambda x: x.qty_per * x.std_cost) \
        .groupby("item").c.sum()
    w_price = float((PRODUCTS.set_index("item").price * mix_s).sum())
    w_mat = float((std_mat * mix_s).sum())
    w_lab = float((PRODUCTS.set_index("item").std_labor_hr * mix_s).sum())
    budget = []
    for mth in pd.period_range(START, END, freq="M"):
        units = 57000 * season[mth.month]
        budget += [(str(mth), "Units", round(units)), (str(mth), "Revenue", round(units * w_price, 2)),
                   (str(mth), "Material", round(units * w_mat, 2)),
                   (str(mth), "Labor", round(units * w_lab * STD_LABOR_RATE, 2)),
                   (str(mth), "Overhead", round(2 * 24 * 26 * OVERHEAD_PER_FURNACE_HR, 2))]
    budget = pd.DataFrame(budget, columns=["month", "account", "amount"])

    return dict(erp_items=PRODUCTS, erp_materials=MATERIALS, erp_bom=BOM, erp_purchase_orders=pos,
                erp_material_issues=issues, erp_labor=labor, erp_invoices=invoices, erp_budget=budget,
                mes_machines=MACHINES, mes_production=prod, mes_downtime=downtime,
                sensor_furnace=sensors, inv_shipments=shipments)


SYSTEM = {"erp": ["erp_items", "erp_materials", "erp_bom", "erp_purchase_orders", "erp_material_issues",
                   "erp_labor", "erp_invoices", "erp_budget"],
          "mes": ["mes_machines", "mes_production", "mes_downtime"],
          "sensors": ["sensor_furnace"], "barcode": ["inv_shipments"]}


def main():
    tables = build(np.random.default_rng(SEED))
    for system, names in SYSTEM.items():
        (LANDING / system).mkdir(parents=True, exist_ok=True)
        for n in names:
            pl.from_pandas(tables[n]).write_parquet(LANDING / system / f"{n}.parquet")
            print(f"{system:8s} {n:22s} {len(tables[n]):>9,} rows")
    print("Saved SIMULATED landing files to", LANDING)


if __name__ == "__main__":
    main()
