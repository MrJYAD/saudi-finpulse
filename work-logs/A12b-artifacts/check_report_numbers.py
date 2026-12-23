"""Cross-check every number of the A12b tables in reports/forecast-methods.md against mart_pos_scorecard."""
import sys, re
sys.stdout.reconfigure(encoding="utf-8")
import pandas as pd
ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[2])   # the finpulse folder
md = open(ROOT + r"\reports\forecast-methods.md", encoding="utf-8").read()
sc = pd.read_parquet(ROOT + r"\data\processed\marts\mart_pos_scorecard.parquet")
b = sc[sc.model_role == "best"].copy()
b["k80"] = (b.cover80 * b.n).round().astype(int); b["k95"] = (b.cover95 * b.n).round().astype(int)
a = b[b.subset == "all"]
EV = {"backtest": "backtest_quarterly", "holdout": "holdout_rolling_frozen"}
bad = 0
def chk(label, got, exp):
    global bad
    if got != exp:
        bad += 1; print("MISMATCH", label, "report:", got, "mart:", exp)
pct0 = lambda v: f"{v:.0%}"
# per-series table
sec = md.split("Per series (all periods;")[1].split("How well calibrated")[0]
rows = [l for l in sec.splitlines() if l.startswith("| ") and not l.startswith("| series") and not l.startswith("|---")]
assert len(rows) == 22, len(rows)
for l in rows:
    c = [x.strip() for x in l.strip("|").split("|")]
    t = a[a.target_label == c[0]]
    assert len(t) == 2, c[0]
    bt, ho = t[t.evaluation == EV["backtest"]].iloc[0], t[t.evaluation == EV["holdout"]].iloc[0]
    chk(c[0] + " bt mape", c[2], f"{bt.mape:.2f}"); chk(c[0] + " ho mape", c[4], f"{ho.mape:.2f}")
    chk(c[0] + " bt cov", c[3].replace("*", ""), f"{pct0(bt.cover80)} / {pct0(bt.cover95)}")
    chk(c[0] + " ho cov", c[5].replace("*", ""), f"{pct0(ho.cover80)} / {pct0(ho.cover95)}")
    for ev, r, cell in (("bt", bt, c[3]), ("ho", ho, c[5])):
        chk(c[0] + f" {ev} bold", "**" in cell, bool(r.cover95 < 0.90))
    learner = bt.model.split("|")[0]
    want = {"sarimax": "SARIMAX", "ridge": "Ridge", "snaive": "seasonal naive"}[learner]
    abl = {"A0_none": ", no calendar", "A3_+payday": " + payday", "A4_+school": " + school"}.get(bt.model.split("|")[1], "?") if learner != "snaive" else ""
    chk(c[0] + " model", c[1], want + abl)
# national table
sec = md.split("**Accuracy and interval coverage of the selected models**")[1].split("Pooled over all 22")[0]
rows = [l for l in sec.splitlines() if l.startswith("| national")]
assert len(rows) == 4
for l in rows:
    c = [x.strip() for x in l.strip("|").split("|")]
    tid = "national_" + c[0].split()[1]
    r = a[(a.target_id == tid) & (a.evaluation == EV[c[1]])].iloc[0]
    exp = [str(r.n), f"{r.mase:.3f}", f"{r.smape:.2f}", f"{r.mape:.2f}", f"{r.rmse_sar_mn:,.0f}",
           f"{r.k80}/{r.n} ({r.cover80:.0%})", f"{r.k95}/{r.n} ({r.cover95:.0%})", f"{r.width80_pct:.1f} / {r.width95_pct:.1f}"]
    for i, e in enumerate(exp):
        chk(f"{tid} {c[1]} col{i+3}", c[i + 3], e)
# pooled table
sec = md.split("Pooled over all 22 selected models")[1].split("Per series (all periods;")[0]
rows = [l for l in sec.splitlines() if l.startswith("| backtest") or l.startswith("| holdout")]
assert len(rows) == 6
SUB = {"all": "all", "Ramadan/Eid": "ramadan_eid", "normal": "normal"}
for l in rows:
    c = [x.strip() for x in l.strip("|").split("|")]
    s = b[(b.evaluation == EV[c[0]]) & (b.subset == SUB[c[1]])]
    n, k80, k95 = s.n.sum(), s.k80.sum(), s.k95.sum()
    chk(f"pooled {c[0]} {c[1]} n", c[2], f"{n:,}")
    chk(f"pooled {c[0]} {c[1]} 80", c[3], f"{k80:,} ({k80/n:.1%})")
    chk(f"pooled {c[0]} {c[1]} 95", c[4], f"{k95:,} ({k95/n:.1%})")
# numbers quoted in prose
for s_ in ["94.7%", "96.7%", "93.9% vs 95.0%", "83.9%", "37 of 45", "Apparel 82%", "Dammam 84%", "Jewelry 84%", "Abha 87%", "Hail 89%",
           "probability 2.4%", "30–175", "median 112", "180–185", "10–48", "median 27", "48–52", "2.0×", "1.8×", "1.53×", "8 of 12", "10 of 12", "64–73%"]:
    if s_ not in md:
        bad += 1; print("MISSING prose number", s_)
# prose facts recomputed
up = a[(a.evaluation == EV["backtest"]) & a.target_id.isin(["sector:Apparel", "sector:Jewelry", "city:Dammam", "city:Abha"])]
print("80% coverage of flagged four:", sorted(up.cover80.round(2)))
print("checked; mismatches:", bad)
