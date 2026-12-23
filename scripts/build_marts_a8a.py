"""A8a marts: Tab 2 (POS engine), changepoint -> law attribution, Tab 3 bridge (calendar side).

Scope: only marts that do NOT depend on review labels. Nothing here reads or writes
data/processed/labeling/. Inputs are the ACCEPTED forecast outputs (A7v2, audited by AUDIT-E), the
calendar tables, the law corpus (local; law text is parsed in memory and NEVER written out) and
law_decisions. Outputs: data/processed/marts/<mart>.parquet + DuckDB views of the same name.

Marts (one row grain each; every number carries an n and a definition; AUDIT-E caveats in `caveat`):
  mart_pos_fan_chart                actual history + 6-month / 8-week forecasts with 80% AND 95% bands
  mart_pos_scorecard                backtest (quarterly design) + holdout scores per target x model x subset,
                                    vs seasonal naive (ratio + DM test for the best model); MAPE / RMSE, and
                                    95% coverage of the selected model (A12b)
  mart_pos_regime_errors            Ramadan/Eid vs normal periods, wide, per target x evaluation x model role
  mart_pos_calendar_ablation        ablation.csv + the holdout score of the same model + headline flags
  mart_pos_elasticity_city_monthly  city (and national) monthly calendar elasticities, three % readings
  mart_pos_elasticity_sector_weekly sector (and national) weekly calendar elasticities, three % readings
  mart_pos_cashless_scenarios       Vision 2030 cashless paths (observed + 3 scenarios), 2016..2030
  mart_pos_cashless_summary         one row per basis x scenario: share now and in Dec-2030
  mart_pos_headlines                the AUDIT-E "safe headline" numbers, recomputed from the marts
  mart_law_calendar                 dated legal events in the corpus (issue / estimated effective / amendment)
  mart_changepoint_law_attribution  changepoint x law events in [T-1 period, T] (temporal co-occurrence only)
  mart_bridge_calendar_weeks        Tab 3 calendar side: Sun-Sat weeks with salary/Ramadan/Eid peaks + join keys

Law attribution check: data/reference/law_attribution/mcp_verification_a8a.csv is a hand-written log of the
Saudi Laws MCP checks (search_laws_tool / read_law_tool) for every candidate in the cut (rank 1 or relevance
>= 0.4). The build fails if a candidate in the cut has no log row or a log row matches no candidate.

95% bands (A7v2 stored only the 80% band):
  * SARIMAX: the interval is Gaussian on the log scale (statsmodels), so the 95% band follows exactly from
    the stored 10/50/90% quantiles: sigma = (ln p90 - ln p10) / (2 z0.90); p2.5/p97.5 = p50 exp(-/+ z0.975 sigma).
    Checked against a refit of national_monthly (statsmodels conf_int(alpha=0.05)).
  * Ridge (direct) and seasonal naive: empirical residual quantiles, so the 95% band needs the 2.5/97.5%
    quantiles of the SAME residual sample. The best model is refit with the project's own code (deterministic)
    and the run asserts that the refit reproduces forecast_next's p10/p50/p90 before the 95% quantiles are used.
  * A12b: the same two rules give the 95% band of the SELECTED model of every target in each quarterly backtest
    fold and in the rolling-frozen holdout (band95_selected): SARIMAX exact (every national_monthly fold is also
    re-fitted and compared with statsmodels); ridge / seasonal naive re-fitted per origin with the engine's fold
    plan, asserting that the refit reproduces the stored p10/p50/p90. mart_pos_scorecard gains mape, rmse_sar_mn
    (all models) and cover95, width95_pct, band95_method (selected models only). No stored forecast, selected
    model or existing scorecard number changes.

Determinism: sorted rows, fixed dtypes, no timestamps in any output; the manifest stores SHA-256 per file.
Usage: .venv\\Scripts\\python.exe -I scripts\\build_marts_a8a.py [--out DIR] [--no-duckdb]
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import hashlib
import importlib.metadata
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "forecast"))  # python -I drops the script dir

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from hijridate import Hijri
from scipy import stats
from sklearn.model_selection import TimeSeriesSplit

import common as C          # scripts/forecast/common.py (A7v2, accepted)
import common_window as CW  # scripts/common_window.py (review analysis windows; constants only)
import engine as E          # scripts/forecast/engine.py: the backtest / holdout fold plan (protocol), reused by A12b
import registry as G
import sigtests as S
from models import Direct, SNaive, _targets

FC = ROOT / "data" / "processed" / "forecast"
LAWS = ROOT / "data" / "processed" / "laws"
CALD = ROOT / "data" / "processed" / "calendar"
RAWLAWS = ROOT / "data" / "raw" / "laws"
MCP_REF = ROOT / "data" / "reference" / "law_attribution" / "mcp_verification_a8a.csv"
DB = ROOT / "finpulse.duckdb"
BACKUP = ROOT / "work-logs" / "A8a-backup"
BUILT_BY = "scripts/build_marts_a8a.py (A8a)"

Z80 = float(stats.norm.ppf(0.90))
Z95 = float(stats.norm.ppf(0.975))

# --------------------------------------------------------------------------------------------- caveats
CAV = {
    "monthly_holdout": "Monthly calendar gain is NOT confirmed on the 2026 holdout: the no-calendar SARIMA scored "
                       "MASE {a0:.3f} vs {best:.3f} for the selected calendar model (calendar {chg:+.0f}% MAE, p={p:.2f}). "
                       "Never show a monthly calendar gain without this sentence (AUDIT-E headline 4).",
    "holdout_use": "Holdout is lightly used, not pristine: viewed three times; one monthly specification change "
                   "(Founding-Day term) came after a look and made the reported monthly score worse (AUDIT-E E-2).",
    "splice": "Sector history before 2024-01 is put on the 2024+ portal scale with a seam-year ratio built from "
              "2023-24 data (look-ahead for backtest folds before 2025; holdout unaffected). Under the Q1-2024 ratio the "
              "seasonal-naive picks for Construction (0.581 vs 0.588) and Recreation (0.728 vs 0.721) flip to SARIMAX: "
              "treat those picks as a toss-up; Furniture's ratio drifts, so its cross-seam levels are approximate "
              "(AUDIT-E E-10).",
    "prelim": "The last 3 weekly data points (2026-11-29, 2026-12-06, 2026-12-13) are preliminary (may be revised); "
              "the weekly forecast origin is one of them.",
    "proj_cal": "2027 calendar inputs (Hijri announcements, official holidays, school year 2027/28) are projections.",
    "hotels": "Hotels May-2018 (value 1,713.6 SAR mn on a normal transaction count) looks like an untreated source "
              "spike (AUDIT-E E-12); the Feb-2019 spike is masked.",
    "direct_intervals": "Direct-model (Ridge/LightGBM) intervals are inner-CV residual quantiles and can exclude their "
                        "own median when residuals are one-signed (104 of 15,850 backtest rows; 0 in the holdout and "
                        "in forecast_next; AUDIT-E E-13).",
    "dense": "Supplementary design (origins every 4 weeks): used only for the Ramadan/Eid split and the ablation "
             "figure; model selection uses the quarterly design.",
    "school": "The +school-holiday gain is small: -3.5% MAE (p=0.29) in the primary quarterly design, -7% (p~0.08) only "
              "in the supplementary dense design (AUDIT-E E-8).",
    "per_day": "Per-day % depends on the reading. The stored convention exp(c)-1 is exact only if the event filled the "
               "whole {period}; it overstates gains and understates drops of short events. For sector/city effects "
               "show the range across readings (AUDIT-E E-1).",
    "one_day": "One-day event: quote the typical-days reading (or the whole-week effect exp(c/7)-1), never the "
               "full-week-equivalent reading.",
    "linear_impossible": "The linear reading is below -100% (impossible): use the typical-days reading.",
    "cashless": "Scenarios, not forecasts. ATM cash withdrawals stand in for cash; the shares are not SAMA's official "
                "e-payment indicator; the trend band covers slope uncertainty only (a lower bound on uncertainty).",
    "count_basis": "Count basis uses cash-withdrawal transaction counts only (banks + mada).",
    "small_holdout_re": "Holdout Ramadan/Eid subsets are small (3 months monthly, 7 weeks weekly).",
    "changepoint": "Changepoints are a descriptive scan of full-sample one-step residuals (holdout included). Law "
                   "matches are TEMPORAL CO-OCCURRENCE ONLY, not evidence of causation; an empty match is a valid result.",
}

# --------------------------------------------------------------------------------------------- labels
EFFECT_LABEL = {
    "ramadan_days_1_19": "Ramadan days 1-19", "ramadan_last10": "Ramadan last 10 nights",
    "eid_fitr": "Eid al-Fitr holiday (rule window)", "post_eid_shawwal_5_14": "Post-Eid (Shawwal 5-14)",
    "pre_adha_dhulhijjah_1_8": "Pre-Adha (Dhu al-Hijjah 1-8)", "eid_adha": "Eid al-Adha holiday (rule window)",
    "post_payday_days": "Days on/after payday (within the month)", "school_break_non_summer": "K-12 non-summer break days",
    "school_summer_break": "K-12 summer break days", "payday_week": "Salary (payday) week",
    "week_after_payday": "Week after payday", "national_day_observed": "National Day (observed day off)",
    "founding_day_observed": "Founding Day (observed day off)",
}
ONE_DAY_EFFECTS = {"national_day_observed", "founding_day_observed"}


def target_label(tid: str) -> str:
    if tid == "national_monthly":
        return "National POS value, monthly"
    if tid == "national_weekly":
        return "National POS value, weekly (Sun-Sat)"
    kind, name = tid.split(":", 1)
    return f"{kind.capitalize()}: {name}"


def dim_type(tid: str) -> str:
    return "national" if tid.startswith("national") else tid.split(":", 1)[0]


def model_label(name: str) -> str:
    if name == "snaive":
        return "Seasonal naive"
    if name == "ets":
        return "ETS (damped additive trend, additive seasonality)"
    lr, ab, cv = name.split("|")
    lr_l = {"sarimax": "SARIMAX", "ridge": "Ridge (direct)", "lgbm": "LightGBM (direct)"}[lr]
    cv_l = {"mask": "COVID months masked", "dummy": "COVID pulse dummies", "exclude": "weeks before 2020-08-02 excluded"}[cv]
    return f"{lr_l}, calendar {C.ABLATION_LABEL[ab]} ({cv_l})"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------------------------- inputs
INPUT_FILES = [
    FC / "best_models.json", FC / "forecast_next.parquet", FC / "backtest_predictions.parquet",
    FC / "backtest_summary.csv", FC / "backtest_summary_by_regime.csv", FC / "holdout_predictions.parquet",
    FC / "holdout_scores.csv", FC / "holdout_tests.csv", FC / "ablation.csv", FC / "elasticity.parquet",
    FC / "cashless_scenarios.parquet", FC / "changepoints.parquet", FC / "peak_weeks.parquet", FC / "targets.csv",
    CALD / "cal_daily.parquet", CALD / "cal_events.parquet", LAWS / "articles.parquet", LAWS / "law_decisions.parquet",
    LAWS / "banking_subset.csv", RAWLAWS / "laws_catalog.json", ROOT / "data" / "processed" / "macro" / "series_v2.parquet",
]


def load_inputs() -> dict:
    I = {
        "best": json.loads((FC / "best_models.json").read_text()),
        "fn": pd.read_parquet(FC / "forecast_next.parquet"),
        "bt": pd.read_parquet(FC / "backtest_predictions.parquet"),
        "bt_sum": pd.read_csv(FC / "backtest_summary.csv"),
        "bt_sum_re": pd.read_csv(FC / "backtest_summary_by_regime.csv"),
        "ho": pd.read_parquet(FC / "holdout_predictions.parquet"),
        "ho_sc": pd.read_csv(FC / "holdout_scores.csv"),
        "ho_t": pd.read_csv(FC / "holdout_tests.csv"),
        "abl": pd.read_csv(FC / "ablation.csv"),
        "el": pd.read_parquet(FC / "elasticity.parquet"),
        "cash": pd.read_parquet(FC / "cashless_scenarios.parquet"),
        "cp": pd.read_parquet(FC / "changepoints.parquet"),
        "pk": pd.read_parquet(FC / "peak_weeks.parquet"),
        "targets": pd.read_csv(FC / "targets.csv"),
    }
    for k in ("bt", "ho"):
        for c in ("fold", "target_date"):
            I[k][c] = pd.to_datetime(I[k][c]).astype("datetime64[ns]")
    I["fn"]["period_start"] = pd.to_datetime(I["fn"].period_start).astype("datetime64[ns]")
    I["fn"]["origin"] = pd.to_datetime(I["fn"].origin).astype("datetime64[ns]")
    return I


def metrics_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Per-forecast metrics, same formulas as common.point_metrics (vectorised)."""
    y, p10, p50, p90, sc = df.y, df.p10, df.p50, df.p90, df.scale
    e50 = y - p50

    def pin(q, tau):
        e = y - q
        return np.maximum(tau * e, (tau - 1) * e) / sc

    return df.assign(abs_err=e50.abs(), mase=e50.abs() / sc, smape=200 * e50.abs() / (y.abs() + p50.abs()),
                     pinball10=pin(p10, 0.1), pinball50=pin(p50, 0.5), pinball90=pin(p90, 0.9),
                     cover80=((p10 <= y) & (y <= p90)).astype(float), width80_pct=100 * (p90 - p10) / y)


def horizons(tid: str) -> int:
    return len(C.H_W) if tid == "national_weekly" else len(C.H_M)


def subset_rows(df: pd.DataFrame, subset: str) -> pd.DataFrame:
    if subset == "all":
        return df
    return df[df.is_ramadan_eid == (1 if subset == "ramadan_eid" else 0)]


def compare_pair(df: pd.DataFrame, model_a: str, model_b: str, tid: str, subset: str, keys=("fold", "k")) -> dict:
    """MAE change of model_a vs model_b (each target period counted once), corrected DM test, block-bootstrap CI,
    target years improved (project's audited sigtests.compare)."""
    a = df[df.model == model_a].set_index(list(keys))
    b = df[df.model == model_b].set_index(list(keys))[["abs_err"]].rename(columns={"abs_err": "abs_err_b"})
    j = subset_rows(a.join(b, how="inner").reset_index(), subset)
    if len(j) < 3:
        return {}
    cl = j.groupby("target_date").target_date.first().dt.year
    r = S.compare(j, "abs_err", "abs_err_b", horizons(tid), cluster=cl)
    return r | {"n_pairs": len(j)}


# ============================================================================================ 1. fan chart
class Direct95(Direct):
    """Direct.fit (scripts/forecast/models.py) + the 2.5/97.5% quantiles of the SAME inner-CV residual sample.
    The body is a copy of Direct.fit; build_fan_chart asserts that it reproduces forecast_next exactly."""

    def fit(self, ly, cal, ks=None):
        self.cal, self.fit_end = cal, ly.dropna().index.max()
        self.models, self.q95 = {}, {}
        ks = ks or ([1, 2, 3, 4, 5, 6] if self.freq == "M" else list(range(1, 10)))
        for k in ks:
            f, y, bad = self._design(ly, cal, k)
            ok = f.notna().all(axis=1) & y.notna() & ~bad & (f.index <= self.fit_end)
            X, Y = f[ok], y[ok]
            mdl = self._learner().fit(X.values, Y.values)
            res = []
            for tr, te in TimeSeriesSplit(n_splits=5).split(X):
                if len(tr) < 24:
                    continue
                mm = self._learner().fit(X.values[tr], Y.values[tr])
                res.extend(Y.values[te] - mm.predict(X.values[te]))
            res = np.asarray(res) if len(res) >= 10 else Y.values - mdl.predict(X.values)
            self.models[k] = (mdl, list(f.columns), np.quantile(res, 0.1), np.quantile(res, 0.9), int(ok.sum()))
            self.q95[k] = (float(np.quantile(res, 0.025)), float(np.quantile(res, 0.975)), int(len(res)))
        return self


class SNaive95(SNaive):
    """SNaive.fit + 2.5/97.5% quantiles of the same de-medianed seasonal-difference sample."""

    def fit(self, ly, cal=None):
        super().fit(ly, cal)
        lag = ly.shift(self.m)
        d = (ly - lag).dropna()
        bad = d.index.isin(self.pulse) | pd.DatetimeIndex(d.index - pd.DateOffset(months=self.m) if self.freq == "M"
                                                          else d.index - pd.Timedelta(weeks=self.m)).isin(self.pulse)
        d = d[~bad]
        c = d - d.median()
        assert np.isclose(np.quantile(c, 0.1), self.q10) and np.isclose(np.quantile(c, 0.9), self.q90)
        self.q95 = (float(np.quantile(c, 0.025)), float(np.quantile(c, 0.975)), int(len(c)))
        return self


def _clone_as(obj, cls):
    new = cls.__new__(cls)
    new.__dict__.update(obj.__dict__)
    return new


