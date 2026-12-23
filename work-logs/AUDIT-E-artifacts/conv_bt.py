import os
for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "1"
import sys, warnings
sys.stdout.reconfigure(encoding="utf-8"); warnings.filterwarnings("ignore")
sys.path.insert(0, r".\scripts\forecast")
import numpy as np, pandas as pd, registry as G, engine as E, sigtests as S, common as C
import models as M
from statsmodels.tsa.statespace.sarimax import SARIMAX
def fit_more(self, ly, cal):
    y = self._endog(ly); X = self._exog(cal, y.index); obs = y.notna()
    keep = [c for c in X.columns if X.loc[obs, c].std() > 1e-9]; self.keep = keep
    self.res = SARIMAX(y, exog=X[keep] if keep else None, order=self.order, seasonal_order=self.sorder,
                       enforce_stationarity=False, enforce_invertibility=False).fit(disp=False, maxiter=2000)
    self.cal = cal; return self
M.SarimaxCal.fit = fit_more
tid = "national_monthly"; ts = G.target_series(tid)
res = {}
for name in ("sarimax|A0_none|mask", "sarimax|A2_+hijri|mask", "sarimax|A3_+payday|mask"):
    df, P, f = E.run_backtest(tid, ts["y"], "M", {name: G.factory(tid, name)}, ts["cal"], ts["flag"], ts["first_origin"], ts["t0"], ts["pulse"], log=lambda *a: None)
    res[name] = df.set_index(["fold", "k"])
old = pd.read_parquet(C.OUT / "_bt_monthly_national.parquet")
for name, d in res.items():
    o = old[old.model == name].set_index(["fold", "k"])
    print(f"{name:<26} backtest MASE published={o.mase.mean():.4f} maxiter2000={d.mase.mean():.4f} | max|p50 change|={float((d.p50 - o.p50.reindex(d.index)).abs().div(d.y).max())*100:.2f}%")
for a, b, sub in (("sarimax|A2_+hijri|mask", "sarimax|A0_none|mask", 1), ("sarimax|A3_+payday|mask", "sarimax|A0_none|mask", None)):
    j = res[a][["target_date", "abs_err", "is_ramadan_eid"]].join(res[b][["abs_err"]].rename(columns={"abs_err": "abs_err_b"})).reset_index()
    if sub is not None: j = j[j.is_ramadan_eid == sub]
    r = S.compare(j, "abs_err", "abs_err_b", 3, cluster=j.groupby("target_date").target_date.first().dt.year)
    print(f"{a} vs A0 subset={'RE' if sub else 'all'}: MAE change {r['mae_change_pct']:.2f}% CI[{r['mae_change_ci_lo']:.1f},{r['mae_change_ci_hi']:.1f}] p={r['dm_p']:.4f} seasons {r['clusters_improved']}/{r['n_clusters']}")
