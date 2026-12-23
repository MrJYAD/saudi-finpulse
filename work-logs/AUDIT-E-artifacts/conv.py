import os
for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "1"
import sys, warnings
sys.stdout.reconfigure(encoding="utf-8"); warnings.filterwarnings("ignore")
sys.path.insert(0, r".\scripts\forecast")
import numpy as np, pandas as pd, registry as G, engine as E
out = []
for tid, name in (("national_monthly", "sarimax|A3_+payday|mask"), ("national_monthly", "sarimax|A0_none|mask"), ("national_monthly", "sarimax|A2_+hijri|mask")):
    ts = G.target_series(tid); ly = G.log_y(tid); P = E.protocol(ts["y"], "M", ts["first_origin"])
    fac, _ = G.factory(tid, name)
    ends = list(P["origins"]) + [E.protocol(ts["y"], "M", pd.Timestamp("2100-01-01"))["hold_origins"][0], ly.index.max()]
    conv = []
    for T in ends:
        m = fac().fit(ly.loc[:T], ts["cal"]); conv.append(bool(m.res.mle_retvals.get("converged", False)))
    print(f"{name:<26} fits={len(conv)} converged={sum(conv)} | backtest folds not converged: {[str(t.date()) for t, c in zip(ends[:-2], conv[:-2]) if not c]} | holdout fit converged={conv[-2]} | full refit converged={conv[-1]}")
# does more iterations change the holdout result for the best model?
tid, name = "national_monthly", "sarimax|A3_+payday|mask"
ts = G.target_series(tid)
from models import SarimaxCal
import models as M
orig = M.SarimaxCal.fit
def fit_more(self, ly, cal):
    from statsmodels.tsa.statespace.sarimax import SARIMAX
    y = self._endog(ly); X = self._exog(cal, y.index); obs = y.notna()
    keep = [c for c in X.columns if X.loc[obs, c].std() > 1e-9]; self.keep = keep
    self.res = SARIMAX(y, exog=X[keep] if keep else None, order=self.order, seasonal_order=self.sorder,
                       enforce_stationarity=False, enforce_invertibility=False).fit(disp=False, maxiter=2000)
    self.cal = cal; return self
fac, extra = G.factory(tid, name)
h0, _ = E.run_holdout(tid, ts["y"], "M", name, fac, extra, ts["cal"], ts["flag"], ts["t0"], ts["pulse"])
M.SarimaxCal.fit = fit_more
h1, _ = E.run_holdout(tid, ts["y"], "M", name, fac, extra, ts["cal"], ts["flag"], ts["t0"], ts["pulse"])
M.SarimaxCal.fit = orig
r0 = h0[h0["mode"] == "rolling_frozen"].mase.mean(); r1 = h1[h1["mode"] == "rolling_frozen"].mase.mean()
print(f"holdout MASE best model: maxiter=200 -> {r0:.4f}; maxiter=2000 -> {r1:.4f}")