def band95_refit(tid: str, name: str, fnt: pd.DataFrame) -> pd.DataFrame:
    """95% band for empirical-quantile models (ridge / snaive), reproducing forecast_next first."""
    ts = G.target_series(tid)
    fac, _ = G.factory(tid, name)
    ly = G.log_y(tid)
    n = len(fnt)
    ks = list(range(1, n + 1))
    base = fac()
    if isinstance(base, Direct):
        m = _clone_as(base, Direct95)
        m.fit(ly, ts["cal"], ks=ks)
        p = m.predict(ly, ly.index.max(), ks)
        r025 = np.array([m.q95[k][0] for k in ks])
        r975 = np.array([m.q95[k][1] for k in ks])
        n_band = np.array([m.q95[k][2] for k in ks])
        method = ("empirical: 2.5%/97.5% quantiles of the model's own inner time-series-CV residuals (5 splits, "
                  "training window only), the same residual sample as its 80% band; refit reproduces forecast_next")
    elif isinstance(base, SNaive):
        m = _clone_as(base, SNaive95)
        m.fit(ly, ts["cal"])
        p = m.predict(ly, ly.index.max(), ks)
        r025 = np.full(n, m.q95[0])
        r975 = np.full(n, m.q95[1])
        n_band = np.full(n, m.q95[2])
        method = ("empirical: 2.5%/97.5% quantiles of the de-medianed year-on-year log differences (COVID/outlier "
                  "pairs excluded), the same sample as the seasonal-naive 80% band; refit reproduces forecast_next")
    else:
        raise TypeError(f"{tid} {name}: not an empirical-quantile model")
    p = p.sort_values("k").reset_index(drop=True)
    f = fnt.sort_values("lead").reset_index(drop=True)
    for q, col in (("q10", "p10"), ("q50", "p50"), ("q90", "p90")):
        assert np.allclose(np.exp(p[q].values), f[col].values, rtol=1e-10, atol=0), f"{tid}: refit != forecast_next {col}"
    return pd.DataFrame({"lead": f.lead.values, "p025": np.exp(p.q50.values + r025), "p975": np.exp(p.q50.values + r975),
                         "n_band": n_band, "band95_method": method})


def band95_gaussian(fnt: pd.DataFrame, n_train: int) -> pd.DataFrame:
    l10, l50, l90 = np.log(fnt.p10.values), np.log(fnt.p50.values), np.log(fnt.p90.values)
    assert np.allclose(l90 - l50, l50 - l10, rtol=0, atol=1e-9), "SARIMAX interval not symmetric on the log scale"
    sig = (l90 - l10) / (2 * Z80)
    return pd.DataFrame({"lead": fnt.lead.values, "p025": np.exp(l50 - Z95 * sig), "p975": np.exp(l50 + Z95 * sig),
                         "n_band": n_train, "band95_method":
                         "exact: SARIMAX state-space interval is Gaussian on the log scale; 95% = p50 x exp(-/+ z0.975 sigma) "
                         "with sigma = (ln p90 - ln p10)/(2 z0.90) from the stored 80% band (checked vs a statsmodels refit)"})


def verify_sarimax_95(fn: pd.DataFrame, best: dict) -> float:
    """Refit national_monthly's SARIMAX with the project's code; compare conf_int(alpha=0.05) with the derived band."""
    tid = "national_monthly"
    name = best[tid]
    assert name.startswith("sarimax"), name
    ts = G.target_series(tid)
    fac, _ = G.factory(tid, name)
    ly = G.log_y(tid)
    mdl = fac().fit(ly, ts["cal"])
    fnt = fn[fn.target_id == tid].sort_values("lead")
    n = len(fnt)
    origin = ly.index.max()
    fidx = pd.DatetimeIndex(_targets(origin, list(range(1, n + 1)), "M"))
    Xf = mdl._exog(mdl.cal, fidx)
    fc = mdl.res.get_forecast(steps=n, exog=Xf[mdl.keep] if mdl.keep else None)
    mu, ci = fc.predicted_mean.values, fc.conf_int(alpha=0.05).values
    assert np.allclose(np.exp(mu), fnt.p50.values, rtol=1e-9), "SARIMAX refit != forecast_next p50"
    der = band95_gaussian(fnt, 0)
    rel = max(np.max(np.abs(np.exp(ci[:, 0]) / der.p025.values - 1)), np.max(np.abs(np.exp(ci[:, 1]) / der.p975.values - 1)))
    assert rel < 1e-8, f"derived 95% band differs from statsmodels by {rel}"
    return float(rel)


def calendar_tables():
    cm = C.cal_monthly_features().copy()
    cw = C.cal_weekly_features().copy()
    return cm, cw


def _event_markers_m(r) -> tuple[str, str]:
    d = r.days_in_month
    parts = [("ramadan_1_19", r.ram_main_share), ("ramadan_last10", r.last10_share), ("eid_fitr", r.eid_fitr_share),
             ("post_eid", r.post_eid_share), ("pre_adha", r.pre_adha_share), ("eid_adha", r.eid_adha_share),
             ("school_break", r.school_break_share), ("summer_break", r.summer_break_share),
             ("national_or_founding_day_off", r.ndfd_obs_share)]
    on = [(k, int(round(v * d))) for k, v in parts if v > 0]
    return "|".join(k for k, _ in on), "; ".join(f"{k}={n}d" for k, n in on)


def _event_markers_w(r) -> tuple[str, str]:
    parts = [("ramadan_1_19", r.ram_main_days), ("ramadan_last10", r.last10_days), ("eid_fitr", r.eid_fitr_days),
             ("post_eid", r.post_eid_days), ("pre_adha", r.pre_adha_days), ("eid_adha", r.eid_adha_days),
             ("school_break", r.school_break_days), ("summer_break", r.summer_break_days),
             ("national_day_off", r.natday_obs), ("founding_day_off", r.founding_obs)]
    on = [(k, int(v)) for k, v in parts if v > 0]
    flags = (["payday_week"] if r.has_payday > 0 else []) + (["week_after_payday"] if r.post_payday_week > 0 else [])
    return "|".join([k for k, _ in on] + flags), "; ".join([f"{k}={n}d" for k, n in on] + flags)


def build_fan_chart(I: dict, cm: pd.DataFrame, cw: pd.DataFrame, checks: dict) -> pd.DataFrame:
    best, fn = I["best"], I["fn"]
    bs = I["bt_sum"].set_index(["target_id", "model"])
    hs = I["ho_sc"]
    hs = hs[(hs["mode"] == "rolling_frozen") & (hs.subset == "all")].set_index(["target_id", "model"])
    tg = I["targets"].set_index("target_id")
    prelim = set(C.weekly_preliminary_weeks())
    d = C.cal_daily()
    proj_m = (d.school_calendar_projected | d.official_holiday_projected | (d.date.dt.year >= 2027)) \
        .groupby(d.date.dt.to_period("M").dt.to_timestamp()).max()
    ws = d.date - pd.to_timedelta((d.date.dt.dayofweek + 1) % 7, unit="D")
    proj_w = (d.school_calendar_projected | d.official_holiday_projected | (d.date.dt.year >= 2027)).groupby(ws).max()
    checks["sarimax_95_refit_max_rel_diff"] = verify_sarimax_95(fn, best)
    out = []
    for tid in sorted(best):
        name = best[tid]
        ts = G.target_series(tid)
        freq = ts["freq"]
        y = ts["y"][ts["y"].index >= ts["t0"]]
        pulse = set(ts["pulse"]) if freq == "M" else set()
        n_train = int(y.notna().sum() - sum(1 for t in y.index if t in pulse))
        fnt = fn[fn.target_id == tid].sort_values("lead").reset_index(drop=True)
        band = band95_gaussian(fnt, n_train) if name.startswith("sarimax") else band95_refit(tid, name, fnt)
        cal = cm if freq == "M" else cw
        mk = _event_markers_m if freq == "M" else _event_markers_w
        proj = proj_m if freq == "M" else proj_w
        tcav = []
        if tid == "national_monthly":
            tcav += ["monthly_holdout", "holdout_use"]
        if tid == "national_weekly":
            tcav += ["prelim", "holdout_use"]
        if tid.startswith("sector:"):
            tcav += ["splice"]
        if tid == "sector:Hotels":
            tcav += ["hotels"]
        if name.split("|")[0] in ("ridge", "lgbm"):
            tcav += ["direct_intervals"]
        bsr = bs.loc[(tid, name)]
        hsr = hs.loc[(tid, name)]
        common = dict(target_id=tid, target_label=target_label(tid), dimension_type=dim_type(tid), freq=freq,
                      model=name, model_label=model_label(name), unit="SAR mn",
                      series_note=f"{tg.loc[tid, 'series_ids']}; splice={tg.loc[tid, 'splice_method']} "
                                  f"(ratio {tg.loc[tid, 'splice_ratio']:.4f})",
                      n_train_obs=n_train, backtest_n=int(bsr.n), backtest_cover80=float(bsr.cover80),
                      backtest_mase=float(bsr.mase), holdout_n=int(hsr.n), holdout_cover80=float(hsr.cover80),
                      holdout_mase=float(hsr.mase))
        for t, v in y.items():
            em, cd = mk(cal.loc[t]) if t in cal.index else ("", "")
            out.append(common | dict(period_start=t, row_type="actual", lead=pd.NA, origin=pd.NaT, y_actual=float(v),
                                     p025=np.nan, p10=np.nan, p50=np.nan, p90=np.nan, p975=np.nan, n_band=pd.NA,
                                     band95_method="", is_ramadan_eid=int(cal.loc[t, ts["flag"]]) if t in cal.index else 0,
                                     event_markers=em, calendar_days=cd, is_masked_in_model=t in pulse,
                                     is_preliminary=t in prelim, calendar_projected=False,
                                     caveat_keys=[k for k in tcav if k != "proj_cal"]))
        fb = fnt.merge(band, on="lead", how="left", validate="1:1")
        for _, r in fb.iterrows():
            t = r.period_start
            em, cd = mk(cal.loc[t])
            cp = bool(proj.get(t, False))
            out.append(common | dict(period_start=t, row_type="forecast", lead=int(r.lead), origin=r.origin, y_actual=np.nan,
                                     p025=float(r.p025), p10=float(r.p10), p50=float(r.p50), p90=float(r.p90),
                                     p975=float(r.p975), n_band=int(r.n_band), band95_method=r.band95_method,
                                     is_ramadan_eid=int(r.is_ramadan_eid), event_markers=em, calendar_days=cd,
                                     is_masked_in_model=False, is_preliminary=False, calendar_projected=cp,
                                     caveat_keys=tcav + (["proj_cal"] if cp else [])))
    df = pd.DataFrame(out)
    last_actual = df[df.row_type == "actual"].groupby("target_id").period_start.max()
    df["is_last_actual"] = (df.row_type == "actual") & (df.period_start == df.target_id.map(last_actual))
    df["period_end"] = [(p + pd.offsets.MonthEnd(0)) if f == "M" else p + pd.Timedelta(days=6)
                        for p, f in zip(df.period_start, df.freq)]
    ho = I["ho_sc"]
    hm = ho[(ho.target_id == "national_monthly") & (ho["mode"] == "rolling_frozen") & (ho.subset == "all")].set_index("model")
    tt = I["ho_t"]
    t_tw = tt[(tt.target_id == "national_monthly") & (tt.vs == G.twin_a0(best["national_monthly"])) & (tt.subset == "all")].iloc[0]
    fmt = dict(a0=hm.loc[G.twin_a0(best["national_monthly"]), "mase"], best=hm.loc[best["national_monthly"], "mase"],
               chg=t_tw.mae_change_pct, p=t_tw.dm_p)
    df["caveat"] = [" ".join(CAV[k].format(**fmt) if k == "monthly_holdout" else CAV[k] for k in ks) for ks in df.caveat_keys]
    df = df.drop(columns=["caveat_keys"])
    df["definition"] = np.where(
        df.row_type == "actual",
        "y_actual = observed POS value (SAR mn) of the modelled series (sector history before 2024-01 x seam-year splice "
        "ratio; see series_note). is_masked_in_model = COVID pulse / flagged outlier, skipped by the model.",
        "p50 = median forecast (SAR mn) of the best model by backtest MASE, refit on all data up to `origin`; "
        "p10-p90 = 80% interval; p025-p975 = 95% interval (band95_method). n_band = observations behind the band "
        "(SARIMAX: training observations; Ridge: inner-CV residuals for that lead; seasonal naive: YoY differences). "
        "backtest_cover80 / holdout_cover80 = share of actuals inside the 80% band (n = backtest_n / holdout_n).")
    cols = ["target_id", "target_label", "dimension_type", "freq", "period_start", "period_end", "row_type", "lead",
            "origin", "model", "model_label", "y_actual", "p025", "p10", "p50", "p90", "p975", "unit", "band95_method",
            "n_band", "n_train_obs", "backtest_n", "backtest_mase", "backtest_cover80", "holdout_n", "holdout_mase",
            "holdout_cover80", "is_ramadan_eid", "event_markers", "calendar_days", "is_masked_in_model", "is_preliminary",
            "calendar_projected", "is_last_actual", "series_note", "definition", "caveat"]
    df = df[cols].sort_values(["target_id", "period_start"]).reset_index(drop=True)
    df["lead"] = df.lead.astype("Int64")
    df["n_band"] = df.n_band.astype("Int64")
    for c in ("period_start", "period_end", "origin"):      # same timestamp unit as the other marts
        df[c] = pd.to_datetime(df[c]).astype("datetime64[ms]")
    f = df[df.row_type == "forecast"]
    assert (f.p025 < f.p10).all() and (f.p10 < f.p50).all() and (f.p50 < f.p90).all() and (f.p90 < f.p975).all()
    checks["fan_forecast_rows"] = int(len(f))
    return df


# ============================================================================================ 2. scorecard
# A12b: 95% band of the SELECTED model per backtest fold and holdout origin (A7v2 stored only p10/p50/p90).
BAND95_SHORT = {
    "sarimax": "exact: SARIMAX Gaussian band on the log scale, from the stored 80% band (z0.975 instead of z0.90)",
    "ridge": "empirical: re-fitted per origin; 2.5%/97.5% quantiles of the same inner-CV residuals as the 80% band",
    "snaive": "empirical: re-fitted per origin; 2.5%/97.5% quantiles of the same de-medianed year-on-year log "
              "differences as the 80% band",
}
SARIMAX_95_REFIT_CHECK = ("national_monthly",)   # every fold re-fitted in each build (A12b also checked all 18 once)


def _eval_plan(tid: str, evaluation: str):
    """The engine's own fold plan (scripts/forecast/engine.protocol): (fit end, forecast origin) pairs. Backtest: a
    fresh fit at every quarterly origin. Holdout: one fit frozen at the first holdout origin, then rolled forward."""
    ts = G.target_series(tid)
    if evaluation == "backtest_quarterly":
        P = E.protocol(ts["y"], ts["freq"], ts["first_origin"], None)
        return P, [(T, T) for T in P["origins"]]
    P = E.protocol(ts["y"], ts["freq"], pd.Timestamp("2100-01-01"))
    return P, [(P["hold_origins"][0], T) for T in P["hold_origins"]]


def _refit_band95(tid: str, name: str, evaluation: str) -> pd.DataFrame:
    """Re-fit an empirical-quantile model (ridge / seasonal naive) the way engine.run_backtest / run_holdout do and
    return, per forecast, the refit p10/p50/p90 (for the reproduction check) and the 2.5/97.5% quantiles of the SAME
    residual sample (Direct95 / SNaive95 above)."""
    ts = G.target_series(tid)
    fac, _ = G.factory(tid, name)
    ly, cal = G.log_y(tid), ts["cal"]
    P, plan = _eval_plan(tid, evaluation)
    fitted, rows = {}, []
    for fit_end, T in plan:
        if fit_end not in fitted:
            base = fac()
            if isinstance(base, Direct):
                m = _clone_as(base, Direct95)
                m.fit(ly.loc[:fit_end], cal, ks=P["ks"])   # each lead is fitted on its own: same models as the run
            elif isinstance(base, SNaive):
                m = _clone_as(base, SNaive95)
                m.fit(ly.loc[:fit_end], cal)
            else:
                raise TypeError(f"{tid} {name}: not an empirical-quantile model")
            fitted[fit_end] = m
        m = fitted[fit_end]
        pred = m.predict(ly, T, P["ks"])
        if evaluation == "holdout_rolling_frozen":
            pred = pred[(pred.target >= P["hold_start"]) & (pred.target <= P["last"])]
        for r in pred.itertuples():
            lo, hi, _n = m.q95[int(r.k)] if isinstance(m, Direct95) else m.q95
            rows.append(dict(fold=pd.Timestamp(T), k=int(r.k), r10=float(np.exp(r.q10)), r50=float(np.exp(r.q50)),
                             r90=float(np.exp(r.q90)), p025=float(np.exp(r.q50 + lo)), p975=float(np.exp(r.q50 + hi))))
    out = pd.DataFrame(rows)
    out["fold"] = pd.to_datetime(out.fold).astype("datetime64[ns]")
    return out


def _sarimax_band95_check(tid: str, name: str, evaluation: str, der: pd.DataFrame) -> float:
    """Re-fit the SARIMAX as the engine does (SarimaxCal.predict, alpha 0.05 instead of 0.2) and return the largest
    relative difference between statsmodels' median / 95% interval and the stored p50 / the derived p025, p975."""
    ts = G.target_series(tid)
    fac, _ = G.factory(tid, name)
    ly, cal = G.log_y(tid), ts["cal"]
    P, plan = _eval_plan(tid, evaluation)
    d = der.set_index(["fold", "k"])
    fitted, worst, n_cmp = {}, 0.0, 0
    for fit_end, T in plan:
        if fit_end not in fitted:
            fitted[fit_end] = fac().fit(ly.loc[:fit_end], cal)
        mdl = fitted[fit_end]
        y_ = mdl._endog(ly.loc[:T])
        res = mdl.res
        if len(y_) != res.nobs or y_.index[-1] != res.model._index[-1]:
            X = mdl._exog(mdl.cal, y_.index)
            res = res.apply(y_, exog=X[mdl.keep] if mdl.keep else None, refit=False)
        n = max(P["ks"])
        Xf = mdl._exog(mdl.cal, pd.DatetimeIndex(_targets(T, list(range(1, n + 1)), ts["freq"])))
        fc = res.get_forecast(steps=n, exog=Xf[mdl.keep] if mdl.keep else None)
        mu, ci = fc.predicted_mean.values, fc.conf_int(alpha=0.05).values
        for k in P["ks"]:
            key = (pd.Timestamp(T), k)
            if key in d.index:
                r = d.loc[key]
                worst = max(worst, abs(np.exp(mu[k - 1]) / r.p50 - 1), abs(np.exp(ci[k - 1, 0]) / r.p025 - 1),
                            abs(np.exp(ci[k - 1, 1]) / r.p975 - 1))
                n_cmp += 1
    assert n_cmp == len(der), f"{tid} {evaluation}: compared {n_cmp} of {len(der)} forecasts"
    return float(worst)


