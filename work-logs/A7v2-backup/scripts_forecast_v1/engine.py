"""Rolling-origin backtest + holdout engine (shared by monthly and weekly targets)."""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import time

import numpy as np
import pandas as pd

import common as C


def offs(freq):
    return (lambda n: pd.DateOffset(months=n)) if freq == "M" else (lambda n: pd.Timedelta(weeks=n))


def protocol(y: pd.Series, freq: str, first_origin: pd.Timestamp, step: int | None = None):
    """Folds: expanding window, quarterly origins (13 weeks for weekly), leads k = EMBARGO + h.
    Holdout = last 12 months / 52 weeks, never touched by the backtest."""
    o = offs(freq)
    H = C.H_M if freq == "M" else C.H_W
    step = step or (3 if freq == "M" else 13)
    n_hold = C.HOLDOUT_M if freq == "M" else C.HOLDOUT_W
    last = y.dropna().index.max()
    hold_start = last - o(n_hold - 1)
    ks = [C.EMBARGO + h for h in H]
    origins, T = [], first_origin
    while T + o(max(ks)) < hold_start:
        origins.append(T)
        T = T + o(step)
    # holdout origins: consecutive blocks so every holdout period is scored once per block
    block = len(H)
    hold_origins, T = [], hold_start - o(C.EMBARGO + 1)
    while T + o(C.EMBARGO + 1) <= last:
        hold_origins.append(T)
        T = T + o(block)
    return dict(origins=origins, ks=ks, H=H, hold_start=hold_start, last=last, hold_origins=hold_origins)


def _score(pred, y, scale, cal_flag, model, fold, extra):
    rows = []
    for _, r in pred.iterrows():
        yt = y.get(r.target, np.nan)
        if np.isnan(yt) or np.isnan(r.q50):
            continue
        p10, p50, p90 = np.exp(r.q10), np.exp(r.q50), np.exp(r.q90)
        met = C.point_metrics(yt, p50, p10, p90, scale)
        base = dict(model=model, fold=fold, h=int(r.k - C.EMBARGO), k=int(r.k), target_date=r.target,
                    y=yt, p10=p10, p50=p50, p90=p90, scale=scale,
                    is_ramadan_eid=int(cal_flag.get(r.target, 0)), **extra)
        rows.append(base | met)
    return rows


def run_backtest(target_id, y, freq, factories, cal, flag_col, first_origin, train_start, pulse=(), log=print, step=None):
    """factories: dict name -> (callable returning a fresh model, extra-dict)."""
    P = protocol(y, freq, first_origin, step)
    ly = np.log(y[y.index >= train_start])
    m = 12 if freq == "M" else 52
    flag = cal[flag_col]
    out = []
    for name, (fac, extra) in factories.items():
        t0 = time.time()
        for T in P["origins"]:
            tr = ly.loc[:T]
            scale = C.mase_scale(np.exp(tr), m, pd.DatetimeIndex(pulse))
            try:
                mdl = fac()
                if hasattr(mdl, "learner"):
                    mdl.fit(tr, cal, ks=P["ks"])
                else:
                    mdl.fit(tr, cal)
                pred = mdl.predict(ly, T, P["ks"])
            except Exception as e:  # noqa: BLE001
                log(f"  ! {target_id} {name} {T:%Y-%m-%d}: {e}")
                continue
            out += _score(pred, y, scale, flag, name, T, {"target_id": target_id, **extra})
        log(f"  {target_id:<28} {name:<26} {time.time() - t0:5.1f}s", flush=True)
    return pd.DataFrame(out), P


def run_holdout(target_id, y, freq, name, fac, extra, cal, flag_col, train_start, pulse=(), static_ks=None):
    """Fit ONCE on everything before the holdout, freeze parameters, roll the state through the
    holdout (origins in consecutive blocks, same leads as the backtest). Also a static path from
    the last pre-holdout month (leads 1..n_hold)."""
    P = protocol(y, freq, pd.Timestamp("2100-01-01"))
    o = offs(freq)
    m = 12 if freq == "M" else 52
    ly = np.log(y[y.index >= train_start])
    fit_end = P["hold_start"] - o(1)
    tr = ly.loc[:fit_end]
    scale = C.mase_scale(np.exp(tr), m, pd.DatetimeIndex(pulse))
    n_hold = C.HOLDOUT_M if freq == "M" else C.HOLDOUT_W
    static_ks = static_ks or list(range(1, n_hold + 1))
    mdl = fac()
    if hasattr(mdl, "learner"):
        mdl.fit(tr, cal, ks=sorted(set(P["ks"]) | set(static_ks)))
    else:
        mdl.fit(tr, cal)
    flag = cal[flag_col]
    rows = []
    for T in P["hold_origins"]:
        pred = mdl.predict(ly, T, P["ks"])
        pred = pred[(pred.target >= P["hold_start"]) & (pred.target <= P["last"])]
        rows += _score(pred, y, scale, flag, name, T, {"target_id": target_id, "mode": "rolling_frozen", **extra})
    pred = mdl.predict(ly, fit_end, static_ks)
    rows += [r | {"mode": "static_path"} for r in _score(pred, y, scale, flag, name, fit_end,
                                                           {"target_id": target_id, **extra})]
    return pd.DataFrame(rows), P


def summarize(df, by=("target_id", "model")):
    g = df.groupby(list(by))
    s = g.agg(n=("mase", "size"), mase=("mase", "mean"), smape=("smape", "mean"),
              pinball10=("pinball10", "mean"), pinball50=("pinball50", "mean"), pinball90=("pinball90", "mean"),
              cover80=("cover80", "mean"), width80_pct=("width80_pct", "mean"))
    return s.reset_index()


def long_metrics(df):
    keep = ["target_id", "model", "covid", "ablation", "learner", "fold", "h", "k", "target_date", "is_ramadan_eid"]
    keep = [c for c in keep if c in df.columns]
    mets = ["mase", "smape", "pinball10", "pinball50", "pinball90", "cover80", "abs_err", "width80_pct"]
    return df.melt(id_vars=keep, value_vars=mets, var_name="metric", value_name="value")
