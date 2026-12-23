import sys, warnings
sys.stdout.reconfigure(encoding="utf-8")
warnings.filterwarnings("ignore")
sys.path.insert(0, r".\scripts\forecast")
import numpy as np, pandas as pd
import common as C
P = C.OUT
se = pd.read_csv(P / "splice_impact_elasticity.csv")
print("splice impact on monthly sector elasticities: max |uplift change| pp =", float(se.uplift_change_pp.abs().max()),
      "| excl. Restaurants:", float(se[~se.dimension_value.str.startswith("Restaurants")].uplift_change_pp.abs().max()))
# Total = sum of 61 cities, max relative difference over all sector slugs used + total
s = C.series_df()
worst = 0
for slug in ["total", "food_beverages", "restaurants_caf_s", "bakeries_pastries", "apparel_clothing_accessories", "transportation", "health",
             "furniture_home_supplies", "construction_building_materials", "jewelry", "recreation_culture", "hotels"]:
    tot = C.get(C.portal_id("total", slug))
    al = C.SLUG_ALIASES.get(slug, [slug])
    ids = [C.portal_id(n, a) for n in C.portal_city_nodes() for a in al]
    c = s[s.series_id.isin(ids)].groupby("period_start").value.sum(); c.index = pd.DatetimeIndex(c.index).as_unit("ns")
    rel = float(((c.reindex(tot.index) - tot) / tot).abs().max()); worst = max(worst, rel)
print("portal Total vs sum of 61 cities, max rel diff:", worst, "| n city nodes:", len(C.portal_city_nodes()))
# targets: no internal NaN in any target series (mase_scale / SNaive use positional shift)
import registry as G
for tid in G.all_target_ids():
    y = G.target_series(tid)["y"]
    print(f"{tid:<40} n={len(y)} NaN={int(y.isna().sum())} freq={y.index.freqstr} {y.index.min():%Y-%m-%d}..{y.index.max():%Y-%m-%d}") if y.isna().any() or tid.startswith("national") else None
print("all targets NaN-free:", all(not G.target_series(t)["y"].isna().any() for t in G.all_target_ids()))
# MASE scale check for one fold: positional vs time-based seasonal differences
ts = G.target_series("sector:Hotels"); y = ts["y"]
T = pd.Timestamp("2024-06-01"); tr = y.loc[:T]
d = (tr - tr.shift(12)).dropna(); ex = C.pulse_for("sector:Hotels")
bad = d.index.isin(ex) | (d.index - pd.DateOffset(months=12)).isin(ex)
print("Hotels scale (mine):", round(d[~bad].abs().mean(), 4), "| common.mase_scale:", round(C.mase_scale(tr, 12, ex), 4),
      "| excluded pairs:", int(bad.sum()))
# holdout scale used in holdout_predictions vs recomputed
hp = pd.read_parquet(P / "holdout_predictions.parquet")
for tid in ("national_monthly", "national_weekly", "sector:Hotels"):
    ts = G.target_series(tid); y = ts["y"]
    fe = hp[(hp.target_id == tid) & (hp["mode"] == "rolling_frozen")].fold.min()
    m = 12 if ts["freq"] == "M" else 52
    print(tid, "frozen at", fe.date(), "scale file:", round(hp[hp.target_id == tid].scale.iloc[0], 3), "recomputed:", round(C.mase_scale(y.loc[:fe], m, ts["pulse"]), 3))
