import sys, json
sys.stdout.reconfigure(encoding="utf-8")
import pandas as pd, numpy as np
P = r".\data\processed\forecast"
Q = r"scratch\A7v2\pre_revert_outputs"
b1 = json.load(open(Q + r"\best_models.json")); b2 = json.load(open(P + r"\best_models.json"))
for k in sorted(b2):
    if b1.get(k) != b2[k]:
        print("best changed:", k, b1.get(k), "->", b2[k])
h1 = pd.read_csv(Q + r"\holdout_scores.csv"); h2 = pd.read_csv(P + r"\holdout_scores.csv")
def best_hold(h):
    g = h[(h["mode"] == "rolling_frozen") & (h.subset == "all")]
    b = g[g.is_best][["target_id", "model", "mase", "mase_snaive"]].set_index("target_id")
    return b
B1, B2 = best_hold(h1), best_hold(h2)
J = B1.join(B2, lsuffix="_pre", rsuffix="_final")
print(J.round(3).to_string())
for tag, B in (("pre", B1), ("final", B2)):
    print(tag, "beats snaive:", int((B.mase < B.mase_snaive).sum()), "of", len(B),
          "| secondary only:", int((B.drop(["national_monthly","national_weekly"]).pipe(lambda d: d.mase < d.mase_snaive)).sum()))
# national monthly holdout by level pre vs final
for tag, h in (("pre", h1), ("final", h2)):
    g = h[(h.target_id == "national_monthly") & (h["mode"] == "rolling_frozen") & (h.subset == "all")]
    print(tag, g[["model", "mase"]].round(3).to_string(index=False))
# backtest summary national monthly pre vs final
s1 = pd.read_csv(Q + r"\backtest_summary.csv"); s2 = pd.read_csv(P + r"\backtest_summary.csv")
for tag, s in (("pre", s1), ("final", s2)):
    g = s[s.target_id == "national_monthly"].sort_values("mase").head(8)
    print(tag, "national monthly backtest top:\n", g[["model", "n", "mase"]].round(4).to_string(index=False))
# secondary: sarimax A3 vs A0 backtest wins pre vs final
for tag, s in (("pre", s1), ("final", s2)):
    sec = s[~s.target_id.str.startswith("national")]
    a3 = sec[sec.model == "sarimax|A3_+payday|mask"].set_index("target_id").mase
    a0 = sec[sec.model == "sarimax|A0_none|mask"].set_index("target_id").mase
    a4 = sec[sec.model == "sarimax|A4_+school|mask"].set_index("target_id").mase
    print(tag, "A3 beats A0:", int((a3 < a0).sum()), "/", len(a0), " A4 beats A3:", int((a4 < a3).sum()),
          " Restaurants A3:", round(a3.get("sector:Restaurants, Cafes & Bakeries"), 3), " Hotels A3:", round(a3.get("sector:Hotels"), 3))
