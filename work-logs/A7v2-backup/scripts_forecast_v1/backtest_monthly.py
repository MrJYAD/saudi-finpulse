"""Monthly backtests: national POS (full ablation x COVID handling x model family) and the
secondary sector/city panel (compact model set)."""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import json
import sys

import pandas as pd

import common as C
import engine as E
from models import ETS, Direct, SarimaxCal, SNaive, select_sarima_order

PULSE = C.COVID_PULSE


def national_factories(order, sorder):
    f = {"snaive": (lambda: SNaive("M", PULSE), dict(learner="snaive", ablation="-", covid="mask")),
         "ets": (lambda: ETS("M", PULSE), dict(learner="ets", ablation="-", covid="impute"))}
    for cov in ("mask", "dummy"):
        for lvl in C.ABLATIONS:
            cols = C.ablation_cols_m(lvl)
            f[f"sarimax|{lvl}|{cov}"] = (
                (lambda cols=cols, cov=cov: SarimaxCal(cols, "M", order, sorder, cov, PULSE)),
                dict(learner="sarimax", ablation=lvl, covid=cov))
            f[f"ridge|{lvl}|{cov}"] = (
                (lambda cols=cols, cov=cov: Direct(cols, "ridge", "M", cov, PULSE)),
                dict(learner="ridge", ablation=lvl, covid=cov))
            f[f"lgbm|{lvl}|{cov}"] = (
                (lambda cols=cols, cov=cov: Direct(cols, "lgbm", "M", cov, PULSE)),
                dict(learner="lgbm", ablation=lvl, covid=cov))
    return f


SECONDARY_BREAK = [pd.Timestamp("2024-01-01")]  # hist grid (2016-2023) -> portal grid (2024+)


def secondary_factories():
    full = C.ablation_cols_m("A3_+payday")
    o, so = (0, 1, 1), (0, 1, 1, 12)  # airline model: no per-series order search
    return {
        "snaive": (lambda: SNaive("M", PULSE), dict(learner="snaive", ablation="-", covid="mask")),
        "sarimax|A0_none|mask": (lambda: SarimaxCal([], "M", o, so, "mask", PULSE, SECONDARY_BREAK),
                                 dict(learner="sarimax", ablation="A0_none", covid="mask")),
        "sarimax|A3_+payday|mask": (lambda: SarimaxCal(full, "M", o, so, "mask", PULSE, SECONDARY_BREAK),
                                    dict(learner="sarimax", ablation="A3_+payday", covid="mask")),
        "ridge|A0_none|mask": (lambda: Direct([], "ridge", "M", "mask", PULSE, SECONDARY_BREAK),
                               dict(learner="ridge", ablation="A0_none", covid="mask")),
        "ridge|A3_+payday|mask": (lambda: Direct(full, "ridge", "M", "mask", PULSE, SECONDARY_BREAK),
                                  dict(learner="ridge", ablation="A3_+payday", covid="mask")),
    }


def secondary_targets():
    t = {}
    for s in C.SECTORS:
        y, meta = C.sector_monthly(s)
        t["sector:" + s] = (y, meta)
    for c in C.CITIES:
        y, meta = C.city_monthly(c)
        t["city:" + c] = (y, meta)
    return t


def main(which="all"):
    cal = C.cal_monthly_features()
    res, meta = [], {}
    if which in ("all", "national"):
        y = C.national_monthly()
        y = y[y.index >= C.TRAIN_START_M]
        init = __import__("numpy").log(y.loc[:C.FIRST_ORIGIN_M])
        best, grid = select_sarima_order(init, cal, "M", PULSE)
        grid.to_csv(C.OUT / "sarima_order_grid.csv", index=False)
        order, sorder = best[0], best[1]
        print("SARIMA order (initial window AIC):", order, sorder)
        meta["national_sarima_order"] = [list(order), list(sorder)]
        df, P = E.run_backtest("national_monthly", y, "M", national_factories(order, sorder), cal,
                               "ramadan_eid_month", C.FIRST_ORIGIN_M, C.TRAIN_START_M, PULSE)
        meta["national_protocol"] = {k: (str(v) if not isinstance(v, list) else [str(x) for x in v]) for k, v in P.items()}
        res.append(df)
    if which in ("all", "secondary"):
        for tid, (y, m) in secondary_targets().items():
            df, P = E.run_backtest(tid, y, "M", secondary_factories(), cal, "ramadan_eid_month",
                                   C.FIRST_ORIGIN_M, pd.Timestamp("2016-01-01"), PULSE)
            meta[tid] = m | {"holdout_start": str(P["hold_start"].date()), "last": str(P["last"].date())}
            res.append(df)
    out = pd.concat(res, ignore_index=True)
    out.to_parquet(C.OUT / f"_bt_monthly_{which}.parquet", index=False)
    (C.OUT / f"_bt_monthly_{which}_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    return out


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "all")
