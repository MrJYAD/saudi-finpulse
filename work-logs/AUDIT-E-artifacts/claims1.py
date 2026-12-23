import sys, json
sys.stdout.reconfigure(encoding="utf-8")
import pandas as pd, numpy as np
P = r".\data\processed\forecast"
pd.set_option("display.width", 250)
s = pd.read_csv(P + r"\backtest_summary.csv")
for tid in ("national_monthly", "national_weekly"):
    g = s[s.target_id == tid].copy()
    g["learner"] = g.model.str.split("|").str[0]
    print(tid, "n per model:", g.n.unique())
    print(g.sort_values("mase").head(6)[["model", "mase", "cover80"]].round(4).to_string(index=False))
    print(g.groupby("learner").mase.min().round(4).to_dict())
    print("A0 rows:", g[g.model.str.contains("A0_none")][["model", "mase"]].round(4).to_dict("records"))
h = pd.read_csv(P + r"\holdout_scores.csv")
r = h[(h["mode"] == "rolling_frozen") & h.target_id.str.startswith("national")]
print(r[["target_id", "model", "is_best", "subset", "n", "mase", "cover80", "mase_snaive", "mase_ratio_vs_snaive", "params_frozen_at", "holdout"]].round(3).to_string(index=False))
st = h[(h["mode"] == "static_path") & h.target_id.str.startswith("national") & (h.subset == "all")]
print("static:", st[["target_id", "model", "mase"]].round(3).to_string(index=False))
sec = h[(h["mode"] == "rolling_frozen") & ~h.target_id.str.startswith("national") & (h.subset == "all") & h.is_best]
print("secondary beats snaive:", int((sec.mase < sec.mase_snaive).sum()), "/", len(sec))
print(sec[["target_id", "model", "mase", "mase_snaive"]].round(3).to_string(index=False))
hp = pd.read_parquet(P + r"\holdout_predictions.parquet")
nm = hp[(hp.target_id == "national_monthly") & (hp["mode"] == "rolling_frozen")]
for mdl in ("sarimax|A3_+payday|mask", "sarimax|A0_none|mask"):
    x = nm[nm.model == mdl].sort_values("target_date")
    x = x.assign(err_pct=100 * (x.p50 / x.y - 1))
    print(mdl, x[["target_date", "k", "y", "p50", "err_pct", "is_ramadan_eid"]].round(2).to_string(index=False))
f = pd.read_parquet(P + r"\forecast_next.parquet")
print(f.assign(p10=f.p10 / 1000, p50=f.p50 / 1000, p90=f.p90 / 1000)[["target_id", "model", "period_start", "lead", "p10", "p50", "p90", "is_ramadan_eid"]].round(2).to_string(index=False))
f1 = pd.read_parquet(P + r"\_v1\forecast_next.parquet")
j = f.merge(f1[["target_id", "period_start", "p50"]], on=["target_id", "period_start"], suffixes=("", "_v1"))
j["chg"] = 100 * (j.p50 / j.p50_v1 - 1)
print(j[["target_id", "period_start", "chg"]].round(2).to_string(index=False))
