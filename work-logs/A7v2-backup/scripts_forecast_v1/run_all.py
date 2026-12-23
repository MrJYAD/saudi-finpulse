"""R2 forecast module - single entry point.

    .venv\\Scripts\\python.exe -I scripts\\forecast\\run_all.py            # everything (~1 h on a laptop)
    .venv\\Scripts\\python.exe -I scripts\\forecast\\run_all.py --skip-backtests   # reuse _bt_*.parquet

Order: backtests (national monthly, secondary monthly, weekly) -> elasticity -> peak weeks ->
cashless scenarios -> final (ablation, best model, holdout, next-6-months) -> changepoints -> figures.
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import time

import backtest_monthly
import backtest_weekly
import cashless
import changepoints
import elasticity
import figures
import final
import peaks


def step(name, fn, *a):
    t = time.time()
    print(f"== {name}", flush=True)
    fn(*a)
    print(f"   done in {time.time() - t:.0f}s", flush=True)


def main():
    if "--skip-backtests" not in _sys.argv:
        step("backtest national monthly", backtest_monthly.main, "national")
        step("backtest secondary monthly", backtest_monthly.main, "secondary")
        step("backtest weekly", backtest_weekly.main)
    step("elasticity", elasticity.main)
    step("peak weeks", peaks.main)
    step("cashless scenarios", cashless.main)
    step("final: ablation, best model, holdout, forecast", final.main)
    step("changepoints", changepoints.main)
    step("figures", figures.main)


if __name__ == "__main__":
    main()
