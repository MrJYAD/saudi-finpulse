"""AUDIT-E leakage test: for each model class, forecasts at origin T must not change when every
observation after T is replaced by garbage (x 3 + noise). Uses the project's registry/models."""
import os
for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "1"
import sys, warnings
sys.stdout.reconfigure(encoding="utf-8")
warnings.filterwarnings("ignore")
sys.path.insert(0, r".\scripts\forecast")
import numpy as np, pandas as pd
import registry as G, engine as E, common as C
rng = np.random.default_rng(1)
cases = [
    ("national_monthly", ["snaive", "ets", "sarimax|A3_+payday|mask", "sarimax|A2_+hijri|dummy", "ridge|A3_+payday|mask", "lgbm|A4_+school|dummy"], pd.Timestamp("2023-06-01")),
    ("national_weekly", ["snaive", "ets", "sarimax|A4_+school|exclude", "ridge|A4_+school|exclude", "lgbm|A3_+payday|exclude"], pd.Timestamp("2024-04-07")),
    ("sector:Hotels", ["snaive", "sarimax|A4_+school|mask", "ridge|A0_none|mask", "ridge|A3_+payday|mask"], pd.Timestamp("2024-06-01")),
]
worst = 0.0
for tid, models, T in cases:
    ts = G.target_series(tid)
    ly = G.log_y(tid)
    bad = ly.copy(); post = bad.index > T
    bad[post] = bad[post] * 3 + rng.normal(0, 5, post.sum())
    P = E.protocol(ts["y"], ts["freq"], ts["first_origin"])
    ks = P["ks"]
    for name in models:
        fac, _ = G.factory(tid, name)
        outs = []
        for series in (ly, bad):
            m = fac()
            tr = series.loc[:T]
            if hasattr(m, "learner"):
                m.fit(tr, ts["cal"], ks=ks)
            else:
                m.fit(tr, ts["cal"])
            outs.append(m.predict(series, T, ks)[["q10", "q50", "q90"]].values)
        d = float(np.nanmax(np.abs(outs[0] - outs[1])))
        worst = max(worst, d)
        print(f"{tid:<18} {name:<28} origin {T:%Y-%m-%d} ks={ks[0]}..{ks[-1]}  max|diff| = {d:.2e}  nan={int(np.isnan(outs[0]).sum())}")
# holdout path: frozen parameters + rolling state must not see beyond each origin
tid, name = "national_monthly", "sarimax|A3_+payday|mask"
ts = G.target_series(tid); fac, extra = G.factory(tid, name)
y = ts["y"]; yb = y.copy()
cut = pd.Timestamp("2026-04-01")  # corrupt everything after the 3rd holdout origin
yb[yb.index > cut] = yb[yb.index > cut] * 1.5
h1, _ = E.run_holdout(tid, y, "M", name, fac, extra, ts["cal"], ts["flag"], ts["t0"], ts["pulse"])
h2, _ = E.run_holdout(tid, yb, "M", name, fac, extra, ts["cal"], ts["flag"], ts["t0"], ts["pulse"])
a = h1[h1["mode"] == "rolling_frozen"].set_index(["fold", "k"]).p50
b = h2[h2["mode"] == "rolling_frozen"].set_index(["fold", "k"]).p50
dd = (a - b).abs()
print("holdout rolling: max|p50 diff| for origins <= 2026-04:", float(dd[dd.index.get_level_values(0) <= cut].max()),
      "| origins > 2026-04 (should differ):", float(dd[dd.index.get_level_values(0) > cut].max()))
print("WORST backtest diff:", worst)
