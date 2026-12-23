"""AUDIT-B D2: sector splice ratio - method comparison and impact (A7v2).

Writes
  sector_splice_v2.csv          bridge factors per sector under 4 methods, their noise, the pre-2024 level
                                change vs A7, and the bias A7's ratio puts into the 2024 YoY growth;
  city_splice_check.csv         the same weekly-bridge factor for the 10 cities (validates ratio 1.0);
  splice_impact_backtest.csv    backtest MASE of the secondary SARIMAX models with A7's ratio vs the
                                seam-year ratio (same folds, same models; only the splice differs);
  splice_impact_elasticity.csv  monthly sector elasticities with A7's ratio vs the seam-year ratio.

Method (chosen): seam-year ratio = geometric mean over 2024-01..2024-12 of (W3 portal / weekly W1-W2
day-weighted) x geometric mean over 2023 of (weekly W1-W2 day-weighted / hist grid). Rationale in
work-logs/A7v2-forecast.md: it is measured in the year adjacent to the 2024-01 seam (so the 2025
re-classification drift that inflates A7's 17-month mean is excluded), it balances the seasonal
pattern of the ratio (every calendar month once; Q1 alone picks the winter value), it makes the 2024
YoY growth across the seam unbiased on average, and its standard error is 0.2-1.0%.
The 'Restaurants, Cafes & Bakeries' row is a composition fix (W3 Restaurants + Bakeries = W1
Restaurants & Cafes), so its 'A7' comparison is against A7's restaurants-only series.
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import common as C
import engine as E

V1_RESTAURANTS_RATIO_COL = "ratio_bulletin30e_W3_to_weekly_W1W2_2024_01_to_2025_05"


def v1_restaurants() -> pd.Series:
    """A7's 'Restaurants & Cafes': hist x 0.862 (restaurants-only W3 / W1) + W3 restaurants only."""
    sm = pd.read_csv(C.MACRO / "sector_map.csv")
    r = sm[(sm.scheme == "W1") & (sm.source == "weekly PDF") & sm.std_sector.str.startswith("Restaurants & Caf")]
    ratio = float(r[V1_RESTAURANTS_RATIO_COL].dropna().iloc[0])
    h = C.get("sama_pos_m__hist_sector__restaurants_caf_s__val") * ratio
    p = C.portal_national("restaurants_caf_s")
    return pd.concat([h[h.index < p.index.min()], p]).asfreq("MS"), ratio


def series_variant(name: str, variant: str) -> pd.Series:
    """variant: 'v2' (seam-year, harmonised Restaurants) or 'a7' (A7's 17-month bridge / A7 Restaurants)."""
    if variant == "v2":
        return C.sector_monthly(name)[0]
    if name == "Restaurants, Cafes & Bakeries":
        return v1_restaurants()[0]
    return C.sector_monthly(name, "a7_bridge17")[0]


def bridge_table() -> pd.DataFrame:
    rows = []
    for name in C.SECTORS:
        b = C.sector_bridge(name)
        f = b["factors"]
        y2 = series_variant(name, "v2")
        y1 = series_variant(name, "a7")
        pre = (y1.index < C.SPLICE_SEAM)
        level = 100 * (y2[pre] / y1[pre] - 1).mean()
        row = dict(sector=name, ratio_seam_year=f["seam_year"], ratio_q1_2024=f["q1_2024"],
                   ratio_jan_feb_2024=f["jan_feb_2024"], ratio_a7_bridge17=f["a7_bridge17"],
                   r2_weekly_over_hist_2023=b["r2_2023"], seam_year_se_pct=b["r1_2024_se_pct"],
                   ratio_drift_per_year=b["r1_slope_per_yr"],
                   a7_vs_seam_year_pct=100 * (f["a7_bridge17"] / f["seam_year"] - 1),
                   q1_vs_seam_year_pct=100 * (f["q1_2024"] / f["seam_year"] - 1),
                   pre2024_level_change_v2_vs_a7_pct=level,
                   a7_bias_in_2024_yoy_growth_pp=100 * np.log(f["seam_year"] / f["a7_bridge17"]))
        if name == "Restaurants, Cafes & Bakeries":
            ratio = v1_restaurants()[1]
            row.update(ratio_a7_bridge17=ratio, a7_vs_seam_year_pct=np.nan, a7_bias_in_2024_yoy_growth_pp=np.nan,
                       note="composition fix: W3 Restaurants+Bakeries vs A7's W3 Restaurants-only x 0.862 history; "
                            "level change = definition change, not ratio error")
        rows.append(row)
    return pd.DataFrame(rows)


