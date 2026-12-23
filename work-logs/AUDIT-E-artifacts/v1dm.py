import sys
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np, pandas as pd
from scipy import stats
P = r".\data\processed\forecast\_v1"
a1 = pd.read_csv(P + r"\ablation.csv")
r = a1[(a1.target_id == "national_monthly") & (a1.learner == "ridge") & (a1.covid == "dummy") & (a1.ablation == "A2_+hijri") & (a1.subset == "ramadan_eid")]
print(r[["n", "mase", "mae_reduction_vs_A0_pct", "dm_p_vs_A0"]].to_string(index=False))
bt = pd.read_parquet(P + r"\_bt_monthly_national.parquet")
g = bt[(bt.learner == "ridge") & (bt.covid == "dummy")]
a = g[g.ablation == "A2_+hijri"].set_index(["fold", "k"]); b = g[g.ablation == "A0_none"].set_index(["fold", "k"])
j = a[["target_date", "abs_err", "is_ramadan_eid"]].join(b[["abs_err"]].rename(columns={"abs_err": "b"}))
j = j[j.is_ramadan_eid == 1].sort_values("target_date")
d = (j.abs_err - j.b).values; n = len(d); e = d - d.mean()
gam = [e @ e / n] + [(e[k:] @ e[:-k]) / n for k in (1, 2)]
rect = gam[0] + 2 * gam[1] + 2 * gam[2]
print(f"n={n} gamma0={gam[0]:.3e} rectangular(2 lags)={rect:.3e} ratio={rect/gam[0]:.4f}")
for L in (2,):
    lrv = gam[0] + 2 * sum((1 - k / (L + 1)) * gam[k] for k in range(1, L + 1))
    h = L + 1; dm = d.mean() / np.sqrt(lrv / n) * np.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    print(f"Bartlett L={L}: p={2 * stats.t.sf(abs(dm), n - 1):.3f}")
gm = [np.mean((d[k:] - d.mean()) * (d[:n - k] - d.mean())) for k in range(3)]
print("v1 normalisation (mean over n-k): ratio (g0+2g1+2g2)/g0 = %.4f" % ((gm[0] + 2 * gm[1] + 2 * gm[2]) / gm[0]))
