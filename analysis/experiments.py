"""Experimentation and causal inference.

1. A/B test  - quench recipe B vs A on FUR-2 (randomised by shift, Sep-Oct 2026):
               pre-registered power analysis, Welch t-test, two-proportion z-test, ANCOVA variance reduction.
2. Difference-in-Differences - FUR-1 preventive-maintenance program (from Jun 2026) vs FUR-2 control:
               naive before/after vs DiD regression with cluster-robust SEs, parallel-trends check, event study.
3. Propensity Score Matching - effect of SPC-trained crews on scrap (observational, confounded by shift
               and machine): naive diff vs 1:1 nearest-neighbour matching with caliper, covariate balance (SMD),
               bootstrap CI.

All data are SIMULATED with known true effects (see src/simulate.TRUE_EFFECTS) so each method can be
checked against the truth.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import NearestNeighbors
from statsmodels.stats.power import TTestIndPower
from statsmodels.stats.proportion import proportions_ztest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis.common import q, save  # noqa: E402
from src.simulate import TRUE_EFFECTS  # noqa: E402


def shifts() -> pd.DataFrame:
    df = q("select * from marts.fct_production_shift")
    df["prod_date"] = pd.to_datetime(df["prod_date"])
    df["temp_dev"] = (df["furnace_temp_c"] - 640).abs()
    df["crew_spc_trained"] = df["crew_spc_trained"].astype(int)
    return df


# ----------------------------------------------------------------------------- 1. A/B test
def ab_test(df: pd.DataFrame, alpha: float = 0.05) -> dict:
    pre = df[(df.machine == "FUR-2") & (df.prod_date < "2026-09-01")]
    trial = df[(df.machine == "FUR-2") & (df.prod_date >= "2026-09-01") & (df.prod_date < "2026-11-01")]
    a, b = trial[trial.recipe == "A"], trial[trial.recipe == "B"]

    # pre-registration: what sample do we need to detect a 0.4-point drop with 80% power?
    sd = pre.scrap_rate.std()
    mde = 0.004
    d = mde / sd
    power = TTestIndPower()
    n_needed = power.solve_power(effect_size=d, alpha=alpha, power=0.8, alternative="two-sided")
    achieved = power.solve_power(effect_size=d, nobs1=len(a), ratio=len(b) / len(a), alpha=alpha)

    t = stats.ttest_ind(b.scrap_rate, a.scrap_rate, equal_var=False)
    z, pz = proportions_ztest([b.scrap_count.sum(), a.scrap_count.sum()], [b.total_count.sum(), a.total_count.sum()])
    diff = b.scrap_rate.mean() - a.scrap_rate.mean()
    se = np.sqrt(b.scrap_rate.var() / len(b) + a.scrap_rate.var() / len(a))
    tcrit = stats.t.ppf(1 - alpha / 2, len(a) + len(b) - 2)

    # ANCOVA: adjusting for furnace temperature deviation shrinks the standard error
    trial = trial.assign(treat=(trial.recipe == "B").astype(int))
    unadj = smf.ols("scrap_rate ~ treat", trial).fit(cov_type="HC1")
    adj = smf.ols("scrap_rate ~ treat + temp_dev + C(shift)", trial).fit(cov_type="HC1")

    # quality guard-rail: recipe B must not hurt throughput
    perf = stats.ttest_ind(b.performance, a.performance, equal_var=False)
    return {
        "design": "FUR-2 shifts Sep-Oct 2026 randomised 50/50 to recipe A (control) or B (treatment)",
        "baseline_scrap_rate": pre.scrap_rate.mean(), "baseline_sd": sd,
        "mde_abs": mde, "cohens_d": d, "n_per_arm_needed_80pct_power": int(np.ceil(n_needed)),
        "n_a": len(a), "n_b": len(b), "achieved_power": achieved,
        "scrap_rate_a": a.scrap_rate.mean(), "scrap_rate_b": b.scrap_rate.mean(),
        "diff_b_minus_a": diff, "ci95": [diff - tcrit * se, diff + tcrit * se],
        "welch_t": t.statistic, "welch_p": t.pvalue,
        "two_prop_z": z, "two_prop_p": pz,
        "ancova_effect": adj.params["treat"], "ancova_se": adj.bse["treat"],
        "unadjusted_se": unadj.bse["treat"],
        "variance_reduction_pct": 1 - (adj.bse["treat"] / unadj.bse["treat"]) ** 2,
        "guardrail_performance_p": perf.pvalue,
        "true_effect": TRUE_EFFECTS["recipe_b_scrap_rate"],
        "decision": "ship recipe B" if (t.pvalue < alpha and diff < 0 and perf.pvalue > alpha) else "do not ship",
    }


# ----------------------------------------------------------------------------- 2. DiD
def did(df: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    down = q("select event_date, machine, shift, downtime_min from marts.fct_downtime where reason = 'Mechanical'")
    down["event_date"] = pd.to_datetime(down["event_date"])
    mech = down.groupby(["event_date", "machine", "shift"]).downtime_min.sum().rename("mech_min")
    p = df.set_index(["prod_date", "machine", "shift"]).join(mech.rename_axis(["prod_date", "machine", "shift"]))
    p = p.reset_index().fillna({"mech_min": 0.0})
    p["treated"] = (p.machine == "FUR-1").astype(int)
    p["post"] = (p.prod_date >= "2026-06-01").astype(int)
    p["week"] = p.prod_date.dt.strftime("%G-%V")
    p["month"] = p.prod_date.dt.strftime("%Y-%m")

    t = p[p.treated == 1]
    naive = t[t.post == 1].mech_min.mean() - t[t.post == 0].mech_min.mean()

    m = smf.ols("mech_min ~ treated * post", p).fit(cov_type="cluster", cov_kwds={"groups": p["week"]})
    est, se = m.params["treated:post"], m.bse["treated:post"]

    # parallel trends: in the pre-period, does the FUR-1 minus FUR-2 gap trend over time?
    pre = p[p.post == 0].copy()
    pre["t"] = (pre.prod_date - pre.prod_date.min()).dt.days / 30.0
    pt = smf.ols("mech_min ~ treated * t", pre).fit(cov_type="cluster", cov_kwds={"groups": pre["week"]})

    # event study: monthly treated-vs-control gap relative to May 2026 (the last pre month)
    months = sorted(p.month.unique())
    ref = "2026-05"
    for mo in months:
        if mo != ref:
            p[f"m_{mo.replace('-', '_')}"] = ((p.month == mo) & (p.treated == 1)).astype(int)
    terms = " + ".join(c for c in p.columns if c.startswith("m_"))
    es = smf.ols(f"mech_min ~ treated + C(month) + {terms}", p).fit(cov_type="cluster",
                                                                     cov_kwds={"groups": p["week"]})
    event = pd.DataFrame([{"month": mo, "effect": 0.0 if mo == ref else es.params[f"m_{mo.replace('-', '_')}"],
                           "se": 0.0 if mo == ref else es.bse[f"m_{mo.replace('-', '_')}"]} for mo in months])
    event["post"] = event.month >= "2026-06"

    return {
        "design": "FUR-1 (treated) gets a PM program from 2026-06-01; FUR-2 is the control. Outcome = mechanical "
                  "downtime minutes per shift. A Jun-Aug heat wave raises downtime on both furnaces.",
        "naive_before_after": naive,
        "did_estimate": est, "did_se_cluster_week": se,
        "did_ci95": [est - 1.96 * se, est + 1.96 * se], "did_p": m.pvalues["treated:post"],
        "parallel_trends_slope_diff_per_month": pt.params["treated:t"],
        "parallel_trends_p": pt.pvalues["treated:t"],
        "true_effect": TRUE_EFFECTS["pm_program_min_per_shift"],
        "n_shifts": len(p),
    }, event


def did_validation(df: pd.DataFrame, reps: int = 500, seed: int = 2026) -> dict:
    """Monte Carlo check of the estimators: re-simulate the mechanical-downtime process (same parameters as
    src/simulate.py) `reps` times on the real calendar and record naive and DiD estimates."""
    rng = np.random.default_rng(seed)
    cal = df[["prod_date", "machine"]].copy()
    treated = (cal.machine == "FUR-1").to_numpy()
    post = (cal.prod_date >= "2026-06-01").to_numpy()
    heat = cal.prod_date.dt.month.isin([6, 7, 8]).to_numpy() & (cal.prod_date.dt.year == 2026).to_numpy()
    base = np.where(treated, 48.0, 14.0) * np.where(treated & post, 0.65, 1.0)
    naive, est, cover = [], [], 0
    true = TRUE_EFFECTS["pm_program_min_per_shift"]
    for _ in range(reps):
        mech = rng.gamma(2.0, base / 2.0) + np.where(heat, rng.gamma(2.0, 3.0, len(base)), 0.0)
        y = mech * (rng.random(len(base)) < 0.55)
        cells = {(t, s): y[(treated == t) & (post == s)] for t in (0, 1) for s in (0, 1)}
        n = cells[1, 1].mean() - cells[1, 0].mean()
        e = n - (cells[0, 1].mean() - cells[0, 0].mean())
        se = np.sqrt(sum(c.var(ddof=1) / len(c) for c in cells.values()))
        naive.append(n)
        est.append(e)
        cover += abs(e - true) <= 1.96 * se
    return {"replications": reps, "true_effect": true,
            "naive_mean": float(np.mean(naive)), "naive_bias": float(np.mean(naive) - true),
            "did_mean": float(np.mean(est)), "did_bias": float(np.mean(est) - true),
            "did_sd": float(np.std(est)), "did_ci95_coverage": cover / reps}


# ----------------------------------------------------------------------------- 3. PSM
def smd(x_t, x_c):
    den = np.sqrt((x_t.var() + x_c.var()) / 2)
    return 0.0 if den == 0 or np.isnan(den) else (x_t.mean() - x_c.mean()) / den


def psm(df: pd.DataFrame, caliper_sd: float = 0.2, n_boot: int = 300, seed: int = 11) -> tuple[dict, pd.DataFrame]:
    d = df.copy()
    X = pd.DataFrame({"shift_2": (d["shift"] == 2).astype(int), "shift_3": (d["shift"] == 3).astype(int),
                      "fur2": (d.machine == "FUR-2").astype(int), "temp_dev": d.temp_dev,
                      "recipe_b": (d.recipe == "B").astype(int)})
    y, w = d.scrap_rate.to_numpy(), d.crew_spc_trained.to_numpy()

    lr = LogisticRegression(max_iter=1000).fit(X, w)
    ps = lr.predict_proba(X)[:, 1]
    logit = np.log(ps / (1 - ps))
    cal = caliper_sd * logit.std()

    def match(idx_t, idx_c):
        nn = NearestNeighbors(n_neighbors=1).fit(logit[idx_c].reshape(-1, 1))
        dist, j = nn.kneighbors(logit[idx_t].reshape(-1, 1))
        keep = dist[:, 0] <= cal
        return idx_t[keep], idx_c[j[keep, 0]]          # with replacement

    it, ic = np.where(w == 1)[0], np.where(w == 0)[0]
    mt, mc = match(it, ic)
    att = (y[mt] - y[mc]).mean()

    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        bt, bc = rng.choice(it, len(it)), rng.choice(ic, len(ic))
        a, b = match(bt, bc)
        boots.append((y[a] - y[b]).mean())

    balance = pd.DataFrame([{"covariate": c, "smd_before": smd(X[c][w == 1], X[c][w == 0]),
                             "smd_after": smd(X[c].iloc[mt], X[c].iloc[mc])} for c in X.columns])
    reg = smf.ols("scrap_rate ~ crew_spc_trained + C(shift) + machine + temp_dev + recipe", d).fit(cov_type="HC1")
    return {
        "design": "Observational: SPC-trained crews are more common on day shifts and FUR-2, which also have lower "
                  "scrap. Estimand = ATT on shift scrap rate.",
        "n_treated": int(w.sum()), "n_control": int((1 - w).sum()), "n_matched_treated": int(len(mt)),
        "naive_diff": y[w == 1].mean() - y[w == 0].mean(),
        "psm_att": att, "psm_ci95_bootstrap": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))],
        "regression_adjusted": reg.params["crew_spc_trained"],
        "max_abs_smd_before": float(balance.smd_before.abs().max()),
        "max_abs_smd_after": float(balance.smd_after.abs().max()),
        "true_effect": TRUE_EFFECTS["spc_training_scrap_rate"],
    }, balance


def main():
    df = shifts()
    ab = ab_test(df)
    d, event = did(df)
    d["estimator_validation"] = did_validation(df)
    p, balance = psm(df)
    save("experiments", {"ab_test": ab, "difference_in_differences": d, "propensity_score_matching": p})
    save("did_event_study", event)
    save("psm_balance", balance)
    print(f"A/B   diff {ab['diff_b_minus_a']*100:+.2f} pts (p={ab['welch_p']:.4f}, power {ab['achieved_power']:.0%}, "
          f"needed {ab['n_per_arm_needed_80pct_power']}/arm, have {ab['n_a']}/{ab['n_b']}) "
          f"ANCOVA var reduction {ab['variance_reduction_pct']:.0%}  -> {ab['decision']}  "
          f"[true {ab['true_effect']*100:+.2f}]")
    print(f"DiD   naive {d['naive_before_after']:+.2f} min  DiD {d['did_estimate']:+.2f} "
          f"[{d['did_ci95'][0]:+.2f},{d['did_ci95'][1]:+.2f}]  pre-trend p={d['parallel_trends_p']:.2f} "
          f"[true {d['true_effect']:+.2f}]")
    v = d["estimator_validation"]
    print(f"      Monte Carlo x{v['replications']}: naive bias {v['naive_bias']:+.2f}, DiD bias {v['did_bias']:+.2f}, "
          f"DiD CI coverage {v['did_ci95_coverage']:.0%}")
    print(f"PSM   naive {p['naive_diff']*100:+.3f} pts  ATT {p['psm_att']*100:+.3f} "
          f"[{p['psm_ci95_bootstrap'][0]*100:+.3f},{p['psm_ci95_bootstrap'][1]*100:+.3f}]  "
          f"SMD {p['max_abs_smd_before']:.2f}->{p['max_abs_smd_after']:.3f}  [true {p['true_effect']*100:+.2f}]")


if __name__ == "__main__":
    main()
