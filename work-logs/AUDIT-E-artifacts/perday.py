"""Per-day effect implied by a weekly day-count coefficient b at d event days: u(d) = 7(exp(b d)-1)/d.
d=7 -> exp(7b)-1 (the file's convention); d->0 -> 7b (linear). d-bar = mean event days over event weeks."""
import sys, warnings
sys.stdout.reconfigure(encoding="utf-8"); warnings.filterwarnings("ignore")
sys.path.insert(0, r".\scripts\forecast")
import numpy as np, pandas as pd, common as C
e = pd.read_parquet(C.OUT / "elasticity.parquet"); e = e[(e.freq == "W") & (e.unit == "per_event_day_vs_ordinary_day")]
cal = C.cal_weekly_features()
col = {"ramadan_last10": "last10_days", "eid_fitr": "eid_fitr_days", "eid_adha": "eid_adha_days", "ramadan_days_1_19": "ram_main_days",
       "national_day_observed": "natday_obs"}
rows = []
for _, r in e[e.effect.isin(col)].iterrows():
    lo, hi = r.period.split("..")
    x = cal.loc[lo:hi, col[r.effect]]; dbar = x[x > 0].mean(); b = r.coef / 7
    rows.append(dict(dim=r.dimension_value, effect=r.effect, full_week=r.uplift_pct, linear=100 * r.coef, dbar=dbar,
                     at_dbar=100 * 7 * (np.exp(b * dbar) - 1) / dbar, at_1day=100 * 7 * (np.exp(b) - 1)))
d = pd.DataFrame(rows)
pd.set_option("display.width", 200)
key = d[d.dim.isin(["Total", "Apparel", "Jewelry", "Makkah", "Al-Madinah", "Construction", "Transportation", "Health", "Furniture"])]
print(key.sort_values(["effect", "full_week"]).round(1).to_string(index=False))
