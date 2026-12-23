import os
for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "1"
import sys, warnings
sys.path.insert(0, r".\scripts\forecast")

def task(name, method, mdl):
    import warnings; warnings.filterwarnings("ignore")
    import common as C, engine as E, registry as G
    tid = "sector:" + name
    y, _ = C.sector_monthly(name, method); y = y[y.index >= C.TRAIN_START_M]
    df, _, fails = E.run_backtest(tid, y, "M", {mdl: G.factory(tid, mdl)}, C.cal_monthly_features(), "ramadan_eid_month",
                                  C.FIRST_ORIGIN_M, C.TRAIN_START_M, C.pulse_for(tid), log=lambda *a, **k: None)
    assert not fails
    return name, method, mdl, float(df.mase.mean())

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8"); warnings.filterwarnings("ignore")
    from concurrent.futures import ProcessPoolExecutor
    import pandas as pd
    models = ["snaive", "sarimax|A0_none|mask", "sarimax|A3_+payday|mask", "sarimax|A4_+school|mask", "ridge|A0_none|mask", "ridge|A3_+payday|mask", "ridge|A4_+school|mask"]
    tasks = [(n, m, md) for n in ("Construction", "Recreation & Culture") for m in ("seam_year", "q1_2024") for md in models]
    with ProcessPoolExecutor(max_workers=14) as ex:
        res = list(ex.map(task, *zip(*tasks)))
    d = pd.DataFrame(res, columns=["sector", "method", "model", "mase"])
    simp = {"snaive": 0, "ets": 1, "sarimax": 2, "ridge": 3, "lgbm": 4}
    for (s, m), g in d.groupby(["sector", "method"]):
        g = g.assign(simp=g.model.str.split("|").str[0].map(simp))
        best = g[g.mase <= g.mase.min() * 1.01].sort_values(["simp", "mase"]).iloc[0]
        print(f"{s:<22} {m:<10} " + " ".join(f"{r.model.replace('|mask','')}={r.mase:.4f}" for r in g.itertuples()) + f"  -> pick {best.model}")
