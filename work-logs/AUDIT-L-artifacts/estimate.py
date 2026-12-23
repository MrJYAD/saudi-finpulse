"""AUDIT-L: stratum-weighted noise estimates from the blind re-label (no review text)."""
import sys, json
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import beta

sys.stdout.reconfigure(encoding="utf-8")
S = Path(r"scratch\AUDIT-L")
design = pd.read_csv(S / "design.csv")
blind = {json.loads(l)["uid"]: json.loads(l)["idx"] for l in open(S / "blind.jsonl", encoding="utf-8")}
design["idx"] = design.review_uid.map(blind)
cls = pd.read_csv(S / "classify.csv")
dis = pd.read_csv(S / "disagreements.csv")
m = dis.merge(cls, on=["idx", "head"], how="left")
assert m.category.notna().all(), m[m.category.isna()]
N = 4850
HEADS = ["friction", "churn_intent", "competitor", "competitor_app_key", "unmet_need", "escalation",
         "sharia_fee_transparency"]


def cp(x, n, a=0.05):
    lo = 0.0 if x <= 0 else beta.ppf(a / 2, x, n - x + 1)
    hi = 1.0 if x >= n else beta.ppf(1 - a / 2, x + 1, n - x)
    return lo, hi


def strat_est(flag):  # flag: dict idx -> 0/1 over the 302 sampled
    d = design.copy()
    d["y"] = d.idx.map(lambda i: flag.get(i, 0))
    p, v = 0.0, 0.0
    for s, g in d.groupby("stratum"):
        Nh, nh = g.N_h.iloc[0], len(g)
        ph = g.y.mean()
        p += Nh / N * ph
        if nh > 1:
            v += (Nh / N) ** 2 * (1 - nh / Nh) * ph * (1 - ph) / (nh - 1)
    w = d.N_h / d.groupby("stratum").review_uid.transform("count")
    kish = w.sum() ** 2 / (w ** 2).sum()
    neff = p * (1 - p) / v if (p > 0 and v > 0) else kish
    neff = min(neff, len(d))
    lo, hi = cp(p * neff, neff)
    return p, lo, hi, neff, int(d.y.sum())


rows = []
for h in HEADS:
    sub = m[m["head"] == h]
    def F(cats):
        return {i: 1 for i in sub[sub.category.isin(cats)].idx}
    r = {"head": h}
    for name, cats in [("disagree", ["final-wrong", "you-wrong", "rubric-gap", "truly-ambiguous"]),
                       ("final_wrong", ["final-wrong"]),
                       ("wrong_or_gap", ["final-wrong", "rubric-gap"]),
                       ("contestable", ["final-wrong", "rubric-gap", "truly-ambiguous"]),
                       ("auditor_wrong", ["you-wrong"])]:
        p, lo, hi, neff, k = strat_est(F(cats))
        r[name + "_k"] = k
        r[name] = f"{100*p:.1f}% [{100*lo:.1f}, {100*hi:.1f}]"
    rows.append(r)
out = pd.DataFrame(rows)
pd.set_option("display.width", 250)
print(out.to_string(index=False))
print()
print("category counts by head:")
print(pd.crosstab(m["head"], m.category).to_string())
w = design.N_h / design.groupby("stratum").review_uid.transform("count")
print("Kish n_eff of design:", round(w.sum() ** 2 / (w ** 2).sum(), 1))
out.to_csv(S / "noise_estimates.csv", index=False)
m.to_csv(S / "disagreements_classified.csv", index=False)
