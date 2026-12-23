"""Monthly backtests: national POS (full ablation x COVID handling x model family) and the
secondary sector/city panel (compact model set). A7v2: tasks run in parallel (engine.run_tasks);
model specifications live in registry.py.

    .venv\\Scripts\\python.exe -I scripts\\forecast\\backtest_monthly.py [national|secondary|all]
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import json
import sys

import numpy as np
import pandas as pd

import common as C
import engine as E
import registry as G
from models import select_sarima_order


def select_order():
    """SARIMA order by AIC on the INITIAL training window only (..2021-12), as in A7."""
    y = G.target_series("national_monthly")["y"]
    init = np.log(y.loc[:C.FIRST_ORIGIN_M])
    best, grid = select_sarima_order(init, C.cal_monthly_features(), "M", C.pulse_for("national_monthly"))
    grid.to_csv(C.OUT / "sarima_order_grid.csv", index=False)
    G.ORDER_FILE.write_text(json.dumps({"order": list(best[0]), "seasonal_order": list(best[1]), "aic": best[2],
                                        "window": f"{y.index.min():%Y-%m}..{C.FIRST_ORIGIN_M:%Y-%m}"}, indent=1))
    print("SARIMA order (initial window AIC):", best[0], best[1], flush=True)
    return best


def tasks(which: str) -> list[tuple[str, str, str]]:
    t = []
    if which in ("all", "national"):
        t += [("national_monthly", "quarterly", m) for m in G.model_names("national_monthly")]
    if which in ("all", "secondary"):
        t += [(tid, "quarterly", m) for tid in G.secondary_ids() for m in G.model_names(tid)]
    return t


def write(df: pd.DataFrame, metas: dict, which: str):
    df.to_parquet(C.OUT / f"_bt_monthly_{which}.parquet", index=False)
    (C.OUT / f"_bt_monthly_{which}_meta.json").write_text(json.dumps(metas, indent=1, default=str))


def main(which="all", n_jobs=None):
    if which in ("all", "national"):
        select_order()
    df, metas, fails = E.run_tasks(tasks(which), n_jobs)
    if fails:
        pd.DataFrame(fails).to_csv(C.OUT / f"_bt_monthly_{which}_failures.csv", index=False)
        raise RuntimeError(f"{len(fails)} backtest failures, see _bt_monthly_{which}_failures.csv")
    if which == "all":
        for part, mask in (("national", df.target_id == "national_monthly"), ("secondary", df.target_id != "national_monthly")):
            write(df[mask], {k: v for k, v in metas.items() if (k.startswith("national_monthly")) == (part == "national")}, part)
    else:
        write(df, metas, which)
    return df


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "all")
