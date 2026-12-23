"""Weekly national POS backtest (stitched canonical W1/W2/W3 series, Sun-Sat weeks).

Weeks before 2020-08-02 (COVID reopening + June-2020 VAT pull-forward) are excluded from
training (exclusion variant only: the weekly series starts inside the COVID window).
SARIMAX here is ARIMA(1,1,1) + annual Fourier (K=4, in the 'gregorian' group) + calendar
counts: a 52-lag seasonal ARIMA is too slow/unstable on ~5 years of data.
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import json

import pandas as pd

import common as C
import engine as E
from models import ETS, Direct, SarimaxCal, SNaive

FIRST_ORIGIN_W = pd.Timestamp("2023-01-01")  # >= 2 years after training start (needs 52-week lags)


def factories():
    f = {"snaive": (lambda: SNaive("W", ()), dict(learner="snaive", ablation="-", covid="exclude")),
         "ets": (lambda: ETS("W", ()), dict(learner="ets", ablation="-", covid="exclude"))}
    for lvl in C.ABLATIONS:
        cols = C.ablation_cols_w(lvl)
        f[f"sarimax|{lvl}|exclude"] = ((lambda cols=cols: SarimaxCal(cols, "W", (1, 1, 1), (0, 0, 0, 0), "mask", ())),
                                       dict(learner="sarimax", ablation=lvl, covid="exclude"))
        f[f"ridge|{lvl}|exclude"] = ((lambda cols=cols: Direct(cols, "ridge", "W", "mask", ())),
                                     dict(learner="ridge", ablation=lvl, covid="exclude"))
        f[f"lgbm|{lvl}|exclude"] = ((lambda cols=cols: Direct(cols, "lgbm", "W", "mask", ())),
                                    dict(learner="lgbm", ablation=lvl, covid="exclude"))
    return f


def main():
    """Primary: quarterly (13-week) origins as in the plan. Supplementary 'dense' run with
    4-week origins, because quarterly origins x h=1..8 hit only ~5 Ramadan/Eid weeks."""
    y = C.weekly_total()
    cal = C.cal_weekly_features()
    df, P = E.run_backtest("national_weekly", y, "W", factories(), cal, "ramadan_eid_week",
                           FIRST_ORIGIN_W, C.WEEKLY_TRAIN_START, ())
    df["fold_design"] = "quarterly"
    dd, _ = E.run_backtest("national_weekly", y, "W", factories(), cal, "ramadan_eid_week",
                           FIRST_ORIGIN_W, C.WEEKLY_TRAIN_START, (), step=4)
    dd["fold_design"] = "dense_4w"
    df = pd.concat([df, dd], ignore_index=True)
    df.to_parquet(C.OUT / "_bt_weekly.parquet", index=False)
    (C.OUT / "_bt_weekly_meta.json").write_text(json.dumps(
        {k: (str(v) if not isinstance(v, list) else [str(x) for x in v]) for k, v in P.items()}, indent=1))
    return df


if __name__ == "__main__":
    main()