def city_check() -> pd.DataFrame:
    rows = []
    for city in C.CITIES:
        key = city.lower().replace("-", "_").replace("'", "_")
        slug = "city_" + key
        try:
            w1, w2 = C.get(f"sama_pos_w__W1__{slug}__val"), C.get(f"sama_pos_w__W2__{slug}__val")
        except KeyError:
            rows.append(dict(city=city, note="no weekly W1/W2 series (bridge not computable)"))
            continue
        w = pd.concat([w1[~w1.index.isin(w2.index)], w2]).sort_index()
        m = C.day_weighted_monthly(w)
        p = C.get(C.portal_id(key, "total"))
        h = C.get(f"sama_pos_m__hist_city__{key}__val")
        r1 = (p / m).dropna()
        r2 = (m / h).dropna()
        f = float(np.exp(np.log(r1[r1.index.year == 2024]).mean()) * np.exp(np.log(r2[r2.index.year == 2023]).mean()))
        se = 100 * float(np.log(r1[r1.index.year == 2024]).std()) / np.sqrt(12)
        rows.append(dict(city=city, seam_year_factor=f, se_pct=se, deviation_from_1_pct=100 * (f - 1),
                         within_2se=abs(100 * (f - 1)) <= 2 * se))
    return pd.DataFrame(rows)


# ---- impact on the secondary backtests (same folds / models, only the splice differs) ---- #
IMPACT_MODELS = ("sarimax|A0_none|mask", "sarimax|A4_+school|mask")


def _impact_task(name: str, variant: str, model: str):
    import registry as G
    tid = "sector:" + name
    y = series_variant(name, variant)
    y = y[y.index >= C.TRAIN_START_M]
    fac = {model: G.factory(tid, model)}
    df, _, fails = E.run_backtest(tid, y, "M", fac, C.cal_monthly_features(), "ramadan_eid_month", C.FIRST_ORIGIN_M,
                                  C.TRAIN_START_M, C.pulse_for(tid), log=lambda *a, **k: None)
    if fails:
        raise RuntimeError(fails)
    df["variant"] = variant
    return df


def impact_backtests(n_jobs=None) -> pd.DataFrame:
    tasks = [(s, v, m) for s in C.SECTORS for v in ("a7", "v2") for m in IMPACT_MODELS]
    n_jobs = n_jobs or max(1, min(14, (os.cpu_count() or 2) - 2))
    with ProcessPoolExecutor(max_workers=n_jobs) as ex:
        parts = list(ex.map(_impact_task, *zip(*tasks)))
    bt = pd.concat(parts, ignore_index=True)
    bt.to_parquet(C.OUT / "_splice_impact_bt.parquet", index=False)
    return bt


def summarize_impact(bt: pd.DataFrame) -> pd.DataFrame:
    bt = bt.copy()
    bt["seam_fold"] = bt.target_date.between("2023-11-01", "2024-12-01")
    rows = []
    for (tid, model), g in bt.groupby(["target_id", "model"]):
        r = dict(target_id=tid, model=model)
        for v in ("a7", "v2"):
            x = g[g.variant == v]
            r[f"mase_{v}"] = x.mase.mean()
            r[f"mase_{v}_2024_targets"] = x[x.seam_fold].mase.mean()
            r[f"bias_{v}_2024_targets_pct"] = 100 * (x[x.seam_fold].p50 / x[x.seam_fold].y - 1).mean()
        r["mase_change_pct"] = 100 * (r["mase_v2"] / r["mase_a7"] - 1)
        rows.append(r)
    return pd.DataFrame(rows)


def impact_elasticity() -> pd.DataFrame:
    import elasticity as EL
    out = []
    for v in ("a7", "v2"):
        panel = {"sector:" + n: (series_variant(n, v), {"hist_id": "hist", "w3_id": v}) for n in C.SECTORS}
        e, _ = EL.run_monthly(panel=panel)
        e["variant"] = v
        out.append(e)
    e = pd.concat(out, ignore_index=True)
    e["uplift_pct"] = 100 * (np.exp(e.coef) - 1)
    w = e.pivot_table(index=["dimension_value", "effect"], columns="variant", values=["uplift_pct", "p_value"])
    w.columns = [f"{a}_{b}" for a, b in w.columns]
    w["uplift_change_pp"] = w.uplift_pct_v2 - w.uplift_pct_a7
    return w.reset_index()


def main(skip_backtests: bool = False, n_jobs=None):
    bridge_table().to_csv(C.OUT / "sector_splice_v2.csv", index=False)
    city_check().to_csv(C.OUT / "city_splice_check.csv", index=False)
    cache = C.OUT / "_splice_impact_bt.parquet"
    bt = pd.read_parquet(cache) if (skip_backtests and cache.exists()) else impact_backtests(n_jobs)
    summarize_impact(bt).to_csv(C.OUT / "splice_impact_backtest.csv", index=False)
    impact_elasticity().to_csv(C.OUT / "splice_impact_elasticity.csv", index=False)


if __name__ == "__main__":
    main("--skip-backtests" in _sys.argv)