def band95_selected(I: dict, checks: dict) -> pd.DataFrame:
    """Per-forecast 95% band (p025, p975) of the SELECTED model of each target, quarterly backtest and rolling-frozen
    holdout, with the fan chart's rules (module docstring). Only the selected models are recomputed; stored
    forecasts are read, never rewritten."""
    best = I["best"]
    src = {"backtest_quarterly": I["bt"][I["bt"].fold_design == "quarterly"],
           "holdout_rolling_frozen": I["ho"][I["ho"]["mode"] == "rolling_frozen"]}
    parts, asym, refit_rel, sar_rel = [], 0.0, 0.0, 0.0
    for tid in sorted(best):
        name = best[tid]
        learner = name.split("|")[0]
        for evaluation, df in src.items():
            s = df[(df.target_id == tid) & (df.model == name)][["fold", "k", "p10", "p50", "p90"]].reset_index(drop=True)
            assert len(s), f"{tid} {name}: no {evaluation} rows"
            if learner == "sarimax":
                l10, l50, l90 = np.log(s.p10.values), np.log(s.p50.values), np.log(s.p90.values)
                asym = max(asym, float(np.max(np.abs((l90 - l50) - (l50 - l10)))))
                sig = (l90 - l10) / (2 * Z80)
                s["p025"], s["p975"] = np.exp(l50 - Z95 * sig), np.exp(l50 + Z95 * sig)
                if tid in SARIMAX_95_REFIT_CHECK:
                    sar_rel = max(sar_rel, _sarimax_band95_check(tid, name, evaluation, s))
            elif learner in ("ridge", "snaive"):
                r = _refit_band95(tid, name, evaluation)
                assert len(r) == len(s), f"{tid} {evaluation}: {len(r)} refit forecasts vs {len(s)} stored"
                s = s.merge(r, on=["fold", "k"], how="left", validate="1:1")
                assert s.r50.notna().all(), f"{tid} {evaluation}: refit misses stored forecasts"
                for a, b in (("r10", "p10"), ("r50", "p50"), ("r90", "p90")):
                    refit_rel = max(refit_rel, float(np.max(np.abs(s[a].values / s[b].values - 1))))
            else:
                raise TypeError(f"{tid}: no 95% rule for {name}")
            s["target_id"], s["model"], s["evaluation"], s["band95_method"] = tid, name, evaluation, BAND95_SHORT[learner]
            parts.append(s[["target_id", "model", "evaluation", "fold", "k", "p10", "p90", "p025", "p975", "band95_method"]])
    out = pd.concat(parts, ignore_index=True)
    assert asym < 1e-9, f"stored SARIMAX 80% band is not symmetric on the log scale ({asym})"
    assert refit_rel < 1e-10, f"refit does not reproduce the stored p10/p50/p90 ({refit_rel})"
    assert sar_rel < 1e-8, f"derived SARIMAX 95% band differs from statsmodels ({sar_rel})"
    assert ((out.p025 <= out.p10) & (out.p90 <= out.p975)).all(), "a 95% band does not contain its 80% band"
    checks["band95_selected_forecasts"] = {ev: int((out.evaluation == ev).sum()) for ev in src}
    checks["band95_sarimax_log_asymmetry_max"] = asym
    checks["band95_refit_vs_stored_p10_p50_p90_max_rel_diff"] = refit_rel
    checks["band95_sarimax_refit_max_rel_diff"] = sar_rel
    return out.drop(columns=["p10", "p90"])


def build_scorecard(I: dict, checks: dict) -> pd.DataFrame:
    best = I["best"]
    bt = metrics_frame(I["bt"][I["bt"].fold_design == "quarterly"].copy())
    ho = I["ho"][I["ho"]["mode"] == "rolling_frozen"].copy()
    # A12b: point errors for MAPE / RMSE (every model) and the selected model's 95% band, attached by key lookup so
    # the row order, and therefore every existing aggregate, stays exactly as it was
    b95 = band95_selected(I, checks).set_index(["target_id", "model", "evaluation", "fold", "k"])
    for ev, df in (("backtest_quarterly", bt), ("holdout_rolling_frozen", ho)):
        e = df.y - df.p50
        df["ape_pct"] = 100 * e.abs() / df.y.abs()
        df["sq_err"] = e ** 2
        key = pd.MultiIndex.from_arrays([df.target_id, df.model, np.repeat(ev, len(df)), df.fold, df.k])
        hit = b95.reindex(key)
        df["p025"], df["p975"], df["band95_method"] = hit.p025.values, hit.p975.values, hit.band95_method.values
        assert int(df.p025.notna().sum()) == checks["band95_selected_forecasts"][ev], f"{ev}: 95% band rows lost"
    # consistency with the accepted summaries
    s_all = bt.groupby(["target_id", "model"]).agg(n=("mase", "size"), mase=("mase", "mean"), cover80=("cover80", "mean"),
                                                    smape=("smape", "mean")).reset_index()
    chk = s_all.merge(I["bt_sum"], on=["target_id", "model"], suffixes=("", "_acc"), validate="1:1")
    assert len(chk) == len(I["bt_sum"]) and (chk.n == chk.n_acc).all()
    checks["scorecard_bt_vs_summary_max_abs_diff"] = float(max((chk.mase - chk.mase_acc).abs().max(),
                                                               (chk.cover80 - chk.cover80_acc).abs().max(),
                                                               (chk.smape - chk.smape_acc).abs().max()))
    assert checks["scorecard_bt_vs_summary_max_abs_diff"] < 1e-9
    rows = []
    for (ev, src) in (("backtest_quarterly", bt), ("holdout_rolling_frozen", ho)):
        for (tid, model), g in src.groupby(["target_id", "model"]):
            for subset in ("all", "ramadan_eid", "normal"):
                s = subset_rows(g, subset)
                if s.empty:
                    continue
                has95 = bool(s.p025.notna().all())
                assert has95 or s.p025.isna().all(), f"{tid} {model} {ev}: partial 95% band"
                rows.append(dict(target_id=tid, model=model, evaluation=ev, subset=subset, n=len(s),
                                 n_targets=int(s.target_date.nunique()), mase=s.mase.mean(), mae_sar_mn=s.abs_err.mean(),
                                 smape=s.smape.mean(), cover80=s.cover80.mean(),
                                 pinball_avg=((s.pinball10 + s.pinball50 + s.pinball90) / 3).mean(),
                                 width80_pct=s.width80_pct.mean(),
                                 target_start=s.target_date.min(), target_end=s.target_date.max(),
                                 mape=s.ape_pct.mean(), rmse_sar_mn=float(np.sqrt(s.sq_err.mean())),
                                 cover95=float(((s.p025 <= s.y) & (s.y <= s.p975)).mean()) if has95 else np.nan,
                                 width95_pct=float((100 * (s.p975 - s.p025) / s.y).mean()) if has95 else np.nan,
                                 band95_method=s.band95_method.iloc[0] if has95 else ""))
    sc = pd.DataFrame(rows)
    b = sc[sc.band95_method != ""]
    assert set(zip(b.target_id, b.model)) == set(best.items()), "95% band columns must cover exactly the selected models"
    assert (b.cover95 >= b.cover80).all() and (sc.rmse_sar_mn >= sc.mae_sar_mn * (1 - 1e-12)).all()
    # holdout consistency
    hchk = sc[sc.evaluation == "holdout_rolling_frozen"].merge(
        I["ho_sc"][I["ho_sc"]["mode"] == "rolling_frozen"], on=["target_id", "model", "subset"], suffixes=("", "_acc"))
    assert len(hchk) == len(I["ho_sc"][I["ho_sc"]["mode"] == "rolling_frozen"])
    checks["scorecard_holdout_vs_scores_max_abs_diff"] = float((hchk.mase - hchk.mase_acc).abs().max())
    assert checks["scorecard_holdout_vs_scores_max_abs_diff"] < 1e-9
    sn = sc[sc.model == "snaive"][["target_id", "evaluation", "subset", "mase", "mae_sar_mn"]].rename(
        columns={"mase": "mase_snaive", "mae_sar_mn": "mae_snaive_sar_mn"})
    sc = sc.merge(sn, on=["target_id", "evaluation", "subset"], how="left", validate="m:1")
    sc["mase_ratio_vs_snaive"] = sc.mase / sc.mase_snaive
    sc["beats_snaive"] = sc.mase < sc.mase_snaive
    sc["rank_in_target"] = sc.groupby(["target_id", "evaluation", "subset"]).mase.rank(method="min").astype(int)
    sc["n_models_compared"] = sc.groupby(["target_id", "evaluation", "subset"]).model.transform("size")
    sc["is_best"] = [best[t] == m for t, m in zip(sc.target_id, sc.model)]

    def role(t, m):
        if m == best[t]:
            return "best"
        if m == "snaive":
            return "seasonal_naive"
        if m == G.twin_a0(best[t]):
            return "no_calendar_twin"
        return "alternative"

    sc["model_role"] = [role(t, m) for t, m in zip(sc.target_id, sc.model)]
    parts = sc.model.str.split("|")
    sc["learner"] = [p[0] for p in parts]
    sc["ablation"] = [p[1] if len(p) == 3 else "-" for p in parts]
    sc["covid"] = [p[2] if len(p) == 3 else "-" for p in parts]
    # tests for the best model (backtest: computed here with the audited sigtests; holdout: holdout_tests.csv)
    test_cols = ["vs_snaive_mae_change_pct", "vs_snaive_ci_lo", "vs_snaive_ci_hi", "vs_snaive_dm_p", "vs_snaive_n_targets",
                 "vs_twin_model", "vs_twin_mae_change_pct", "vs_twin_ci_lo", "vs_twin_ci_hi", "vs_twin_dm_p",
                 "vs_twin_n_targets", "years_improved_vs_snaive", "n_years"]
    for c in test_cols:
        sc[c] = np.nan if c != "vs_twin_model" else ""
    ht = I["ho_t"]
    for i, r in sc[sc.model_role == "best"].iterrows():
        tw = G.twin_a0(r.model)
        tw = tw if tw and tw != r.model else None
        if r.evaluation == "backtest_quarterly":
            g = bt[bt.target_id == r.target_id]
            a = compare_pair(g, r.model, "snaive", r.target_id, r.subset) if r.model != "snaive" else {}
            b = compare_pair(g, r.model, tw, r.target_id, r.subset) if tw else {}
            if a:
                sc.loc[i, ["vs_snaive_mae_change_pct", "vs_snaive_ci_lo", "vs_snaive_ci_hi", "vs_snaive_dm_p",
                           "vs_snaive_n_targets", "years_improved_vs_snaive", "n_years"]] = [
                    a["mae_change_pct"], a["mae_change_ci_lo"], a["mae_change_ci_hi"], a["dm_p"], a["n_targets"],
                    a["clusters_improved"], a["n_clusters"]]
            if b:
                sc.loc[i, ["vs_twin_mae_change_pct", "vs_twin_ci_lo", "vs_twin_ci_hi", "vs_twin_dm_p", "vs_twin_n_targets"]] = [
                    b["mae_change_pct"], b["mae_change_ci_lo"], b["mae_change_ci_hi"], b["dm_p"], b["n_targets"]]
        else:
            for vs, pre in (("snaive", "vs_snaive"), (tw, "vs_twin")):
                if vs is None:
                    continue
                x = ht[(ht.target_id == r.target_id) & (ht.vs == vs) & (ht.subset == r.subset)]
                if len(x):
                    x = x.iloc[0]
                    sc.loc[i, [f"{pre}_mae_change_pct", f"{pre}_ci_lo", f"{pre}_ci_hi", f"{pre}_dm_p", f"{pre}_n_targets"]] = [
                        x.mae_change_pct, x.ci_lo, x.ci_hi, x.dm_p, x.n_targets]
        if tw:
            sc.loc[i, "vs_twin_model"] = tw
    sc["target_label"] = sc.target_id.map(target_label)
    sc["dimension_type"] = sc.target_id.map(dim_type)
    sc["freq"] = np.where(sc.target_id == "national_weekly", "W", "M")
    sc["model_label"] = sc.model.map(model_label)

    def cav(r):
        ks = []
        if r.evaluation.startswith("holdout"):
            ks.append("holdout_use")
            if r.subset == "ramadan_eid":
                ks.append("small_holdout_re")
        if r.target_id == "national_monthly" and r.model != "snaive" and r.model_role in ("best", "no_calendar_twin"):
            ks.append("monthly_holdout")
        if r.target_id.startswith("sector:"):
            ks.append("splice")
        if r.target_id == "sector:Hotels":
            ks.append("hotels")
        if r.learner in ("ridge", "lgbm"):
            ks.append("direct_intervals")
        if r.target_id == "national_weekly" and r.evaluation.startswith("holdout"):
            ks.append("prelim")
        return ks

    hm = I["ho_sc"]
    hm = hm[(hm.target_id == "national_monthly") & (hm["mode"] == "rolling_frozen") & (hm.subset == "all")].set_index("model")
    tw_m = G.twin_a0(best["national_monthly"])
    t_tw = ht[(ht.target_id == "national_monthly") & (ht.vs == tw_m) & (ht.subset == "all")].iloc[0]
    fmt = dict(a0=hm.loc[tw_m, "mase"], best=hm.loc[best["national_monthly"], "mase"], chg=t_tw.mae_change_pct, p=t_tw.dm_p)
    sc["caveat"] = [" ".join(CAV[k].format(**fmt) if k == "monthly_holdout" else CAV[k] for k in cav(r))
                    for r in sc.itertuples()]
    sc["definition"] = (
        "MASE = |actual - p50| / in-sample seasonal-naive MAE of the training window (1 = as bad as repeating last "
        "year), averaged over n forecasts; n_targets = distinct target periods. mae_sar_mn = mean absolute error. "
        "cover80 = share of actuals inside the 80% band. mase_ratio_vs_snaive < 1 = better than seasonal naive. "
        "vs_* columns (best model only): % change in MAE vs the named model with each target period counted once "
        "(negative = best model better), 95% moving-block bootstrap CI, corrected Diebold-Mariano p "
        "(backtest: computed by A8a with scripts/forecast/sigtests.py; holdout: holdout_tests.csv). "
        "Evaluation: backtest_quarterly = rolling origin, quarterly origins, 1-period embargo, h=1..3 months / "
        "1..8 weeks (model-selection design); holdout_rolling_frozen = 2025-12..2026-11 / 2025-12-21..2026-12-13 "
        "with parameters frozen at the first holdout origin. "
        "Added by A12b: mape = mean of 100 x |actual - p50| / actual (%, like smape); rmse_sar_mn = root mean squared "
        "error (SAR mn), always >= mae_sar_mn. cover95 = share of actuals inside the 95% band, width95_pct = its mean "
        "width as % of the actual: selected model (model_role best) only, empty for every other model, because A7v2 "
        "stored only the 80% band and the 95% band was recomputed for the selected models only (band95_method). "
        "Nominal coverage is 0.80 for cover80 and 0.95 for cover95; forecasts from the same origin overlap, so "
        "coverage over n forecasts is noisier than over n independent ones.")
    sc["source"] = np.where(sc.evaluation == "backtest_quarterly", "backtest_predictions.parquet (fold_design=quarterly)",
                            "holdout_predictions.parquet (mode=rolling_frozen); holdout_tests.csv")
    cols = ["target_id", "target_label", "dimension_type", "freq", "evaluation", "subset", "model", "model_label",
            "learner", "ablation", "covid", "model_role", "is_best", "n", "n_targets", "target_start", "target_end",
            "mase", "mae_sar_mn", "smape", "cover80", "pinball_avg", "width80_pct",
            "mape", "rmse_sar_mn", "cover95", "width95_pct", "band95_method",          # A12b
            "mase_snaive", "mae_snaive_sar_mn",
            "mase_ratio_vs_snaive", "beats_snaive", "rank_in_target", "n_models_compared"] + test_cols + \
           ["definition", "caveat", "source"]
    sc = sc[cols].sort_values(["target_id", "evaluation", "subset", "rank_in_target", "model"]).reset_index(drop=True)
    sc["target_start"] = sc.target_start.astype("datetime64[ms]")
    sc["target_end"] = sc.target_end.astype("datetime64[ms]")
    for c in ("vs_snaive_n_targets", "vs_twin_n_targets", "years_improved_vs_snaive", "n_years"):
        sc[c] = sc[c].astype("Int64")
    return sc


