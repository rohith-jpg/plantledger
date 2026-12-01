"""Unit tests for the statistical and finance methods on small synthetic inputs with known answers."""
import numpy as np
import pandas as pd
import pytest

from analysis import experiments, finance


def test_npv_irr_known_values():
    cfs = [-1000, 500, 500, 500]
    assert finance.npv(0.10, cfs) == pytest.approx(243.426, abs=1e-3)
    assert finance.irr(cfs) == pytest.approx(0.2338, abs=1e-4)


def test_smd_zero_for_identical_groups():
    x = pd.Series([1.0, 2.0, 3.0, 4.0])
    assert experiments.smd(x, x) == 0


def test_psm_recovers_effect_under_confounding():
    rng = np.random.default_rng(0)
    n = 4000
    shift = rng.choice([1, 2, 3], n)
    machine = np.where(rng.random(n) < 0.5, "FUR-1", "FUR-2")
    p = {1: 0.6, 2: 0.45, 3: 0.2}
    trained = rng.random(n) < np.vectorize(p.get)(shift) + (machine == "FUR-2") * 0.15
    temp = 640 + rng.normal(0, 3, n)
    scrap = 0.02 + 0.008 * (shift == 3) - 0.004 * (machine == "FUR-2") - 0.003 * trained + rng.normal(0, 0.004, n)
    df = pd.DataFrame({"shift": shift, "machine": machine, "crew_spc_trained": trained.astype(int),
                       "temp_dev": np.abs(temp - 640), "furnace_temp_c": temp, "recipe": "A", "scrap_rate": scrap})
    res, bal = experiments.psm(df, n_boot=50)
    assert abs(res["naive_diff"] - (-0.003)) > abs(res["psm_att"] - (-0.003))      # matching reduces bias
    assert res["psm_att"] == pytest.approx(-0.003, abs=0.0008)
    assert bal.smd_after.abs().max() < 0.1


def test_lp_respects_capacity(warehouse):
    lp, s = finance.production_mix()
    assert s["furnace_min_used_pct"] <= 1 + 1e-9 and s["labor_hr_used_pct"] <= 1 + 1e-9
    assert (lp.optimal_units <= lp.demand_cap + 1e-6).all()


def test_fifo_conserves_quantity(warehouse):
    df, s = finance.fifo_float_glass()
    po = finance.q("select sum(qty) from marts.fct_purchases where material='Float Glass'").iloc[0, 0]
    assert df.issued_qty.sum() + df.ending_qty.iloc[-1] == pytest.approx(po + df.stockout_qty.sum(), rel=1e-9)


def test_did_estimator_unbiased(warehouse):
    v = experiments.did_validation(experiments.shifts(), reps=200)
    assert abs(v["did_bias"]) < 0.5 < abs(v["naive_bias"])
    assert 0.90 <= v["did_ci95_coverage"] <= 0.99
