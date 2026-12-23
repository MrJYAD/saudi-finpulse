"""Calendar elasticity by sector and city (task 4).

Log-linear regressions with HAC (Newey-West) standard errors:

  monthly:  log(value_t / days_t) = spline trend + Gregorian month FE + weekend share
            + sum_e beta_e * share_e(t)  [share of the month's days in Hijri/payday window e]
            + COVID pulse dummies (2020-03..06) + scheme-break step (2024-01 hist->portal grid)
  weekly:   log(value_w) = spline trend + annual Fourier (K=6) + sum_e beta_e * days_e(w)/7
            + payday-week / post-payday-week dummies + school/National/Founding Day
            + scheme-break step (2025-06-29, W2->W3 sector re-cut)

With event features expressed as a share of days, exp(beta)-1 ~ the PER-DAY uplift of an
event day vs an ordinary day of the same season and trend (the monthly impact of an event
is that uplift times the share of the month it covers). Day categories are mutually
exclusive (Eid > last-10 > rest of Ramadan). Benjamini-Hochberg q-values across all tests.
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import numpy as np
import pandas as pd
import statsmodels.api as sm
from sklearn.preprocessing import SplineTransformer
from statsmodels.stats.multitest import multipletests

import common as C

EFFECTS_M = {"ram_main_share": "ramadan_days_1_19", "last10_share": "ramadan_last10", "eid_fitr_share": "eid_fitr",
             "post_eid_share": "post_eid_shawwal_5_14", "pre_adha_share": "pre_adha_dhulhijjah_1_8",
             "eid_adha_share": "eid_adha", "post_payday_share": "post_payday_days"}
EFFECTS_W = {"ram_main_days": "ramadan_days_1_19", "last10_days": "ramadan_last10", "eid_fitr_days": "eid_fitr",
             "post_eid_days": "post_eid_shawwal_5_14", "pre_adha_days": "pre_adha_dhulhijjah_1_8",
             "eid_adha_days": "eid_adha", "has_payday": "payday_week", "post_payday_week": "week_after_payday"}

W_SECTORS = {  # name -> (W1/W2 slug, W3 slug)
    "Food & Beverages": ("beverage_food", "food_beverages"),
    "Restaurants & Cafes": ("restaurants_caf_s", "restaurants_caf_s"),
    "Apparel": ("clothing_footwear", "apparel_clothing_accessories"),
    "Transportation": ("transportation", "transportation"),
    "Health": ("health", "health"),
    "Furniture": ("furniture", "furniture_home_supplies"),
    "Construction": ("construction_building_materials", "construction_building_materials"),
    "Jewelry": ("jewelry", "jewelry"),
    "Recreation & Culture": ("recreation_culture", "recreation_culture"),
    "Hotels": ("hotels", "hotels"),
    "Gas Stations": ("gas_stations", "gas_stations"),
}
W_CITIES = ["Riyadh", "Jeddah", "Dammam", "Makkah", "Al-Madinah", "Al-Khubar", "Buraidah", "Tabuk", "Hail", "Abha"]
W3_START = pd.Timestamp("2025-06-29")


def _spline(n, n_knots):
    t = np.arange(n).reshape(-1, 1)
    return SplineTransformer(n_knots=n_knots, degree=3, include_bias=False).fit_transform(t)


def _fit(y, X, effects, maxlags):
    ok = y.notna() & X.notna().all(axis=1)
    X = X[ok].loc[:, X[ok].std() > 0]
    mod = sm.OLS(y[ok], sm.add_constant(X, has_constant="add")).fit(cov_type="HAC", cov_kwds={"maxlags": maxlags})
    rows = []
    for col, eff in effects.items():
        if col not in mod.params:
            continue
        b, se = mod.params[col], mod.bse[col]
        scale = 1.0 if col in ("has_payday", "post_payday_week") else (7.0 if col.endswith("_days") else 1.0)
        # weekly day counts -> per-day share: beta per day*7
        b7, se7 = b * scale, se * scale
        rows.append(dict(effect=eff, coef=b7, se=se7, ci_lo=b7 - 1.96 * se7, ci_hi=b7 + 1.96 * se7,
                         p_value=mod.pvalues[col]))
    return pd.DataFrame(rows), mod, int(ok.sum())


def monthly_panel():
    t = {"national:Total": (C.national_monthly(), {"hist_id": C.NATIONAL_M, "w3_id": C.NATIONAL_M_EXT})}
    for s in C.SECTORS:
        t["sector:" + s] = C.sector_monthly(s)
    for c in C.CITIES:
        t["city:" + c] = C.city_monthly(c)
    return t


def run_monthly():
    cal = C.cal_monthly_features()
    out, fitted = [], {}
    for key, (y, meta) in monthly_panel().items():
        y = y[(y.index >= pd.Timestamp("2016-01-01"))]
        f = cal.reindex(y.index)
        dep = np.log(y / f.days_in_month)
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
        for p in C.COVID_PULSE:
            X[f"pulse_{p:%Y%m}"] = (y.index == p).astype(float)
        if not key.startswith("national"):
            X["step_2024"] = (y.index >= pd.Timestamp("2024-01-01")).astype(float)
        r, mod, n = _fit(dep, X, EFFECTS_M, maxlags=3)
        dt, dv = key.split(":")
        r = r.assign(dimension_type=dt, dimension_value=dv, freq="M", n_obs=n,
                     period=f"{y.index.min():%Y-%m}..{y.index.max():%Y-%m}",
                     series_ids=f"{meta['hist_id']} + {meta['w3_id']}", r2=mod.rsquared)
        out.append(r)
        fitted[key] = mod
    return pd.concat(out, ignore_index=True), fitted


def weekly_series(slug_w12, slug_w3):
    parts = []
    for sch, slug in (("W1", slug_w12), ("W2", slug_w12), ("W3", slug_w3)):
        try:
            parts.append(C.get(f"sama_pos_w__{sch}__{slug}__val"))
        except KeyError:
            pass
    y = pd.concat(parts)
    y = y[~y.index.duplicated(keep="last")].sort_index().asfreq("7D")
    ids = " + ".join(f"sama_pos_w__{s}__{g}__val" for s, g in (("W1", slug_w12), ("W2", slug_w12), ("W3", slug_w3)))
    return y, ids


def weekly_design(idx, cal, step=True):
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
    X["natday"] = f.natday
    X["founding"] = f.founding
    if step:
        X["step_w3"] = (idx >= W3_START).astype(float)
    return X


def run_weekly():
    cal = C.cal_weekly_features()
    targets = {"national:Total": (C.weekly_total(), "sama_pos_w__stitched__total__val (W1+W2+W3 canonical)")}
    for s, (a, b) in W_SECTORS.items():
        targets["sector:" + s] = weekly_series(a, b)
    for c in W_CITIES:
        slug = "city_" + c.lower().replace("-", "_")
        targets["city:" + c] = weekly_series(slug, slug)
    out, fitted = [], {}
    for key, (y, ids) in targets.items():
        y = y[y.index >= C.WEEKLY_TRAIN_START]
        X = weekly_design(y.index, cal, step=not key.startswith("national"))
        r, mod, n = _fit(np.log(y), X, EFFECTS_W, maxlags=4)
        dt, dv = key.split(":")
        r = r.assign(dimension_type=dt, dimension_value=dv, freq="W", n_obs=n,
                     period=f"{y.index.min():%Y-%m-%d}..{y.index.max():%Y-%m-%d}", series_ids=ids, r2=mod.rsquared)
        out.append(r)
        fitted[key] = (mod, X, y)
    return pd.concat(out, ignore_index=True), fitted


def main():
    m, _ = run_monthly()
    w, fitted_w = run_weekly()
    e = pd.concat([m, w], ignore_index=True)
    # payday/week dummies are whole-week effects, the rest are per-day effects
    e["unit"] = np.where(e.effect.isin(["payday_week", "week_after_payday"]), "whole_week_vs_other_weeks",
                         "per_event_day_vs_ordinary_day")
    e["uplift_pct"] = 100 * (np.exp(e.coef) - 1)
    e["uplift_ci_lo_pct"] = 100 * (np.exp(e.ci_lo) - 1)
    e["uplift_ci_hi_pct"] = 100 * (np.exp(e.ci_hi) - 1)
    e["q_value_bh"] = multipletests(e.p_value.fillna(1), method="fdr_bh")[1]
    e["certainty"] = np.select([e.q_value_bh < 0.01, e.q_value_bh < 0.05, e.q_value_bh < 0.2],
                               ["high", "medium", "low"], "not_distinguishable_from_0")
    e["method"] = np.where(e.freq == "M", "OLS log(value/day), spline trend + month FE, HAC(3)",
                           "OLS log(value), spline trend + Fourier(6), HAC(4)")
    cols = ["freq", "dimension_type", "dimension_value", "effect", "unit", "uplift_pct", "uplift_ci_lo_pct",
            "uplift_ci_hi_pct", "coef", "se", "ci_lo", "ci_hi", "p_value", "q_value_bh", "certainty", "n_obs",
            "period", "r2", "series_ids", "method"]
    e = e[cols].sort_values(["freq", "dimension_type", "dimension_value", "effect"]).reset_index(drop=True)
    e.to_parquet(C.OUT / "elasticity.parquet", index=False)
    return e, fitted_w


if __name__ == "__main__":
    e, _ = main()
    pd.set_option("display.width", 220)
    print(e[e.dimension_type == "national"][["freq", "effect", "uplift_pct", "uplift_ci_lo_pct", "uplift_ci_hi_pct", "q_value_bh"]].round(3))