# ============================================================================================ 3. regime errors
def build_regime_errors(I: dict, sc: pd.DataFrame, checks: dict) -> pd.DataFrame:
    best = I["best"]
    dense = metrics_frame(I["bt"][I["bt"].fold_design == "dense_4w"].copy())
    rows = []
    # dense design (national weekly only): best / twin / snaive
    tid = "national_weekly"
    for model in [best[tid], G.twin_a0(best[tid]), "snaive"]:
        g = dense[(dense.target_id == tid) & (dense.model == model)]
        for subset in ("all", "ramadan_eid", "normal"):
            s = subset_rows(g, subset)
            rows.append(dict(target_id=tid, model=model, evaluation="backtest_dense_4w", subset=subset, n=len(s),
                             n_targets=int(s.target_date.nunique()), mase=s.mase.mean(), mae_sar_mn=s.abs_err.mean(),
                             cover80=s.cover80.mean()))
    dn = pd.DataFrame(rows)
    keep = sc[sc.model_role.isin(["best", "no_calendar_twin", "seasonal_naive"])][
        ["target_id", "model", "evaluation", "subset", "n", "n_targets", "mase", "mae_sar_mn", "cover80"]]
    long = pd.concat([keep, dn], ignore_index=True)
    w = long.pivot_table(index=["target_id", "model", "evaluation"], columns="subset",
                         values=["n", "n_targets", "mase", "mae_sar_mn", "cover80"], aggfunc="first")
    w.columns = [f"{v}_{s}" for v, s in w.columns]
    w = w.reset_index()
    w = w.rename(columns={c: c.replace("_ramadan_eid", "_re") for c in w.columns})
    w["mase_ratio_re_vs_normal"] = w.mase_re / w.mase_normal

    def role(t, m):
        return "best" if m == best[t] else ("seasonal_naive" if m == "snaive" else "no_calendar_twin")

    w["model_role"] = [role(t, m) for t, m in zip(w.target_id, w.model)]
    # calendar value inside Ramadan/Eid periods: best vs its no-calendar twin (and vs seasonal naive)
    for c in ("re_gain_vs_twin_mae_change_pct", "re_gain_vs_twin_ci_lo", "re_gain_vs_twin_ci_hi", "re_gain_vs_twin_dm_p",
              "re_gain_vs_twin_n_targets", "re_vs_snaive_mae_change_pct", "re_vs_snaive_dm_p", "re_vs_snaive_n_targets"):
        w[c] = np.nan
    bt_q = metrics_frame(I["bt"][I["bt"].fold_design == "quarterly"].copy())
    ht = I["ho_t"]
    abl = I["abl"]
    for i, r in w[w.model_role == "best"].iterrows():
        tw = G.twin_a0(r.model)
        tw = tw if tw and tw != r.model else None
        if r.evaluation.startswith("backtest"):
            src = bt_q if r.evaluation == "backtest_quarterly" else dense
            g = src[src.target_id == r.target_id]
            a = compare_pair(g, r.model, tw, r.target_id, "ramadan_eid") if tw else {}
            b = compare_pair(g, r.model, "snaive", r.target_id, "ramadan_eid") if r.model != "snaive" else {}
            if a:
                w.loc[i, ["re_gain_vs_twin_mae_change_pct", "re_gain_vs_twin_ci_lo", "re_gain_vs_twin_ci_hi",
                          "re_gain_vs_twin_dm_p", "re_gain_vs_twin_n_targets"]] = [
                    a["mae_change_pct"], a["mae_change_ci_lo"], a["mae_change_ci_hi"], a["dm_p"], a["n_targets"]]
                # cross-check against ablation.csv (same sigtests code) for the national targets
                if r.target_id.startswith("national"):
                    lr, lv, cv = r.model.split("|")
                    design = "quarterly" if r.evaluation == "backtest_quarterly" else "dense_4w"
                    x = abl[(abl.target_id == r.target_id) & (abl.fold_design == design) & (abl.learner == lr) &
                            (abl.covid == cv) & (abl.ablation == lv) & (abl.subset == "ramadan_eid")]
                    if len(x):
                        d = abs(-x.iloc[0].mae_reduction_vs_A0_pct - a["mae_change_pct"])
                        checks[f"regime_vs_ablation_{r.target_id}_{design}"] = float(d)
                        assert d < 1e-9
            if b:
                w.loc[i, ["re_vs_snaive_mae_change_pct", "re_vs_snaive_dm_p", "re_vs_snaive_n_targets"]] = [
                    b["mae_change_pct"], b["dm_p"], b["n_targets"]]
        else:
            for vs, pre in ((tw, "re_gain_vs_twin"), ("snaive", "re_vs_snaive")):
                if vs is None:
                    continue
                x = ht[(ht.target_id == r.target_id) & (ht.vs == vs) & (ht.subset == "ramadan_eid")]
                if len(x):
                    x = x.iloc[0]
                    w.loc[i, f"{pre}_mae_change_pct"] = x.mae_change_pct
                    w.loc[i, f"{pre}_dm_p"] = x.dm_p
                    w.loc[i, f"{pre}_n_targets"] = x.n_targets
                    if pre == "re_gain_vs_twin":
                        w.loc[i, ["re_gain_vs_twin_ci_lo", "re_gain_vs_twin_ci_hi"]] = [x.ci_lo, x.ci_hi]
    w["target_label"] = w.target_id.map(target_label)
    w["dimension_type"] = w.target_id.map(dim_type)
    w["freq"] = np.where(w.target_id == "national_weekly", "W", "M")
    w["model_label"] = w.model.map(model_label)
    hm = I["ho_sc"]
    hm = hm[(hm.target_id == "national_monthly") & (hm["mode"] == "rolling_frozen") & (hm.subset == "all")].set_index("model")
    tw_m = G.twin_a0(best["national_monthly"])
    t_tw = ht[(ht.target_id == "national_monthly") & (ht.vs == tw_m) & (ht.subset == "all")].iloc[0]
    fmt = dict(a0=hm.loc[tw_m, "mase"], best=hm.loc[best["national_monthly"], "mase"], chg=t_tw.mae_change_pct, p=t_tw.dm_p)

    def cav(r):
        ks = []
        if r.evaluation == "backtest_dense_4w":
            ks.append("dense")
        if r.evaluation.startswith("holdout"):
            ks += ["holdout_use", "small_holdout_re"]
        if r.target_id == "national_monthly" and r.model_role != "seasonal_naive":
            ks.append("monthly_holdout")
        if r.target_id.startswith("sector:"):
            ks.append("splice")
        if r.target_id == "sector:Hotels":
            ks.append("hotels")
        return ks

    w["caveat"] = [" ".join(CAV[k].format(**fmt) if k == "monthly_holdout" else CAV[k] for k in cav(r)) for r in w.itertuples()]
    w["definition"] = (
        "Error of the same model in Ramadan/Eid periods (_re: target month/week contains any Ramadan or Eid-holiday "
        "day) vs normal periods. mase_* = mean MASE over n_* forecasts (n_targets_* distinct periods); mae_* in SAR mn; "
        "cover80_* = share inside the 80% band. mase_ratio_re_vs_normal > 1 = Ramadan/Eid periods are harder. "
        "re_gain_vs_twin_* (best model only) = % change in MAE vs the same learner without calendar terms, Ramadan/Eid "
        "periods only, each period counted once (negative = calendar terms help), 95% block-bootstrap CI, corrected DM p.")
    cols = ["target_id", "target_label", "dimension_type", "freq", "evaluation", "model", "model_label", "model_role",
            "n_re", "n_targets_re", "mase_re", "mae_sar_mn_re", "cover80_re", "n_normal", "n_targets_normal",
            "mase_normal", "mae_sar_mn_normal", "cover80_normal", "n_all", "n_targets_all", "mase_all",
            "mase_ratio_re_vs_normal", "re_gain_vs_twin_mae_change_pct", "re_gain_vs_twin_ci_lo", "re_gain_vs_twin_ci_hi",
            "re_gain_vs_twin_dm_p", "re_gain_vs_twin_n_targets", "re_vs_snaive_mae_change_pct", "re_vs_snaive_dm_p",
            "re_vs_snaive_n_targets", "definition", "caveat"]
    w = w[cols]
    for c in ("n_re", "n_targets_re", "n_normal", "n_targets_normal", "n_all", "n_targets_all",
              "re_gain_vs_twin_n_targets", "re_vs_snaive_n_targets"):
        w[c] = w[c].astype("Int64")
    order = {"best": 0, "no_calendar_twin": 1, "seasonal_naive": 2}
    ev_order = {"backtest_quarterly": 0, "backtest_dense_4w": 1, "holdout_rolling_frozen": 2}
    w = w.assign(_o=w.model_role.map(order), _e=w.evaluation.map(ev_order)).sort_values(
        ["target_id", "_e", "_o"]).drop(columns=["_o", "_e"]).reset_index(drop=True)
    return w


# ============================================================================================ 4. ablation
HEADLINE_ABL = {
    ("national_weekly", "dense_4w", "ridge", "exclude", "A2_+hijri", "ramadan_eid"): "H1_weekly_ramadan_hijri",
    ("national_weekly", "dense_4w", "ridge", "exclude", "A3_+payday", "normal"): "H2_weekly_normal_payday",
    ("national_monthly", "quarterly", "sarimax", "mask", "A2_+hijri", "ramadan_eid"): "H4_monthly_ramadan_hijri",
}


def build_ablation(I: dict) -> pd.DataFrame:
    a = I["abl"].copy()
    ho = I["ho_sc"][I["ho_sc"]["mode"] == "rolling_frozen"]
    a["model"] = a.learner + "|" + a.ablation + "|" + a.covid
    h = ho[["target_id", "model", "subset", "n", "mase", "mase_snaive"]].rename(
        columns={"n": "holdout_n", "mase": "holdout_mase", "mase_snaive": "holdout_mase_snaive"})
    a = a.merge(h, on=["target_id", "model", "subset"], how="left", validate="m:1")
    levels = list(C.ABLATIONS)
    a["level_order"] = a.ablation.map({l: i for i, l in enumerate(levels)}).astype(int)
    a["target_label"] = a.target_id.map(target_label)
    a["freq"] = np.where(a.target_id == "national_weekly", "W", "M")
    a["headline_id"] = [HEADLINE_ABL.get(k, "") for k in zip(a.target_id, a.fold_design, a.learner, a.covid, a.ablation, a.subset)]
    a["is_headline"] = a.headline_id != ""
    best = I["best"]
    ht = I["ho_t"]
    hm = ho[(ho.target_id == "national_monthly") & (ho.subset == "all")].set_index("model")
    tw_m = G.twin_a0(best["national_monthly"])
    t_tw = ht[(ht.target_id == "national_monthly") & (ht.vs == tw_m) & (ht.subset == "all")].iloc[0]
    fmt = dict(a0=hm.loc[tw_m, "mase"], best=hm.loc[best["national_monthly"], "mase"], chg=t_tw.mae_change_pct, p=t_tw.dm_p)

    def cav(r):
        ks = []
        if r.target_id == "national_monthly":
            ks.append("monthly_holdout")
        if r.fold_design == "dense_4w":
            ks.append("dense")
        if r.ablation == "A4_+school":
            ks.append("school")
        if r.learner in ("ridge", "lgbm"):
            ks.append("direct_intervals")
        if pd.notna(r.holdout_mase):
            ks.append("holdout_use")
        return ks

    a["caveat"] = [" ".join(CAV[k].format(**fmt) if k == "monthly_holdout" else CAV[k] for k in cav(r)) for r in a.itertuples()]
    a["definition"] = (
        "Nested calendar levels A0 none < A1 +Gregorian < A2 +Hijri/Ramadan < A3 +payday/back-to-school < A4 +school "
        "holidays < A5 +official Eid windows, same learner. mase = mean backtest MASE over n forecasts (n_targets "
        "distinct periods). mae_reduction_vs_*_pct = % reduction in MAE vs the named level with each target period "
        "counted once (POSITIVE = calendar terms better); _ci_lo/_ci_hi = 95% moving-block bootstrap; dm_p = corrected "
        "Diebold-Mariano p; seasons_improved_vs_A0 of n_seasons = target years with lower MAE; wilcoxon_p is indicative "
        "only. holdout_mase/holdout_n = the same model on the 2026 holdout (rolling, frozen parameters), where scored.")
    a["source"] = "ablation.csv; holdout_scores.csv"
    front = ["target_id", "target_label", "freq", "fold_design", "learner", "covid", "model", "ablation", "ablation_label",
             "level_order", "subset", "n", "n_targets", "mase", "smape", "cover80", "pinball_avg"]
    rest = [c for c in a.columns if c not in front + ["definition", "caveat", "source", "headline_id", "is_headline",
                                                       "holdout_n", "holdout_mase", "holdout_mase_snaive"]]
    a = a[front + rest + ["holdout_n", "holdout_mase", "holdout_mase_snaive", "is_headline", "headline_id", "definition",
                          "caveat", "source"]]
    for c in ("nw_lag", "seasons_improved_vs_A0", "n_seasons", "holdout_n"):
        a[c] = a[c].astype("Int64")
    sub_order = {"all": 0, "ramadan_eid": 1, "normal": 2}
    a = a.assign(_s=a.subset.map(sub_order)).sort_values(
        ["target_id", "fold_design", "learner", "covid", "level_order", "_s"]).drop(columns="_s").reset_index(drop=True)
    return a


# ============================================================================================ 5. elasticity
REGRESSOR_M = {v: k for k, v in __import__("elasticity").EFFECTS_M.items()}
REGRESSOR_W = {v: k for k, v in __import__("elasticity").EFFECTS_W.items()}


def _typical_exposure(cal: pd.DataFrame, col: str, period: str, freq: str) -> tuple[float, int]:
    lo, hi = period.split("..")
    if freq == "M":
        lo, hi = pd.Timestamp(lo + "-01"), pd.Timestamp(hi + "-01")
    else:
        lo, hi = pd.Timestamp(lo), pd.Timestamp(hi)
    x = cal.loc[(cal.index >= lo) & (cal.index <= hi), col]
    x = x[x > 0]
    return (float(x.mean()), int(len(x))) if len(x) else (np.nan, 0)


def _readings(c: np.ndarray, expo: np.ndarray, freq: str, whole: np.ndarray):
    """Per-day readings (in %) of a log coefficient c: convention exp(c)-1; typical exposure; linear c."""
    conv = 100 * (np.exp(c) - 1)
    lin = 100 * c
    with np.errstate(invalid="ignore", divide="ignore"):
        if freq == "W":
            typ = 100 * 7 * (np.exp(c * expo / 7) - 1) / expo
        else:
            typ = 100 * (np.exp(c * expo) - 1) / expo
    typ = np.where(whole, np.nan, typ)
    lin = np.where(whole, np.nan, lin)
    return conv, typ, lin


def build_elasticity(I: dict, cm: pd.DataFrame, cw: pd.DataFrame, freq: str, dims: tuple, checks: dict) -> pd.DataFrame:
    e = I["el"]
    e = e[(e.freq == freq) & (e.dimension_type.isin(dims)) & (e.spec == "main")].copy()
    cal = cm if freq == "M" else cw
    regmap = REGRESSOR_M if freq == "M" else REGRESSOR_W
    whole = e.unit.eq("whole_week_vs_other_weeks").values
    expo, n_expo = [], []
    for r in e.itertuples():
        if r.unit == "whole_week_vs_other_weeks":
            expo.append(np.nan)
            n_expo.append(int(r.n_event_periods))
            continue
        m, n = _typical_exposure(cal, regmap[r.effect], r.period, freq)
        expo.append(m)
        n_expo.append(n)
    e["typical_exposure"] = expo
    e["n_periods_for_typical"] = n_expo
    ex = e.typical_exposure.values
    for tag, col in (("", "coef"), ("_ci_lo", "ci_lo"), ("_ci_hi", "ci_hi")):
        conv, typ, lin = _readings(e[col].values, ex, freq, whole)
        e[f"uplift_convention_pct{tag}"] = conv
        e[f"uplift_typical_pct{tag}"] = typ
        e[f"uplift_linear_pct{tag}"] = lin
    assert np.allclose(e.uplift_convention_pct, e.uplift_pct) and np.allclose(e.uplift_convention_pct_ci_lo, e.uplift_ci_lo_pct)
    R = e[["uplift_convention_pct", "uplift_typical_pct", "uplift_linear_pct"]].values
    e["reading_range_lo_pct"] = np.nanmin(R, axis=1)
    e["reading_range_hi_pct"] = np.nanmax(R, axis=1)
    e["linear_reading_impossible"] = e.uplift_linear_pct < -100
    e["reading_spread_pts"] = e.reading_range_hi_pct - e.reading_range_lo_pct
    e["effect_label"] = e.effect.map(EFFECT_LABEL)
    if freq == "W":
        e["pct_convention"] = np.where(whole, "whole_week: exp(c)-1, the salary week (or the week after) vs other weeks",
                                       "full_week_equivalent: exp(c)-1 with c = 7b (b per event day in the week); exact "
                                       "only if all 7 days were event days")
        e["typical_exposure_unit"] = np.where(whole, "", "mean event days per event week in the sample")
    else:
        e["pct_convention"] = ("full_month_equivalent per-day reading: exp(c)-1 with c = coefficient on the share of the "
                               "month's days that are event days; exact only if every day of the month were an event day")
        e["typical_exposure_unit"] = "mean share of the month's days among event months in the sample"
    period_word = "week" if freq == "W" else "month"

    def cav(r):
        ks = []
        if r.unit != "whole_week_vs_other_weeks":
            ks.append("per_day")
        if r.effect in ONE_DAY_EFFECTS:
            ks.append("one_day")
        if r.linear_reading_impossible:
            ks.append("linear_impossible")
        if r.dimension_type == "sector":
            ks.append("splice" if freq == "M" else "")
        if r.dimension_value == "Hotels":
            ks.append("hotels")
        return [k for k in ks if k]

    e["caveat"] = [" ".join(CAV[k].format(period=period_word) if k == "per_day" else CAV[k] for k in cav(r))
                   for r in e.itertuples()]
    if freq == "W":
        defin = ("Calendar effect on weekly POS value, vs an ordinary week/day of the same season and trend (OLS on "
                 "log value, spline trend + annual Fourier, HAC SEs with small-sample correction, t CIs; BH q over all 453 "
                 "tests). Three % readings of the same coefficient: convention = exp(c)-1 (stored uplift_pct; "
                 "full-week-equivalent per event day); typical = 7(exp(c d/7)-1)/d at the typical d event days per event "
                 "week; linear = 100c (limit for very short events). Whole-week effects (salary week, week after payday) "
                 "have only the convention reading. n_obs = weeks in the regression; n_event_periods = weeks with the "
                 "event; n_periods_for_typical = event weeks behind typical_exposure.")
    else:
        defin = ("Calendar effect on monthly POS value per day, vs an ordinary day of the same season and trend (OLS on "
                 "log(value/day), spline trend + month FE, HAC SEs with small-sample correction, t CIs; BH q over all 453 "
                 "tests). Three % readings of the same coefficient c on the event's share s of the month's days: "
                 "convention = exp(c)-1 (stored uplift_pct; full-month-equivalent); typical = (exp(c s)-1)/s at the typical "
                 "share s; linear = 100c (limit for very short events). n_obs = months in the regression; n_event_periods "
                 "= months with the event; n_periods_for_typical = event months behind typical_exposure.")
    e["definition"] = defin
    e["source"] = "elasticity.parquet (spec=main)"
    e["is_national_benchmark"] = e.dimension_type == "national"
    cols = ["freq", "dimension_type", "dimension_value", "is_national_benchmark", "effect", "effect_label", "unit",
            "pct_convention", "uplift_convention_pct", "uplift_convention_pct_ci_lo", "uplift_convention_pct_ci_hi",
            "typical_exposure", "typical_exposure_unit", "n_periods_for_typical", "uplift_typical_pct",
            "uplift_typical_pct_ci_lo", "uplift_typical_pct_ci_hi", "uplift_linear_pct", "uplift_linear_pct_ci_lo",
            "uplift_linear_pct_ci_hi", "reading_range_lo_pct", "reading_range_hi_pct", "reading_spread_pts",
            "linear_reading_impossible", "coef", "se", "ci_lo", "ci_hi", "p_value", "q_value_bh", "certainty", "n_obs",
            "n_event_periods", "hac_lags", "period", "r2", "series_ids", "method", "definition", "caveat", "source"]
    e = e[cols].sort_values(["dimension_type", "dimension_value", "effect"]).reset_index(drop=True)
    return e


