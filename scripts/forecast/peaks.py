"""Peak-load weeks (task 5) -> peak_weeks.parquet, consumed by module R3 (A7; revised by A7v2).

Uses the national weekly elasticity regression (elasticity.py main spec: spline trend + annual
Fourier + calendar terms, HAC). For every Sun-Sat week of the calendar (2015-2027) the *expected*
calendar uplift vs a no-event baseline week of the same season/trend is

    expected_uplift = exp(sum_j beta_j * x_j(week)) - 1   (j = Hijri, payday, back-to-school,
                                                            observed ND/FD, K-12 breaks)

with a delta-method 95% CI (t quantile) from the HAC covariance. Because the calendar is
deterministic this is known in advance for future weeks. Where POS data exist we also report the
observed uplift (actual / model baseline - 1). peak_type = largest positive calendar component.
v2: K-12 school-break and observed National/Founding Day components; HAC as in elasticity.py.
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
import elasticity as EL

COMPONENTS = {  # regressor -> peak label
    "last10_days": "ramadan_last10", "ram_main_days": "ramadan", "pre_adha_days": "pre_eid_adha",
    "eid_fitr_days": "eid_fitr_holiday", "eid_adha_days": "eid_adha_holiday", "post_eid_days": "post_eid_fitr",
    "has_payday": "salary_week", "post_payday_week": "post_salary_week", "school_days": "back_to_school",
    "natday_obs": "national_day", "founding_obs": "founding_day",
    "school_break_days": "school_break", "summer_break_days": "summer_break",
}
PEAK_MIN_UPLIFT = 0.10  # a week is a 'peak' if expected uplift >= 10% and the CI excludes 0


def fit_national():
    cal = C.cal_weekly_features()
    y = C.weekly_total()
    y = y[y.index >= C.WEEKLY_TRAIN_START]
    X = EL.weekly_design(y.index, cal, step=False)
    ok = X.notna().all(axis=1)
    X = X[ok].loc[:, X[ok].std() > 0]
    n = int(ok.sum())
    mod = sm.OLS(np.log(y[ok]), sm.add_constant(X, has_constant="add")).fit(
        cov_type="HAC", cov_kwds={"maxlags": EL.nw_maxlags(n), "use_correction": True}, use_t=True)
    return mod, cal, y


def main():
    mod, cal, y = fit_national()
    comp = [c for c in COMPONENTS if c in mod.params]
    beta, V = mod.params[comp].values, mod.cov_params().loc[comp, comp].values
    tcrit = float(stats.t.ppf(0.975, mod.df_resid))

    W = cal[comp].astype(float)
    contrib = W.values * beta
    total = contrib.sum(axis=1)
    se = np.sqrt(np.einsum("ij,jk,ik->i", W.values, V, W.values))
    out = pd.DataFrame(index=cal.index)
    out["week_end"] = out.index + pd.Timedelta(days=6)
    out["expected_uplift"] = np.exp(total) - 1
    out["expected_uplift_ci_lo"] = np.exp(total - tcrit * se) - 1
    out["expected_uplift_ci_hi"] = np.exp(total + tcrit * se) - 1
    cdf = pd.DataFrame(contrib, index=cal.index, columns=[COMPONENTS[c] for c in comp])
    pos = cdf.clip(lower=0)
    dom = pos.idxmax(axis=1).where(pos.max(axis=1) > 0.02, "none")
    out["is_peak"] = (out.expected_uplift >= PEAK_MIN_UPLIFT) & (out.expected_uplift_ci_lo > 0)
    out["is_trough"] = (out.expected_uplift <= -PEAK_MIN_UPLIFT) & (out.expected_uplift_ci_hi < 0)
    out["peak_type"] = np.where(out.is_peak, dom, np.where(out.is_trough, "trough_" + cdf.idxmin(axis=1), "none"))
    out["components"] = [
        ";".join(f"{k}:{100 * (np.exp(v) - 1):+.1f}%" for k, v in row.items() if abs(v) > 0.005)
        for _, row in cdf.iterrows()]
    # observed uplift where data exist: actual vs model baseline (fitted minus calendar part)
    fitted = mod.fittedvalues
    cal_part = pd.Series(total, index=cal.index).reindex(fitted.index)
    base = np.exp(fitted - cal_part)
    obs = (y.reindex(fitted.index) / base - 1)
    out["observed_uplift"] = obs.reindex(out.index)
    wt = C.weekly_total()
    out["pos_value_sar_mn"] = wt.reindex(out.index)
    out["is_future"] = out.index > wt.index.max()
    out["is_preliminary"] = out.index.isin(C.weekly_preliminary_weeks())
    # calendar inputs that are projections: 2027 Hijri dates (Umm al-Qura) / official holidays, and the
    # projected 2027/28 school calendar
    d = C.cal_daily()
    ws = d.date - pd.to_timedelta((d.date.dt.dayofweek + 1) % 7, unit="D")
    proj = (d.school_calendar_projected | d.official_holiday_projected | (d.date.dt.year >= 2027)).groupby(ws).max()
    out["calendar_projected"] = proj.reindex(out.index).fillna(False).astype(bool).values
    out["week_def"] = "sun"
    out.index.name = "week_start"
    out = out.reset_index()
    out["week_start"] = out.week_start.astype("datetime64[ms]")
    out["week_end"] = out.week_end.astype("datetime64[ms]")
    out.to_parquet(C.OUT / "peak_weeks.parquet", index=False)
    return out, mod


if __name__ == "__main__":
    o, _ = main()
    print(o.peak_type.value_counts())
    print(o[o.is_peak & (o.week_start >= "2026-01-01")][["week_start", "peak_type", "expected_uplift", "observed_uplift"]].round(3).head(30))
