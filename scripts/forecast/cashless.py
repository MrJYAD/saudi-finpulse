"""Cashless simulator inputs (task 7) -> cashless_scenarios.parquet.

Card share = card spending / (card spending + ATM cash withdrawals), on 12-month rolling sums
(removes Ramadan/Eid/seasonal noise). Three bases:
  value_pos      POS value / (POS value + ATM withdrawal value)                 [1996-07+]
  value_pos_ecom (POS + mada e-commerce value) / (... + ATM withdrawal value)   [2019-01+]
  count_pos      POS transactions / (POS tx + ATM cash-withdrawal tx)           [2018-01+]
ATM withdrawals are a proxy for cash use, not a measure of it (cash can be withdrawn at
branches, used for transfers, or hoarded), so these are proxy shares, not SAMA's official
e-payment indicator.

Projection = a logit-linear trend fitted on 2022-01..last (post-COVID, after the 2020-21 jump)
with three explicit scenarios to 2030-12. These are SCENARIOS, not forecasts.
  trend         logit slope stays at the fitted post-COVID slope
  slowdown      slope halves (saturation: the easy cash-to-card switches are done)
  acceleration  slope x1.5 (e.g. faster merchant acceptance / mobile wallets)
The 'trend' scenario also carries a 95% band from the HAC standard error of the slope
(parameter uncertainty only; it ignores model uncertainty).
A7v2 review: logic kept (mada e-commerce is a separate block of bulletin table 30c, not part of
the POS total, so value_pos_ecom does not double count; units match). The slope SE now uses the
HAC small-sample correction and a t reference; with ~58 overlapping 12-month sums even HAC(12) is
optimistic, so read the band as a lower bound on uncertainty.
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

import common as C

FIT_START = pd.Timestamp("2022-01-01")
END = pd.Timestamp("2030-12-01")
SCEN = {"trend": 1.0, "slowdown": 0.5, "acceleration": 1.5}
CASH_CNT = ["sama_bull_30a__no_of_transactions_banks_cash_withdrawals__count_k__m",
            "sama_bull_30a__no_of_transactions_mada_cash_withdrawals__count_k__m"]


def shares():
    pos, atm = C.get(C.NATIONAL_M), C.get(C.ATM_M)
    ecom = C.get(C.ECOM_M)
    posn = C.get(C.NATIONAL_M_CNT)
    atmn = C.get(CASH_CNT[0]) + C.get(CASH_CNT[1])
    r = lambda s: s.asfreq("MS").rolling(12, min_periods=12).sum()  # noqa: E731
    out = {
        "value_pos": (r(pos) / (r(pos) + r(atm)), f"{C.NATIONAL_M} / ({C.NATIONAL_M} + {C.ATM_M})"),
        "value_pos_ecom": ((r(pos) + r(ecom)) / (r(pos) + r(ecom) + r(atm)),
                           f"({C.NATIONAL_M} + {C.ECOM_M}) / (... + {C.ATM_M})"),
        "count_pos": (r(posn) / (r(posn) + r(atmn)), f"{C.NATIONAL_M_CNT} / ({C.NATIONAL_M_CNT} + {' + '.join(CASH_CNT)})"),
    }
    return {k: (v[0].dropna(), v[1]) for k, v in out.items()}


def main():
    rows = []
    for basis, (s, ids) in shares().items():
        s = s[s.index >= pd.Timestamp("2016-01-01")]
        fit = s[s.index >= FIT_START]
        lg = np.log(fit / (1 - fit))
        t = np.arange(len(fit)) / 12.0
        # 12-month rolling sums are heavily autocorrelated -> HAC with 12 lags
        m = sm.OLS(lg.values, sm.add_constant(t)).fit(cov_type="HAC", cov_kwds={"maxlags": 12, "use_correction": True},
                                                       use_t=True)
        a, b = m.params
        se_b = m.bse[1]
        tq = float(stats.t.ppf(0.975, m.df_resid))
        last = fit.index.max()
        lg_last = float(lg.iloc[-1])  # anchor at the last observed value, not the fitted line
        fut = pd.date_range(last + pd.DateOffset(months=1), END, freq="MS")
        yrs = np.arange(1, len(fut) + 1) / 12.0
        for dt, v in s.items():
            rows.append(dict(basis=basis, period_start=dt, scenario="observed", share=v, share_lo=np.nan,
                             share_hi=np.nan, is_projection=False))
        for sc, mult in SCEN.items():
            lgp = lg_last + mult * b * yrs
            lo = hi = np.full(len(fut), np.nan)
            if sc == "trend":
                lo = 1 / (1 + np.exp(-(lg_last + (b - tq * se_b) * yrs)))
                hi = 1 / (1 + np.exp(-(lg_last + (b + tq * se_b) * yrs)))
            for i, dt in enumerate(fut):
                rows.append(dict(basis=basis, period_start=dt, scenario=sc, share=1 / (1 + np.exp(-lgp[i])),
                                 share_lo=lo[i], share_hi=hi[i], is_projection=True))
        for r in rows:
            if r["basis"] == basis:
                r.update(logit_slope_per_year=b, logit_slope_se=se_b, fit_window=f"{FIT_START:%Y-%m}..{last:%Y-%m}",
                         series_ids=ids)
    df = pd.DataFrame(rows)
    df["assumption"] = df.scenario.map({
        "observed": "12-month rolling share, observed",
        "trend": "logit share keeps its 2022+ fitted slope (95% band = slope +/- t(0.975) x HAC se, small-sample corrected)",
        "slowdown": "logit slope halves from the last observed month (saturation)",
        "acceleration": "logit slope x1.5 from the last observed month",
    })
    df["note"] = "scenario, not a forecast; ATM withdrawals are a cash proxy; not SAMA's official e-payment share"
    df["period_start"] = df.period_start.astype("datetime64[ms]")
    df.to_parquet(C.OUT / "cashless_scenarios.parquet", index=False)
    return df


if __name__ == "__main__":
    d = main()
    pd.set_option("display.width", 200)
    x = d[d.period_start.dt.month == 12]
    print(x.pivot_table(index=["basis", "period_start"], columns="scenario", values="share").round(3).tail(30))
    print(d.groupby("basis")[["logit_slope_per_year", "logit_slope_se"]].first())