def elasticity_checks(ew: pd.DataFrame, checks: dict):
    """Reproduce the AUDIT-E per-day examples (forecast-methods.md par. 'Reading the per-day numbers')."""
    def row(dim, eff):
        return ew[(ew.dimension_value == dim) & (ew.effect == eff)].iloc[0]
    def near(got, exp, tol=1.0):
        return all(abs(g - e) <= tol for g, e in zip(got, exp))

    r = row("Apparel", "ramadan_last10")  # AUDIT-E: +211% / ~+162% at 4.2 days / +113% linear (113.5, printed truncated)
    checks["apparel_last10_conv_typ_lin_d"] = [round(float(r.uplift_convention_pct), 1), round(float(r.uplift_typical_pct), 1),
                                               round(float(r.uplift_linear_pct), 1), round(float(r.typical_exposure), 2)]
    assert near(checks["apparel_last10_conv_typ_lin_d"], [211, 162, 113, 4.2]), checks["apparel_last10_conv_typ_lin_d"]
    r = row("Construction", "eid_fitr")  # AUDIT-E: -73% / ~-99% at 3.1 days / -130% linear
    checks["construction_eidfitr_conv_typ_lin_d"] = [round(float(r.uplift_convention_pct), 1), round(float(r.uplift_typical_pct), 1),
                                                     round(float(r.uplift_linear_pct), 1), round(float(r.typical_exposure), 2)]
    assert near(checks["construction_eidfitr_conv_typ_lin_d"], [-73, -99, -130, 3.1]), checks["construction_eidfitr_conv_typ_lin_d"]
    r = row("Furniture", "national_day_observed")  # AUDIT-E: +412% full-week reading, ~+184% for the single day
    one_day = 100 * 7 * (np.exp(r.coef / 7) - 1)
    checks["furniture_ndobs_conv_oneday"] = [round(float(r.uplift_convention_pct), 1), round(float(one_day), 1)]
    assert near(checks["furniture_ndobs_conv_oneday"], [412, 184]), checks["furniture_ndobs_conv_oneday"]
    r = row("Total", "ramadan_last10")  # AUDIT-E: +27% vs +26%
    checks["national_last10_conv_typ"] = [round(float(r.uplift_convention_pct), 1), round(float(r.uplift_typical_pct), 1)]
    assert near(checks["national_last10_conv_typ"], [27, 26]), checks["national_last10_conv_typ"]
    nat = ew[(ew.dimension_type == "national") & (ew.unit != "whole_week_vs_other_weeks") &
             ~ew.effect.isin(ONE_DAY_EFFECTS) & (ew.certainty != "not_distinguishable_from_0")]
    checks["national_weekly_max_conv_vs_typical_gap_pts"] = round(float((nat.uplift_convention_pct - nat.uplift_typical_pct).abs().max()), 2)


# ============================================================================================ 6. cashless
BASIS_LABEL = {"value_pos": "Value: POS vs ATM cash withdrawals",
               "value_pos_ecom": "Value: POS + mada e-commerce vs ATM cash withdrawals",
               "count_pos": "Count: POS transactions vs ATM cash-withdrawal transactions"}
SCEN_LABEL = {"observed": "Observed (12-month rolling)", "trend": "Trend (fitted 2022+ logit slope)",
              "slowdown": "Slowdown (slope halved)", "acceleration": "Acceleration (slope x1.5)"}


def build_cashless(I: dict):
    c = I["cash"].copy()
    c["period_start"] = pd.to_datetime(c.period_start).astype("datetime64[ms]")
    fw = c.fit_window.iloc[0]
    lo, hi = [pd.Timestamp(x + "-01") for x in fw.split("..")]
    n_fit = (hi.year - lo.year) * 12 + hi.month - lo.month + 1
    c["n_fit_months"] = n_fit
    c["basis_label"] = c.basis.map(BASIS_LABEL)
    c["scenario_label"] = c.scenario.map(SCEN_LABEL)
    c["share_pct"] = 100 * c.share
    c["share_lo_pct"] = 100 * c.share_lo
    c["share_hi_pct"] = 100 * c.share_hi
    c["caveat"] = [CAV["cashless"] + (" " + CAV["count_basis"] if b == "count_pos" else "") for b in c.basis]
    c["definition"] = ("share = card / (card + ATM cash withdrawals) on 12-month rolling sums (each observed point uses "
                       "12 months of data); projections from the last observed month along a logit-linear trend fitted on "
                       "fit_window (n_fit_months monthly points): trend = fitted slope, slowdown = half, acceleration = 1.5x; "
                       "share_lo/hi = 95% HAC t-band on the slope (trend rows only).")
    c["source"] = "cashless_scenarios.parquet"
    cols = ["basis", "basis_label", "period_start", "scenario", "scenario_label", "is_projection", "share", "share_lo",
            "share_hi", "share_pct", "share_lo_pct", "share_hi_pct", "logit_slope_per_year", "logit_slope_se", "fit_window",
            "n_fit_months", "series_ids", "assumption", "definition", "caveat", "note", "source"]
    paths = c[cols].sort_values(["basis", "scenario", "period_start"]).reset_index(drop=True)
    rows = []
    for basis, g in c.groupby("basis"):
        ob = g[g.scenario == "observed"].sort_values("period_start")
        now = ob.iloc[-1]
        dec = {}
        for y in (2022, 2023, 2024, 2025):
            x = ob[ob.period_start == pd.Timestamp(f"{y}-12-01")]
            dec[y] = float(x.share.iloc[0]) if len(x) else np.nan
        for sc in ("trend", "slowdown", "acceleration"):
            p = g[(g.scenario == sc)].sort_values("period_start")
            end = p.iloc[-1]
            rows.append(dict(basis=basis, basis_label=BASIS_LABEL[basis], scenario=sc, scenario_label=SCEN_LABEL[sc],
                             share_now=float(now.share), share_now_month=now.period_start, share_2030=float(end.share),
                             share_2030_month=end.period_start, share_2030_lo=float(end.share_lo) if sc == "trend" else np.nan,
                             share_2030_hi=float(end.share_hi) if sc == "trend" else np.nan,
                             change_pts_to_2030=100 * (float(end.share) - float(now.share)),
                             share_dec_2022=dec[2022], share_dec_2023=dec[2023], share_dec_2024=dec[2024],
                             share_dec_2025=dec[2025], logit_slope_per_year=float(now.logit_slope_per_year),
                             logit_slope_se=float(now.logit_slope_se), slope_multiplier={"trend": 1.0, "slowdown": 0.5,
                                                                                         "acceleration": 1.5}[sc],
                             fit_window=fw, n_fit_months=n_fit, n_months_projected=len(p),
                             assumption=p.assumption.iloc[0]))
    s = pd.DataFrame(rows)
    s["caveat"] = [CAV["cashless"] + (" " + CAV["count_basis"] if b == "count_pos" else "") for b in s.basis]
    s["definition"] = ("share_now = observed 12-month rolling card share for the 12 months to share_now_month; share_2030 = "
                       "scenario value for Dec-2030; change_pts_to_2030 = percentage-point change. Shares are fractions (0-1). "
                       "The scenario applies slope_multiplier x the logit slope fitted on n_fit_months points (fit_window).")
    s["source"] = "cashless_scenarios.parquet"
    s["share_now_month"] = s.share_now_month.astype("datetime64[ms]")
    s["share_2030_month"] = s.share_2030_month.astype("datetime64[ms]")
    o = {"trend": 0, "slowdown": 1, "acceleration": 2}
    s = s.assign(_o=s.scenario.map(o)).sort_values(["basis", "_o"]).drop(columns="_o").reset_index(drop=True)
    return paths, s


