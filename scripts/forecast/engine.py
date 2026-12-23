"""Rolling-origin backtest + holdout engine (shared by monthly and weekly targets).

A7v2 changes:
  * no silent failures: a model error or a missing (NaN) forecast is recorded and the run stops
    with a list of the failing (target, model, fold) instead of being skipped;
  * holdout parameters are frozen at the FIRST holdout origin (A7 froze them one period later, so
    the first block's fit had seen the embargo month after its origin);
  * parallel execution over (target, design, model) tasks in worker processes.
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")  # one BLAS/OpenMP thread per worker process

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import time
from concurrent.futures import ProcessPoolExecutor, as_completed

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
    return dict(origins=origins, ks=ks, H=H, hold_start=hold_start, last=last, hold_origins=hold_origins,
                step=step)


def _score(pred, y, scale, cal_flag, model, fold, extra):
    rows, missing = [], []
    for _, r in pred.iterrows():
        yt = y.get(r.target, np.nan)
        if np.isnan(yt):
            continue  # target outside the data (holdout tail) -> not a forecast to score
        if np.isnan(r.q50):
            missing.append((model, str(fold), int(r.k)))
            continue
        p10, p50, p90 = np.exp(r.q10), np.exp(r.q50), np.exp(r.q90)
        met = C.point_metrics(yt, p50, p10, p90, scale)
        base = dict(model=model, fold=fold, h=int(r.k - C.EMBARGO), k=int(r.k), target_date=r.target,
                    y=yt, p10=p10, p50=p50, p90=p90, scale=scale,
                    is_ramadan_eid=int(cal_flag.get(r.target, 0)), **extra)
        rows.append(base | met)
    return rows, missing


def run_backtest(target_id, y, freq, factories, cal, flag_col, first_origin, train_start, pulse=(), log=print,
                 step=None):
    """factories: dict name -> (callable returning a fresh model, extra-dict).
    Returns (scored rows, protocol, failures). Every (fold, k) must produce a forecast."""
    P = protocol(y, freq, first_origin, step)
    ly = np.log(y[y.index >= train_start])
    m = 12 if freq == "M" else 52
    flag = cal[flag_col]
    out, failures = [], []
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
            except Exception as e:  # noqa: BLE001  (recorded, then the run fails loudly)
                failures.append(dict(target_id=target_id, model=name, fold=str(T), error=repr(e)[:300]))
                log(f"  ! {target_id} {name} {T:%Y-%m-%d}: {e}")
                continue
            rows, missing = _score(pred, y, scale, flag, name, T, {"target_id": target_id, **extra})
            failures += [dict(target_id=target_id, model=mm, fold=f, error=f"NaN forecast k={k}") for mm, f, k in missing]
            out += rows
        log(f"  {target_id:<34} {name:<26} {time.time() - t0:6.1f}s")
    return pd.DataFrame(out), P, failures


def run_holdout(target_id, y, freq, name, fac, extra, cal, flag_col, train_start, pulse=()):
    """Fit ONCE with data up to the first holdout origin (= hold_start - 1 - EMBARGO), freeze the
    parameters, roll the state through the holdout (origins in consecutive blocks, same leads as the
    backtest). Also a static path from the last pre-holdout period (state updated to hold_start - 1
    with the frozen parameters; leads 1..n_hold, no embargo - as in A7)."""
    P = protocol(y, freq, pd.Timestamp("2100-01-01"))
    m = 12 if freq == "M" else 52
    ly = np.log(y[y.index >= train_start])
    fit_end = P["hold_origins"][0]
    assert fit_end == P["hold_start"] - offs(freq)(C.EMBARGO + 1)
    tr = ly.loc[:fit_end]
    scale = C.mase_scale(np.exp(tr), m, pd.DatetimeIndex(pulse))
    n_hold = C.HOLDOUT_M if freq == "M" else C.HOLDOUT_W
    static_ks = list(range(1, n_hold + 1))
    static_origin = P["hold_start"] - offs(freq)(1)
    mdl = fac()
    if hasattr(mdl, "learner"):
        mdl.fit(tr, cal, ks=sorted(set(P["ks"]) | set(static_ks)))
    else:
        mdl.fit(tr, cal)
    flag = cal[flag_col]
    rows, missing = [], []
    for T in P["hold_origins"]:
        pred = mdl.predict(ly, T, P["ks"])
        pred = pred[(pred.target >= P["hold_start"]) & (pred.target <= P["last"])]
        r, mi = _score(pred, y, scale, flag, name, T, {"target_id": target_id, "mode": "rolling_frozen", **extra})
        rows += r
        missing += mi
    pred = mdl.predict(ly, static_origin, static_ks)
    r, mi = _score(pred, y, scale, flag, name, static_origin, {"target_id": target_id, **extra})
    rows += [x | {"mode": "static_path"} for x in r]
    missing += mi
    if missing:
        raise RuntimeError(f"holdout NaN forecasts for {target_id} {name}: {missing[:5]}")
    df = pd.DataFrame(rows)
    n_roll = int((df["mode"] == "rolling_frozen").sum())
    assert n_roll == n_hold, f"{target_id} {name}: {n_roll} holdout periods scored, expected {n_hold}"
    return df, P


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


# --------------------------------------------------------------------------- #
# Parallel tasks
# --------------------------------------------------------------------------- #
DESIGN_STEP = {"quarterly": None, "dense_4w": 4}


def bt_task(target_id: str, design: str, model_name: str):
    """One (target, fold design, model) backtest in a worker process."""
    import registry as G  # local import: worker processes build everything from names
    ts = G.target_series(target_id)
    fac = {model_name: G.factory(target_id, model_name)}
    logs = []
    df, P, fails = run_backtest(target_id, ts["y"], ts["freq"], fac, ts["cal"], ts["flag"], ts["first_origin"],
                                ts["t0"], ts["pulse"], log=logs.append, step=DESIGN_STEP[design])
    if len(df):
        df["fold_design"] = design
    meta = {k: (str(v) if not isinstance(v, list) else [str(x) for x in v]) for k, v in P.items()}
    return df, meta, fails, logs


def run_tasks(tasks: list[tuple[str, str, str]], n_jobs: int | None = None, log=print):
    """Run backtest tasks (target_id, design, model_name) in parallel; deterministic output order."""
    n_jobs = n_jobs or max(1, min(14, (os.cpu_count() or 2) - 2))
    res, metas, fails = {}, {}, []
    t0 = time.time()
    if n_jobs == 1:
        for t in tasks:
            res[t] = bt_task(*t)
    else:
        with ProcessPoolExecutor(max_workers=n_jobs) as ex:
            futs = {ex.submit(bt_task, *t): t for t in tasks}
            for i, f in enumerate(as_completed(futs), 1):
                t = futs[f]
                res[t] = f.result()
                for line in res[t][3]:
                    log(line)
                if i % 10 == 0 or i == len(tasks):
                    log(f"  .. {i}/{len(tasks)} tasks done ({time.time() - t0:.0f}s)")
    out = []
    for t in tasks:  # input order => reproducible row order
        df, meta, fl, _ = res[t]
        out.append(df)
        metas[f"{t[0]}|{t[1]}"] = meta
        fails += fl
    return pd.concat(out, ignore_index=True), metas, fails
