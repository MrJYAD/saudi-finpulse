"""AUDIT-E: does the (look-ahead) splice ratio change secondary-panel model selection? Recompute the snaive and
Ridge backtests for every sector under alternative ratios (seam_year = chosen, q1_2024, jan_feb_2024, a7_bridge17)."""
import os
for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "1"
import sys, warnings
sys.stdout.reconfigure(encoding="utf-8")
warnings.filterwarnings("ignore")
sys.path.insert(0, r".\scripts\forecast")
import numpy as np, pandas as pd
import common as C, engine as E, registry as G
summ = pd.read_csv(C.OUT / "backtest_summary.csv")
best = __import__("json").loads((C.OUT / "best_models.json").read_text())
rows = []
for name in C.SECTORS:
    tid = "sector:" + name
    s = summ[summ.target_id == tid].set_index("model").mase
    for method in ("seam_year", "q1_2024", "jan_feb_2024", "a7_bridge17"):
        y, _ = C.sector_monthly(name, method)
        y = y[y.index >= C.TRAIN_START_M]
        r = dict(sector=name, method=method)
        for mdl in ("snaive", "ridge|A0_none|mask"):
            fac = {mdl: G.factory(tid, mdl)}
            df, _, fails = E.run_backtest(tid, y, "M", fac, C.cal_monthly_features(), "ramadan_eid_month", C.FIRST_ORIGIN_M,
                                          C.TRAIN_START_M, C.pulse_for(tid), log=lambda *a, **k: None)
            assert not fails
            r[mdl] = df.mase.mean()
        r["best_sarimax_published"] = s[[m for m in s.index if m.startswith("sarimax")]].min()
        r["published_best"] = best[tid]
        rows.append(r)
d = pd.DataFrame(rows)
pd.set_option("display.width", 220)
print(d.round(4).to_string(index=False))
