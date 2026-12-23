"""A12b one-off check: for EVERY selected SARIMAX model (18 series), re-fit each quarterly backtest fold and the frozen
holdout fit, and compare statsmodels' 95% interval (conf_int(alpha=0.05)) and median with the band that
build_marts_a8a.band95_selected derives from the stored 80% band. The build itself re-checks national_monthly only.

Run from the project root:  .venv\\Scripts\\python.exe -I work-logs\\A12b-artifacts\\verify_band95_sarimax_all.py
"""
import os
import sys
import time
from pathlib import Path

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "forecast"))
import warnings  # noqa: E402

warnings.filterwarnings("ignore")  # statsmodels convergence chatter; the fits are the run's own
import build_marts_a8a as A  # noqa: E402

I = A.load_inputs()
checks: dict = {}
band = A.band95_selected(I, checks)
worst_all, t0 = 0.0, time.time()
for tid in sorted(I["best"]):
    name = I["best"][tid]
    if not name.startswith("sarimax"):
        continue
    for ev in ("backtest_quarterly", "holdout_rolling_frozen"):
        der = band[(band.target_id == tid) & (band.evaluation == ev)][["fold", "k", "p025", "p975"]]
        src = I["bt"][I["bt"].fold_design == "quarterly"] if ev.startswith("backtest") else I["ho"][I["ho"]["mode"] == "rolling_frozen"]
        p50 = src[(src.target_id == tid) & (src.model == name)][["fold", "k", "p50"]]
        der = der.merge(p50, on=["fold", "k"], validate="1:1")
        w = A._sarimax_band95_check(tid, name, ev, der)
        worst_all = max(worst_all, w)
        print(f"{tid:38s} {ev:24s} n={len(der):3d} max rel diff {w:.1e}", flush=True)
print(f"ALL 18 SARIMAX series: max relative difference {worst_all:.2e} ({time.time() - t0:.0f}s); "
      f"PASS" if worst_all < 1e-8 else "FAIL")
