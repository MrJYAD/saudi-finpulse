import sys
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np, pandas as pd
P = r".\data\processed\forecast"
pd.set_option("display.width", 230)
p = pd.read_parquet(P + r"\peak_weeks.parquet")
print("weeks:", len(p), p.week_start.min().date(), p.week_start.max().date(), "| peaks", int(p.is_peak.sum()), "troughs", int(p.is_trough.sum()))
pk = p[p.is_peak]
print(pk.groupby("peak_type").expected_uplift.agg(["size", "mean", "max"]).round(3).to_string())
print(p[p.is_trough].peak_type.value_counts().to_dict())
print("calendar_projected:", int(p.calendar_projected.sum()), "is_preliminary:", p[p.is_preliminary].week_start.dt.date.tolist(), "is_future:", int(p.is_future.sum()))
print(pd.read_csv(P + r"\compare_v1_v2\peak_counts.csv").to_string(index=False))
ch = pd.read_csv(P + r"\compare_v1_v2\peak_changes.csv")
print("peak_changes rows:", len(ch))
cp = pd.read_parquet(P + r"\changepoints.parquet")
print(cp[["series_id", "kind", "tier", "period_start", "magnitude_pct", "score", "paired_impulse_12m", "model"]].round(2).to_string(index=False))
# panel claims
s = pd.read_csv(P + r"\backtest_summary.csv"); r = pd.read_csv(P + r"\backtest_summary_by_regime.csv")
sec = s[~s.target_id.str.startswith("national")]
def m(df, model): return df[df.model == model].set_index("target_id").mase
a0, a3, a4 = m(sec, "sarimax|A0_none|mask"), m(sec, "sarimax|A3_+payday|mask"), m(sec, "sarimax|A4_+school|mask")
print("A3 beats A0:", int((a3 < a0).sum()), "| A4 beats A3:", int((a4 < a3).sum()), "| A4 beats A0:", int((a4 < a0).sum()))
rs = r[~r.target_id.str.startswith("national")]
for flag, lab in ((1, "ramadan_eid"), (0, "normal")):
    x = rs[rs.is_ramadan_eid == flag]
    c = (m(x, "sarimax|A3_+payday|mask") / m(x, "sarimax|A0_none|mask") - 1) * 100
    c4 = (m(x, "sarimax|A4_+school|mask") / m(x, "sarimax|A3_+payday|mask") - 1) * 100
    print(lab, "median MASE change A3 vs A0: %.1f%%" % c.median(), "| A4 vs A3 median %.1f%%" % c4.median())
# ridge too: A4 vs A3
ra3, ra4 = m(sec, "ridge|A3_+payday|mask"), m(sec, "ridge|A4_+school|mask")
print("ridge A4 beats ridge A3:", int((ra4 < ra3).sum()), "| any A4 (sarimax or ridge) beats the same-learner A3:", int(((a4 < a3) | (ra4 < ra3)).sum()))
# 'helps' measured on MAE with matching folds? check abs_err sums
bt = pd.read_parquet(P + r"\_bt_monthly_secondary.parquet")
mae = bt.groupby(["target_id", "model"]).abs_err.mean().unstack()
print("A4 vs A3 by MAE (sarimax):", int((mae["sarimax|A4_+school|mask"] < mae["sarimax|A3_+payday|mask"]).sum()),
      "| A4 vs A0 by MAE:", int((mae["sarimax|A4_+school|mask"] < mae["sarimax|A0_none|mask"]).sum()))
hm = pd.read_csv(P + r"\compare_v1_v2\holdout_mase.csv")
print(hm[["target_id", "v1_best_model", "v1_mase_best", "v2_best_model", "v2_mase_best", "v2_mase_snaive"]].round(3).to_string(index=False))
print("v1 beats snaive:", int(hm.v1_beats_snaive.sum()), "v2:", int(hm.v2_beats_snaive.sum()))
