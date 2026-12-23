"""A12b: generate the markdown numbers for reports/forecast-methods.md and reports/calibration.md
from the marts / Space tables (no retyping). Prints markdown to stdout."""
import sys
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np, pandas as pd
from scipy import stats

ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[2])   # the finpulse folder
sc = pd.read_parquet(ROOT + r"\data\processed\marts\mart_pos_scorecard.parquet")
rel = pd.read_parquet(ROOT + r"\space\data\space_model_reliability.parquet")

EV = {"backtest_quarterly": "backtest", "holdout_rolling_frozen": "holdout"}
b = sc[sc.model_role == "best"].copy()
assert b.cover95.notna().all() and (b.band95_method != "").all()
b["k80"] = (b.cover80 * b.n).round().astype(int)
b["k95"] = (b.cover95 * b.n).round().astype(int)
assert np.allclose(b.k80 / b.n, b.cover80) and np.allclose(b.k95 / b.n, b.cover95)

def short(lbl):
    return lbl.split(": ", 1)[-1]

def mlab(m):
    if "|" not in m:
        return {"snaive": "seasonal naive"}.get(m, m)
    learner, abl, covid = m.split("|")
    lname = {"sarimax": "SARIMAX", "ridge": "Ridge", "snaive": "seasonal naive"}.get(learner, learner)
    a = {"A0_none": "no calendar", "A1_+greg": "+Gregorian", "A2_+hijri": "+Hijri", "A3_+payday": "+payday",
         "A4_+school": "+school", "A5_+official": "+official"}.get(abl, abl)
    return lname if learner == "snaive" else f"{lname} {a}" if a == "no calendar" else f"{lname} {a}"

print("## FORECAST: national rows (subset all)\n")
print("| target | evaluation | selected model | n | MASE | sMAPE % | MAPE % | RMSE (SAR mn) | in 80% band | in 95% band | width 80% / 95% (% of median) |")
print("|---|---|---|---|---|---|---|---|---|---|---|")
a = b[b.subset == "all"]
for tid in ["national_monthly", "national_weekly"]:
    for ev in ["backtest_quarterly", "holdout_rolling_frozen"]:
        r = a[(a.target_id == tid) & (a.evaluation == ev)].iloc[0]
        print(f"| {short(r.target_label) if ':' in r.target_label else r.target_label} | {EV[ev]} | {mlab(r.model)} | {r.n} | {r.mase:.3f} | {r.smape:.2f} | {r.mape:.2f} | {r.rmse_sar_mn:,.0f} | {r.k80}/{r.n} ({r.cover80:.0%}) | {r.k95}/{r.n} ({r.cover95:.0%}) | {r.width80_pct:.1f} / {r.width95_pct:.1f} |")

print("\n## FORECAST: pooled coverage over all 22 selected models, by subset\n")
print("| evaluation | subset | forecasts | in 80% band | in 95% band |")
print("|---|---|---|---|---|")
for ev in ["backtest_quarterly", "holdout_rolling_frozen"]:
    for sub in ["all", "ramadan_eid", "normal"]:
        s = b[(b.evaluation == ev) & (b.subset == sub)]
        n, k80, k95 = s.n.sum(), s.k80.sum(), s.k95.sum()
        print(f"| {EV[ev]} | {sub} | {n:,} | {k80:,} ({k80/n:.1%}) | {k95:,} ({k95/n:.1%}) |")

print("\n## FORECAST: panel (20 sector/city series), subset all\n")
pan = a[~a.target_id.str.startswith("national")]
assert len(pan) == 40
for ev in ["backtest_quarterly", "holdout_rolling_frozen"]:
    s = pan[pan.evaluation == ev]
    lo95 = s.sort_values(["cover95", "target_id"]).iloc[0]
    print(f"{EV[ev]}: n per series {sorted(s.n.unique())}; MAPE median {s.mape.median():.2f} (range {s.mape.min():.2f}-{s.mape.max():.2f}); "
          f"80% cov median {s.cover80.median():.0%} (range {s.cover80.min():.0%}-{s.cover80.max():.0%}); "
          f"95% cov median {s.cover95.median():.0%} (range {s.cover95.min():.0%}-{s.cover95.max():.0%}); lowest 95%: {short(lo95.target_label)} {lo95.k95}/{lo95.n}; "
          f"at 100%: {(s.cover95 == 1).sum()} of 20; width95 median {s.width95_pct.median():.1f}%")

# binomial lower 2.5% quantile under independence
for n in [45, 12, 96, 52]:
    q = stats.binom.ppf(0.025, n, 0.95)
    print(f"binom n={n} p=0.95: ppf(0.025) = {q:.0f} ({q/n:.1%}); P(X<=q)={stats.binom.cdf(q, n, 0.95):.4f}; P(X<=q-1)={stats.binom.cdf(q-1, n, 0.95):.4f} ({(q-1)/n:.1%})")