# ============================================================================================ 7. law calendar
DIAC = re.compile(r"[\u064B-\u0652\u0640\u0670]")
AR_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def norm_ar(s: str) -> str:
    s = DIAC.sub("", (s or "").translate(AR_DIG))
    s = re.sub("[إأآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"[ \t\u00a0]+", " ", s).strip()


D_DMY = re.compile(r"(?<!\d)(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(1[234]\d\d)(?!\d)")
D_YMD = re.compile(r"(?<!\d)(1[234]\d\d)\s*/\s*(\d{1,2})\s*/\s*(\d{1,2})(?!\d)")
INSTR = re.compile(r"^(مرسوم ملكي|المرسوم الملكي|امر ملكي|الامر الملكي|امر سامي|الامر السامي|قرار مجلس الوزراء|"
                   r"قرار رقم|قرار وزاري|قرار|التاريخ)")
SKIP = re.compile(r"^(و?بناء|و?بعد|و?على\s|بعون|نحن\s|ان\s)")
INSTR_KIND = {"مرسوم ملكي": "royal_decree", "المرسوم الملكي": "royal_decree", "امر ملكي": "royal_order",
              "الامر الملكي": "royal_order", "امر سامي": "high_order", "الامر السامي": "high_order",
              "قرار مجلس الوزراء": "council_of_ministers_resolution", "قرار رقم": "resolution", "قرار وزاري": "ministerial_resolution",
              "قرار": "resolution", "التاريخ": "dated_header"}
INSTR_AR = {"royal_decree": "مرسوم ملكي", "royal_order": "أمر ملكي", "high_order": "أمر سامٍ",
            "council_of_ministers_resolution": "قرار مجلس الوزراء", "resolution": "قرار", "ministerial_resolution": "قرار وزاري",
            "dated_header": "تاريخ الإصدار"}


def h2g(y: int, m: int, d: int) -> tuple[pd.Timestamp | None, str]:
    try:
        return pd.Timestamp(Hijri(y, m, d).to_gregorian().isoformat()), "exact_day"
    except Exception:  # noqa: BLE001  (day 30 in a 29-day month in the source)
        try:
            return pd.Timestamp(Hijri(y, m, min(d, 29)).to_gregorian().isoformat()), "day_clipped_to_29"
        except Exception:  # noqa: BLE001
            return None, "invalid_date"


def hijri_year_span(y: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    lo = pd.Timestamp(Hijri(y, 1, 1).to_gregorian().isoformat())
    hi = pd.Timestamp(Hijri(y + 1, 1, 1).to_gregorian().isoformat()) - pd.Timedelta(days=1)
    return lo, hi


def instrument_number(raw: str) -> str:
    """'رقم (م 21) بتاريخ' / 'رقم ( م / 39 )' / 'رقم أ/90' -> 'م/21', 'م/39', 'أ/90' (letters kept as in the source)."""
    t = DIAC.sub("", raw.translate(AR_DIG))
    m = re.search(r"رقم\s*[:(]?\s*(.+?)\s*\)?\s*(?:،|,|و?بتاريخ|وتاريخ|تاريخ|وفي\s|في\s|$)", t)
    if not m:
        return ""
    no = m.group(1).strip(" ()[]:")
    no = re.sub(r"\s*/\s*", "/", no)
    no = re.sub(r"^([مأاب])\s+(\d)", r"\1/\2", no)   # 'م 21' -> 'م/21'
    return re.sub(r"\s+", " ", no)


def parse_issue(lines: list[str]) -> dict | None:
    for i, raw in enumerate(lines[2:60], start=2):
        t = norm_ar(raw)
        if re.match(r"^الماده\s", t):
            break
        if not t or SKIP.match(t) or not INSTR.match(t):
            continue
        m = D_DMY.search(t)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            m = D_YMD.search(t)
            if not m:
                continue
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        no = instrument_number(raw)
        kind = INSTR_KIND[INSTR.match(t).group(1)]
        g, prec = h2g(y, mo, d)
        return dict(instrument_kind=kind, instrument_no=no, date_hijri=f"{y}/{mo:02d}/{d:02d}", date=g,
                    date_precision=prec, header_line=i)
    return None


ONES = {"واحد": 1, "واحده": 1, "اثنين": 2, "اثنان": 2, "اثني": 2, "ثلاث": 3, "ثلاثه": 3, "اربع": 4, "اربعه": 4, "خمس": 5,
        "خمسه": 5, "ست": 6, "سته": 6, "سبع": 7, "سبعه": 7, "ثمان": 8, "ثماني": 8, "ثمانيه": 8, "تسع": 9, "تسعه": 9,
        "عشر": 10, "عشره": 10}
TENS = {"عشرين": 20, "عشرون": 20, "ثلاثين": 30, "ثلاثون": 30, "اربعين": 40, "اربعون": 40, "خمسين": 50, "خمسون": 50,
        "ستين": 60, "ستون": 60, "سبعين": 70, "سبعون": 70, "ثمانين": 80, "ثمانيين": 80, "ثمانون": 80, "تسعين": 90, "تسعون": 90}
HUND = {"مائه": 100, "مئه": 100, "ماه": 100, "مائتين": 200, "مائتي": 200, "مئتين": 200, "ثلاثمائه": 300, "ثلاثمئه": 300,
        "اربعمائه": 400, "خمسمائه": 500, "ستمائه": 600}


def cardinal(phrase: str) -> int | None:
    m = re.search(r"\(\s*(\d{1,4})\s*\)|(?<![\d/])(\d{1,4})(?![\d/])", phrase)
    if m:
        return int(m.group(1) or m.group(2))
    toks = [t for t in re.split(r"[\s()]+", phrase) if t]
    tot, ok, i = 0, False, 0
    while i < len(toks):
        w = toks[i]
        if w.startswith("و") and (w[1:] in ONES or w[1:] in TENS or w[1:] in HUND):
            w = w[1:]
        if w in HUND:
            tot += HUND[w]
        elif w in TENS:
            tot += TENS[w]
        elif w in ONES:
            if i + 1 < len(toks) and toks[i + 1] in ("عشر", "عشره"):
                tot += ONES[w] + 10
                i += 1
            else:
                tot += ONES[w]
        else:
            return None
        ok = True
        i += 1
    return tot if ok else None


CLAUSE = re.compile(r"عمل\s+(?:بهذا|بهذه|به|بها)(?P<rest>[^.؛\n]{0,220})")
OBJ_OK = re.compile(r"^\s*(?:\S+\s+){0,3}?(?:من|بعد|اعتبارا|ابتداء|في)\b")
OFF_UNIT = re.compile(r"بعد\s+(?:مضي\s+|انقضاء\s+|مرور\s+)?(?P<unit>سنه|سنتين|عام|عامين|شهر|شهرين)(?=[\s)،,]|$)")
OFF_NUM = re.compile(r"(?:بعد|لانقضاء|انقضاء)\s+(?:مضي\s+|انقضاء\s+|مرور\s+)?(?P<num>[^يشسع]{0,40}?|\(?[\w\s]{1,40}?\)?)\s*"
                     r"(?P<unit>يوما|يوم|ايام|شهرا|شهر|اشهر|سنوات|سنه|سنين)(?=[\s)،,]|$)")


def parse_clause(rest: str) -> dict | None:
    if not OBJ_OK.match(rest):
        return None
    if "نشر" in rest:
        base = "publication"
    elif re.search(r"صدور|اقرار|اعتماد|الموافقه|توقيع", rest):
        base = "issue_or_approval"
    else:
        return None
    if base == "issue_or_approval" and re.search(r"صدور\s+(لائحت|اللائح)", rest):
        return dict(basis="linked_instrument", offset_days=None, offset_months=None, parse_status="linked_to_other_instrument")
    explicit = D_YMD.search(rest) or D_DMY.search(rest)
    out = dict(basis=base, offset_days=None, offset_months=None, parse_status="unparsed", explicit_base_hijri="",
               first_of_next_month="اول الشهر" in rest)
    if explicit:
        g = explicit.groups()
        y, mo, d = (int(g[0]), int(g[1]), int(g[2])) if len(g[0]) == 4 else (int(g[2]), int(g[1]), int(g[0]))
        out["explicit_base_hijri"] = f"{y}/{mo:02d}/{d:02d}"
    m = OFF_UNIT.search(rest)
    if m:
        n = {"سنه": 12, "عام": 12, "سنتين": 24, "عامين": 24, "شهر": 1, "شهرين": 2}[m.group("unit")]
        return out | dict(offset_days=0, offset_months=n, parse_status="ok")
    m = OFF_NUM.search(rest)
    if m:
        n = cardinal(m.group("num"))
        if n is None:
            return out | dict(parse_status="unparsed_number")
        u = m.group("unit")
        if u.startswith(("يوم", "ايام")):
            return out | dict(offset_days=n, offset_months=0, parse_status="ok")
        if u.startswith(("شهر", "اشهر")):
            return out | dict(offset_days=0, offset_months=n, parse_status="ok")
        return out | dict(offset_days=0, offset_months=12 * n, parse_status="ok")
    if "اليوم التالي" in rest:
        return out | dict(offset_days=1, offset_months=0, parse_status="ok")
    if re.search(r"من\s+(?:تاريخ|يوم)", rest) or "اعتبارا" in rest:
        return out | dict(offset_days=0, offset_months=0, parse_status="ok")
    return out


def find_effective_clause(arts: pd.DataFrame, header: list[str]) -> dict | None:
    """Entry-into-force clause: the highest-numbered article whose clause is about the instrument itself;
    falls back to the decree items before the first article. Law text is used only here, in memory."""
    best = None
    for r in arts.sort_values(["article_no", "article_bis"]).itertuples():
        t = norm_ar(r.article_text)
        for m in CLAUSE.finditer(t):
            p = parse_clause(m.group("rest"))
            if p is not None:
                best = p | dict(article_key=str(r.article_key), clause_source="article")
    if best is not None:
        return best
    for raw in header:
        t = norm_ar(raw)
        for m in CLAUSE.finditer(t):
            p = parse_clause(m.group("rest"))
            if p is not None:
                return p | dict(article_key="", clause_source="decree_preamble")
    return None


# relevance to payments / banking / consumer finance (transparent heuristic; documented in SCHEMA.md)
LEX = [  # (weight, family, normalised title patterns)
    (1.0, "payments_banking_consumer_finance",
     ["المدفوعات", "الدفع", "البنك المركزي", "مؤسسه النقد", "النقد العربي", "مراقبه البنوك", "شركات التمويل",
      "التمويل الاستهلاكي", "المعلومات الائتمانيه", "حمايه المستهلك", "التجاره الالكترونيه", "الاوراق التجاريه",
      "الشيكات", "التعاملات الالكترونيه", "الايجار التمويلي", "التمويل العقاري", "القيمه المضافه", "الاحتيال المالي"]),
    (0.6, "finance_adjacent",
     ["بنك", "البنوك", "مصرف", "غسل", "الارهاب وتمويله", "البيانات الشخصيه", "السوق الماليه", "شركات التامين",
      "هيئه التامين", "التامين التعاوني", "المنشات الماليه", "الرهن", "ضمان الحقوق", "الافلاس", "الغش التجاري", "الزكاه",
      "ضريبه", "الضريبه", "الجمارك", "الاوراق الماليه", "المساهمات العقاريه", "الادخار", "التسليف"]),
    (0.3, "household_income_or_commerce",
     ["التامينات الاجتماعيه", "التقاعد", "الخدمه المدنيه", "الضمان الاجتماعي", "السجل التجاري", "المنافسه",
      "الامتياز التجاري", "نظام الشركات", "نظام العمل", "التجاره"]),
]
REL_Q = ["q_consumer_protection", "q_fee_transparency", "q_dispute_timeline", "q_compensation", "q_service_availability",
         "q_privacy_secrecy", "q_licensing"]
W_LEX, W_SUBSET, W_CLF = 0.6, 0.2, 0.2
PUB_LAG = pd.Timedelta(days=30)  # assumed max lag instrument -> Umm al-Qura publication (no publication dates in the corpus)
TIERS = ((0.7, "high"), (0.4, "medium"), (1e-9, "low"))


def lexicon(title: str, category: str) -> tuple[float, str, str]:
    t = norm_ar(title)
    for w, fam, pats in LEX:
        hits = [p for p in pats if (p == "نظام العمل" and t == "نظام العمل") or (p != "نظام العمل" and p in t)]
        if hits:
            return w, fam, "|".join(hits)
    if category == "financial":
        return 0.3, "category_financial", "category=financial"
    return 0.0, "", ""


def tier(s: float) -> str:
    for th, name in TIERS:
        if s >= th:
            return name
    return "none"


def build_law_calendar(checks: dict) -> pd.DataFrame:
    cat = json.loads((RAWLAWS / "laws_catalog.json").read_text(encoding="utf-8"))
    arts = pd.read_parquet(LAWS / "articles.parquet",
                           columns=["law_id", "article_no", "article_bis", "article_key", "article_text", "amendment_ref"])
    subset = set(pd.read_csv(LAWS / "banking_subset.csv").law_id)
    ld = pd.read_parquet(LAWS / "law_decisions.parquet")
    ld = ld[ld.question_id.isin(REL_Q) & (ld.option_id == "yes")]
    art_clf = ld.groupby(["law_id", "article_key"]).prob.max()
    law_clf = art_clf.groupby(level=0).mean()
    law_clf_n = art_clf.groupby(level=0).size()
    rows, n_issue, n_year_only, n_eff = [], 0, 0, 0
    for idx, c in enumerate(cat):
        lid = f"L{idx:03d}"
        fp = RAWLAWS / "laws" / c["filename"]
        lines = fp.read_text(encoding="utf-8").splitlines() if fp.exists() else []
        src = lines[1].split("Source:", 1)[1].strip() if len(lines) > 1 and "Source:" in lines[1] else ""
        lex_w, fam, terms = lexicon(c["title"], c["category"])
        in_sub = lid in subset
        clf = float(law_clf.get(lid, np.nan))
        score = W_LEX * lex_w + W_SUBSET * in_sub + W_CLF * (0.0 if np.isnan(clf) else clf)
        base = dict(law_id=lid, law_title=c["title"], category=c["category"], catalog_year_hijri=c.get("year_hijri") or "",
                    catalog_decree=c.get("royal_decree") or "", source_url=src, filename=c["filename"],
                    relevance_lexicon=lex_w, relevance_family=fam, relevance_terms=terms, in_banking_subset=in_sub,
                    classifier_signal=clf, classifier_n_articles=int(law_clf_n.get(lid, 0)))
        iss = parse_issue(lines)
        hdr = []
        if iss:
            n_issue += 1
            first_art = next((i for i, l in enumerate(lines) if re.match(r"^الماده\s", norm_ar(l))), min(len(lines), 60))
            hdr = lines[iss["header_line"]:first_art]
            rows.append(base | dict(event_type="issue", instrument_kind=iss["instrument_kind"],
                                    instrument_no=iss["instrument_no"], date_hijri=iss["date_hijri"],
                                    date_lo=iss["date"], date_hi=iss["date"], date_precision=iss["date_precision"],
                                    article_keys="", n_articles=pd.NA, effective_basis="", effective_offset="",
                                    clause_source="", relevance_score=score))
        else:
            y = c.get("year_hijri")
            if y and str(y).isdigit() and 1343 <= int(y) <= 1499:
                lo, hi = hijri_year_span(int(y))
                n_year_only += 1
                rows.append(base | dict(event_type="issue", instrument_kind="", instrument_no=c.get("royal_decree") or "",
                                        date_hijri=f"{y}", date_lo=lo, date_hi=hi, date_precision="hijri_year_only",
                                        article_keys="", n_articles=pd.NA, effective_basis="", effective_offset="",
                                        clause_source="", relevance_score=score))
        la = arts[arts.law_id == lid]
        if iss and iss["date"] is not None and len(la):
            cl = find_effective_clause(la, hdr)
            if cl and cl["parse_status"] == "ok":
                if cl.get("explicit_base_hijri"):
                    y, mo, d = map(int, cl["explicit_base_hijri"].split("/"))
                    b, _ = h2g(y, mo, d)
                    lag, prec = pd.Timedelta(days=0), "explicit_base_date_in_clause"
                else:
                    b = iss["date"]
                    lag = PUB_LAG if cl["basis"] == "publication" else pd.Timedelta(days=0)
                    prec = (f"estimated: publication assumed 0-{PUB_LAG.days} days after the instrument date"
                            if cl["basis"] == "publication" else "estimated: offset from the instrument date")
                if b is not None:
                    lo = b + pd.DateOffset(months=int(cl["offset_months"])) + pd.Timedelta(days=int(cl["offset_days"]))
                    hi = lo + lag + (pd.Timedelta(days=31) if cl["first_of_next_month"] else pd.Timedelta(days=0))
                    off = (f"{cl['offset_days']} days" if cl["offset_days"] else "") + \
                          (f"{cl['offset_months']} months" if cl["offset_months"] else "")
                    n_eff += 1
                    rows.append(base | dict(event_type="effective_est", instrument_kind=iss["instrument_kind"],
                                            instrument_no=iss["instrument_no"], date_hijri=cl.get("explicit_base_hijri") or "",
                                            date_lo=lo, date_hi=hi, date_precision=prec, article_keys=cl["article_key"],
                                            n_articles=pd.NA, effective_basis=cl["basis"], effective_offset=off or "0 days",
                                            clause_source=cl["clause_source"], relevance_score=score))
        # amendments (dated instruments listed in the amendment panels)
        am = {}
        for r in la[la.amendment_ref.fillna("") != ""].sort_values(["article_no", "article_bis"]).itertuples():
            for part in r.amendment_ref.split("; "):
                m = re.match(r"^\s*(RD|CoM|RO|Dec)\s*(.*?)\s*\((1[34]\d\d)/(\d{2})/(\d{2})H\)", part)
                if not m:
                    continue
                am.setdefault(part.strip(), (m, []))[1].append(str(r.article_key))
        for part, (m, keys) in sorted(am.items()):
            y, mo, d = int(m.group(3)), int(m.group(4)), int(m.group(5))
            g, prec = h2g(y, mo, d)
            if g is None:
                continue
            kind = {"RD": "royal_decree", "CoM": "council_of_ministers_resolution", "RO": "royal_order",
                    "Dec": "resolution"}[m.group(1)]
            ak = [k for k in keys]
            a_clf = [art_clf.get((lid, k), np.nan) for k in ak]
            a_clf = [x for x in a_clf if not np.isnan(x)]
            clf_a = float(np.mean(a_clf)) if a_clf else (0.0 if np.isnan(clf) else clf)
            s_a = W_LEX * lex_w + W_SUBSET * in_sub + W_CLF * clf_a
            rows.append(base | dict(event_type="amendment", instrument_kind=kind, instrument_no=m.group(2).strip(),
                                    date_hijri=f"{y}/{mo:02d}/{d:02d}", date_lo=g, date_hi=g, date_precision=prec,
                                    article_keys=",".join(ak), n_articles=len(ak), effective_basis="", effective_offset="",
                                    clause_source="", relevance_score=s_a, classifier_signal=clf_a if a_clf else clf))
    lc = pd.DataFrame(rows)
    lc["relevance_tier"] = lc.relevance_score.map(tier)
    lc["date_lo"] = pd.to_datetime(lc.date_lo).astype("datetime64[ms]")
    lc["date_hi"] = pd.to_datetime(lc.date_hi).astype("datetime64[ms]")
    lc["n_articles"] = lc.n_articles.astype("Int64")
    lc["instrument_ref"] = [f"{INSTR_AR.get(k, '')} {n}".strip() for k, n in zip(lc.instrument_kind, lc.instrument_no)]
    lc["definition"] = (
        "One row per dated legal event in the 514-law corpus. issue = date of the issuing instrument in the law's header "
        "(Hijri -> Gregorian, Umm al-Qura); effective_est = entry into force estimated from the law's own clause "
        "(offset from publication, publication assumed 0-30 days after the instrument; [date_lo, date_hi] is the "
        "window); amendment = date of an amending instrument listed in an article's amendment panel (article_keys = "
        "amended articles). relevance_score = 0.6 x title lexicon (1 payments/banking/consumer finance, 0.6 finance-"
        "adjacent, 0.3 household income/commerce or category=financial) + 0.2 x in the curated banking subset + 0.2 x "
        "classifier_signal (mean over articles of the max jeb P(yes) on consumer-finance questions; subset laws only). "
        "Tiers: high >= 0.7, medium >= 0.4, low > 0. No law text is stored.")
    lc["source"] = "data/raw/laws headers + laws_catalog.json; articles.parquet (clauses/amendment panels, text not stored); law_decisions.parquet; banking_subset.csv"
    cols = ["law_id", "law_title", "category", "event_type", "instrument_kind", "instrument_no", "instrument_ref",
            "date_hijri", "date_lo", "date_hi", "date_precision", "article_keys", "n_articles", "effective_basis",
            "effective_offset", "clause_source", "relevance_score", "relevance_tier", "relevance_lexicon",
            "relevance_family", "relevance_terms", "in_banking_subset", "classifier_signal", "classifier_n_articles",
            "catalog_year_hijri", "catalog_decree", "source_url", "filename", "definition", "source"]
    ev_order = {"issue": 0, "effective_est": 1, "amendment": 2}
    lc = lc.assign(_e=lc.event_type.map(ev_order))[cols + ["_e"]].sort_values(
        ["law_id", "_e", "date_lo", "instrument_no", "article_keys"]).drop(columns="_e").reset_index(drop=True)
    checks["law_calendar_counts"] = dict(laws_in_catalog=len(cat), issue_exact=n_issue, issue_year_only=n_year_only,
                                         effective_est=n_eff, amendment_events=int((lc.event_type == "amendment").sum()))
    return lc


# ============================================================================================ 8. attribution
def cp_window(freq: str, t: pd.Timestamp) -> tuple[pd.Timestamp, pd.Timestamp]:
    if freq == "M":
        return t - pd.DateOffset(months=1), t + pd.DateOffset(months=1) - pd.Timedelta(days=1)
    return t - pd.Timedelta(days=7), t + pd.Timedelta(days=6)


MCP_COLS = ["law_id", "event_type", "instrument_no", "article_checked", "mcp_tool", "mcp_query", "verified",
            "check_level", "verified_title", "verified_date_hijri", "note", "checked_on"]
MCP_CUT_NOTE = "not checked with the MCP (outside the verification cut: candidate_rank 1 or relevance_score >= 0.4)"


# A10 (2026-12-23): citation strings are shown in the Space, so they are written in Arabic only. Before this fix the
# entry-into-force offset was pasted in English ("سريان بعد 1 days من النشر"), a decree-preamble clause gave an empty
# "المادة ()", and an undated-instrument header read "تاريخ الإصدار بتاريخ". The machine-readable columns
# (effective_offset, instrument_ref, article_no) are unchanged.
def _count_ar(n: int, one: str, two: str, few: str, many: str) -> str:
    """Arabic counted noun: 1 -> '<one> واحد', 2 -> dual, 3-10 -> 'n <plural>', 11+ -> 'n <accusative singular>'."""
    if n == 1:
        return one
    if n == 2:
        return two
    return f"{n} {few}" if 3 <= n <= 10 else f"{n} {many}"


def offset_ar(offset: str, basis: str) -> str:
    """'90 days' / '6 months' / '0 days' (mart_law_calendar.effective_offset) -> an Arabic entry-into-force phrase."""
    base = "النشر" if basis == "publication" else "الصدور"
    m = re.fullmatch(r"\s*(\d+) (days|months)\s*", offset or "")
    assert m, f"unexpected effective_offset {offset!r}"
    n, unit = int(m.group(1)), m.group(2)
    if n == 0:
        return f"سريان من تاريخ {base}"
    if unit == "days":
        span = _count_ar(n, "يوم واحد", "يومين", "أيام", "يومًا")
    else:
        span = _count_ar(n, "شهر واحد", "شهرين", "أشهر", "شهرًا")
    return f"سريان بعد {span} من {base}"


def title_ar(title: str) -> str:
    """Law title as cited: collapsed whitespace, no padding inside brackets, no trailing full stop (a few corpus titles
    carry one, a double space or '( ... )')."""
    t = re.sub(r"\s+", " ", title or "").strip().rstrip(".").strip()
    return re.sub(r"\s+\)", ")", re.sub(r"\(\s+", "(", t))


def articles_ar(keys: str) -> str:
    """'1,14' -> 'المواد (1، 14)'; '30' -> 'المادة (30)'; '' -> ''."""
    k = [s.strip() for s in str(keys or "").split(",") if s.strip()]
    if not k:
        return ""
    return f"المادة ({k[0]})" if len(k) == 1 else f"المواد ({'، '.join(k)})"


def load_mcp() -> pd.DataFrame:
    """Manual verification log (one row per law event checked with the Saudi Laws MCP; written by hand, see SCHEMA)."""
    if not MCP_REF.exists():
        return pd.DataFrame(columns=MCP_COLS)
    m = pd.read_csv(MCP_REF, dtype=str, keep_default_na=False)
    missing = [c for c in MCP_COLS if c not in m.columns]
    assert not missing, f"MCP verification log lacks columns {missing}"
    assert set(m.check_level) <= {"verified", "partial"}, "check_level must be verified|partial"
    m["verified"] = m.verified.str.lower().eq("true")
    assert (m.verified == m.check_level.eq("verified")).all(), "verified must equal (check_level == verified)"
    assert not m.duplicated(["law_id", "event_type", "instrument_no"]).any(), "duplicate MCP log keys"
    return m


def build_attribution(I: dict, lc: pd.DataFrame, cm: pd.DataFrame, cw: pd.DataFrame, checks: dict) -> pd.DataFrame:
    cp = I["cp"].copy()
    cp["period_start"] = pd.to_datetime(cp.period_start).astype("datetime64[ns]")
    ev = pd.read_parquet(CALD / "cal_events.parquet")
    ev["event_date"] = pd.to_datetime(ev.event_date)
    mcp = load_mcp()
    mcp_used: set = set()
    dated = lc[lc.date_precision != "hijri_year_only"]
    yr_only = lc[lc.date_precision == "hijri_year_only"]
    rows = []
    cp = cp.sort_values(["series_id", "period_start", "kind"]).reset_index(drop=True)
    for i, r in cp.iterrows():
        t = r.period_start
        ws, we = cp_window(r.freq, t)
        cpid = f"{r.series_id}|{r.kind}|{t:%Y-%m-%d}"
        lag = pd.DateOffset(months=1) if r.freq == "M" else pd.Timedelta(days=7)
        m = dated[(dated.date_lo <= we) & (dated.date_hi >= ws)].copy()
        und = yr_only[(yr_only.date_lo <= we) & (yr_only.date_hi >= ws)]
        in_ev = ev[(ev.event_date >= ws) & (ev.event_date <= we)]
        nxt = ev[(ev.event_date > we) & (ev.event_date <= we + lag)]
        cal = cm if r.freq == "M" else cw
        ctx = []
        for p in ([t - pd.DateOffset(months=1), t] if r.freq == "M" else [t - pd.Timedelta(days=7), t]):
            if p in cal.index:
                em, _ = (_event_markers_m if r.freq == "M" else _event_markers_w)(cal.loc[p])
                ctx.append(f"{p:%Y-%m-%d}: {em or 'none'}")
        head = dict(changepoint_id=cpid, series_id=r.series_id, freq=r.freq, cp_kind=r.kind, cp_period_start=t,
                    cp_magnitude_pct=r.magnitude_pct, cp_score=r.score, cp_tier=r.tier,
                    cp_paired_impulse_12m=bool(r.paired_impulse_12m), window_start=ws, window_end=we,
                    window_rule="[T-1 period, T]: the previous " + ("month" if r.freq == "M" else "Sun-Sat week") +
                                " and the changepoint period itself",
                    n_law_events_screened=len(dated), n_law_events_in_window=len(m),
                    n_relevant_in_window=int((m.relevance_score >= 0.4).sum()),
                    n_undatable_laws_overlapping=len(und),
                    cal_events_in_window="; ".join(f"{e.event_id} ({e.event_date:%Y-%m-%d}: {e.label})" for e in in_ev.itertuples()),
                    cal_events_next_period_outside_window="; ".join(
                        f"{e.event_id} ({e.event_date:%Y-%m-%d}: {e.label})" for e in nxt.itertuples()),
                    calendar_context="; ".join(ctx))
        if m.empty:
            rows.append(head | dict(candidate_rank=0, match_status="no_dated_law_event_in_window",
                                    n_relevant_exact_in_window=0))
            continue
        m["dist_days"] = [0 if d <= t <= h else min(abs((d - t).days), abs((h - t).days)) for d, h in zip(m.date_lo, m.date_hi)]
        m["match_strength"] = np.where(m.event_type == "effective_est",
                                       np.where(m.date_precision == "explicit_base_date_in_clause", "explicit_base_date",
                                                "estimated_window_overlap"), "exact_date")
        m["_ms"] = m.match_strength.map({"exact_date": 0, "explicit_base_date": 1, "estimated_window_overlap": 2})
        m = m.sort_values(["relevance_score", "_ms", "dist_days", "law_id", "event_type", "instrument_no", "article_keys"],
                          ascending=[False, True, True, True, True, True, True]).reset_index(drop=True)
        head["n_relevant_exact_in_window"] = int(((m.relevance_score >= 0.4) & (m.match_strength == "exact_date")).sum())
        status = "relevant_cooccurrence" if (m.relevance_score >= 0.4).any() else "only_low_relevance_laws_in_window"
        for k, x in m.iterrows():
            t_ar = title_ar(x.law_title)
            if x.event_type == "issue":
                instr = "صدر" if x.instrument_kind == "dated_header" else f"{x.instrument_ref}"
                cit = f"{t_ar} — {instr} بتاريخ {x.date_hijri}هـ ({x.date_lo:%Y-%m-%d})"
            elif x.event_type == "effective_est":
                # a clause in the decree items before the first article has no article number: cite the instrument
                where = (f"، المادة ({x.article_keys})" if str(x.article_keys).strip()
                         else (f" — {x.instrument_ref}" if str(x.instrument_ref).strip() else ""))
                cit = (f"{t_ar}{where}: {offset_ar(x.effective_offset, x.effective_basis)} "
                       f"(تقدير {x.date_lo:%Y-%m-%d}..{x.date_hi:%Y-%m-%d})")
            else:
                arts_ = articles_ar(x.article_keys)
                cit = (f"{t_ar}{'، ' + arts_ if arts_ else ''} — تعديل {x.instrument_ref} بتاريخ {x.date_hijri}هـ "
                       f"({x.date_lo:%Y-%m-%d})")
            assert re.search(r"[A-Za-z]", cit) is None, f"Latin letters in an Arabic citation: {x.law_id} {x.event_type}"
            v = mcp[(mcp.law_id == x.law_id) & (mcp.event_type == x.event_type) & (mcp.instrument_no == x.instrument_no)]
            vr = v.iloc[0] if len(v) else None
            if vr is not None:
                mcp_used.add((vr.law_id, vr.event_type, vr.instrument_no))
            rows.append(head | dict(
                candidate_rank=k + 1, match_status=status, law_id=x.law_id, law_title=x.law_title, category=x.category,
                event_type=x.event_type, instrument_ref=x.instrument_ref, date_hijri=x.date_hijri, event_date_lo=x.date_lo,
                event_date_hi=x.date_hi, date_precision=x.date_precision, match_strength=x.match_strength,
                days_from_cp=int(x.dist_days),
                article_no=x.article_keys, citation=cit, source_url=x.source_url, relevance_score=x.relevance_score,
                relevance_tier=x.relevance_tier, relevance_family=x.relevance_family, relevance_terms=x.relevance_terms,
                in_banking_subset=bool(x.in_banking_subset), classifier_signal=x.classifier_signal,
                mcp_verified=bool(vr.verified) if vr is not None else False,
                mcp_check_level=vr.check_level if vr is not None else "not_checked",
                mcp_tool=vr.mcp_tool if vr is not None else "", mcp_article_checked=vr.article_checked if vr is not None else "",
                mcp_note=vr.note if vr is not None else MCP_CUT_NOTE))
    out = pd.DataFrame(rows)
    out["interpretation"] = ("Temporal co-occurrence only: the event date falls in the window; this is NOT evidence that "
                             "the law caused the changepoint.")
    out["definition"] = (
        "One row per changepoint x dated law event whose date (or estimated effective window) overlaps [T-1 period, T]; "
        "candidate_rank 0 = no event in the window (a valid result). Ranked by relevance_score (payments/banking/"
        "consumer finance), then match_strength (exact_date > explicit_base_date > estimated_window_overlap), then "
        "days_from_cp (0 = the event window contains T). n_law_events_screened = dated events in mart_law_calendar; "
        "n_undatable_laws_overlapping = laws dated only to a Hijri year that overlaps the window (not matched). "
        "cal_events_* = calendar regulatory events (cal_events) in the window / in the period after it (context only, "
        "never a match). calendar_context = calendar regressors already in the model for the window's periods. "
        "MCP check (Saudi Laws MCP search_laws_tool / read_law_tool, log in data/reference/law_attribution/"
        "mcp_verification_a8a.csv): mcp_check_level = verified (the MCP-served text confirms the dated element: the "
        "amendment note with instrument number and Hijri date in the named article, or the entry-into-force clause "
        "with the parsed offset), partial (law title and related text confirmed, but the instrument number/date line "
        "is not served by the MCP; the date then rests on the local BOE header), not_checked (outside the cut: "
        "candidate_rank 1 or relevance_score >= 0.4). mcp_verified = (mcp_check_level == 'verified').")
    out["caveat"] = CAV["changepoint"]
    for c in ("cp_period_start", "window_start", "window_end", "event_date_lo", "event_date_hi"):
        out[c] = pd.to_datetime(out[c]).astype("datetime64[ms]")
    for c in ("days_from_cp",):
        out[c] = out[c].astype("Int64")
    cols = ["changepoint_id", "series_id", "freq", "cp_kind", "cp_period_start", "cp_magnitude_pct", "cp_score", "cp_tier",
            "cp_paired_impulse_12m", "window_start", "window_end", "window_rule", "match_status", "candidate_rank",
            "law_id", "law_title", "category", "event_type", "instrument_ref", "date_hijri", "event_date_lo",
            "event_date_hi", "date_precision", "match_strength", "days_from_cp", "article_no", "citation", "source_url",
            "relevance_score",
            "relevance_tier", "relevance_family", "relevance_terms", "in_banking_subset", "classifier_signal",
            "mcp_verified", "mcp_check_level", "mcp_tool", "mcp_article_checked", "mcp_note", "n_law_events_screened",
            "n_law_events_in_window", "n_relevant_in_window", "n_relevant_exact_in_window", "n_undatable_laws_overlapping",
            "cal_events_in_window",
            "cal_events_next_period_outside_window", "calendar_context", "interpretation", "definition", "caveat"]
    for c in cols:
        if c not in out:
            out[c] = np.nan
    out = out[cols].sort_values(["series_id", "cp_period_start", "cp_kind", "candidate_rank"]).reset_index(drop=True)
    for c in ("mcp_verified", "in_banking_subset"):
        out[c] = out[c].astype("boolean")
    checks["attribution_counts"] = out.groupby("match_status").changepoint_id.nunique().to_dict()
    # verification coverage: every candidate in the cut has a log entry, and every log entry matched a candidate
    if len(mcp):
        cand = out[out.candidate_rank > 0]
        cut = cand[(cand.candidate_rank == 1) | (cand.relevance_score >= 0.4)]
        uncovered = cut[cut.mcp_check_level == "not_checked"]
        unused = sorted(set(map(tuple, mcp[["law_id", "event_type", "instrument_no"]].values)) - mcp_used)
        assert uncovered.empty, f"candidates in the MCP cut without a log entry: {uncovered[['changepoint_id', 'law_id']].values.tolist()}"
        assert not unused, f"MCP log rows that match no candidate: {unused}"
        checks["mcp_verification"] = dict(
            log_rows=len(mcp), cut_rows=len(cut),
            cut_by_level=cut.mcp_check_level.value_counts().sort_index().to_dict(),
            all_candidates_by_level=cand.mcp_check_level.value_counts().sort_index().to_dict())
    return out


# ============================================================================================ 9. Tab 3 bridge
BRIDGE_PRIORITY = [("eid_fitr_days", "eid_fitr_holiday"), ("eid_adha_days", "eid_adha_holiday"),
                   ("last10_days", "ramadan_last10"), ("ram_main_days", "ramadan"), ("pre_adha_days", "pre_eid_adha"),
                   ("post_eid_days", "post_eid_fitr"), ("has_payday", "salary_week"),
                   ("post_payday_week", "post_salary_week")]


def build_bridge(I: dict, cw: pd.DataFrame) -> pd.DataFrame:
    pk = I["pk"].copy()
    pk["week_start"] = pd.to_datetime(pk.week_start).astype("datetime64[ns]")
    d = C.cal_daily()
    d = d.assign(week_start=d.date - pd.to_timedelta((d.date.dt.dayofweek + 1) % 7, unit="D"))
    pay = d[d.c_payday == 1].groupby("week_start").date.min()
    mid = d.set_index("date")
    cal = cw.reindex(pk.week_start)
    b = pk.merge(cal.reset_index().rename(columns={"index": "week_start"}), on="week_start", how="left", validate="1:1")
    assert b.n_days.eq(7).all()
    b["payday_date"] = b.week_start.map(pay)
    b["payday_weekday"] = b.payday_date.dt.day_name()
    b["hijri_year_mid"] = [int(mid.loc[w + pd.Timedelta(days=3), "hijri_year"]) for w in b.week_start]
    b["hijri_month_mid"] = [int(mid.loc[w + pd.Timedelta(days=3), "hijri_month"]) for w in b.week_start]

    def hy_of(w, flag):
        x = d[(d.week_start == w) & (d[flag] == 1)]
        return int(x.hijri_year.iloc[0]) if len(x) else None

    ev, wid = [], []
    prev_pay = None
    for r in b.itertuples():
        lab = next((lab for col, lab in BRIDGE_PRIORITY if getattr(r, col) > 0), "normal")
        ev.append(lab)
        flagcol = {"eid_fitr_holiday": "c_eid_fitr", "eid_adha_holiday": "c_eid_adha", "ramadan_last10": "c_last10",
                   "ramadan": "c_ram_main", "pre_eid_adha": "c_pre_adha", "post_eid_fitr": "c_post_eid"}.get(lab)
        if flagcol:
            hy = hy_of(r.week_start, flagcol)
            base = {"ramadan_last10": "ramadan", "ramadan": "ramadan"}.get(lab, lab)
            wid.append(f"{base}_{hy}H")
        elif lab == "salary_week":
            wid.append(f"salary_{r.payday_date:%Y-%m}")
        elif lab == "post_salary_week" and prev_pay is not None:
            wid.append(f"post_salary_{prev_pay:%Y-%m}")
        else:
            wid.append("")
        if pd.notna(r.payday_date):
            prev_pay = r.payday_date
    b["bridge_event"] = ev
    b["event_window_id"] = wid
    fn = I["fn"]
    fw = fn[fn.target_id == "national_weekly"][["period_start", "p10", "p50", "p90", "model", "origin"]].rename(
        columns={"period_start": "week_start", "p10": "forecast_p10_sar_mn", "p50": "forecast_p50_sar_mn",
                 "p90": "forecast_p90_sar_mn", "model": "forecast_model", "origin": "forecast_origin"})
    b = b.merge(fw, on="week_start", how="left", validate="1:1")
    lo, hi = pd.Timestamp(CW.COMMON_WINDOW[0]), pd.Timestamp(CW.COMMON_WINDOW[1])
    rlo, rhi = pd.Timestamp(CW.ROBUST_WINDOW[0]), pd.Timestamp(CW.ROBUST_WINDOW[1])
    we = b.week_start + pd.Timedelta(days=6)
    b["n_days_in_review_common_window"] = [max(0, (min(e, hi) - max(s, lo)).days + 1) for s, e in zip(b.week_start, we)]
    b["in_review_common_window"] = b.n_days_in_review_common_window == 7
    b["in_review_robust_window"] = (b.week_start >= rlo) & (we <= rhi)
    b["salary_window_days"] = b.salary_window_days.astype(int)
    b["expected_uplift_pct"] = 100 * b.expected_uplift
    b["expected_uplift_ci_lo_pct"] = 100 * b.expected_uplift_ci_lo
    b["expected_uplift_ci_hi_pct"] = 100 * b.expected_uplift_ci_hi
    b["observed_uplift_pct"] = 100 * b.observed_uplift
    b["join_keys"] = ("week_start (DATE, Sunday of a Sun-Sat week; = cal_weekly.week_start with week_def='sun'). "
                      "Reviews: week_start = review_date - dayofweek(review_date) in DuckDB (Sunday=0). Event-level: "
                      "event_window_id. Daily joins: cal_daily.date.")
    b["definition"] = (
        "Tab 3 calendar side, one row per Sun-Sat week 2015-2027. expected_uplift_pct = whole-week calendar effect vs a "
        "no-event week of the same season and trend, from the national weekly elasticity regression (n_obs = weeks "
        "2020-08..2026-12; other weeks are extrapolations), 95% delta-method CI; peak = >= +10% with CI above 0, trough "
        "= <= -10% with CI below 0. observed_uplift_pct = actual / model baseline - 1 where data exist. bridge_event = "
        "the week's main salary/Ramadan/Eid label by priority Eid > last-10 > Ramadan > pre-Adha > post-Eid > salary > "
        "post-salary. Day counts are from the model calendar (mutually exclusive categories). forecast_* = national "
        "weekly forecast (80% band) where the week is in forecast_next.")
    b["caveat"] = [" ".join(([CAV["prelim"]] if p else []) + ([CAV["proj_cal"]] if c else []) +
                            (["Expected uplift outside 2020-08..2026-12 is an extrapolation of the 2020-26 coefficients."]
                             if (w < pd.Timestamp("2020-08-02") or w > pd.Timestamp("2026-12-13")) else []))
                   for p, c, w in zip(b.is_preliminary, b.calendar_projected, b.week_start)]
    cols = ["week_start", "week_end", "hijri_year_mid", "hijri_month_mid", "bridge_event", "event_window_id", "peak_type",
            "is_peak", "is_trough", "expected_uplift_pct", "expected_uplift_ci_lo_pct", "expected_uplift_ci_hi_pct",
            "components", "observed_uplift_pct", "pos_value_sar_mn", "forecast_p10_sar_mn", "forecast_p50_sar_mn",
            "forecast_p90_sar_mn", "forecast_model", "forecast_origin", "payday_date", "payday_weekday", "has_payday",
            "post_payday_week", "salary_window_days", "ram_main_days", "last10_days", "eid_fitr_days", "post_eid_days",
            "pre_adha_days", "eid_adha_days", "school_break_days", "summer_break_days", "natday_obs", "founding_obs",
            "is_future", "is_preliminary", "calendar_projected", "n_days_in_review_common_window",
            "in_review_common_window", "in_review_robust_window", "join_keys", "definition", "caveat"]
    b = b[cols].copy()
    for c in ("has_payday", "post_payday_week", "ram_main_days", "last10_days", "eid_fitr_days", "post_eid_days",
              "pre_adha_days", "eid_adha_days", "school_break_days", "summer_break_days", "natday_obs", "founding_obs"):
        b[c] = b[c].astype(int)
    for c in ("week_start", "week_end", "payday_date", "forecast_origin"):
        b[c] = pd.to_datetime(b[c]).astype("datetime64[ms]")
    return b.sort_values("week_start").reset_index(drop=True)


# ============================================================================================ 10. headlines
def build_headlines(I: dict, marts: dict, checks: dict) -> pd.DataFrame:
    abl, sc, ew, fan, cs, rg = (marts["mart_pos_calendar_ablation"], marts["mart_pos_scorecard"],
                                marts["mart_pos_elasticity_sector_weekly"], marts["mart_pos_fan_chart"],
                                marts["mart_pos_cashless_summary"], marts["mart_pos_regime_errors"])
    best = I["best"]
    H = []

    def a_row(hid):
        return abl[abl.headline_id == hid].iloc[0]

    r = a_row("H1_weekly_ramadan_hijri")
    hw = rg[(rg.target_id == "national_weekly") & (rg.evaluation == "holdout_rolling_frozen")].set_index("model_role")
    H.append(dict(headline_id="H1_weekly_ramadan_hijri", audit_e_item=1, tab="Tab 2",
                  statement=(f"Weekly: Hijri calendar terms cut Ramadan/Eid-week forecast error by {r.mae_reduction_vs_A0_pct:.0f}% "
                             f"(MAE, 95% CI {r.mae_reduction_vs_A0_ci_lo:.0f}-{r.mae_reduction_vs_A0_ci_hi:.0f}%, "
                             f"p={r.dm_p_vs_A0:.3f}; {r.n_targets} distinct weeks, {r.seasons_improved_vs_A0}/{r.n_seasons} "
                             f"seasons; backtest 2023-25). Holdout 2026: Ramadan/Eid-week MASE "
                             f"{hw.loc['no_calendar_twin', 'mase_re']:.2f} without calendar vs {hw.loc['best', 'mase_re']:.2f} "
                             f"with it ({int(hw.loc['best', 'n_re'])} weeks)."),
                  value=r.mae_reduction_vs_A0_pct, ci_lo=r.mae_reduction_vs_A0_ci_lo, ci_hi=r.mae_reduction_vs_A0_ci_hi,
                  p_value=r.dm_p_vs_A0, n=int(r.n_targets), n_unit="distinct Ramadan/Eid weeks (dense 4-weekly origins)",
                  definition="% reduction in MAE, ridge +Hijri vs ridge without calendar, each target week counted once",
                  source_mart="mart_pos_calendar_ablation", source_filter="headline_id='H1_weekly_ramadan_hijri'",
                  caveat=CAV["dense"]))
    r = a_row("H2_weekly_normal_payday")
    H.append(dict(headline_id="H2_weekly_normal_payday", audit_e_item=2, tab="Tab 2",
                  statement=(f"Weekly, normal weeks: payday terms cut forecast error by {r.mae_reduction_vs_A0_pct:.0f}% "
                             f"(MAE, CI {r.mae_reduction_vs_A0_ci_lo:.0f}-{r.mae_reduction_vs_A0_ci_hi:.0f}%, "
                             f"p={r.dm_p_vs_A0:.4f}; {r.n_targets} weeks)."),
                  value=r.mae_reduction_vs_A0_pct, ci_lo=r.mae_reduction_vs_A0_ci_lo, ci_hi=r.mae_reduction_vs_A0_ci_hi,
                  p_value=r.dm_p_vs_A0, n=int(r.n_targets), n_unit="distinct normal weeks (dense 4-weekly origins)",
                  definition="% reduction in MAE, ridge +payday (nested, incl. Hijri) vs ridge without calendar",
                  source_mart="mart_pos_calendar_ablation", source_filter="headline_id='H2_weekly_normal_payday'",
                  caveat=CAV["dense"]))
    for tid, hid, item in (("national_weekly", "H3a_holdout_weekly", 3), ("national_monthly", "H3b_holdout_monthly", 3)):
        s = sc[(sc.target_id == tid) & (sc.evaluation == "holdout_rolling_frozen") & (sc.subset == "all") &
               (sc.model_role == "best")].iloc[0]
        extra = (f" It is also {abs(s.vs_twin_mae_change_pct):.0f}% lower than the same model without calendar terms "
                 f"(p={s.vs_twin_dm_p:.3f}).") if tid == "national_weekly" else \
            " Show only together with H4 (monthly calendar gain not confirmed on the holdout)."
        # monthly MASE at 3 decimals: 0.3647 is 0.36 at 2 d.p. (AUDIT-E printed 0.37 = 0.365 rounded twice) and H4
        # quotes 0.320 / 0.365, so 3 decimals keep H3b and H4 consistent; weekly 0.390 / 0.854 -> 0.39 / 0.85 as in AUDIT-E
        dp = 2 if tid == "national_weekly" else 3
        H.append(dict(headline_id=hid, audit_e_item=item, tab="Tab 2",
                      statement=(f"Holdout 2026 ({target_label(tid)}): MASE {s.mase:.{dp}f} vs {s.mase_snaive:.{dp}f} for seasonal "
                                 f"naive, i.e. {abs(s.vs_snaive_mae_change_pct):.0f}% lower MAE (p={s.vs_snaive_dm_p:.3f}; "
                                 f"n={s.n_targets} {'weeks' if tid == 'national_weekly' else 'months'}).{extra}"),
                      value=s.vs_snaive_mae_change_pct, ci_lo=s.vs_snaive_ci_lo, ci_hi=s.vs_snaive_ci_hi,
                      p_value=s.vs_snaive_dm_p, n=int(s.n_targets), n_unit="holdout periods",
                      definition="% change in MAE of the best model vs seasonal naive on the 2026 holdout (rolling, frozen "
                                 "parameters); MASE = error / in-sample seasonal-naive MAE",
                      source_mart="mart_pos_scorecard",
                      source_filter=f"target_id='{tid}' AND evaluation='holdout_rolling_frozen' AND subset='all' AND model_role='best'",
                      caveat=s.caveat))
    r = a_row("H4_monthly_ramadan_hijri")
    hm = sc[(sc.target_id == "national_monthly") & (sc.evaluation == "holdout_rolling_frozen") & (sc.subset == "all")].set_index("model_role")
    H.append(dict(headline_id="H4_monthly_ramadan_hijri", audit_e_item=4, tab="Tab 2",
                  statement=(f"Monthly: Hijri terms cut Ramadan/Eid-month error by {r.mae_reduction_vs_A0_pct:.0f}% in the "
                             f"backtest (CI {r.mae_reduction_vs_A0_ci_lo:.0f}-{r.mae_reduction_vs_A0_ci_hi:.0f}%, "
                             f"p={r.dm_p_vs_A0:.3f}, {r.seasons_improved_vs_A0}/{r.n_seasons} seasons, {r.n_targets} months) "
                             f"but this is NOT confirmed on the 2026 holdout: no-calendar MASE "
                             f"{hm.loc['no_calendar_twin', 'mase']:.3f} vs {hm.loc['best', 'mase']:.3f} for the selected model."),
                  value=r.mae_reduction_vs_A0_pct, ci_lo=r.mae_reduction_vs_A0_ci_lo, ci_hi=r.mae_reduction_vs_A0_ci_hi,
                  p_value=r.dm_p_vs_A0, n=int(r.n_targets), n_unit="distinct Ramadan/Eid months (backtest)",
                  definition="% reduction in MAE, SARIMAX +Hijri vs SARIMA without calendar, Ramadan/Eid months",
                  source_mart="mart_pos_calendar_ablation", source_filter="headline_id='H4_monthly_ramadan_hijri'",
                  caveat=r.caveat))
    nat = ew[ew.dimension_type == "national"].set_index("effect")
    parts = []
    for eff, lab in (("payday_week", "salary week"), ("week_after_payday", "week after payday"),
                     ("ramadan_last10", "Ramadan last-10 nights (per day)"), ("pre_adha_dhulhijjah_1_8", "pre-Adha (per day)"),
                     ("eid_fitr", "Eid al-Fitr holiday (per day)"), ("eid_adha", "Eid al-Adha holiday (per day)")):
        x = nat.loc[eff]
        parts.append(f"{lab} {x.uplift_convention_pct:+.0f}% [{x.uplift_convention_pct_ci_lo:.0f}, {x.uplift_convention_pct_ci_hi:.0f}]")
    x = nat.loc["ramadan_last10"]
    H.append(dict(headline_id="H5_national_weekly_effects", audit_e_item=5, tab="Tab 2",
                  statement="National weekly calendar effects (2020-08..2026-12, vs an ordinary week/day of the same season "
                            "and trend): " + "; ".join(parts) + ". Readings differ by <= 2 pts nationally.",
                  value=x.uplift_convention_pct, ci_lo=x.uplift_convention_pct_ci_lo, ci_hi=x.uplift_convention_pct_ci_hi,
                  p_value=x.p_value, n=int(x.n_obs), n_unit="weeks in the regression (value/CI shown for last-10 nights)",
                  definition="uplift % = exp(c)-1 (salary weeks: whole week; other effects: full-week-equivalent per event day)",
                  source_mart="mart_pos_elasticity_sector_weekly", source_filter="dimension_type='national'",
                  caveat="National readings differ by at most "
                         f"{checks['national_weekly_max_conv_vs_typical_gap_pts']:.1f} pts between conventions (AUDIT-E)."))
    f = fan[(fan.target_id == "national_monthly") & (fan.row_type == "forecast")].sort_values("lead")
    f0, f1 = f.iloc[0], f.iloc[-1]
    H.append(dict(headline_id="H6_next6_national_forecast", audit_e_item=6, tab="Tab 2",
                  statement=(f"Next-6-month national forecast (median, 80% interval): {f0.period_start:%b-%Y} "
                             f"{f0.p50 / 1000:.1f} bn ({f0.p10 / 1000:.1f}-{f0.p90 / 1000:.1f}) ... {f1.period_start:%b-%Y} "
                             f"{f1.p50 / 1000:.1f} bn ({f1.p10 / 1000:.1f}-{f1.p90 / 1000:.1f}) SAR."),
                  value=f0.p50, ci_lo=f0.p10, ci_hi=f0.p90, p_value=np.nan, n=int(f0.n_train_obs),
                  n_unit="monthly observations in the refit (value/interval shown for the first month, SAR mn)",
                  definition="median and 80% interval of the best monthly model (SARIMAX + payday) refit on all data",
                  source_mart="mart_pos_fan_chart", source_filter="target_id='national_monthly' AND row_type='forecast'",
                  caveat=f0.caveat))
    v = cs[cs.basis == "value_pos"].set_index("scenario")
    H.append(dict(headline_id="H7_cashless_scenarios", audit_e_item=7, tab="Tab 2",
                  statement=(f"Cashless scenarios (not forecasts; ATM withdrawals as the cash proxy): card share of card + "
                             f"cash value {100 * v.loc['trend', 'share_now']:.0f}% (12 months to "
                             f"{v.loc['trend', 'share_now_month']:%b-%Y}) -> {100 * v.loc['slowdown', 'share_2030']:.0f}% / "
                             f"{100 * v.loc['trend', 'share_2030']:.0f}% / {100 * v.loc['acceleration', 'share_2030']:.0f}% by "
                             f"Dec-2030 (slowdown / trend / acceleration)."),
                  value=100 * v.loc["trend", "share_2030"], ci_lo=100 * v.loc["trend", "share_2030_lo"],
                  ci_hi=100 * v.loc["trend", "share_2030_hi"], p_value=np.nan, n=int(v.loc["trend", "n_fit_months"]),
                  n_unit="monthly points in the trend fit (value = trend scenario, %)",
                  definition="share = card / (card + ATM cash withdrawals), 12-month rolling sums; logit-linear scenarios",
                  source_mart="mart_pos_cashless_summary", source_filter="basis='value_pos'", caveat=v.loc["trend", "caveat"]))
    h = pd.DataFrame(H)
    h["is_safe_headline"] = True
    h["rule"] = np.where(h.headline_id == "H3b_holdout_monthly", "show only together with H4", "")
    # regression check against the AUDIT-E safe-headline list (rounded as printed there)
    exp = {"H1_weekly_ramadan_hijri": (68, 53, 76, 22), "H2_weekly_normal_payday": (30, 18, 44, None),
           "H4_monthly_ramadan_hijri": (32, 2, 47, 13)}
    for hid, (v_, lo_, hi_, n_) in exp.items():
        x = h[h.headline_id == hid].iloc[0]
        assert (round(x.value), round(x.ci_lo), round(x.ci_hi)) == (v_, lo_, hi_), (hid, x.value, x.ci_lo, x.ci_hi)
        if n_:
            assert x.n == n_, (hid, x.n)
    x = h[h.headline_id == "H3a_holdout_weekly"].iloc[0]
    assert round(x.value) == -54 and round(x.p_value, 3) == 0.002
    x = h[h.headline_id == "H3b_holdout_monthly"].iloc[0]
    assert round(x.value) == -45 and round(x.p_value, 3) == 0.029
    checks["headlines_match_audit_e"] = True
    return h[["headline_id", "audit_e_item", "tab", "statement", "value", "ci_lo", "ci_hi", "p_value", "n", "n_unit",
              "definition", "caveat", "rule", "is_safe_headline", "source_mart", "source_filter"]]


# ============================================================================================ writing
def write_parquet(df: pd.DataFrame, path: Path):
    t = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(t, path, compression="zstd", compression_level=9, write_statistics=True)


SAFE_VIEW = re.compile(r"^mart_[a-z0-9_]{1,60}$")


def register_duckdb(paths: dict[str, Path]):
    """Views over the mart Parquet files (same convention as build_duckdb.py: view name = file stem).
    DDL cannot bind identifiers, so names are validated against SAFE_VIEW and path literals are quote-escaped."""
    import duckdb
    BACKUP.mkdir(parents=True, exist_ok=True)
    pre = BACKUP / "finpulse.duckdb.pre-A8a"
    if not pre.exists():                      # first run: keep the original forever
        shutil.copy2(DB, pre)
    shutil.copy2(DB, BACKUP / "finpulse.duckdb.before-last-A8a-run")
    con = duckdb.connect(str(DB))
    try:
        for name, p in sorted(paths.items()):
            if not SAFE_VIEW.match(name):
                raise ValueError(f"unsafe view name {name!r}")
            lit = p.resolve().as_posix().replace("'", "''")
            # Reviewed: `name` is a validated identifier from this script's fixed mart list and `lit` is an escaped
            # literal of a path this script wrote; DuckDB cannot bind parameters inside CREATE VIEW.
            ddl = "CREATE OR REPLACE VIEW " + name + " AS SELECT * FROM read_parquet(['" + lit + "'], union_by_name=true)"
            con.execute(ddl)  # nosemgrep
            n = con.execute("SELECT count(*) FROM " + name).fetchone()[0]  # nosemgrep
            print(f"[duckdb] {name:38s} {n:6d} rows")
    finally:
        con.close()


def main():
    sys.stdout.reconfigure(encoding="utf-8")   # -I ignores PYTHONIOENCODING; the Windows console is not UTF-8
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "processed" / "marts"))
    ap.add_argument("--no-duckdb", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    checks: dict = {}
    I = load_inputs()
    cm, cw = calendar_tables()
    marts: dict[str, pd.DataFrame] = {}
    marts["mart_pos_fan_chart"] = build_fan_chart(I, cm, cw, checks)
    marts["mart_pos_scorecard"] = build_scorecard(I, checks)
    marts["mart_pos_regime_errors"] = build_regime_errors(I, marts["mart_pos_scorecard"], checks)
    marts["mart_pos_calendar_ablation"] = build_ablation(I)
    marts["mart_pos_elasticity_city_monthly"] = build_elasticity(I, cm, cw, "M", ("city", "national"), checks)
    marts["mart_pos_elasticity_sector_weekly"] = build_elasticity(I, cm, cw, "W", ("sector", "national"), checks)
    elasticity_checks(marts["mart_pos_elasticity_sector_weekly"], checks)
    marts["mart_pos_cashless_scenarios"], marts["mart_pos_cashless_summary"] = build_cashless(I)
    marts["mart_pos_headlines"] = build_headlines(I, marts, checks)
    marts["mart_law_calendar"] = build_law_calendar(checks)
    marts["mart_changepoint_law_attribution"] = build_attribution(I, marts["mart_law_calendar"], cm, cw, checks)
    marts["mart_bridge_calendar_weeks"] = build_bridge(I, cw)
    paths, manifest = {}, {"built_by": BUILT_BY, "marts": {}, "inputs": {}, "checks": checks}
    for name in sorted(marts):
        df = marts[name]
        p = out / f"{name}.parquet"
        write_parquet(df, p)
        paths[name] = p
        manifest["marts"][name] = dict(rows=int(len(df)), cols=int(df.shape[1]), sha256=sha256(p))
        print(f"[write] {name:38s} {len(df):6d} rows x {df.shape[1]:3d} cols")
    for f in INPUT_FILES:
        manifest["inputs"][f.relative_to(ROOT).as_posix()] = sha256(f)
    if MCP_REF.exists():
        manifest["inputs"][MCP_REF.relative_to(ROOT).as_posix()] = sha256(MCP_REF)
    law_files = sorted((RAWLAWS / "laws").glob("*.txt"), key=lambda p: p.name)   # headers parsed by the law calendar
    agg = hashlib.sha256()
    for f in law_files:
        agg.update(f.name.encode("utf-8") + b"\0" + sha256(f).encode("ascii") + b"\n")
    manifest["inputs"][f"data/raw/laws/laws/*.txt ({len(law_files)} files; sha256 over name + file sha256)"] = agg.hexdigest()
    manifest["environment"] = {m: importlib.metadata.version(m) for m in
                               ("pandas", "numpy", "pyarrow", "statsmodels", "scikit-learn", "scipy", "hijridate", "duckdb")}
    manifest["environment"]["python"] = sys.version.split()[0]
    (out / "_manifest_a8a.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    if not a.no_duckdb:
        register_duckdb(paths)
    print("checks:", json.dumps(checks, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
