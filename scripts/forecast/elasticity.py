"""Calendar elasticity by sector and city (task 4; A7, revised by A7v2).

Log-linear regressions with HAC (Newey-West, Bartlett) standard errors:

  monthly:  log(value_t / days_t) = spline trend + Gregorian month FE + weekend share
            + sum_e beta_e * share_e(t)  [share of the month's days in Hijri/payday/school window e]
            + observed National/Founding Day share + COVID pulse dummies (2020-03..06)
            + flagged-outlier dummies (Hotels 2019-02) + scheme-break step (2024-01, sector/city)
  weekly:   log(value_w) = spline trend + annual Fourier (K=6) + sum_e beta_e * days_e(w)/7
            + payday-week / post-payday-week dummies + back-to-school days + observed National /
            Founding Day days + K-12 break days (non-summer, summer) + scheme-break step (2025-06-29)

With event features expressed as a share of days, exp(beta)-1 ~ the PER-DAY uplift of an event
day vs an ordinary day of the same season and trend. Day categories are mutually exclusive
(Eid > last-10 > rest of Ramadan; Eid and observed ND/FD days are not counted as school-break days).
Benjamini-Hochberg q-values across all tests of the main specification.

v2 (A7v2): series_v2 inputs (canonical weekly rows; seam-year sector splice; harmonised
Restaurants incl. bakeries); HAC lag by the Newey-West rule floor(4(n/100)^(2/9)) (A7: fixed 3/4)
with the small-sample correction and t reference (A7: none, z) ; school-break and observed ND/FD
regressors; a second specification adds the official gov-only and bank Eid days beyond the
generic window -> elasticity_official_windows.parquet (kept separate from the main contract).
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from sklearn.preprocessing import SplineTransformer
from statsmodels.stats.multitest import multipletests

import common as C

EFFECTS_M = {"ram_main_share": "ramadan_days_1_19", "last10_share": "ramadan_last10", "eid_fitr_share": "eid_fitr",
             "post_eid_share": "post_eid_shawwal_5_14", "pre_adha_share": "pre_adha_dhulhijjah_1_8",
             "eid_adha_share": "eid_adha", "post_payday_share": "post_payday_days",
             "school_break_share": "school_break_non_summer", "summer_break_share": "school_summer_break"}
EFFECTS_W = {"ram_main_days": "ramadan_days_1_19", "last10_days": "ramadan_last10", "eid_fitr_days": "eid_fitr",
             "post_eid_days": "post_eid_shawwal_5_14", "pre_adha_days": "pre_adha_dhulhijjah_1_8",
             "eid_adha_days": "eid_adha", "has_payday": "payday_week", "post_payday_week": "week_after_payday",
             "school_break_days": "school_break_non_summer", "summer_break_days": "school_summer_break",
             "natday_obs": "national_day_observed", "founding_obs": "founding_day_observed"}
OFFICIAL_M = {"gov_only_extra_share": "eid_gov_only_extra_days", "bank_extra_share": "eid_bank_extra_days"}
OFFICIAL_W = {"gov_only_extra_days": "eid_gov_only_extra_days", "bank_extra_days": "eid_bank_extra_days"}
WHOLE_WEEK = ("has_payday", "post_payday_week")

W_SECTORS = {name: (sp["w12"], sp["w3w"]) for name, sp in C.SECTORS.items()}
W_SECTORS["Gas Stations"] = ("gas_stations", ["gas_stations"])
W_CITIES = ["Riyadh", "Jeddah", "Dammam", "Makkah", "Al-Madinah", "Al-Khubar", "Buraidah", "Tabuk", "Hail", "Abha"]
W3_START = pd.Timestamp("2025-06-29")


def nw_maxlags(n: int) -> int:
    return int(np.floor(4 * (n / 100) ** (2 / 9)))


def _spline(n, n_knots):
    t = np.arange(n).reshape(-1, 1)
    return SplineTransformer(n_knots=n_knots, degree=3, include_bias=False).fit_transform(t)


def _fit(y, X, effects, weekly):
    ok = y.notna() & X.notna().all(axis=1)
    X = X[ok].loc[:, X[ok].std() > 0]
    n = int(ok.sum())
    L = nw_maxlags(n)
    mod = sm.OLS(y[ok], sm.add_constant(X, has_constant="add")).fit(
        cov_type="HAC", cov_kwds={"maxlags": L, "use_correction": True}, use_t=True)
    rows = []
    tcrit = float(stats.t.ppf(0.975, mod.df_resid))
    for col, eff in effects.items():
        if col not in mod.params:
            continue
        b, se = mod.params[col], mod.bse[col]
        # weekly day counts -> per-day uplift: log(1 + u * x / 7) ~ (u/7) x  =>  per-day log effect = 7 b;
        # payday-week dummies are whole-week effects (scale 1); monthly shares are already per day
        scale = 7.0 if (weekly and col not in WHOLE_WEEK) else 1.0
        b7, se7 = b * scale, se * scale
        rows.append(dict(effect=eff, coef=b7, se=se7, ci_lo=b7 - tcrit * se7, ci_hi=b7 + tcrit * se7,
                         p_value=mod.pvalues[col], n_event_periods=int((X[col] != 0).sum())))
    return pd.DataFrame(rows), mod, n, L


def monthly_panel():
    t = {"national:Total": (C.national_monthly(), {"hist_id": C.NATIONAL_M, "w3_id": C.NATIONAL_M_EXT})}
    for s in C.SECTORS:
        t["sector:" + s] = C.sector_monthly(s)
    for c in C.CITIES:
        t["city:" + c] = C.city_monthly(c)
    return t


def monthly_design(y: pd.Series, f: pd.DataFrame, key: str, official: bool = False) -> pd.DataFrame:
    X = pd.DataFrame(index=y.index)
    sp = _spline(len(y), 8)
    for i in range(sp.shape[1]):
        X[f"sp{i}"] = sp[:, i]
    for mth in range(2, 13):
        X[f"m{mth}"] = (y.index.month == mth).astype(float)
    X["weekend_share"] = f.weekend_share
    for col in EFFECTS_M:
        X[col] = f[col]
    X["n_paydays"] = f.n_paydays
    X["school_share"] = f.school_share
    X["ndfd_obs_share"] = f.ndfd_obs_share
    if official:
        for col in OFFICIAL_M:
            X[col] = f[col]
    tid = key.replace("national:Total", "national_monthly")
    for p in C.pulse_for(tid):
        X[f"pulse_{p:%Y%m}"] = (y.index == p).astype(float)
    if not key.startswith("national"):
        X["step_2024"] = (y.index >= C.SPLICE_SEAM).astype(float)
    return X


def run_monthly(official: bool = False, panel=None):
    cal = C.cal_monthly_features()
    out, fitted = [], {}
    effects = EFFECTS_M | (OFFICIAL_M if official else {})
    panel = panel if panel is not None else monthly_panel()
    for key, (y, meta) in panel.items():
        if official and not key.startswith("national"):
            continue
        y = y[(y.index >= pd.Timestamp("2016-01-01"))]
        f = cal.reindex(y.index)
        dep = np.log(y / f.days_in_month)
        X = monthly_design(y, f, key, official)
        r, mod, n, L = _fit(dep, X, effects, weekly=False)
        dt, dv = key.split(":")
        r = r.assign(dimension_type=dt, dimension_value=dv, freq="M", n_obs=n, hac_lags=L,
                     period=f"{y.index.min():%Y-%m}..{y.index.max():%Y-%m}",
                     series_ids=f"{meta['hist_id']} + {meta['w3_id']}", r2=mod.rsquared)
        out.append(r)
        fitted[key] = mod
    return pd.concat(out, ignore_index=True), fitted


def weekly_targets():
    targets = {"national:Total": (C.weekly_total(), "sama_pos_w__stitched__total__val (W1+W2+W3 canonical)")}
    for s, (a, b) in W_SECTORS.items():
        targets["sector:" + s] = C.weekly_canonical(a, b)
    for c in W_CITIES:
        slug = "city_" + c.lower().replace("-", "_")
        targets["city:" + c] = C.weekly_canonical(slug, [slug])
    return targets


def weekly_design(idx, cal, step=True, official=False):
    f = cal.reindex(idx)
    X = pd.DataFrame(index=idx)
    sp = _spline(len(idx), max(4, len(idx) // 26))
    for i in range(sp.shape[1]):
        X[f"sp{i}"] = sp[:, i]
    doy = (idx + pd.Timedelta(days=3)).dayofyear.values
    for k in range(1, 7):
        X[f"sin{k}"] = np.sin(2 * np.pi * k * doy / 365.25)
        X[f"cos{k}"] = np.cos(2 * np.pi * k * doy / 365.25)
    for col in EFFECTS_W:
        X[col] = f[col]
    X["school_days"] = f.school_days
    if official:
        for col in OFFICIAL_W:
            X[col] = f[col]
    if step:
        X["step_w3"] = (idx >= W3_START).astype(float)
    return X


def run_weekly(official: bool = False, targets=None):
    cal = C.cal_weekly_features()
    targets = targets if targets is not None else weekly_targets()
    effects = EFFECTS_W | (OFFICIAL_W if official else {})
    out, fitted = [], {}
    for key, (y, ids) in targets.items():
        y = y[y.index >= C.WEEKLY_TRAIN_START]
        X = weekly_design(y.index, cal, step=not key.startswith("national"), official=official)
        r, mod, n, L = _fit(np.log(y), X, effects, weekly=True)
        dt, dv = key.split(":")
        r = r.assign(dimension_type=dt, dimension_value=dv, freq="W", n_obs=n, hac_lags=L,
                     period=f"{y.index.min():%Y-%m-%d}..{y.index.max():%Y-%m-%d}", series_ids=ids, r2=mod.rsquared)
        out.append(r)
        fitted[key] = (mod, X, y)
    return pd.concat(out, ignore_index=True), fitted


def finish(e: pd.DataFrame, spec: str) -> pd.DataFrame:
    whole = e.effect.isin(["payday_week", "week_after_payday"])
    e["unit"] = np.where(whole, "whole_week_vs_other_weeks", "per_event_day_vs_ordinary_day")
    e["uplift_pct"] = 100 * (np.exp(e.coef) - 1)
    e["uplift_ci_lo_pct"] = 100 * (np.exp(e.ci_lo) - 1)
    e["uplift_ci_hi_pct"] = 100 * (np.exp(e.ci_hi) - 1)
    e["q_value_bh"] = multipletests(e.p_value.fillna(1), method="fdr_bh")[1]
    e["certainty"] = np.select([e.q_value_bh < 0.01, e.q_value_bh < 0.05, e.q_value_bh < 0.2],
                               ["high", "medium", "low"], "not_distinguishable_from_0")
    e["method"] = np.where(e.freq == "M",
                           "OLS log(value/day), spline trend + month FE, HAC(NW rule, small-sample corr.), t",
                           "OLS log(value), spline trend + Fourier(6), HAC(NW rule, small-sample corr.), t")
    e["spec"] = spec
    cols = ["freq", "dimension_type", "dimension_value", "effect", "unit", "uplift_pct", "uplift_ci_lo_pct",
            "uplift_ci_hi_pct", "coef", "se", "ci_lo", "ci_hi", "p_value", "q_value_bh", "certainty", "n_obs",
            "n_event_periods", "hac_lags", "period", "r2", "series_ids", "method", "spec"]
    return e[cols].sort_values(["freq", "dimension_type", "dimension_value", "effect"]).reset_index(drop=True)


def main():
    panel_m, targets_w = monthly_panel(), weekly_targets()
    m, _ = run_monthly(panel=panel_m)
    w, fitted_w = run_weekly(targets=targets_w)
    e = finish(pd.concat([m, w], ignore_index=True), "main")
    e.to_parquet(C.OUT / "elasticity.parquet", index=False)
    # official Eid windows (gov-only / bank days beyond the generic window): national monthly + all weekly
    mo, _ = run_monthly(official=True, panel=panel_m)
    wo, _ = run_weekly(official=True, targets=targets_w)
    eo = finish(pd.concat([mo, wo], ignore_index=True), "official_windows")
    eo.to_parquet(C.OUT / "elasticity_official_windows.parquet", index=False)
    return e, fitted_w


if __name__ == "__main__":
    e, _ = main()
    pd.set_option("display.width", 220)
    print(e[e.dimension_type == "national"][["freq", "effect", "uplift_pct", "uplift_ci_lo_pct", "uplift_ci_hi_pct",
                                              "q_value_bh"]].round(3))
