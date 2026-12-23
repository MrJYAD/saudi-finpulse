"""C2 churn-alert marts: weekly anomaly flags for exit intent, complaints and involuntary failures, per app.

IBM-style churn "anomaly detection" on the A6 review labels: flag Sun-Sat weeks in which an app's exit-intent rate,
complaint rate or involuntary-failure rate jumps above its own recent normal level, control false alarms across the
many app-weeks, and attach release / calendar context (co-occurrence, not cause).

Metrics per app-week (A8b CONFIG measures and AUDIT-F section 5 rules; see CONFIG below):
  quit                 exit intent as the rage-quit index: share of reviews with P(active_quit) > 0.75 (= A8b `quit`,
                       not A8b's broader `exit_intent` = quit or considering, which is a sensitivity row here)
  complaint            mean calibrated P(friction != no_problem) (= A8b `complaint`, mean_prob rule)
  involuntary_failure  mean calibrated P(transfer/payment/card fail + login/OTP/Nafath lock + crash/slow/bug)
                       (all three are common classes, so AUDIT-F allows the mean probability)
Test (one per app x metric x week):
  baseline   the 12 weeks before the week, skipping the week just before it (gap 1); past weeks only; covered weeks
             with >= 1 review; needs >= 8 such weeks and >= 100 reviews
  model      predictive beta-binomial: the week's true rate ~ Beta(mean = pooled baseline rate with a Jeffreys half
             count, variance = the baseline's between-week variance (one-way ANOVA moment estimator) + the baseline's
             own sampling error); the week's reviews are binomial around it. One-sided p = P(count >= observed): exact
             for the 0/1 quit count, linear between whole counts for the soft counts (sum of probabilities).
             A plain binomial p-chart (no between-week variance) is kept for comparison only.
  guards     week n >= 20 (SCHEMA rule 1); an alert needs >= 3 (soft) events
  flags      raw: p < 0.05; FDR: Benjamini-Hochberg q < 0.05 within each metric (q over all metrics also stored)
Validation: alert rates; placebo = weeks shuffled within each app (200 seeded shuffles) and the whole pipeline re-run;
the p-chart under the same placebo; baseline-window and metric-rule sensitivity; release / calendar co-occurrence vs
non-alert weeks (Mantel-Haenszel by app); cross-checks against the A8b marts.

Inputs (all read-only):
  models/a6/20261223-071506/out/predictions/a6_corpus_predictions.parquet  A6 MARBERTv2 corpus predictions
  data/processed/reviews/reviews.parquet  app, store, date, version (the masked `text` is read in memory only, for the
        privacy self-check; no text, user name or review id reaches a mart)
  data/processed/reviews/apps.csv, app_coverage.csv, releases.parquet (cross-check)
  data/processed/marts/mart_bridge_calendar_weeks.parquet  (A8a; payday / Ramadan / Eid / POS peak per Sun-Sat week)
  data/processed/marts/mart_review_ragequit_weekly.parquet, mart_review_post_update_events.parquet (A8b; cross-checks)
  scripts/common_window.py  COMMON_WINDOW and filter_common()
Outputs (data/processed/marts/; nothing else is written; no DuckDB views are created by this script):
  mart_churn_alert_weekly      app x metric x Sun-Sat week: observed rate, trailing baseline, bands, p / q, flags,
                               placebo share, calendar and release context (chart this one)
  mart_churn_alert_events      one row per raw alert: FDR flag, effect size and ranks, context in plain words
  mart_churn_alert_validation  alert rates, placebo, p-chart comparison, sensitivity, co-occurrence, cross-checks
Determinism: sorted rows, fixed dtypes, seeded shuffles, single-threaded BLAS, no timestamps in any output; the CONFIG
and the input SHA-256s ride in each file's Parquet metadata (key `c2_build`).
Usage: .venv\\Scripts\\python.exe -I scripts\\build_marts_churn_alerts.py [--out DIR]
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import copy
import hashlib
import importlib.metadata
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))  # python -I drops the script dir

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from scipy import special, stats

import ar_text as AT          # scripts/ar_text.py: normalize() (privacy self-check only)
import common_window as CW    # scripts/common_window.py: COMMON_WINDOW, filter_common()

FRICTION_PROBLEMS = ["login_otp_nafath_lock", "transfer_payment_card_fail", "app_crash_slow_bug", "fees_charges_refund",
                     "credit_decision_limit", "customer_service_unresolved", "feature_missing_request", "other_problem"]
INVOLUNTARY = ["transfer_payment_card_fail", "login_otp_nafath_lock", "app_crash_slow_bug"]

# =====================================================================================================================
# CONFIG: every rule and threshold of this build. Edit here only.
# =====================================================================================================================
CONFIG = {
    "config_id": "C2-2026-12-23 churn alerts v1 (A8b / AUDIT-F rules)",
    # Alert metrics (the BH family is one metric). rule: "threshold" = 0/1 per review, P(class set) > threshold;
    # "mean_prob" = calibrated probability per review, summed per week (a soft count); "argmax" = 0/1 argmax in set.
    "metrics": {
        "quit": {"head": "churn_intent", "classes": ["active_quit"], "rule": "threshold", "threshold": 0.75},
        "complaint": {"head": "friction", "classes": FRICTION_PROBLEMS, "rule": "mean_prob"},
        "involuntary_failure": {"head": "friction", "classes": INVOLUNTARY, "rule": "mean_prob"},
    },
    # Sensitivity only (validation mart): another rule for the same idea, compared with its primary metric.
    "sensitivity_metrics": {
        "exit_intent_a8b": {"head": "churn_intent", "classes": ["active_quit", "considering_switch"],
                            "rule": "threshold", "threshold": 0.75, "primary": "quit"},
        "complaint_argmax": {"head": "friction", "classes": FRICTION_PROBLEMS, "rule": "argmax", "primary": "complaint"},
        "involuntary_failure_argmax": {"head": "friction", "classes": INVOLUNTARY, "rule": "argmax",
                                       "primary": "involuntary_failure"},
    },
    "baseline": {"weeks": 12, "gap_weeks": 1, "min_weeks": 8, "min_reviews": 100,
                 "prior_half_count": 0.5,          # Jeffreys: baseline mean = (sum + 0.5) / (n + 1)
                 "min_beta_concentration": 0.5},   # floor on alpha + beta of the predictive beta (hits are recorded)
    "test": {"alpha_raw": 0.05, "fdr_q": 0.05, "min_week_n": 20, "min_alert_count": 3,
             "band": [0.05, 0.95],                 # band_lo / band_hi = rates with upper-tail p of 0.95 / 0.05
             "tail_shares": [0.05, 0.01, 0.001]},  # calibration shares reported for real data and the placebo
    "placebo": {"n_shuffles": 200, "seed": 20261223, "n_shuffles_sensitivity": 50, "top_weeks": 5},
    "sensitivity_windows": [{"weeks": 8, "gap_weeks": 1, "min_weeks": 6}, {"weeks": 12, "gap_weeks": 0, "min_weeks": 8},
                            {"weeks": 12, "gap_weeks": 2, "min_weeks": 8}, {"weeks": 16, "gap_weeks": 1, "min_weeks": 10},
                            {"weeks": 26, "gap_weeks": 1, "min_weeks": 16}],
    # A8b post-update logic: version event = first Play review with a new, non-stale, not left-censored version string
    # that has >= 5 reviews (same-day versions keep the highest); its post window = the event day + 13 days.
    "release": {"post_days": 14, "min_version_reviews": 5},
    "calendar_events": ["is_salary_week", "is_post_salary_week", "is_ramadan_week", "is_eid_week"],
    "ci_level": 0.95,
    "min_cell_n": 20,                              # SCHEMA rule 1 (`meets_min_cell`)
}

# ---------------------------------------------------------------------------------------------------------- paths
PRED = ROOT / "models" / "a6" / "20261223-071506" / "out" / "predictions" / "a6_corpus_predictions.parquet"
REV = ROOT / "data" / "processed" / "reviews"
MARTS = ROOT / "data" / "processed" / "marts"
CAL_MART = MARTS / "mart_bridge_calendar_weeks.parquet"
RQ_MART = MARTS / "mart_review_ragequit_weekly.parquet"
PU_MART = MARTS / "mart_review_post_update_events.parquet"
BUILT_BY = "scripts/build_marts_churn_alerts.py (C2)"

ALPHA_CI = 1 - CONFIG["ci_level"]
ZCRIT = float(stats.norm.ppf(1 - ALPHA_CI / 2))
WIN_LO, WIN_HI = pd.Timestamp(CW.COMMON_WINDOW[0]), pd.Timestamp(CW.COMMON_WINDOW[1])
REVIEW_WINDOW = (f"COMMON_WINDOW {CW.COMMON_WINDOW[0]}..{CW.COMMON_WINDOW[1]}: Google Play, Arabic, usable reviews "
                 "(common_window.filter_common)")
METRIC_LABEL = {
    "quit": "Exit intent (rage-quit index): share of reviews with P(active_quit) > 0.75",
    "complaint": "Any complaint: mean P(friction other than no_problem)",
    "involuntary_failure": ("Involuntary failure: mean P(transfer / payment / card failure + login / OTP / Nafath lock "
                            "+ app crash / slowness / bug)"),
}
AGGREGATION = {
    "quit": "quit: share with P(active_quit) > 0.75 (0/1 count per week)",
    "complaint": "complaint: mean calibrated probability (8 problem classes = 1 - P(no_problem); soft count per week)",
    "involuntary_failure": ("involuntary_failure: mean calibrated probability (3 classes summed per review; soft count "
                            "per week)"),
}
CAL_LABEL = {"is_salary_week": "salary week", "is_post_salary_week": "week after payday", "is_ramadan_week": "Ramadan week",
             "is_eid_week": "Eid week", "has_release_in_window": "release in the 14-day post window",
             "is_pos_peak_week": "POS peak week", "has_calendar_event": "any of payday / post-payday / Ramadan / Eid"}

CAV = {
    # same wording as the A8b marts, so the model caveat reads the same everywhere. I1 (2026-12-23): updated to the
    # post-A13 A8b text (the human VERIFY round is done); human_check_caveat() stops the build if it drifts from
    # reports/human-verification.json.
    "model": ("Labels are predictions of the A6 fine-tuned MARBERTv2 (run marbertv2_s2026), not human labels: test_silver "
              "headline macro-F1 0.767 [0.720, 0.879] (one test row drives that CI; the 4-head mean is 0.834 [0.775, "
              "0.874]; n = 250, Claude-silver references, so agreement is an upper bound). Against human-verified labels "
              "(200 of the 300 test_human reviews, checked with the Claude Opus answers pre-filled, so also an upper "
              "bound: anchoring) the headline is 0.753 [0.695, 0.805] and the 4-head mean 0.784 [0.730, 0.828]; unmet "
              "need is the weak question there (0.545 [0.399, 0.699]), and escalation has no human-verified score (no "
              "SAMA case among the 200; reports/human-verification.md). Probabilities are top-label calibrated only, so "
              "rare classes are counted with thresholds or argmax, never as summed probabilities (AUDIT-F)."),
    "quit": ("The quit series is the rage-quit index (P(active_quit) > 0.75): population precision 0.93 [0.70, 0.99] but "
             "recall about 0.66, so it under-counts by about 20-35%: an index, not prevalence."),
    "alerts": ("An alert is a screening signal about what reviews say, not measured churn, an outage or a cause: the week's "
               "rate is unusually high against the app's own recent weeks. Release and calendar columns record "
               "co-occurrence only: salary and post-salary weeks are about 46% of all weeks and several apps ship a "
               "release every week or two, so coincidence is common by chance (mart_churn_alert_validation, section "
               "context, compares alert weeks with the other tested weeks). Release dates are the first review that "
               "carries the version, a lower bound on adoption (A8b). No test before 2025-05-04 (baseline build-up), and "
               "apps with fewer than 20 reviews in most weeks (sab, saib, tiqmo, bsf, anb, aljazira, vision_bank) are "
               "rarely tested. A shift in review volume (volume_ratio_vs_baseline far from 1) can mean a change in who "
               "reviews, not only in service: Tamara's Play review volume fell sharply from February 2026 while its "
               "complaint rate rose."),
    "placebo": ("Placebo (weeks shuffled within each app): the share of weeks with p < 0.05 stays near the nominal 5%, but "
                "Benjamini-Hochberg survivors do not fall to zero, because a few weeks of long episodes stay extreme "
                "wherever they are placed. placebo_fdr_share tells them apart: high = extreme for the app at any time; "
                "low = it stands out only against the weeks just before it."),
    "window": ("Cross-app comparisons use COMMON_WINDOW only (Google Play, Arabic, usable reviews); Apple feeds are "
               "snapshots and are excluded."),
}


HUMAN_REPORT = ROOT / "reports" / "human-verification.json"   # I1: written by scripts/score_verified.py (A13)


def human_check_caveat(checks: dict):
    """I1: CAV["model"] quotes the human VERIFY round (as in build_marts_a8b.py); stop if the JSON report disagrees."""
    hv = json.loads(HUMAN_REPORT.read_text(encoding="utf-8"))
    w = hv["scores"]["model_vs_human_w"]
    fmt = lambda v, ci: f"{v:.3f} [{ci[0]:.3f}, {ci[1]:.3f}]"  # noqa: E731
    quoted = {"headline": fmt(w["headline"]["value"], w["headline"]["ci"]),
              "four_head": fmt(w["four_head"]["value"], w["four_head"]["ci"]),
              "unmet_need": fmt(w["unmet_need"]["macro_f1"], w["unmet_need"]["macro_f1_ci"])}
    for k, s in quoted.items():
        assert s in CAV["model"], f"the model caveat does not quote the human-verified {k} {s}"
    st = hv["status"]
    assert not st["partial"] and (st["verified"], hv["design"]["population"]) == (200, 300), st
    assert w["escalation"]["macro_f1"] is None, "the caveat says escalation has no human-verified score"
    assert "pending" not in CAV["model"], "the model caveat still calls the human check pending"
    checks["human_check_caveat"] = quoted


# ======================================================================================================== helpers
def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def week_key(d: pd.Series) -> pd.Series:
    """Sunday of the Sun-Sat week (the documented Tab 3 / A8b key; DuckDB: review_date - dayofweek(review_date))."""
    return d - pd.to_timedelta((d.dt.day_of_week + 1) % 7, unit="D")


def window_weeks() -> pd.DatetimeIndex:
    """Full Sun-Sat weeks inside COMMON_WINDOW (same rule as A8b: 91 weeks, 2025-03-02..2026-11-22 starts)."""
    first = WIN_LO + pd.Timedelta(days=(6 - WIN_LO.day_of_week) % 7)
    last_sat = WIN_HI - pd.Timedelta(days=(WIN_HI.day_of_week - 5) % 7)
    return pd.date_range(first, last_sat - pd.Timedelta(days=6), freq="7D")


def wilson(x, n):
    x, n = np.broadcast_arrays(np.asarray(x, dtype=float), np.asarray(n, dtype=float))
    ok = n > 0
    ns = np.where(ok, n, 1.0)
    p = np.clip(np.where(ok, x / ns, 0.0), 0.0, 1.0)
    z2 = ZCRIT ** 2
    den = 1 + z2 / ns
    c = (p + z2 / (2 * ns)) / den
    h = ZCRIT * np.sqrt(p * (1 - p) / ns + z2 / (4 * ns * ns)) / den
    return np.where(ok, np.clip(c - h, 0, 1), np.nan), np.where(ok, np.clip(c + h, 0, 1), np.nan)


def mean_t_ci(s1, s2, n):
    """t interval of a mean from the sums of x and x^2 (A8b mean_ci), clipped to [0, 1]."""
    s1, s2, n = (np.asarray(v, dtype=float) for v in (s1, s2, n))
    ok = n >= 2
    ns = np.where(ok, n, 2.0)
    m = np.where(n > 0, s1 / np.where(n > 0, n, 1.0), np.nan)
    var = np.clip((s2 - s1 ** 2 / ns) / (ns - 1), 0, None)
    h = stats.t.ppf(1 - ALPHA_CI / 2, ns - 1) * np.sqrt(var / ns)
    return np.where(ok, np.clip(m - h, 0, 1), np.nan), np.where(ok, np.clip(m + h, 0, 1), np.nan)


def bh(p):
    """Benjamini-Hochberg q-values (NaN p-values are ignored and stay NaN); A8b implementation."""
    p = np.asarray(p, dtype=float)
    q = np.full(p.shape, np.nan)
    ok = ~np.isnan(p)
    m = int(ok.sum())
    if m == 0:
        return q
    pv = p[ok]
    order = np.argsort(pv, kind="mergesort")
    ranked = pv[order] * m / np.arange(1, m + 1)
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    out = np.empty(m)
    out[order] = np.minimum(ranked, 1.0)
    q[ok] = out
    return q


def bh_cut(p, q_level):
    """The p-value cut of BH at level q (largest i q / m with p_(i) <= i q / m; q / m when nothing is rejected)."""
    pv = np.sort(np.asarray(p, dtype=float)[~np.isnan(p)], kind="mergesort")
    m = len(pv)
    if m == 0:
        return np.nan
    i = np.arange(1, m + 1)
    ok = pv <= i * q_level / m
    return float((i[ok].max() if ok.any() else 1) * q_level / m)


def beta_from_mean_var(mu, var, floor):
    """Beta(a, b) with mean mu and variance var (concentration a + b floored)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        conc = mu * (1 - mu) / var - 1
    clamped = conc < floor
    conc = np.where(clamped, floor, conc)
    return mu * conc, (1 - mu) * conc, clamped


