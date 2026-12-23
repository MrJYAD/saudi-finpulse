"""R2 forecast module - single entry point (A7; revised by A7v2).

    .venv\\Scripts\\python.exe -I scripts\\forecast\\run_all.py                   # everything (~12 min with 12 workers)
    .venv\\Scripts\\python.exe -I scripts\\forecast\\run_all.py --skip-backtests  # reuse _bt_*.parquet + splice cache (~2.5 min)
    .venv\\Scripts\\python.exe -I scripts\\forecast\\run_all.py --jobs 8          # worker processes (default cpu-2, max 14)

Order: backtests (national monthly + secondary monthly + weekly, one process pool) -> elasticity ->
peak weeks -> cashless scenarios -> final (ablation, best model, holdout, next-6-months) ->
changepoints -> splice impact (AUDIT-B D2) -> v1-vs-v2 comparison -> figures.
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import time

import pandas as pd

import backtest_monthly
import backtest_weekly
import cashless
import changepoints
import common as C
import compare_v1_v2
import elasticity
import engine as E
import figures
import final
import peaks
import splice


def step(name, fn, *a):
    t = time.time()
    print(f"== {name}", flush=True)
    r = fn(*a)
    print(f"   done in {time.time() - t:.0f}s", flush=True)
    return r


def _cost(task):
    tid, design, model = task
    w = 5.0 if model.startswith("lgbm") else 3.0 if model.startswith("sarimax") else 1.0
    w *= 3.0 if design == "dense_4w" else 1.0
    w *= 2.0 if tid == "national_weekly" else 1.0
    w *= 1.5 if any(a in model for a in ("A3", "A4", "A5")) else 1.0
    return -w


def run_backtests(n_jobs=None):
    backtest_monthly.select_order()
    tasks = backtest_monthly.tasks("all") + backtest_weekly.tasks()
    order = sorted(range(len(tasks)), key=lambda i: _cost(tasks[i]))
    df, metas, fails = E.run_tasks([tasks[i] for i in order], n_jobs)
    if fails:
        pd.DataFrame(fails).to_csv(C.OUT / "_bt_failures.csv", index=False)
        raise RuntimeError(f"{len(fails)} backtest failures, see _bt_failures.csv")
    nat = df.target_id == "national_monthly"
    wk = df.target_id == "national_weekly"
    backtest_monthly.write(df[nat].reset_index(drop=True), {k: v for k, v in metas.items() if k.startswith("national_monthly")},
                           "national")
    backtest_monthly.write(df[~nat & ~wk].reset_index(drop=True),
                           {k: v for k, v in metas.items() if not k.startswith("national_")}, "secondary")
    backtest_weekly.write(df[wk].reset_index(drop=True), {k: v for k, v in metas.items() if k.startswith("national_weekly")})
    print(f"   {len(tasks)} tasks, {len(df)} scored forecasts", flush=True)


def main():
    jobs = None
    if "--jobs" in _sys.argv:
        jobs = int(_sys.argv[_sys.argv.index("--jobs") + 1])
    skip = "--skip-backtests" in _sys.argv
    if not skip:
        step("backtests (national monthly, secondary monthly, weekly)", run_backtests, jobs)
    step("elasticity", elasticity.main)
    step("peak weeks", peaks.main)
    step("cashless scenarios", cashless.main)
    step("final: ablation, best model, holdout, forecast", final.main)
    step("changepoints", changepoints.main)
    step("splice impact (AUDIT-B D2)", splice.main, skip, jobs)
    step("v1 vs v2 comparison", compare_v1_v2.main)
    step("figures", figures.main)


if __name__ == "__main__":
    main()