print("\n## FORECAST: per series (subset all)\n")
print("| series | selected model | backtest MAPE % | backtest in 80% / 95% band | holdout MAPE % | holdout in 80% / 95% band |")
print("|---|---|---|---|---|---|")
order = ["national_monthly", "national_weekly"] + sorted(pan.target_id.unique(), key=lambda t: (not t.startswith("sector"), t))
for tid in order:
    bt = a[(a.target_id == tid) & (a.evaluation == "backtest_quarterly")].iloc[0]
    ho = a[(a.target_id == tid) & (a.evaluation == "holdout_rolling_frozen")].iloc[0]
    def cell(r):
        f80 = f"{r.cover80:.0%}"; f95 = f"{r.cover95:.0%}"
        if r.cover95 < 0.90: f95 = f"**{f95}**"
        return f"{f80} / {f95}"
    print(f"| {bt.target_label} | {mlab(bt.model)} | {bt.mape:.2f} | {cell(bt)} | {ho.mape:.2f} | {cell(ho)} |")

print("\n## FORECAST: band95 methods\n")
print(b.groupby("band95_method").size())
w = a[a.target_id == "national_weekly"]
for _, r in w.iterrows():
    print(EV[r.evaluation], "weekly width ratio 95/80 =", round(r.width95_pct / r.width80_pct, 3), "Gaussian:", round(stats.norm.ppf(0.975) / stats.norm.ppf(0.9), 3))
m = a[a.target_id == "national_monthly"]
for _, r in m.iterrows():
    print(EV[r.evaluation], "monthly width ratio 95/80 =", round(r.width95_pct / r.width80_pct, 3))

print("\n\n## CALIBRATION: reliability per head\n")
h = rel.drop_duplicates(["head_id", "calibration"]).sort_values(["head_order", "calibration"], ascending=[True, False])
print("| question | T | ECE, 15 equal-width bins: before → after | change [95% CI] | ECE, 10 equal-mass bins: before → after | change [95% CI] | largest bin gap (equal-mass): before → after |")
print("|---|---|---|---|---|---|---|")
for hid, g in rel.groupby("head_id", sort=False):
    g = g.sort_values("head_order")
    be = g[g.calibration == "before"]; af = g[g.calibration == "after"]
    r0, r1 = be.iloc[0], af.iloc[0]
    gb = be.loc[be.gap.abs().idxmax()]; ga = af.loc[af.gap.abs().idxmax()]
    T = r1.temperature
    tn = r1.temperature_note
    print(f"| {r0.head_en} | {T:.2f} ({tn}) | {r0.ece_equal_width:.3f} [{r0.ece_equal_width_ci_lo:.3f}, {r0.ece_equal_width_ci_hi:.3f}] → {r1.ece_equal_width:.3f} [{r1.ece_equal_width_ci_lo:.3f}, {r1.ece_equal_width_ci_hi:.3f}] "
          f"| {r1.ece_change_equal_width:+.3f} [{r1.ece_change_equal_width_ci_lo:+.3f}, {r1.ece_change_equal_width_ci_hi:+.3f}] "
          f"| {r0.ece_equal_mass:.3f} [{r0.ece_equal_mass_ci_lo:.3f}, {r0.ece_equal_mass_ci_hi:.3f}] → {r1.ece_equal_mass:.3f} [{r1.ece_equal_mass_ci_lo:.3f}, {r1.ece_equal_mass_ci_hi:.3f}] "
          f"| {r1.ece_change_equal_mass:+.3f} [{r1.ece_change_equal_mass_ci_lo:+.3f}, {r1.ece_change_equal_mass_ci_hi:+.3f}] "
          f"| {gb.gap:+.3f} → {ga.gap:+.3f} |")
print()
print("rows", rel.shape, "n_test", rel.n_test.unique(), "n_boot", rel.n_boot.unique(), "n_bins", rel.n_bins.unique(), "n_in_bin", sorted(rel.n_in_bin.unique()))
# friction detail
f = rel[rel.head_id == rel.head_id.iloc[0]]
print(f[["calibration", "bin", "n_in_bin", "mean_confidence", "accuracy", "accuracy_ci_lo", "accuracy_ci_hi", "gap"]].round(3).to_string())
# Wilson half-width range (all heads)
hw = (rel.accuracy_ci_hi - rel.accuracy_ci_lo) / 2
print("Wilson half-width range all bins:", round(hw.min(), 3), round(hw.max(), 3))
# per head: share of bins whose Wilson CI excludes the bin's mean confidence
for (hid, cal), g in rel.groupby(["head_id", "calibration"], sort=False):
    out = ((g.mean_confidence < g.accuracy_ci_lo) | (g.mean_confidence > g.accuracy_ci_hi)).sum()
    print(hid, cal, "bins whose 95% CI excludes mean confidence:", out, "of", len(g), "| min conf", round(g.conf_min.min(), 3))
for _, r in rel.drop_duplicates("head_id").iterrows():
    print(r.head_id, "|", r.note)
