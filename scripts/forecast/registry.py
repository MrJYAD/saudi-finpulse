"""Targets and model factories addressed by *name*, so backtest tasks are picklable strings and can
run in parallel worker processes (A7v2). Replaces the factory/target helpers that A7 spread over
backtest_monthly.py, backtest_weekly.py and final.py (same model specifications)."""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import json

import numpy as np
import pandas as pd

import common as C
from models import ETS, Direct, SarimaxCal, SNaive

NATIONAL_TARGETS = ("national_monthly", "national_weekly")
SECONDARY_BREAK = [C.SPLICE_SEAM]               # hist grid (2016-2023) -> portal grid (2024+)
FIRST_ORIGIN_W = pd.Timestamp("2023-01-01")     # >= 2 years after weekly training start (52-week lags)
ORDER_FILE = C.OUT / "_sarima_order.json"
SECONDARY_LEVELS = ("A0_none", "A3_+payday", "A4_+school")   # A3 kept for a like-for-like v1 comparison


def secondary_ids() -> list[str]:
    return ["sector:" + s for s in C.SECTORS] + ["city:" + c for c in C.CITIES]


def all_target_ids() -> list[str]:
    return list(NATIONAL_TARGETS) + secondary_ids()


_TS_CACHE: dict = {}


def target_series(tid: str) -> dict:
    """y (training start applied), freq, calendar features, Ramadan/Eid flag column, train start, pulse."""
    if tid in _TS_CACHE:
        return _TS_CACHE[tid]
    if tid == "national_monthly":
        y = C.national_monthly()
        out = dict(y=y[y.index >= C.TRAIN_START_M], freq="M", cal=C.cal_monthly_features(), flag="ramadan_eid_month",
                   t0=C.TRAIN_START_M, pulse=C.pulse_for(tid), first_origin=C.FIRST_ORIGIN_M)
    elif tid == "national_weekly":
        out = dict(y=C.weekly_total(), freq="W", cal=C.cal_weekly_features(), flag="ramadan_eid_week",
                   t0=C.WEEKLY_TRAIN_START, pulse=pd.DatetimeIndex([]), first_origin=FIRST_ORIGIN_W)
    else:
        kind, name = tid.split(":", 1)
        y, _ = C.sector_monthly(name) if kind == "sector" else C.city_monthly(name)
        t0 = C.TRAIN_START_M
        out = dict(y=y[y.index >= t0], freq="M", cal=C.cal_monthly_features(), flag="ramadan_eid_month",
                   t0=t0, pulse=C.pulse_for(tid), first_origin=C.FIRST_ORIGIN_M)
    _TS_CACHE[tid] = out
    return out


def sarima_order():
    meta = json.loads(ORDER_FILE.read_text())
    return tuple(meta["order"]), tuple(meta["seasonal_order"])


def model_names(tid: str) -> list[str]:
    if tid == "national_monthly":
        return ["snaive", "ets"] + [f"{l}|{a}|{c}" for c in ("mask", "dummy") for a in C.ABLATIONS
                                    for l in ("sarimax", "ridge", "lgbm")]
    if tid == "national_weekly":
        return ["snaive", "ets"] + [f"{l}|{a}|exclude" for a in C.ABLATIONS for l in ("sarimax", "ridge", "lgbm")]
    return ["snaive"] + [f"{l}|{a}|mask" for l in ("sarimax", "ridge") for a in SECONDARY_LEVELS]


def factory(tid: str, name: str):
    """-> (callable returning a fresh model, extra-dict of labels)."""
    ts = target_series(tid)
    pulse = ts["pulse"]
    if tid == "national_weekly":
        if name == "snaive":
            return (lambda: SNaive("W", ())), dict(learner="snaive", ablation="-", covid="exclude")
        if name == "ets":
            return (lambda: ETS("W", ())), dict(learner="ets", ablation="-", covid="exclude")
        learner, lvl, cov = name.split("|")
        cols = C.ablation_cols_w(lvl)
        extra = dict(learner=learner, ablation=lvl, covid=cov)
        if learner == "sarimax":  # ARIMA(1,1,1) + Fourier (in 'gregorian') + calendar counts
            return (lambda: SarimaxCal(cols, "W", (1, 1, 1), (0, 0, 0, 0), "mask", ())), extra
        return (lambda: Direct(cols, learner, "W", "mask", ())), extra
    if name == "snaive":
        return (lambda: SNaive("M", pulse)), dict(learner="snaive", ablation="-", covid="mask")
    if name == "ets":
        return (lambda: ETS("M", pulse)), dict(learner="ets", ablation="-", covid="impute")
    learner, lvl, cov = name.split("|")
    cols = C.ablation_cols_m(lvl)
    extra = dict(learner=learner, ablation=lvl, covid=cov)
    if tid == "national_monthly":
        order, sorder = sarima_order()
        if learner == "sarimax":
            return (lambda: SarimaxCal(cols, "M", order, sorder, cov, pulse)), extra
        return (lambda: Direct(cols, learner, "M", cov, pulse)), extra
    # secondary panel: airline model (no per-series order search) + scheme-break step at the seam
    if learner == "sarimax":
        return (lambda: SarimaxCal(cols, "M", (0, 1, 1), (0, 1, 1, 12), cov, pulse, SECONDARY_BREAK)), extra
    return (lambda: Direct(cols, learner, "M", cov, pulse, SECONDARY_BREAK)), extra


def twin_a0(name: str) -> str | None:
    p = name.split("|")
    return "|".join([p[0], "A0_none", p[2]]) if len(p) == 3 else None


def log_y(tid: str) -> pd.Series:
    ts = target_series(tid)
    return np.log(ts["y"][ts["y"].index >= ts["t0"]])
