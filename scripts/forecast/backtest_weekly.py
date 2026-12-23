"""Weekly national POS backtest (stitched canonical W1/W2/W3 series, Sun-Sat weeks).

Weeks before 2020-08-02 (COVID reopening + June-2020 VAT pull-forward) are excluded from
training (the weekly series starts inside the COVID window). SARIMAX here is ARIMA(1,1,1) +
annual Fourier (K=4, in the 'gregorian' group) + calendar counts: a 52-lag seasonal ARIMA is too
slow/unstable on ~5 years of data. Primary design: quarterly (13-week) origins as in the plan;
supplementary 'dense_4w' design (4-week origins) because quarterly origins x h=1..8 hit only a
handful of Ramadan/Eid weeks. A7v2: tasks run in parallel; specs in registry.py.
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import json

import pandas as pd

import common as C
import engine as E
import registry as G

DESIGNS = ("quarterly", "dense_4w")


def tasks() -> list[tuple[str, str, str]]:
    return [("national_weekly", d, m) for d in DESIGNS for m in G.model_names("national_weekly")]


def write(df: pd.DataFrame, metas: dict):
    df.to_parquet(C.OUT / "_bt_weekly.parquet", index=False)
    (C.OUT / "_bt_weekly_meta.json").write_text(json.dumps(metas, indent=1, default=str))


def main(n_jobs=None):
    df, metas, fails = E.run_tasks(tasks(), n_jobs)
    if fails:
        pd.DataFrame(fails).to_csv(C.OUT / "_bt_weekly_failures.csv", index=False)
        raise RuntimeError(f"{len(fails)} weekly backtest failures")
    write(df, metas)
    return df


if __name__ == "__main__":
    main()