def metric_values(D: pd.DataFrame, spec: dict) -> np.ndarray:
    """Per-review value of a metric under its rule: 0/1 for threshold / argmax, the probability for mean_prob."""
    if spec["rule"] == "argmax":
        return D[spec["head"]].isin(spec["classes"]).to_numpy(np.float64)
    p = D[[f"{spec['head']}__{c}" for c in spec["classes"]]].to_numpy(np.float64).sum(axis=1)
    if spec["rule"] == "mean_prob":
        return np.clip(p, 0.0, 1.0)
    if spec["rule"] == "threshold":
        return (p > float(spec["threshold"])).astype(np.float64)
    raise ValueError(f"unknown rule {spec['rule']!r}")


# ============================================================================================================ inputs
def load_window(checks: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    P = pd.read_parquet(PRED)
    assert len(P) == 142603 and P.review_uid.is_unique, "unexpected corpus prediction file"
    R = pd.read_parquet(REV / "reviews.parquet", columns=["review_uid", "app_key", "store", "review_date", "lang_flag",
                                                          "is_low_content"])
    D = P.merge(R, on="review_uid", how="left", validate="1:1")
    assert D.app_key.notna().all(), "prediction rows without a review"
    D["review_date"] = pd.to_datetime(D.review_date).dt.normalize().astype("datetime64[ns]")
    for h in ("friction", "churn_intent"):
        cols = [c for c in P.columns if c.startswith(h + "__")]
        arr = D[cols].to_numpy(np.float64)
        assert np.abs(arr.sum(axis=1) - 1).max() < 1e-4, f"{h}: probabilities do not sum to 1"
        assert (np.array([c.split("__", 1)[1] for c in cols])[arr.argmax(axis=1)] == D[h].to_numpy()).all()
    C = CW.filter_common(D).copy()
    C["week_start"] = week_key(C.review_date)
    C = C.sort_values("review_uid", kind="mergesort").reset_index(drop=True)
    apps = pd.read_csv(REV / "apps.csv")[["app_key", "display_name", "type"]].rename(
        columns={"display_name": "app_name", "type": "app_type"}).sort_values("app_key").reset_index(drop=True)
    cov = pd.read_csv(REV / "app_coverage.csv")
    cov = cov[cov.store == "play"].set_index("app_key")
    cov["first_review_date"] = pd.to_datetime(cov.first_review_date)
    assert set(C.app_key) <= set(apps.app_key) and set(apps.app_key) <= set(cov.index)
    checks["window"] = dict(rows=int(len(C)), apps=int(C.app_key.nunique()), first=str(C.review_date.min().date()),
                            last=str(C.review_date.max().date()))
    return C, apps, cov


def build_panel(C: pd.DataFrame, apps: pd.DataFrame, cov: pd.DataFrame, checks: dict) -> dict:
    """App x week arrays: n reviews and, per metric, the sum and sum of squares of the per-review values."""
    weeks = window_weeks()
    W = C[C.week_start.isin(weeks)]
    akeys = apps.app_key.tolist()
    ai = pd.Series(np.arange(len(akeys)), index=akeys)[W.app_key].to_numpy()
    ti = pd.Series(np.arange(len(weeks)), index=weeks)[W.week_start].to_numpy()
    shape = (len(akeys), len(weeks))
    n = np.zeros(shape)
    np.add.at(n, (ai, ti), 1.0)
    s, ss = {}, {}
    specs = {**CONFIG["metrics"], **CONFIG["sensitivity_metrics"]}
    for m, spec in specs.items():
        v = metric_values(W, spec)
        s[m], ss[m] = np.zeros(shape), np.zeros(shape)
        np.add.at(s[m], (ai, ti), v)
        np.add.at(ss[m], (ai, ti), v * v)
    first = cov.first_review_date.reindex(akeys).to_numpy(dtype="datetime64[ns]")
    covered = weeks.to_numpy(dtype="datetime64[ns]")[None, :] >= first[:, None]
    assert int(n.sum()) == len(W)
    checks["panel"] = dict(weeks=int(len(weeks)), first_week=str(weeks[0].date()), last_week=str(weeks[-1].date()),
                           apps=len(akeys), reviews_in_full_weeks=int(len(W)), covered_app_weeks=int(covered.sum()),
                           app_weeks_n_ge_min=int((n >= CONFIG["test"]["min_week_n"]).sum()))
    return dict(weeks=weeks, apps=akeys, n=n, s=s, ss=ss, cov=covered)


# ===================================================================================== baseline + predictive model
def trailing(x: np.ndarray, L: int, gap: int) -> np.ndarray:
    """Sum of x over weeks t-gap-L .. t-gap-1 for every week t (weeks before the window count as 0)."""
    A, T = x.shape
    pad = np.concatenate([np.zeros((A, L + gap)), x], axis=1)
    return np.lib.stride_tricks.sliding_window_view(pad, L, axis=1)[:, :T, :].sum(axis=2)


def baseline(n, s, ss, cov, win: dict) -> dict:
    """Trailing baseline per app-week and the predictive Beta for the week's true rate.

    One-way random-effects ANOVA over the baseline weeks j (n_j reviews, per-review values x): MSW = within-week mean
    square, MSB = between-week mean square, n0 = (N - sum n_j^2 / N) / (k - 1), between-week variance
    tau2 = max(0, (MSB - MSW) / n0). Baseline mean mu = (S + 0.5) / (N + 1). Its sampling variance
    mu (1 - mu) / (N + 2) + tau2 sum n_j^2 / N^2; the week's true rate gets tau2 on top of that."""
    L, gap = int(win["weeks"]), int(win["gap_weeks"])
    bc = CONFIG["baseline"]
    valid = (cov & (n >= 1)).astype(float)
    k = trailing(valid, L, gap)
    N = trailing(n * valid, L, gap)
    NN = trailing(n * n * valid, L, gap)
    with np.errstate(divide="ignore", invalid="ignore"):
        s2n = np.where(n > 0, s * s / np.where(n > 0, n, 1.0), 0.0) * valid
        S, SS, Q2 = trailing(s * valid, L, gap), trailing(ss * valid, L, gap), trailing(s2n, L, gap)
        has = (k >= win["min_weeks"]) & (N >= bc["min_reviews"])
        hc = bc["prior_half_count"]
        mu = (S + hc) / (N + 2 * hc)
        msw = np.where(N > k, np.clip((SS - Q2) / (N - k), 0, None), 0.0)
        msb = np.where(k >= 2, (Q2 - S ** 2 / np.where(N > 0, N, 1.0)) / (k - 1), 0.0)
        n0 = np.where(k >= 2, (N - NN / np.where(N > 0, N, 1.0)) / (k - 1), 0.0)
        tau2 = np.where(has & (n0 > 0), np.clip((msb - msw) / np.where(n0 > 0, n0, 1.0), 0, None), 0.0)
        var_base = mu * (1 - mu) / (N + 2) + tau2 * NN / np.where(N > 0, N, 1.0) ** 2
    a, b, clamped = beta_from_mean_var(mu, var_base + tau2, bc["min_beta_concentration"])
    ab_b, bb_b, _ = beta_from_mean_var(mu, var_base, bc["min_beta_concentration"])
    nan = lambda x: np.where(has, x, np.nan)          # noqa: E731
    return dict(has=has, k=k.astype(int), N=N, mu=nan(mu), tau2=nan(tau2), var_base=nan(var_base), a=nan(a), b=nan(b),
                a_base=nan(ab_b), b_base=nan(bb_b), clamped=has & clamped)


def bb_sf_groups(nv: np.ndarray, a: np.ndarray, b: np.ndarray, track: dict):
    """Per distinct n: (cell indices, sf) with sf[:, k] = P(Y >= k), k = 0..n+1, Y ~ BetaBinomial(n, a, b)."""
    for nn in np.unique(nv):
        idx = np.flatnonzero(nv == nn)
        nn = int(nn)
        kk = np.arange(nn + 1, dtype=float)
        lc = special.gammaln(nn + 1) - special.gammaln(kk + 1) - special.gammaln(nn - kk + 1)
        lp = (lc[None, :] + special.betaln(kk[None, :] + a[idx, None], nn - kk[None, :] + b[idx, None])
              - special.betaln(a[idx], b[idx])[:, None])
        pmf = np.exp(lp)
        track["pmf_sum_max_abs_err"] = max(track.get("pmf_sum_max_abs_err", 0.0), float(np.abs(pmf.sum(1) - 1).max()))
        sf = np.zeros((len(idx), nn + 2))
        sf[:, :nn + 1] = np.cumsum(pmf[:, ::-1], axis=1)[:, ::-1]
        yield idx, np.minimum(sf, 1.0)


def p_from_sf(sf: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Upper-tail p at a (soft) count y: sf at whole counts, linear in between (p(0) = 1)."""
    r = np.arange(len(y))
    y = np.clip(y, 0.0, sf.shape[1] - 1.0)
    k0 = np.floor(y).astype(int)
    f = y - k0
    k1 = np.minimum(k0 + 1, sf.shape[1] - 1)
    return (1 - f) * sf[r, k0] + f * sf[r, k1]


def y_at(sf: np.ndarray, level: float) -> np.ndarray:
    """The (soft) count whose upper-tail p equals `level` (inverse of p_from_sf; sf is non-increasing)."""
    r = np.arange(sf.shape[0])
    k = np.clip((sf >= level).sum(axis=1) - 1, 0, sf.shape[1] - 2)
    s0, s1 = sf[r, k], sf[r, k + 1]
    with np.errstate(divide="ignore", invalid="ignore"):
        f = np.where(s0 > s1, (s0 - level) / (s0 - s1), 0.0)
    return k + np.clip(f, 0.0, 1.0)


def binom_p(nv, mu, y):
    """Plain binomial p-chart p-value against the baseline rate (no between-week variance), same interpolation."""
    k0 = np.floor(y)
    f = y - k0
    s0 = np.where(k0 <= 0, 1.0, stats.binom.sf(k0 - 1, nv, mu))
    s1 = stats.binom.sf(k0, nv, mu)
    return (1 - f) * s0 + f * s1


def score(panel: dict, metrics: list[str], win: dict, track: dict, bands: bool = False, binomial: bool = False,
          bh_cuts: dict | None = None) -> dict:
    """Baseline, p-values (tested cells) and, optionally, bands (every covered week with a baseline and a review)."""
    tc = CONFIG["test"]
    n, cov = panel["n"], panel["cov"]
    out = {}
    for m in metrics:
        bl = baseline(n, panel["s"][m], panel["ss"][m], cov, win)
        tested = cov & (n >= tc["min_week_n"]) & bl["has"]
        need = (cov & (n >= 1) & bl["has"]) if bands else tested
        ia, it = np.nonzero(need)
        nv = n[ia, it].astype(int)
        y = panel["s"][m][ia, it]
        p = np.full(n.shape, np.nan)
        res = dict(bl=bl, tested=tested, p=p)
        pv = np.empty(len(nv))
        if bands:
            lo, hi = np.empty(len(nv)), np.empty(len(nv))
            hf = np.full(len(nv), np.nan)
        for idx, sf in bb_sf_groups(nv, bl["a"][ia, it], bl["b"][ia, it], track):
            pv[idx] = p_from_sf(sf, y[idx])
            if bands:
                lo[idx] = y_at(sf, tc["band"][1]) / nv[idx]
                hi[idx] = y_at(sf, tc["band"][0]) / nv[idx]
                if bh_cuts is not None and np.isfinite(bh_cuts.get(m, np.nan)):
                    hf[idx] = y_at(sf, bh_cuts[m]) / nv[idx]
        keep = tested[ia, it]
        p[ia[keep], it[keep]] = pv[keep]
        if bands:
            for nm, v in (("band_lo", lo), ("band_hi", hi), ("band_hi_fdr", hf)):
                arr = np.full(n.shape, np.nan)
                arr[ia, it] = np.clip(v, 0.0, 1.0)
                res[nm] = arr
        if binomial:
            pb = np.full(n.shape, np.nan)
            ib, tb = np.nonzero(tested)
            pb[ib, tb] = binom_p(n[ib, tb], bl["mu"][ib, tb], panel["s"][m][ib, tb])
            res["p_binomial"] = pb
        out[m] = res
    return out


def flags(res: dict, s: np.ndarray, q_level: float, p_key: str = "p") -> dict:
    """Raw and BH flags for one metric (count guard included)."""
    tc = CONFIG["test"]
    p = res[p_key]
    q = bh(p.ravel()).reshape(p.shape)
    ok = s >= tc["min_alert_count"]
    raw = (p < tc["alpha_raw"]) & ok
    fdr = (q < q_level) & ok
    return dict(q=q, raw=raw, fdr=fdr)


# ============================================================================================================ placebo
def shuffled(panel: dict, r: int, metrics: list[str]) -> tuple[dict, np.ndarray]:
    """Weeks shuffled within each app (covered weeks only; the same permutation for every metric)."""
    seed = CONFIG["placebo"]["seed"]
    n = panel["n"].copy()
    s = {m: panel["s"][m].copy() for m in metrics}
    ss = {m: panel["ss"][m].copy() for m in metrics}
    origin = np.tile(np.arange(n.shape[1]), (n.shape[0], 1))
    for a in range(n.shape[0]):
        ci = np.flatnonzero(panel["cov"][a])
        perm = ci[np.random.default_rng([seed, r, a]).permutation(len(ci))]
        n[a, ci] = panel["n"][a, perm]
        origin[a, ci] = perm
        for m in metrics:
            s[m][a, ci] = panel["s"][m][a, perm]
            ss[m][a, ci] = panel["ss"][m][a, perm]
    return dict(weeks=panel["weeks"], apps=panel["apps"], n=n, s=s, ss=ss, cov=panel["cov"]), origin


def run_placebo(panel: dict, metrics: list[str], win: dict, n_shuffles: int, track: dict, per_cell: bool) -> dict:
    tc = CONFIG["test"]
    shape = panel["n"].shape
    acc = {m: dict(rows=[], rows_b=[], seen=np.zeros(shape), hit_raw=np.zeros(shape), hit_fdr=np.zeros(shape))
           for m in metrics}
    for r in range(n_shuffles):
        sp, origin = shuffled(panel, r, metrics)
        res = score(sp, metrics, win, track, binomial=per_cell)
        for m in metrics:
            f = flags(res[m], sp["s"][m], tc["fdr_q"])
            t = res[m]["tested"]
            pv = res[m]["p"][t]
            acc[m]["rows"].append([int(t.sum())] + [float(np.mean(pv < a)) for a in tc["tail_shares"]]
                                  + [int(f["raw"].sum()), int(f["fdr"].sum())])
            if per_cell:
                fb = flags(res[m], sp["s"][m], tc["fdr_q"], p_key="p_binomial")
                pb = res[m]["p_binomial"][t]
                acc[m]["rows_b"].append([int(t.sum())] + [float(np.mean(pb < a)) for a in tc["tail_shares"]]
                                        + [int(fb["raw"].sum()), int(fb["fdr"].sum())])
                ia, it = np.nonzero(t)
                og = origin[ia, it]
                np.add.at(acc[m]["seen"], (ia, og), 1.0)
                np.add.at(acc[m]["hit_raw"], (ia, og), f["raw"][ia, it].astype(float))
                np.add.at(acc[m]["hit_fdr"], (ia, og), f["fdr"][ia, it].astype(float))
    for m in metrics:
        acc[m]["rows"] = np.array(acc[m]["rows"], dtype=float)
        acc[m]["rows_b"] = np.array(acc[m]["rows_b"], dtype=float) if acc[m]["rows_b"] else None
    return acc


# ===================================================================================================== releases
def version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", str(v)))


def detect_version_events(checks: dict) -> pd.DataFrame:
    """A8b detect_version_events, reproduced: version changes from the review data's app_version field (Play, all
    reviews incl. non-Arabic / low-content); cross-checked against releases.parquet and the A8b post-update mart."""
    rc = CONFIG["release"]
    Ra = pd.read_parquet(REV / "reviews.parquet", columns=["app_key", "store", "review_date", "app_version"])
    Ra = Ra[Ra.store == "play"].copy()
    Ra["review_date"] = pd.to_datetime(Ra.review_date).dt.normalize()
    first_play = Ra.groupby("app_key").review_date.min()
    v = Ra[Ra.app_version.notna() & (Ra.app_version.astype(str).str.len() > 0)]
    g = v.groupby(["app_key", "app_version"], sort=True).agg(first_seen=("review_date", "min"),
                                                            n_version_reviews=("review_date", "size")).reset_index()
    rel = pd.read_parquet(REV / "releases.parquet")
    rel = rel[rel.store == "play"].rename(columns={"version": "app_version"})
    cmp = g.merge(rel, on=["app_key", "app_version"], how="outer", indicator=True)
    both = cmp[cmp._merge == "both"]
    rr = dict(versions=int(len(g)), only_in_reviews=int((cmp._merge == "left_only").sum()),
              only_in_releases=int((cmp._merge == "right_only").sum()),
              first_seen_mismatch=int((pd.to_datetime(both.first_seen_date).dt.normalize() != both.first_seen).sum()),
              n_mismatch=int((both.n_reviews != both.n_version_reviews).sum()))
    assert rr["only_in_reviews"] == rr["only_in_releases"] == rr["first_seen_mismatch"] == rr["n_mismatch"] == 0, rr
    g["vt"] = g.app_version.map(version_tuple)
    stale = np.zeros(len(g), dtype=bool)
    for _, d in g.groupby("app_key", sort=True):
        for i, (fs, vt) in zip(d.index, zip(d.first_seen, d.vt)):
            earlier = d.vt[d.first_seen < fs]
            stale[i] = bool(len(earlier)) and max(earlier) > vt
    g["is_stale"] = stale
    g["is_left_censored"] = g.first_seen == g.app_key.map(first_play)
    g["qualifies"] = (g.n_version_reviews >= rc["min_version_reviews"]) & ~g.is_stale & ~g.is_left_censored
    q = g[g.qualifies].sort_values(["app_key", "first_seen", "vt"], kind="mergesort").copy()
    q = q.groupby(["app_key", "first_seen"], sort=True).tail(1).copy()      # same day: keep the highest version
    prev_vt = q.groupby("app_key").vt.shift(1)

    def level(vt, pv):
        if not isinstance(pv, tuple):
            return "first_in_coverage"
        if vt[:1] != pv[:1]:
            return "major"
        if vt[:2] != pv[:2]:
            return "minor"
        return "patch"

    q["version_level"] = [level(a, b) for a, b in zip(q.vt, prev_vt)]
    q = q.rename(columns={"first_seen": "event_date", "app_version": "version"}).reset_index(drop=True)
    q["event_date"] = pd.to_datetime(q.event_date).astype("datetime64[ns]")
    chk = dict(releases_parquet=rr, qualifying_versions=int(g.qualifies.sum()), events=int(len(q)))
    if PU_MART.exists():
        pu = pd.read_parquet(PU_MART, columns=["app_key", "event_date", "version", "version_level"]).drop_duplicates()
        pu["event_date"] = pd.to_datetime(pu.event_date).astype("datetime64[ns]")
        j = pu.merge(q[["app_key", "event_date", "version", "version_level"]], on=["app_key", "event_date", "version"],
                     how="left", suffixes=("_a8b", ""), validate="1:1")
        chk["a8b_post_update_events"] = int(len(pu))
        chk["a8b_events_missing_here"] = int(j.version_level.isna().sum())
        chk["a8b_level_mismatch"] = int((j.version_level.notna() & (j.version_level != j.version_level_a8b)).sum())
        assert chk["a8b_events_missing_here"] == 0 and chk["a8b_level_mismatch"] == 0, chk
    else:
        chk["a8b_post_update_events"] = "skipped: mart not found"
    checks["release_events"] = chk
    return q[["app_key", "event_date", "version", "version_level", "n_version_reviews"]]


def release_context(ev: pd.DataFrame, apps: list[str], weeks: pd.DatetimeIndex) -> dict:
    """Per app-week: releases whose post window [event, event + post_days - 1] overlaps the Sun-Sat week."""
    pdays = CONFIG["release"]["post_days"]
    shape = (len(apps), len(weeks))
    out = dict(n=np.zeros(shape, dtype=int), dates=np.full(shape, None, dtype=object),
               versions=np.full(shape, None, dtype=object), levels=np.full(shape, None, dtype=object),
               days=np.full(shape, np.nan))
    for a, app in enumerate(apps):
        e = ev[ev.app_key == app].sort_values(["event_date", "version"], kind="mergesort")
        for t, ws in enumerate(weeks):
            we = ws + pd.Timedelta(days=6)
            w = e[(e.event_date >= ws - pd.Timedelta(days=pdays - 1)) & (e.event_date <= we)]
            if len(w):
                out["n"][a, t] = len(w)
                out["dates"][a, t] = "; ".join(d.strftime("%Y-%m-%d") for d in w.event_date)
                out["versions"][a, t] = "; ".join(w.version.astype(str))
                out["levels"][a, t] = "; ".join(w.version_level.astype(str))
                out["days"][a, t] = float((we - w.event_date.max()).days)
    return out


def calendar_context(weeks: pd.DatetimeIndex, checks: dict) -> pd.DataFrame:
    cal = pd.read_parquet(CAL_MART)
    cal["week_start"] = pd.to_datetime(cal.week_start).astype("datetime64[ns]")
    keep = ["week_start", "bridge_event", "event_window_id", "payday_date", "has_payday", "post_payday_week",
            "ram_main_days", "last10_days", "eid_fitr_days", "eid_adha_days", "is_peak", "in_review_common_window"]
    c = pd.DataFrame({"week_start": weeks}).merge(cal[keep], on="week_start", how="left", validate="1:1")
    assert c.bridge_event.notna().all() and c.in_review_common_window.astype(bool).all(), "weeks missing in the calendar"
    c["is_salary_week"] = c.has_payday == 1
    c["is_post_salary_week"] = c.post_payday_week == 1
    c["is_ramadan_week"] = (c.ram_main_days + c.last10_days) > 0
    c["is_eid_week"] = (c.eid_fitr_days + c.eid_adha_days) > 0
    c["is_pos_peak_week"] = c.is_peak.astype(bool)
    c["has_calendar_event"] = c[CONFIG["calendar_events"]].any(axis=1)
    c["payday_date"] = pd.to_datetime(c.payday_date)
    checks["calendar"] = dict(weeks=int(len(c)), **{f"share_{k}": round(float(c[k].mean()), 4) for k in
                                                    CONFIG["calendar_events"] + ["is_pos_peak_week", "has_calendar_event"]})
    return c.drop(columns=["in_review_common_window"])


# ========================================================================================================= marts
def build_weekly(panel: dict, res: dict, fl: dict, q_all: dict, plc: dict, rel: dict, cal: pd.DataFrame,
                 apps: pd.DataFrame) -> pd.DataFrame:
    win = CONFIG["baseline"]
    L, gap = win["weeks"], win["gap_weeks"]
    weeks, akeys = panel["weeks"], panel["apps"]
    A, T = len(akeys), len(weeks)
    n = panel["n"]
    frames = []
    for m, spec in CONFIG["metrics"].items():
        r, bl, f = res[m], res[m]["bl"], fl[m]
        s, ss = panel["s"][m], panel["ss"][m]
        binary = spec["rule"] != "mean_prob"
        obs = np.where(n > 0, s / np.where(n > 0, n, 1.0), np.nan)
        lo, hi = wilson(s, n) if binary else mean_t_ci(s, ss, n)
        b_lo = np.where(bl["has"], special.betaincinv(np.nan_to_num(bl["a_base"], nan=1.0),
                                                      np.nan_to_num(bl["b_base"], nan=1.0), ALPHA_CI / 2), np.nan)
        b_hi = np.where(bl["has"], special.betaincinv(np.nan_to_num(bl["a_base"], nan=1.0),
                                                      np.nan_to_num(bl["b_base"], nan=1.0), 1 - ALPHA_CI / 2), np.nan)
        base = bl["mu"]
        d = obs - base
        ex_lo = d - np.sqrt((obs - lo) ** 2 + (b_hi - base) ** 2)      # MOVER (Newcombe-type) interval
        ex_hi = d + np.sqrt((hi - obs) ** 2 + (base - b_lo) ** 2)
        with np.errstate(divide="ignore", invalid="ignore"):
            h = 2 * np.arcsin(np.sqrt(np.clip(obs, 0, 1))) - 2 * np.arcsin(np.sqrt(np.clip(base, 0, 1)))
            ratio = obs / base
            vol = n / (bl["N"] / np.where(bl["k"] > 0, bl["k"], 1))
        reason = np.select([~panel["cov"], bl["k"] < win["min_weeks"], bl["N"] < win["min_reviews"],
                            n < CONFIG["test"]["min_week_n"]],
                           ["app_not_covered", "baseline_weeks_below_min", "baseline_reviews_below_min",
                            "week_n_below_min"], "")
        has_base = bl["has"] & panel["cov"]
        df = pd.DataFrame({
            "app_key": np.repeat(akeys, T), "metric": m, "week_start": np.tile(weeks.to_numpy(), A),
            "app_covered": panel["cov"].ravel(), "n_reviews": n.ravel().astype(int),
            "observed_count": s.ravel(), "observed_rate": obs.ravel(), "observed_rate_ci_lo": lo.ravel(),
            "observed_rate_ci_hi": hi.ravel(), "has_baseline": has_base.ravel(), "is_tested": r["tested"].ravel(),
            "not_tested_reason": np.where(r["tested"], "", reason).ravel(),
            "baseline_weeks": np.where(panel["cov"], bl["k"], 0).ravel(),
            "baseline_n_reviews": np.where(panel["cov"], bl["N"], 0).ravel().astype(int),
            "baseline_rate": np.where(has_base, base, np.nan).ravel(),
            "baseline_rate_ci_lo": np.where(has_base, b_lo, np.nan).ravel(),
            "baseline_rate_ci_hi": np.where(has_base, b_hi, np.nan).ravel(),
            "between_week_sd": np.where(has_base, np.sqrt(bl["tau2"]), np.nan).ravel(),
            "volume_ratio_vs_baseline": np.where(has_base, vol, np.nan).ravel(),
            "expected_count": np.where(has_base, n * base, np.nan).ravel(),
            "excess_count": np.where(has_base, s - n * base, np.nan).ravel(),
            "band_lo": r["band_lo"].ravel(), "band_hi": r["band_hi"].ravel(), "band_hi_fdr": r["band_hi_fdr"].ravel(),
            "excess_pts": np.where(has_base, 100 * d, np.nan).ravel(),
            "excess_pts_ci_lo": np.where(has_base, 100 * ex_lo, np.nan).ravel(),
            "excess_pts_ci_hi": np.where(has_base, 100 * ex_hi, np.nan).ravel(),
            "rate_ratio": np.where(has_base, ratio, np.nan).ravel(),
            "effect_h": np.where(has_base, h, np.nan).ravel(),
            "p_value": r["p"].ravel(), "p_value_binomial": r["p_binomial"].ravel(),
            "q_value": f["q"].ravel(), "q_value_all_metrics": q_all[m].ravel(),
            "is_alert_raw": f["raw"].ravel(), "is_alert_fdr": f["fdr"].ravel(),
            "is_alert_fdr_all_metrics": ((q_all[m] < CONFIG["test"]["fdr_q"]) & f["raw"]).ravel(),
            "placebo_n_tested": plc[m]["seen"].ravel().astype(int),
            "placebo_raw_share": np.where(plc[m]["seen"] > 0, plc[m]["hit_raw"] / np.maximum(plc[m]["seen"], 1),
                                          np.nan).ravel(),
            "placebo_fdr_share": np.where(plc[m]["seen"] > 0, plc[m]["hit_fdr"] / np.maximum(plc[m]["seen"], 1),
                                          np.nan).ravel(),
            "n_releases_in_window": rel["n"].ravel(), "release_dates": rel["dates"].ravel(),
            "release_versions": rel["versions"].ravel(), "release_levels": rel["levels"].ravel(),
            "days_from_latest_release_to_week_end": rel["days"].ravel(),
        })
        df["has_release_in_window"] = df.n_releases_in_window > 0
        df["meets_min_cell"] = df.n_reviews >= CONFIG["min_cell_n"]
        df["aggregation"] = AGGREGATION[m]
        frames.append(df)
    W = pd.concat(frames, ignore_index=True)
    W["week_start"] = pd.to_datetime(W.week_start)
    W["week_end"] = W.week_start + pd.Timedelta(days=6)
    W["baseline_first_week"] = W.week_start - pd.Timedelta(weeks=L + gap)
    W["baseline_last_week"] = W.week_start - pd.Timedelta(weeks=gap + 1)
    W = W.merge(cal[["week_start", "bridge_event", "event_window_id", "payday_date", "is_salary_week",
                     "is_post_salary_week", "is_ramadan_week", "is_eid_week", "is_pos_peak_week", "has_calendar_event"]],
                on="week_start", how="left", validate="many_to_one")
    am = apps.set_index("app_key")
    W["app_name"], W["app_type"] = W.app_key.map(am.app_name), W.app_key.map(am.app_type)
    W["metric_label"] = W.metric.map(METRIC_LABEL)
    # untested / uncovered weeks carry no test output
    for c in ("p_value", "p_value_binomial", "q_value", "q_value_all_metrics", "placebo_raw_share",
              "placebo_fdr_share"):
        W.loc[~W.is_tested, c] = np.nan
    W["placebo_n_tested"] = W.placebo_n_tested.astype("Int64").where(W.is_tested, pd.NA)
    for c in ("is_alert_raw", "is_alert_fdr", "is_alert_fdr_all_metrics"):
        W[c] = W[c] & W.is_tested
    W.loc[~W.app_covered, ["observed_count", "observed_rate", "observed_rate_ci_lo", "observed_rate_ci_hi"]] = np.nan
    W["review_window"] = REVIEW_WINDOW
    W["config_id"] = CONFIG["config_id"]
    tc = CONFIG["test"]
    W["definition"] = (
        "One row per app x metric x full Sun-Sat week in COMMON_WINDOW (2025-03-02..2026-11-28, 91 weeks; week_start = "
        "review_date - dayofweek(review_date), the A8b / Tab 3 key). Metrics (A8b / AUDIT-F rules): quit = exit intent as "
        "the rage-quit index, the share of reviews with P(active_quit) > 0.75 (equal to A8b quit_rate; A8b's broader "
        "exit_intent_rate, quit or considering, is a sensitivity row in the validation mart); complaint = mean calibrated "
        "P(friction other than no_problem) (A8b complaint); involuntary_failure = mean calibrated P(transfer / payment / "
        "card failure + login / OTP / Nafath lock + app crash / slowness / bug). observed_count = reviews over the "
        "threshold (quit) or the sum of probabilities (a soft count); observed CI: Wilson (quit) or t (others). Baseline "
        f"= the {L} weeks from baseline_first_week to baseline_last_week (the {gap} week(s) just before this week are "
        f"skipped), past weeks only, covered weeks with >= 1 review; has_baseline needs >= {win['min_weeks']} such weeks "
        f"and >= {win['min_reviews']} reviews. baseline_rate = (sum + 0.5) / (n + 1) over those weeks (CI: beta with "
        "the baseline's sampling variance); between_week_sd = the baseline weeks' spread beyond sampling noise (one-way "
        "ANOVA moment estimator; 0 when they vary no more than chance). Test (is_tested = covered, n_reviews >= "
        f"{tc['min_week_n']} and has_baseline): one-sided predictive beta-binomial p_value = P(count >= observed_count) "
        "if this week's rate is drawn from a beta with the baseline mean and variance = between-week variance + the "
        "baseline's sampling error, and its reviews are binomial around it; exact for quit, linear between whole counts "
        "for the soft counts. p_value_binomial = the same without the between-week variance (a plain binomial p-chart, "
        "for comparison only: it over-alerts). q_value = Benjamini-Hochberg within the metric over all tested app-weeks; "
        f"q_value_all_metrics = over the three metrics together. is_alert_raw = p_value < {tc['alpha_raw']} and "
        f"observed_count >= {tc['min_alert_count']}; is_alert_fdr = q_value < {tc['fdr_q']} and the same count guard. "
        f"band_lo / band_hi = the rates whose upper-tail p is {tc['band'][1]} / {tc['band'][0]} at this week's n (the "
        "central 90% of rates expected if nothing changed; an observed rate above band_hi has p < 0.05); band_hi_fdr = "
        "the rate needed to pass the metric's BH cut. expected_count = n x baseline_rate; excess_pts = 100 x (observed - "
        "baseline) with a MOVER CI; rate_ratio = observed / baseline; effect_h = Cohen's h = 2 asin(sqrt(observed)) - 2 "
        "asin(sqrt(baseline)); volume_ratio_vs_baseline = n_reviews / the baseline's mean weekly n. placebo_* (tested "
        f"weeks) = how often this week, moved to a random week of the app's own coverage ({CONFIG['placebo']['n_shuffles']} "
        "seeded within-app shuffles, everything re-run), is flagged again; placebo_n_tested = shuffles in which it was "
        "tested. Calendar columns come from mart_bridge_calendar_weeks (same week key); has_calendar_event = salary week, "
        "week after payday, Ramadan or Eid. Releases = A8b version events (first Play review with a new version, >= 5 "
        "reviews, not stale, not left-censored; same-day versions keep the highest) whose 14-day post window (event day + "
        "13 days, the A8b post-update window) overlaps the week; days_from_latest_release_to_week_end counts from the "
        "latest of them.")
    W["caveat"] = " ".join([CAV["alerts"], CAV["placebo"], CAV["quit"], CAV["model"], CAV["window"]])
    cols = ["app_key", "app_name", "app_type", "metric", "metric_label", "week_start", "week_end", "app_covered",
            "n_reviews", "meets_min_cell", "observed_count", "observed_rate", "observed_rate_ci_lo", "observed_rate_ci_hi",
            "has_baseline", "is_tested", "not_tested_reason", "baseline_first_week", "baseline_last_week",
            "baseline_weeks", "baseline_n_reviews", "baseline_rate", "baseline_rate_ci_lo", "baseline_rate_ci_hi",
            "between_week_sd", "volume_ratio_vs_baseline", "expected_count", "excess_count", "band_lo", "band_hi",
            "band_hi_fdr", "excess_pts", "excess_pts_ci_lo", "excess_pts_ci_hi", "rate_ratio", "effect_h", "p_value",
            "p_value_binomial", "q_value", "q_value_all_metrics", "is_alert_raw", "is_alert_fdr",
            "is_alert_fdr_all_metrics", "placebo_n_tested", "placebo_raw_share", "placebo_fdr_share", "bridge_event",
            "event_window_id", "payday_date", "is_salary_week", "is_post_salary_week", "is_ramadan_week", "is_eid_week",
            "is_pos_peak_week", "has_calendar_event", "n_releases_in_window", "has_release_in_window", "release_dates",
            "release_versions", "release_levels", "days_from_latest_release_to_week_end", "review_window", "aggregation",
            "config_id", "definition", "caveat"]
    W = W[cols].sort_values(["app_key", "metric", "week_start"], kind="mergesort").reset_index(drop=True)
    for c in ("app_covered", "meets_min_cell", "has_baseline", "is_tested", "is_alert_raw", "is_alert_fdr",
              "is_alert_fdr_all_metrics", "is_salary_week", "is_post_salary_week", "is_ramadan_week", "is_eid_week",
              "is_pos_peak_week", "has_calendar_event", "has_release_in_window"):
        W[c] = W[c].astype(bool)
    return W


def coincides_text(r) -> str:
    parts = []
    if r.has_release_in_window:
        rel = [f"release {v} ({lv}, first seen {d})" for v, lv, d in
               zip(r.release_versions.split("; "), r.release_levels.split("; "), r.release_dates.split("; "))]
        parts.append("; ".join(rel))
    if r.is_salary_week:
        parts.append(f"salary week (payday {pd.Timestamp(r.payday_date).strftime('%Y-%m-%d')})"
                     if pd.notna(r.payday_date) else "salary week")
    if r.is_post_salary_week:
        parts.append("week after payday")
    if r.is_ramadan_week:
        parts.append("Ramadan week")
    if r.is_eid_week:
        parts.append("Eid week")
    if not parts:
        parts.append("no release or payday / Ramadan / Eid week")
    if r.n_other_apps_alert_same_week:
        parts.append(f"same metric also flagged that week at: {r.other_apps_alert_same_week}")
    return "; ".join(parts)


def build_events(W: pd.DataFrame) -> pd.DataFrame:
    E = W[W.is_alert_raw].copy()
    same = E.groupby(["metric", "week_start"]).app_key.agg(lambda s: sorted(s))
    E["other_apps_alert_same_week"] = [", ".join(a for a in same[(m, w)] if a != k)
                                       for m, w, k in zip(E.metric, E.week_start, E.app_key)]
    E["n_other_apps_alert_same_week"] = [len(same[(m, w)]) - 1 for m, w in zip(E.metric, E.week_start)]
    E["alert_level"] = np.where(E.is_alert_fdr, "fdr", "raw_only")
    # effect ranks (Cohen's h, ties broken by p then keys): among FDR alerts and among all raw alerts
    E = E.sort_values(["effect_h", "p_value", "app_key", "metric", "week_start"],
                      ascending=[False, True, True, True, True], kind="mergesort")
    E["rank_effect_all"] = np.arange(1, len(E) + 1)
    E["rank_effect_fdr"] = pd.array([pd.NA] * len(E), dtype="Int64")
    fd = E.is_alert_fdr.to_numpy()
    E.loc[fd, "rank_effect_fdr"] = np.arange(1, int(fd.sum()) + 1)
    E["coincides_release"] = E.has_release_in_window
    E["coincides_calendar"] = E.has_calendar_event
    E["coincides_with"] = [coincides_text(r) for r in E.itertuples()]
    E["definition"] = (
        "One row per raw alert of mart_churn_alert_weekly (is_alert_raw: p_value < 0.05 and observed_count >= 3); "
        "alert_level = fdr when the week also passes Benjamini-Hochberg q < 0.05 within its metric, else raw_only. All "
        "columns of the weekly mart are kept. rank_effect_fdr / rank_effect_all = rank by effect_h (Cohen's h, the "
        "arcsine difference between observed and baseline rates, which puts jumps at low and high base rates on one "
        "scale) among FDR alerts / all raw alerts. n_other_apps_alert_same_week / other_apps_alert_same_week = other apps "
        "with a raw alert for the same metric in the same week (a hint of a shared cause, not proof). coincides_with = "
        "the week's releases (14-day post window) and payday / Ramadan / Eid flags in words; coincides_release / "
        "coincides_calendar are the same as booleans. Co-occurrence, not cause.")
    lead = ["metric", "app_key", "app_name", "app_type", "week_start", "week_end", "alert_level", "rank_effect_fdr",
            "rank_effect_all", "n_reviews", "observed_count", "observed_rate", "observed_rate_ci_lo", "observed_rate_ci_hi",
            "baseline_rate", "baseline_rate_ci_lo", "baseline_rate_ci_hi", "excess_pts", "excess_pts_ci_lo",
            "excess_pts_ci_hi", "rate_ratio", "effect_h", "p_value", "q_value", "q_value_all_metrics",
            "placebo_fdr_share", "placebo_raw_share", "coincides_with", "coincides_release", "coincides_calendar",
            "n_other_apps_alert_same_week", "other_apps_alert_same_week"]
    rest = [c for c in W.columns if c not in lead]
    E = E[lead + rest].sort_values(["metric", "app_key", "week_start"], kind="mergesort").reset_index(drop=True)
    return E


# ===================================================================================================== validation
def vrow(section, metric, statistic, value, ci=(np.nan, np.nan), n=np.nan, n_unit="", config="primary", definition=""):
    return dict(section=section, metric=metric, statistic=statistic, config=config, value=float(value),
                ci_lo=float(ci[0]), ci_hi=float(ci[1]), n=float(n), n_unit=n_unit, definition=definition)


def mantel_haenszel(alert: np.ndarray, flag: np.ndarray, strata: np.ndarray):
    """MH pooled odds ratio of flag among alert vs non-alert cells, by stratum (app), Robins-Breslow-Greenland 95% CI,
    and the CMH chi-square test (no continuity correction). Strata with one class only add nothing."""
    R_, S_, PR, PSQR, QS, Oa, Ea, Va = (0.0,) * 8
    for g in np.unique(strata):
        k = strata == g
        a = float(np.sum(alert[k] & flag[k]))
        b = float(np.sum(alert[k] & ~flag[k]))
        c = float(np.sum(~alert[k] & flag[k]))
        d = float(np.sum(~alert[k] & ~flag[k]))
        nn = a + b + c + d
        if nn < 2 or (a + b) == 0 or (c + d) == 0:
            continue
        r_, s_ = a * d / nn, b * c / nn
        p_, q_ = (a + d) / nn, (b + c) / nn
        R_, S_ = R_ + r_, S_ + s_
        PR, PSQR, QS = PR + p_ * r_, PSQR + p_ * s_ + q_ * r_, QS + q_ * s_
        Oa, Ea = Oa + a, Ea + (a + b) * (a + c) / nn
        Va += (a + b) * (c + d) * (a + c) * (b + d) / (nn * nn * (nn - 1))
    if R_ <= 0 or S_ <= 0:
        orr, lo, hi = np.nan, np.nan, np.nan
    else:
        orr = R_ / S_
        se = np.sqrt(PR / (2 * R_ ** 2) + PSQR / (2 * R_ * S_) + QS / (2 * S_ ** 2))
        lo, hi = orr * np.exp(-ZCRIT * se), orr * np.exp(ZCRIT * se)
    p = float(stats.chi2.sf((Oa - Ea) ** 2 / Va, 1)) if Va > 0 else np.nan
    return orr, lo, hi, p


def build_validation(panel, res, fl, q_all, plc, sens_win, sens_met, W, checks) -> pd.DataFrame:
    tc, pc = CONFIG["test"], CONFIG["placebo"]
    rows = []
    mets = list(CONFIG["metrics"])
    # ------------------------------------------------------------------ real-data alert rates
    tot = dict(t=0, raw=0, fdr=0, fdr_all=0, p=dict.fromkeys(tc["tail_shares"], 0))
    for m in mets + ["all"]:
        if m == "all":
            t, raw, fdr, fdr_all = tot["t"], tot["raw"], tot["fdr"], tot["fdr_all"]
            pcount = tot["p"]
            apps_t = int(W[W.is_tested].app_key.nunique())
            apps_f = int(W[W.is_alert_fdr].app_key.nunique())
        else:
            tm = res[m]["tested"]
            t, raw, fdr = int(tm.sum()), int(fl[m]["raw"].sum()), int(fl[m]["fdr"].sum())
            fdr_all = int(((q_all[m] < tc["fdr_q"]) & fl[m]["raw"]).sum())
            pcount = {a: int(np.sum(res[m]["p"][tm] < a)) for a in tc["tail_shares"]}
            apps_t = int(tm.any(axis=1).sum())
            apps_f = int(fl[m]["fdr"].any(axis=1).sum())
            tot["t"] += t
            tot["raw"] += raw
            tot["fdr"] += fdr
            tot["fdr_all"] += fdr_all
            for a in tc["tail_shares"]:
                tot["p"][a] += pcount[a]
        rows.append(vrow("alerts", m, "tested_app_weeks", t, n=t, n_unit="app-weeks",
                         definition="app-weeks tested (covered, n >= 20, baseline >= 8 weeks and >= 100 reviews)"))
        for a in tc["tail_shares"]:
            rows.append(vrow("alerts", m, f"share_p_below_{a}", pcount[a] / t, wilson(pcount[a], t), t, "app-weeks",
                             definition=f"share of tested app-weeks with p < {a} (no count guard; nominal under no "
                                        f"change: {a})"))
        rows.append(vrow("alerts", m, "raw_alerts", raw, n=t, n_unit="app-weeks",
                         definition="p < 0.05 and >= 3 (soft) events"))
        rows.append(vrow("alerts", m, "raw_alert_rate", raw / t, wilson(raw, t), t, "app-weeks",
                         definition="raw alerts / tested app-weeks"))
        rows.append(vrow("alerts", m, "fdr_alerts", fdr, n=raw, n_unit="raw alerts",
                         definition="BH q < 0.05 within the metric, and >= 3 (soft) events"))
        rows.append(vrow("alerts", m, "fdr_alerts_bh_over_all_metrics", fdr_all, n=raw, n_unit="raw alerts",
                         definition="BH q < 0.05 over the three metrics together, and >= 3 (soft) events"))
        rows.append(vrow("alerts", m, "apps_tested", apps_t, n=len(panel["apps"]), n_unit="apps",
                         definition="apps with at least one tested week"))
        rows.append(vrow("alerts", m, "apps_with_fdr_alert", apps_f, n=apps_t, n_unit="apps",
                         definition="apps with at least one FDR alert"))
    # ------------------------------------------------------------------ binomial p-chart on the real data
    for m in mets:
        tm = res[m]["tested"]
        fb = flags(res[m], panel["s"][m], tc["fdr_q"], p_key="p_binomial")
        t = int(tm.sum())
        k = int(np.sum(res[m]["p_binomial"][tm] < tc["alpha_raw"]))
        rows.append(vrow("binomial_pchart_real", m, "share_p_below_0.05", k / t, wilson(k, t), t, "app-weeks",
                         definition="plain binomial test against the baseline rate (no between-week variance)"))
        rows.append(vrow("binomial_pchart_real", m, "raw_alerts", int(fb["raw"].sum()), n=t, n_unit="app-weeks",
                         definition="p-chart raw alerts (p < 0.05, >= 3 events)"))
        rows.append(vrow("binomial_pchart_real", m, "fdr_alerts", int(fb["fdr"].sum()), n=t, n_unit="app-weeks",
                         definition="p-chart BH alerts"))
    # ------------------------------------------------------------------ placebo
    ns = pc["n_shuffles"]
    for sec, key in (("placebo", "rows"), ("placebo_binomial_pchart", "rows_b")):
        for m in mets:
            arr = plc[m][key]
            rows.append(vrow(sec, m, "mean_tested_app_weeks", arr[:, 0].mean(), (arr[:, 0].min(), arr[:, 0].max()), ns,
                             "shuffles", definition="tested app-weeks per shuffle (mean; CI columns = min, max)"))
            for j, a in enumerate(tc["tail_shares"]):
                v = arr[:, 1 + j]
                rows.append(vrow(sec, m, f"share_p_below_{a}", v.mean(), tuple(np.quantile(v, [0.025, 0.975])), ns,
                                 "shuffles", definition=f"share of tested app-weeks with p < {a} (mean over shuffles; "
                                                        f"CI = 2.5-97.5% of shuffles; nominal {a})"))
            ra, fd = arr[:, 1 + len(tc["tail_shares"])], arr[:, 2 + len(tc["tail_shares"])]
            rows.append(vrow(sec, m, "raw_alerts_per_shuffle", ra.mean(), tuple(np.quantile(ra, [0.025, 0.975])), ns,
                             "shuffles", definition="raw alerts per shuffle (p < 0.05, >= 3 events)"))
            rows.append(vrow(sec, m, "fdr_alerts_per_shuffle", fd.mean(), tuple(np.quantile(fd, [0.025, 0.975])), ns,
                             "shuffles", definition="BH alerts per shuffle"))
            rows.append(vrow(sec, m, "share_shuffles_with_fdr_alert", np.mean(fd >= 1), wilson(np.sum(fd >= 1), ns), ns,
                             "shuffles", definition="share of shuffles with at least one BH alert (<= 0.05 if every "
                                                    "p-value were valid under the shuffle)"))
        if key == "rows":
            for m in mets:
                hit = plc[m]["hit_fdr"]
                tot_h = hit.sum()
                top = np.sort(hit.ravel())[::-1][:pc["top_weeks"]].sum()
                rows.append(vrow(sec, m, f"share_of_fdr_hits_from_top{pc['top_weeks']}_weeks",
                                 top / tot_h if tot_h else np.nan, n=tot_h, n_unit="placebo BH hits",
                                 definition=f"share of all placebo BH alerts that come from the {pc['top_weeks']} "
                                            "original weeks flagged most often (concentration in a few extreme weeks)"))
                rows.append(vrow(sec, m, "distinct_weeks_with_fdr_hits", int((hit > 0).sum()), n=tot_h,
                                 n_unit="placebo BH hits", definition="original app-weeks BH-flagged in >= 1 shuffle"))
    # ------------------------------------------------------------------ sensitivity: baseline window
    for cfg, d in sens_win.items():
        for m in mets:
            for stat, v, nn, unit, dfn in (
                    ("tested_app_weeks", d[m]["tested"], d[m]["tested"], "app-weeks", "tested app-weeks"),
                    ("share_p_below_0.05", d[m]["p05"], d[m]["tested"], "app-weeks", "share with p < 0.05"),
                    ("raw_alerts", d[m]["raw"], d[m]["tested"], "app-weeks", "raw alerts"),
                    ("fdr_alerts", d[m]["fdr"], d[m]["tested"], "app-weeks", "BH alerts"),
                    ("fdr_alerts_shared_with_primary", d[m]["overlap"], d[m]["primary_fdr"], "primary BH alerts",
                     "BH alerts of this window that are also primary BH alerts"),
                    ("placebo_share_p_below_0.05", d[m]["pl_p05"], pc["n_shuffles_sensitivity"], "shuffles",
                     "placebo share with p < 0.05 (mean over shuffles)"),
                    ("placebo_fdr_alerts_per_shuffle", d[m]["pl_fdr"], pc["n_shuffles_sensitivity"], "shuffles",
                     "placebo BH alerts per shuffle (mean)")):
                rows.append(vrow("sensitivity_window", m, stat, v, n=nn, n_unit=unit, config=cfg, definition=dfn))
    # ------------------------------------------------------------------ sensitivity: metric rule
    for v, d in sens_met.items():
        prim = CONFIG["sensitivity_metrics"][v]["primary"]
        for stat, val, nn, unit, dfn in (
                ("tested_app_weeks", d["tested"], d["tested"], "app-weeks", "tested app-weeks"),
                ("raw_alerts", d["raw"], d["tested"], "app-weeks", "raw alerts"),
                ("fdr_alerts", d["fdr"], d["tested"], "app-weeks", "BH alerts"),
                ("fdr_alerts_shared_with_primary", d["overlap"], d["primary_fdr"], "primary BH alerts",
                 f"BH alerts also BH-flagged for {prim}"),
                ("raw_alerts_shared_with_primary", d["overlap_raw"], d["primary_raw"], "primary raw alerts",
                 f"raw alerts also raw-flagged for {prim}")):
            rows.append(vrow("sensitivity_metric", v, stat, val, n=nn, n_unit=unit, config=f"vs {prim}",
                             definition=dfn))
    # ------------------------------------------------------------------ context: co-occurrence vs non-alert weeks
    ctx = ["has_release_in_window"] + CONFIG["calendar_events"] + ["has_calendar_event", "is_pos_peak_week"]
    T_ = W[W.is_tested]
    levels = [(m, "raw", T_[T_.metric == m]) for m in mets]
    aw = T_.groupby(["app_key", "week_start"], sort=True).agg(
        raw=("is_alert_raw", "any"), fdr=("is_alert_fdr", "any"),
        **{c: (c, "first") for c in ctx}).reset_index()
    levels += [("any_metric", "raw", aw.rename(columns={"raw": "is_alert_raw"})),
               ("any_metric", "fdr", aw.rename(columns={"fdr": "is_alert_raw"}))]
    ctx_p = []
    for m, lev, d in levels:
        al = d.is_alert_raw.to_numpy(bool)
        for c in ctx:
            fg = d[c].to_numpy(bool)
            na, nb = int(al.sum()), int((~al).sum())
            xa, xb = int((al & fg).sum()), int((~al & fg).sum())
            orr, lo, hi, p = mantel_haenszel(al, fg, d.app_key.to_numpy())
            cfg = f"{lev} alerts vs other tested weeks"
            rows.append(vrow("context", m, f"{c}: share_of_alert_weeks", xa / na if na else np.nan, wilson(xa, na), na,
                             "alert app-weeks", config=cfg, definition=f"share of alert weeks with {CAL_LABEL[c]}"))
            rows.append(vrow("context", m, f"{c}: share_of_other_weeks", xb / nb if nb else np.nan, wilson(xb, nb), nb,
                             "other tested app-weeks", config=cfg,
                             definition=f"share of the other tested weeks with {CAL_LABEL[c]}"))
            rows.append(vrow("context", m, f"{c}: mh_odds_ratio", orr, (lo, hi), na, "alert app-weeks", config=cfg,
                             definition="Mantel-Haenszel odds ratio by app (RGB 95% CI); weeks are not independent "
                                        "(episodes span weeks), so read it as descriptive"))
            rows.append(vrow("context", m, f"{c}: cmh_p_value", p, n=na, n_unit="alert app-weeks", config=cfg,
                             definition="Cochran-Mantel-Haenszel test by app (no continuity correction)"))
            ctx_p.append((m, c, cfg, na, p))
    cq = bh(np.array([t[4] for t in ctx_p], dtype=float))
    for (m, c, cfg, na, _), qv in zip(ctx_p, cq):
        rows.append(vrow("context", m, f"{c}: cmh_q_value", qv, n=len(ctx_p), n_unit="context tests", config=cfg,
                         definition="Benjamini-Hochberg q over all context tests of this section"))
    # ------------------------------------------------------------------ cross-checks
    for k, v in checks["crosscheck"].items():
        rows.append(vrow("crosscheck", "all", k, v, definition="build check (asserted); see the work log"))
    V = pd.DataFrame(rows)
    V["config_id"] = CONFIG["config_id"]
    V["caveat"] = " ".join([CAV["placebo"], CAV["alerts"]])
    V = V.sort_values(["section", "metric", "config", "statistic"], kind="mergesort").reset_index(drop=True)
    return V


# =================================================================================================== cross-checks
def crosscheck_ragequit(panel: dict, checks: dict):
    """Weekly n and quit counts must equal A8b's mart_review_ragequit_weekly (same window, key and rule)."""
    if not RQ_MART.exists():
        checks["crosscheck"]["ragequit_mart_mismatches"] = -1
        return
    rq = pd.read_parquet(RQ_MART, columns=["scope", "app_key", "week_start", "n_reviews", "quit_count"])
    rq = rq[rq.scope == "app"].copy()
    rq["week_start"] = pd.to_datetime(rq.week_start).astype("datetime64[ns]")
    mine = pd.DataFrame({"app_key": np.repeat(panel["apps"], len(panel["weeks"])),
                         "week_start": np.tile(panel["weeks"].to_numpy(), len(panel["apps"])),
                         "n": panel["n"].ravel(), "quit": panel["s"]["quit"].ravel()})
    j = mine.merge(rq, on=["app_key", "week_start"], how="outer", validate="1:1")
    mism = int(((j.n != j.n_reviews) | (j.quit != j.quit_count.astype(float))).sum())
    checks["crosscheck"]["ragequit_mart_mismatches"] = mism
    checks["crosscheck"]["ragequit_mart_cells"] = int(len(j))
    assert mism == 0 and len(j) == panel["n"].size, "weekly n / quit counts differ from mart_review_ragequit_weekly"


def crosscheck_scipy(panel: dict, res: dict, checks: dict):
    """Own beta-binomial tail at whole counts vs scipy.stats.betabinom.sf on every tested cell."""
    worst = 0.0
    for m in CONFIG["metrics"]:
        bl, t = res[m]["bl"], res[m]["tested"]
        ia, it = np.nonzero(t)
        nv = panel["n"][ia, it].astype(int)
        y = np.floor(panel["s"][m][ia, it])
        mine = np.empty(len(nv))
        for idx, sf in bb_sf_groups(nv, bl["a"][ia, it], bl["b"][ia, it], {}):
            mine[idx] = sf[np.arange(len(idx)), y[idx].astype(int)]
        ref = np.where(y <= 0, 1.0, stats.betabinom.sf(y - 1, nv, bl["a"][ia, it], bl["b"][ia, it]))
        worst = max(worst, float(np.abs(mine - ref).max()))
    checks["crosscheck"]["betabinom_sf_vs_scipy_max_abs_diff"] = worst
    assert worst < 1e-8, worst


def privacy_check(marts: dict, checks: dict):
    """No forbidden column, no long hex run (review id), no 6-word run shared with any review text (A8b check)."""
    forbidden = {"text", "review_uid", "user", "user_name", "username", "author", "review_id", "reply_text",
                 "dev_reply"}
    hexrun = re.compile(r"[0-9a-f]{16,}")
    cells = set()
    for name, df in marts.items():
        bad = forbidden & set(df.columns)
        assert not bad, f"{name} has forbidden columns {bad}"
        for c in df.columns:
            if df[c].dtype == object or str(df[c].dtype) in ("str", "string"):
                for v in df[c].dropna().unique():
                    s = str(v)
                    assert not hexrun.search(s), f"{name}.{c} holds a long hex run (review id?)"
                    cells.add(s)

    def shingles(t: str, k: int) -> set:
        w = t.split()
        return {" ".join(w[i:i + k]) for i in range(len(w) - k + 1)}

    sh6 = set().union(*(shingles(AT.normalize(s), 6) for s in cells)) if cells else set()
    T = pd.read_parquet(REV / "reviews.parquet", columns=["text"])
    hits = 0
    for t in T.text.dropna():
        w = AT.normalize(t).split()
        if any(" ".join(w[i:i + 6]) in sh6 for i in range(len(w) - 5)):
            hits += 1
    del T
    checks["privacy"] = dict(string_cells=len(cells), review_texts_sharing_a_6word_run_with_a_mart=hits)
    assert hits == 0, "a mart string shares a 6-word run with a review text"


# ========================================================================================================= writing
def finalize(df: pd.DataFrame) -> pd.DataFrame:
    """Stable dtypes: datetimes -> timestamp[ms]; float32 -> float64 (A8b)."""
    df = df.copy()
    for c in df.columns:
        if str(df[c].dtype).startswith("datetime64"):
            df[c] = df[c].astype("datetime64[ms]")
        elif df[c].dtype == np.float32:
            df[c] = df[c].astype(np.float64)
    return df


def write_parquet(df: pd.DataFrame, path: Path, meta: bytes):
    t = pa.Table.from_pandas(df, preserve_index=False)
    t = t.replace_schema_metadata({**(t.schema.metadata or {}), b"c2_build": meta})
    pq.write_table(t, path, compression="zstd", compression_level=9, write_statistics=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # -I ignores PYTHONIOENCODING; the Windows console is not UTF-8
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(MARTS))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tc, pc = CONFIG["test"], CONFIG["placebo"]
    checks: dict = {"crosscheck": {}}
    track: dict = {}
    C, apps, cov = load_window(checks)
    panel = build_panel(C, apps, cov, checks)
    del C
    crosscheck_ragequit(panel, checks)
    mets = list(CONFIG["metrics"])
    prim = {"weeks": CONFIG["baseline"]["weeks"], "gap_weeks": CONFIG["baseline"]["gap_weeks"],
            "min_weeks": CONFIG["baseline"]["min_weeks"]}

    # ---- real data: p-values, flags, BH cuts, then bands at the cuts
    res0 = score(panel, mets, prim, track, binomial=True)
    fl = {m: flags(res0[m], panel["s"][m], tc["fdr_q"]) for m in mets}
    allp = np.concatenate([res0[m]["p"].ravel() for m in mets])
    qa = bh(allp)
    q_all = {m: qa[i * panel["n"].size:(i + 1) * panel["n"].size].reshape(panel["n"].shape) for i, m in enumerate(mets)}
    cuts = {m: bh_cut(res0[m]["p"].ravel(), tc["fdr_q"]) for m in mets}
    res = score(panel, mets, prim, track, bands=True, binomial=True, bh_cuts=cuts)
    for m in mets:                                   # the band pass must reproduce the p-values exactly
        assert np.array_equal(res0[m]["p"], res[m]["p"], equal_nan=True), m
        assert np.array_equal(res0[m]["p_binomial"], res[m]["p_binomial"], equal_nan=True), m
    del res0
    checks["bh_p_cut"] = cuts
    # cells whose baseline is so heterogeneous that the predictive beta hits the concentration floor (the band is then
    # as wide as a beta with that mean allows, so such a week can hardly alert); recorded, not an error
    checks["beta_concentration_floor_hits"] = {
        m: [f"{panel['apps'][a]} {panel['weeks'][t].date()}" for a, t in zip(*np.nonzero(res[m]["bl"]["clamped"]))]
        for m in mets}
    checks["crosscheck"]["beta_concentration_floor_hits"] = sum(len(v) for v in
                                                                checks["beta_concentration_floor_hits"].values())
    crosscheck_scipy(panel, res, checks)

    # ---- placebo (primary window), with per-week persistence and the p-chart under the same shuffles
    plc = run_placebo(panel, mets, prim, pc["n_shuffles"], track, per_cell=True)

    # ---- sensitivity: baseline windows (real + a shorter placebo) and metric rules
    sens_win = {}
    for w in CONFIG["sensitivity_windows"]:
        cfg = f"weeks={w['weeks']},gap={w['gap_weeks']},min_weeks={w['min_weeks']}"
        rs = score(panel, mets, w, track)
        pl = run_placebo(panel, mets, w, pc["n_shuffles_sensitivity"], track, per_cell=False)
        sens_win[cfg] = {}
        for m in mets:
            f = flags(rs[m], panel["s"][m], tc["fdr_q"])
            t = rs[m]["tested"]
            sens_win[cfg][m] = dict(tested=int(t.sum()), p05=float(np.mean(rs[m]["p"][t] < tc["alpha_raw"])),
                                    raw=int(f["raw"].sum()), fdr=int(f["fdr"].sum()),
                                    overlap=int((f["fdr"] & fl[m]["fdr"]).sum()), primary_fdr=int(fl[m]["fdr"].sum()),
                                    pl_p05=float(pl[m]["rows"][:, 1].mean()),
                                    pl_fdr=float(pl[m]["rows"][:, 2 + len(tc["tail_shares"])].mean()))
    sens_met = {}
    rsm = score(panel, list(CONFIG["sensitivity_metrics"]), prim, track)
    for v, spec in CONFIG["sensitivity_metrics"].items():
        f = flags(rsm[v], panel["s"][v], tc["fdr_q"])
        pm = spec["primary"]
        sens_met[v] = dict(tested=int(rsm[v]["tested"].sum()), raw=int(f["raw"].sum()), fdr=int(f["fdr"].sum()),
                           overlap=int((f["fdr"] & fl[pm]["fdr"]).sum()), primary_fdr=int(fl[pm]["fdr"].sum()),
                           overlap_raw=int((f["raw"] & fl[pm]["raw"]).sum()), primary_raw=int(fl[pm]["raw"].sum()))

    # ---- context
    ev = detect_version_events(checks)
    rel = release_context(ev, panel["apps"], panel["weeks"])
    cal = calendar_context(panel["weeks"], checks)

    # ---- marts
    W = build_weekly(panel, res, fl, q_all, plc, rel, cal, apps)
    E = build_events(W)
    Tw = W[W.is_tested]                              # chart bands must agree with the test
    checks["crosscheck"]["band_hi_vs_p_disagreements"] = int(
        ((Tw.observed_rate > Tw.band_hi) != (Tw.p_value < tc["alpha_raw"])).sum())
    checks["crosscheck"]["band_hi_fdr_vs_q_disagreements"] = int(
        ((Tw.observed_rate > Tw.band_hi_fdr) != (Tw.q_value < tc["fdr_q"])).sum())
    assert checks["crosscheck"]["band_hi_vs_p_disagreements"] == 0
    assert checks["crosscheck"]["band_hi_fdr_vs_q_disagreements"] == 0
    checks["crosscheck"].update({
        "pmf_sum_max_abs_err": track.get("pmf_sum_max_abs_err", 0.0),
        "release_events_vs_releases_parquet_mismatches": sum(checks["release_events"]["releases_parquet"][k] for k in
                                                             ("only_in_reviews", "only_in_releases",
                                                              "first_seen_mismatch", "n_mismatch")),
        "a8b_post_update_events_missing_here": checks["release_events"].get("a8b_events_missing_here", -1),
        "calendar_weeks_joined": checks["calendar"]["weeks"]})
    assert checks["crosscheck"]["pmf_sum_max_abs_err"] < 1e-8
    V = build_validation(panel, res, fl, q_all, plc, sens_win, sens_met, W, checks)
    marts = {"mart_churn_alert_weekly": W, "mart_churn_alert_events": E, "mart_churn_alert_validation": V}
    marts = {k: finalize(v) for k, v in marts.items()}
    # bookkeeping
    assert len(W) == len(panel["apps"]) * len(panel["weeks"]) * len(mets)
    assert W.groupby(["app_key", "metric", "week_start"]).size().max() == 1
    assert int(W.is_alert_raw.sum()) == len(E) and int(W.is_alert_fdr.sum()) == int((E.alert_level == "fdr").sum())
    assert (W[W.is_alert_fdr].is_alert_raw).all() and (W[W.is_alert_raw].is_tested).all()
    assert (W[W.is_tested].n_reviews >= tc["min_week_n"]).all()
    privacy_check(marts, checks)
    human_check_caveat(checks)

    inputs = {}
    for f in (PRED, REV / "reviews.parquet", REV / "apps.csv", REV / "app_coverage.csv", REV / "releases.parquet",
              CAL_MART, RQ_MART, PU_MART, ROOT / "scripts" / "common_window.py", ROOT / "scripts" / "ar_text.py",
              HUMAN_REPORT):
        if f.exists():
            inputs[f.relative_to(ROOT).as_posix()] = sha256(f)
    env = {m: importlib.metadata.version(m) for m in ("pandas", "numpy", "pyarrow", "scipy")}
    env["python"] = sys.version.split()[0]
    meta = json.dumps({"built_by": BUILT_BY, "config": copy.deepcopy(CONFIG), "inputs": inputs, "environment": env},
                      sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    for name in sorted(marts):
        df = marts[name]
        p = out / f"{name}.parquet"
        write_parquet(df, p, meta)
        print(f"[write] {name:30s} {len(df):6d} rows x {df.shape[1]:3d} cols  sha256 {sha256(p)}")
    print("inputs:", json.dumps(inputs))
    print("checks:", json.dumps(checks, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
