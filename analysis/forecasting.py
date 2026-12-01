"""Demand forecasting -> 13-week cash-flow forecast.

* Daily shipped units (barcode scans) per channel
* Models: seasonal-naive baseline, Holt-Winters (additive trend + weekly seasonality), SARIMA(1,0,1)(0,1,1,7)
* Rolling-origin backtest (6 origins x 14-day horizon), scored with MAPE and WAPE; best model per channel wins
* 90-day forecast with 80% prediction intervals, rolled to weekly units, revenue and a 13-week cash-flow
  forecast (receipts lagged by customer payment terms; material, labor and overhead outflows)
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis.common import q, save  # noqa: E402

warnings.filterwarnings("ignore")
H, ORIGINS = 14, 6


def daily_units() -> pd.DataFrame:
    df = q("""select ship_date, channel, count(*) as units, sum(unit_price) as revenue
              from marts.fct_sales where ship_date is not null group by 1, 2""")
    df["ship_date"] = pd.to_datetime(df["ship_date"])
    wide = df.pivot(index="ship_date", columns="channel", values="units")
    idx = pd.date_range(wide.index.min(), wide.index.max(), freq="D")
    return wide.reindex(idx).fillna(0.0).iloc[:-5]          # last 5 days still filling (ship lag cut-off)


def fit_predict(name: str, y: pd.Series, h: int):
    if name == "seasonal_naive":
        last = y.iloc[-7:].to_numpy()
        mean = np.tile(last, h // 7 + 1)[:h]
        resid = (y - y.shift(7)).dropna().std()
        return mean, mean - 1.28 * resid, mean + 1.28 * resid
    if name == "holt_winters":
        m = ExponentialSmoothing(y, trend="add", damped_trend=True, seasonal="add", seasonal_periods=7).fit()
        mean = m.forecast(h).to_numpy()
        s = np.std(m.resid) * np.sqrt(np.arange(1, h + 1) ** 0.5)
        return mean, mean - 1.28 * s, mean + 1.28 * s
    if name == "sarima":
        m = SARIMAX(y, order=(1, 0, 1), seasonal_order=(0, 1, 1, 7)).fit(disp=False)
        f = m.get_forecast(h)
        ci = f.conf_int(alpha=0.2).to_numpy()
        return f.predicted_mean.to_numpy(), ci[:, 0], ci[:, 1]
    raise ValueError(name)


MODELS = ["seasonal_naive", "holt_winters", "sarima"]


def backtest(series: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for ch in series.columns:
        y = series[ch]
        for k in range(ORIGINS, 0, -1):
            cut = len(y) - k * H
            train, test = y.iloc[:cut], y.iloc[cut:cut + H]
            for m in MODELS:
                f, _, _ = fit_predict(m, train, H)
                err = test.to_numpy() - f
                nz = test.to_numpy() > 0
                rows.append({"channel": ch, "model": m, "origin": str(train.index[-1].date()),
                             "mape": float(np.mean(np.abs(err[nz]) / test.to_numpy()[nz])),
                             "wape": float(np.abs(err).sum() / test.sum()), "bias": float(err.sum() / test.sum())})
    return pd.DataFrame(rows)


def cash_flow(fc: pd.DataFrame) -> pd.DataFrame:
    """13-week cash forecast from forecast units. Receipts arrive after payment terms; costs at standard."""
    price = q("""select channel, avg(unit_price) as price, avg(std_material_cost) as mat, avg(std_unit_cost) as cost
                 from marts.fct_sales where recon_status='Matched' and month >= '2026-09' group by 1""")
    terms = q("select channel, max(payment_terms_days) as days from marts.dim_customer group by 1")
    hist = q("""select ship_date, channel, sum(unit_price) as revenue from marts.fct_sales
                where recon_status = 'Matched' group by 1, 2""")
    hist["ship_date"] = pd.to_datetime(hist["ship_date"])
    labor_oh = q("""select sum(labor_cost) / count(distinct prod_date) as labor_day,
                           sum(run_min) / 60.0 * 310 / count(distinct prod_date) as oh_day
                    from marts.fct_production_shift where month >= '2026-09'""").iloc[0]
    start = fc.index.min()
    weeks = pd.date_range(start, periods=13, freq="7D")
    rows = []
    for w in weeks:
        wk = slice(w, w + pd.Timedelta(days=6))
        receipts, material = 0.0, 0.0
        for _, r in price.iterrows():
            lag = int(terms.set_index("channel").loc[r.channel, "days"])
            # cash received this week = revenue shipped `lag` days earlier (actuals first, forecast after)
            src = pd.date_range(w - pd.Timedelta(days=lag), periods=7, freq="D")
            act = hist[(hist.channel == r.channel) & hist.ship_date.isin(src)].revenue.sum()
            fut = fc.loc[fc.index.isin(src) & (fc.index > hist.ship_date.max()), r.channel].sum() * r.price
            receipts += act + fut
            material += fc.loc[wk, r.channel].sum() * r.mat        # buy material for the week's output (net 0)
        workdays = sum(1 for d in pd.date_range(w, periods=7) if d.weekday() != 6)
        rows.append({"week_start": w.date(), "receipts": receipts, "material_out": material,
                     "labor_out": labor_oh.labor_day * workdays, "overhead_out": labor_oh.oh_day * workdays})
    cf = pd.DataFrame(rows)
    cf["net_cash_flow"] = cf.receipts - cf.material_out - cf.labor_out - cf.overhead_out
    cf["cumulative"] = cf.net_cash_flow.cumsum()
    return cf


def main():
    series = daily_units()
    bt = backtest(series)
    score = bt.groupby(["channel", "model"])[["mape", "wape", "bias"]].mean().reset_index()
    best = score.loc[score.groupby("channel").wape.idxmin()].set_index("channel")

    fut_idx = pd.date_range(series.index.max() + pd.Timedelta(days=1), periods=90, freq="D")
    fc, rows = pd.DataFrame(index=fut_idx), []
    for ch in series.columns:
        mean, lo, hi = fit_predict(best.loc[ch, "model"], series[ch], 90)
        fc[ch] = np.clip(mean, 0, None)
        rows += [{"date": d.date(), "channel": ch, "forecast": m, "lo80": lo_, "hi80": hi_}
                 for d, m, lo_, hi_ in zip(fut_idx, mean, lo, hi, strict=True)]
    forecast = pd.DataFrame(rows)
    cf = cash_flow(fc)

    save("forecast_backtest", score)
    save("forecast_daily", forecast)
    save("cash_flow_13wk", cf)
    hist = series.reset_index().rename(columns={"index": "date"})
    save("demand_history", hist)
    for ch, r in best.iterrows():
        base = score[(score.channel == ch) & (score.model == "seasonal_naive")].wape.iloc[0]
        print(f"{ch}: best={r.model:14s} WAPE {r.wape:.1%} MAPE {r.mape:.1%} bias {r.bias:+.1%} "
              f"(seasonal-naive WAPE {base:.1%})")
    print(f"13-week cash: receipts ${cf.receipts.sum():,.0f}  outflows "
          f"${(cf.material_out+cf.labor_out+cf.overhead_out).sum():,.0f}  net ${cf.net_cash_flow.sum():,.0f}  "
          f"min weekly ${cf.net_cash_flow.min():,.0f}")


if __name__ == "__main__":
    main()
