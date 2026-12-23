"""C1 churn drivers: "Why they leave" marts for the FinPulse app, framed with IBM's churn concepts.

IBM Think, "What is customer churn?" (Keith O'Brien, Amanda Downie; ibm.com/think/topics/customer-churn): voluntary
churn relates to a "change in preference" (switching to a competitor, price, a bad customer experience); involuntary
churn to issues "often beyond a customer's control" (technical or payment problems). Here that split is applied to the
FRICTION a review names, not to churn events: the data are app reviews, not customers, accounts or revenue
(mart_churn_limits lists what IBM-style churn analysis needs and this data cannot give).

Aggregation follows the AUDIT-F rules (work-logs/AUDIT-F.md section 5) as A8b applied them:
  * friction classes and the voluntary / involuntary mix = argmax shares with Wilson CIs (no summed probabilities);
  * exit intent, primary = rage-quit index P(active_quit) > 0.75; secondary = quit or considering,
    P(active_quit) + P(considering_switch) > 0.75; considering_switch alone is never used;
  * cross-app comparisons use COMMON_WINDOW only (Google Play, Arabic, usable reviews; common_window.filter_common).
Every rule and threshold sits in CONFIG below; every mart row carries `config_id`, `definition` and `caveat`.

Inputs (all read-only):
  models/a6/20261223-071506/out/predictions/a6_corpus_predictions.parquet  A6 MARBERTv2 predictions (142,603 rows)
  data/processed/reviews/reviews.parquet  app, store, date, stars, language / content flags. The masked `text` column is
        read in memory only, by the privacy self-check; no text, user name or review id reaches a mart.
  data/processed/reviews/apps.csv
  data/processed/labeling/silver/final/*.jsonl  4,850 Claude-Opus silver labels (only review_uid, friction and
        churn_intent are read; the notes field is never read)
  data/processed/labeling/splits.parquet  split and selection reason of the silver rows (the sampling design)
  models/a6/20261223-071506/cv/marbertv2_f*/oof.parquet  out-of-fold A6 probabilities of the 4,600 train+val silver rows
  models/a6/20261223-071506/out/model/a6_config.json  per-head temperatures (applied to the out-of-fold probabilities)
  data/processed/marts/mart_review_app_scorecard.parquet  A8b scorecard (consistency check of the counts only)

Marts (data/processed/marts/; COMMON_WINDOW unless a row says otherwise; every number has its n):
  mart_churn_friction_mix       scope x friction group (involuntary / voluntary / other / no problem): mix, exit composition
  mart_churn_driver_models      model x term: odds ratios of exit intent by friction class or group (app fixed effects)
  mart_churn_driver_robustness  comparison x term: population model labels vs silver labels vs same-rows model labels
  mart_churn_fix_first          outcome x scope x friction class / group: population attributable fraction, ranking
  mart_churn_cx_proxies         scope: customer-effort and satisfaction PROXIES (not CES / CSAT surveys)
  mart_churn_limits             IBM-style churn analyses this data cannot support, and why
  mart_churn_headlines          key findings, each with n and CI, rebuilt from the marts
Determinism: sorted rows, fixed dtypes, seeded bootstraps, single-threaded BLAS, no timestamps in any output.
The script writes nothing else: no DuckDB views (an integrator registers them) and no manifest file
(--checks-json FILE writes the checks, input hashes and mart hashes to a file of your choice).
Usage: .venv\\Scripts\\python.exe -I scripts\\build_marts_churn_drivers.py [--out DIR] [--checks-json FILE]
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
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))  # python -I drops the script dir

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import statsmodels.api as sm
from scipy import stats
from scipy.special import expit

import ar_text as AT          # scripts/ar_text.py: normalize() for the privacy self-check
import common_window as CW    # scripts/common_window.py: COMMON_WINDOW, filter_common()

FRICTION = ["login_otp_nafath_lock", "transfer_payment_card_fail", "app_crash_slow_bug", "fees_charges_refund",
            "credit_decision_limit", "customer_service_unresolved", "feature_missing_request", "other_problem",
            "no_problem"]                                   # A6 head order (no_problem = index 8)
PROBLEMS = FRICTION[:-1]
CHURN = ["active_quit", "considering_switch", "frustrated_staying", "satisfied"]
INVOLUNTARY = ["transfer_payment_card_fail", "login_otp_nafath_lock", "app_crash_slow_bug"]
VOLUNTARY = ["fees_charges_refund", "customer_service_unresolved", "credit_decision_limit", "feature_missing_request"]

# =====================================================================================================================
# CONFIG: every rule and threshold of this build. Edit here only.
# =====================================================================================================================
CONFIG = {
    "config_id": "C1-2026-12-23 churn drivers (IBM voluntary/involuntary framing; AUDIT-F rules)",
    # IBM churn types applied to the friction class (argmax of the A6 friction head)
    "groups": {
        "involuntary": INVOLUNTARY,       # beyond the customer's control: technical or payment problems
        "voluntary": VOLUNTARY,           # preference or value: price, service experience, the offer, features
        "other_problem": ["other_problem"],
        "no_problem": ["no_problem"],
    },
    # credit_decision_limit is a debatable placement (C1 log): the *_credit_as_involuntary columns and the
    # group_credit_inv_* models move it to involuntary.
    "credit_sensitivity": {"class": "credit_decision_limit", "move_to": "involuntary"},
    # exit outcomes. Model labels: P(class set) > threshold (strict). Silver labels: the hard label is in the set.
    "outcomes": {
        "quit": {"role": "primary", "classes": ["active_quit"], "threshold": 0.75},
        "exit_intent": {"role": "secondary", "classes": ["active_quit", "considering_switch"], "threshold": 0.75},
    },
    "drivers": {
        "reference_class": "other_problem",          # an unspecified complaint
        "group_reference": "involuntary",
        "sample": "problem reviews only (friction other than no_problem)",
        "fixed_effects": ["app"],
        "stars_levels": {"1": [1], "2": [2], "3": [3], "4-5": [4, 5]},   # sensitivity only (stars mediate)
        "stars_reference": "1",
        "primary_se": "cluster_app_week",            # CR1 sandwich by app x Sun-Sat week, z critical values
        "sensitivity_se": ["jackknife_app", "cluster_app", "model_based"],   # app ones with t(G - 1)
        "drop_apps_without_outcome_variation": True,
        "min_events_term": 10,
        "newton": {"max_iter": 200, "tol": 1e-10},
    },
    "robustness": {
        "paired_bootstrap": {"n": 500, "seed": 20261223},   # silver vs same-rows model labels, rows within app
        "param_sim": {"n": 2000, "seed": 20261223},         # rank-correlation CI for independent fits
        "quit_keyword_stratum": "heur_churn_quit",          # silver rows picked by a quit keyword (A5a)
    },
    "paf": {
        "baseline_class": "no_problem",
        "not_actionable": ["other_problem"],
        "min_events_app": 20,          # an app is ranked only with >= 20 exit reviews (SCHEMA min cell)
        "min_n_class": 20,             # a class is ranked only with >= 20 reviews in the app
        "bootstrap": {"n": 2000, "seed": 20261223, "cluster": "Sun-Sat week within app"},
        "clear_share_rank1": 0.95,
    },
    "proxies": {"ces_class": "customer_service_unresolved", "csat_top2_min_stars": 4},
    "ci_level": 0.95,
    "ci_method": "wilson",
    "min_cell_n": 20,
    "fdr_q": 0.05,
}

# ---------------------------------------------------------------------------------------------------------- paths
RUN = ROOT / "models" / "a6" / "20261223-071506"
PRED = RUN / "out" / "predictions" / "a6_corpus_predictions.parquet"
A6_CONFIG = RUN / "out" / "model" / "a6_config.json"
OOF_FILES = [RUN / "cv" / f"marbertv2_f{i}" / "oof.parquet" for i in range(5)]
REV = ROOT / "data" / "processed" / "reviews"
SILVER_DIR = ROOT / "data" / "processed" / "labeling" / "silver" / "final"
SPLITS = ROOT / "data" / "processed" / "labeling" / "splits.parquet"
SCORECARD = ROOT / "data" / "processed" / "marts" / "mart_review_app_scorecard.parquet"
MARTS_OUT = ROOT / "data" / "processed" / "marts"
HUMAN_VERIFIED_REPORT = "reports/human-verification.md"

MARKET = "ALL_APPS"
WIN_LO, WIN_HI = pd.Timestamp(CW.COMMON_WINDOW[0]), pd.Timestamp(CW.COMMON_WINDOW[1])
REVIEW_WINDOW = (f"COMMON_WINDOW {CW.COMMON_WINDOW[0]}..{CW.COMMON_WINDOW[1]}: Google Play, Arabic, usable reviews "
                 "(common_window.filter_common)")
ALPHA = 1 - CONFIG["ci_level"]
ZCRIT = float(stats.norm.ppf(1 - ALPHA / 2))
GROUP_OF = {c: g for g, cl in CONFIG["groups"].items() for c in cl}
GROUP_OF_CREDIT_INV = {**GROUP_OF, CONFIG["credit_sensitivity"]["class"]: CONFIG["credit_sensitivity"]["move_to"]}
CLASSES7 = [c for c in PROBLEMS if c != CONFIG["drivers"]["reference_class"]]
GROUPS4 = ["involuntary", "voluntary", "other_problem", "no_problem"]
IBM_SOURCE = ("IBM Think, 'What is customer churn?' (Keith O'Brien, Amanda Downie), "
              "https://www.ibm.com/think/topics/customer-churn")

CLASS_LABEL = {
    "login_otp_nafath_lock": "Login / OTP / Nafath / account lock",
    "transfer_payment_card_fail": "Transfer / payment / card failure",
    "app_crash_slow_bug": "App crash / slowness / bug",
    "fees_charges_refund": "Fees / charges / refund",
    "credit_decision_limit": "Credit decision / limit",
    "customer_service_unresolved": "Customer service unresolved",
    "feature_missing_request": "Missing feature / request",
    "other_problem": "Other / unspecified problem",
    "no_problem": "No problem",
}
GROUP_LABEL = {
    "involuntary": "Involuntary-type friction (beyond the customer's control)",
    "voluntary": "Voluntary-type friction (preference or value)",
    "other_problem": "Other / unspecified problem (kept separate)",
    "no_problem": "No problem",
    "all_problems": "Any problem (all eight problem classes)",
}
IBM_TYPE = {
    "involuntary": "IBM involuntary churn: issues often beyond a customer's control (technical or payment problems)",
    "voluntary": ("IBM voluntary churn: a change in preference (price, service experience, the offer, switching to a "
                  "competitor)"),
    "other_problem": "not classified: the review names no specific problem",
    "no_problem": "not classified: no problem named",
    "all_problems": "involuntary + voluntary + other_problem",
}
OUTCOME_LABEL = {
    "quit": "Rage-quit index: P(active_quit) > 0.75 (primary)",
    "exit_intent": "Quit or considering a switch: P(active_quit) + P(considering_switch) > 0.75 (secondary)",
}
SILVER_OUTCOME_LABEL = {
    "quit": "silver label active_quit",
    "exit_intent": "silver label active_quit or considering_switch",
}
TYPE_LABEL = {"bank": "Banks", "digital_bank": "Digital banks", "wallet": "Wallets", "bnpl": "BNPL apps"}


# ======================================================================================================== helpers
def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stable_seed(key: str, base: int) -> int:
    return (int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16) + base) % (2 ** 32)


def week_key(d: pd.Series) -> pd.Series:
    """Sunday of the Sun-Sat week (the documented Tab 3 key; DuckDB: review_date - dayofweek(review_date))."""
    return d - pd.to_timedelta((d.dt.day_of_week + 1) % 7, unit="D")


def ci_prop(x, n):
    """Wilson score CI for a proportion x/n (NaN where n = 0)."""
    x = np.atleast_1d(np.asarray(x, dtype=float))
    n = np.atleast_1d(np.asarray(n, dtype=float))
    x, n = np.broadcast_arrays(x, n)
    ok = n > 0
    ns = np.where(ok, n, 1.0)
    p = np.clip(np.where(ok, x / ns, 0.0), 0.0, 1.0)
    assert CONFIG["ci_method"] == "wilson"
    z2 = ZCRIT ** 2
    den = 1 + z2 / ns
    c = (p + z2 / (2 * ns)) / den
    h = ZCRIT * np.sqrt(p * (1 - p) / ns + z2 / (4 * ns * ns)) / den
    return np.where(ok, np.clip(c - h, 0, 1), np.nan), np.where(ok, np.clip(c + h, 0, 1), np.nan)


def rate(x, n):
    x = np.asarray(x, dtype=float)
    n = np.asarray(n, dtype=float)
    return np.where(n > 0, x / np.where(n > 0, n, 1.0), np.nan)


def mean_ci(s1, s2, n):
    """Mean with a t interval from the sums of x and x^2; returns (mean, lo, hi, variance)."""
    s1, s2, n = (np.atleast_1d(np.asarray(v, dtype=float)) for v in (s1, s2, n))
    ok = n >= 2
    ns = np.where(ok, n, 2.0)
    m = np.where(n > 0, s1 / np.where(n > 0, n, 1.0), np.nan)
    var = np.clip((s2 - s1 ** 2 / ns) / (ns - 1), 0, None)
    h = stats.t.ppf(1 - ALPHA / 2, ns - 1) * np.sqrt(var / ns)
    return m, np.where(ok, m - h, np.nan), np.where(ok, m + h, np.nan), np.where(ok, var, np.nan)


def newcombe(xa, na, xb, nb):
    """Difference pa - pb with the Newcombe hybrid score interval (built on the Wilson CI)."""
    pa, pb = np.atleast_1d(rate(xa, na)), np.atleast_1d(rate(xb, nb))
    la, ua = ci_prop(xa, na)
    lb, ub = ci_prop(xb, nb)
    d = pa - pb
    return d, d - np.sqrt((pa - la) ** 2 + (ub - pb) ** 2), d + np.sqrt((ua - pa) ** 2 + (pb - lb) ** 2)


def two_prop_p(xa, na, xb, nb):
    """Two-sided pooled z test of pa = pb."""
    xa, na, xb, nb = (np.atleast_1d(np.asarray(v, dtype=float)) for v in (xa, na, xb, nb))
    ok = (na > 0) & (nb > 0)
    pa, pb = rate(xa, na), rate(xb, nb)
    pool = np.where(ok, (xa + xb) / np.where(ok, na + nb, 1.0), np.nan)
    se = np.sqrt(pool * (1 - pool) * (1 / np.where(ok, na, 1.0) + 1 / np.where(ok, nb, 1.0)))
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (pa - pb) / se
    p = 2 * stats.norm.sf(np.abs(z))
    p = np.where(ok & (se == 0), 1.0, p)
    return np.where(ok, p, np.nan)


def welch(ma, va, na, mb, vb, nb):
    """Difference ma - mb, Welch CI and two-sided p."""
    ma, va, na, mb, vb, nb = (np.atleast_1d(np.asarray(v, dtype=float)) for v in (ma, va, na, mb, vb, nb))
    ok = (na >= 2) & (nb >= 2)
    a = np.where(ok, va / np.where(ok, na, 1.0), np.nan)
    b = np.where(ok, vb / np.where(ok, nb, 1.0), np.nan)
    se = np.sqrt(a + b)
    with np.errstate(divide="ignore", invalid="ignore"):
        df = (a + b) ** 2 / (a ** 2 / (na - 1) + b ** 2 / (nb - 1))
        t = (ma - mb) / se
    tc = stats.t.ppf(1 - ALPHA / 2, df)
    d = ma - mb
    p = 2 * stats.t.sf(np.abs(t), df)
    return d, d - tc * se, d + tc * se, np.where(ok, p, np.nan)


def bh(p):
    """Benjamini-Hochberg q-values (NaN p-values are ignored and stay NaN)."""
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


def fmt_pct(v, d=1):
    return f"{100 * v:.{d}f}%"


def fmt_or(v, lo, hi):
    return f"{v:.2f} [{lo:.2f}, {hi:.2f}]"


def spearman_rows(A: np.ndarray, B: np.ndarray) -> np.ndarray:
    """Spearman correlation row by row of two (draws x k) arrays (no ties expected)."""
    ra = np.argsort(np.argsort(A, axis=1, kind="mergesort"), axis=1, kind="mergesort").astype(float)
    rb = np.argsort(np.argsort(B, axis=1, kind="mergesort"), axis=1, kind="mergesort").astype(float)
    ra -= ra.mean(axis=1, keepdims=True)
    rb -= rb.mean(axis=1, keepdims=True)
    return (ra * rb).sum(axis=1) / np.sqrt((ra ** 2).sum(axis=1) * (rb ** 2).sum(axis=1))


# ============================================================================================================ inputs
def model_outcome(df: pd.DataFrame, name: str, prefix: str = "churn_intent__") -> np.ndarray:
    s = CONFIG["outcomes"][name]
    p = df[[f"{prefix}{c}" for c in s["classes"]]].to_numpy(np.float64).sum(axis=1)
    return (p > float(s["threshold"])).astype(np.float64)


def stars_cat(stars: pd.Series) -> np.ndarray:
    m = {s: k for k, v in CONFIG["drivers"]["stars_levels"].items() for s in v}
    out = stars.map(m)
    assert out.notna().all(), "a star rating outside the stars_levels map"
    return out.to_numpy(object)


def load_apps() -> pd.DataFrame:
    return pd.read_csv(REV / "apps.csv")[["app_key", "display_name", "type"]].rename(
        columns={"display_name": "app_name", "type": "app_type"}).sort_values("app_key").reset_index(drop=True)


def load_corpus(checks: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """COMMON_WINDOW rows with model labels (C) and the test_silver rows of the corpus predictions (Dts)."""
    cols = (["review_uid", "split", "friction", "churn_intent"] + [f"friction__{c}" for c in FRICTION]
            + [f"churn_intent__{c}" for c in CHURN])
    P = pd.read_parquet(PRED, columns=cols)
    assert len(P) == 142603 and P.review_uid.is_unique, "unexpected corpus prediction file"
    err = {}
    for h, cl in (("friction", FRICTION), ("churn_intent", CHURN)):
        arr = P[[f"{h}__{c}" for c in cl]].to_numpy(np.float64)
        err[h] = float(np.abs(arr.sum(axis=1) - 1).max())
        assert err[h] < 1e-4, f"{h}: probabilities do not sum to 1"
        assert (np.array(cl)[arr.argmax(axis=1)] == P[h].to_numpy()).all(), f"{h}: stored label is not the argmax"
    R = pd.read_parquet(REV / "reviews.parquet", columns=["review_uid", "app_key", "store", "review_date", "rating",
                                                          "lang_flag", "is_low_content"])
    D = P.merge(R, on="review_uid", how="left", validate="1:1")
    assert D.app_key.notna().all(), "prediction rows without a review"
    D["review_date"] = pd.to_datetime(D.review_date).dt.normalize().astype("datetime64[ns]")
    Dts = D[D.split == "test_silver"].copy()
    C = CW.filter_common(D).copy().sort_values("review_uid", kind="mergesort").reset_index(drop=True)
    del D
    C["week_start"] = week_key(C.review_date)
    for o in CONFIG["outcomes"]:
        C[o] = model_outcome(C, o)
    assert (C.quit <= C.exit_intent).all(), "a quit review must also count as exit intent"
    C["group"] = C.friction.map(GROUP_OF)
    C["group_credit_inv"] = C.friction.map(GROUP_OF_CREDIT_INV)
    C["stars"] = C.rating.astype(int)
    assert C.stars.between(1, 5).all()
    C["stars_cat"] = stars_cat(C.stars)
    C["is_silver_labelled"] = C.split.isin(["train_label_set", "val", "test_silver"])
    checks["corpus"] = dict(rows=int(len(P)), prob_sum_max_abs_err=err)
    checks["common_window"] = dict(
        rows=int(len(C)), apps=int(C.app_key.nunique()), first=str(C.review_date.min().date()),
        last=str(C.review_date.max().date()), quit=int(C.quit.sum()), exit_intent=int(C.exit_intent.sum()),
        problem_reviews=int((C.friction != "no_problem").sum()),
        silver_labelled_rows=int(C.is_silver_labelled.sum()),
        silver_labelled_quit=int(C.loc[C.is_silver_labelled, "quit"].sum()),
        silver_labelled_exit_intent=int(C.loc[C.is_silver_labelled, "exit_intent"].sum()))
    return C, Dts


def check_against_scorecard(C: pd.DataFrame, checks: dict):
    """The A8b scorecard counts (friction argmax per app, quit and exit intent) must equal this build's counts."""
    sc = pd.read_parquet(SCORECARD, columns=["app_key", "group", "measure", "n_reviews", "count"])
    fm = sc[sc.group == "friction_mix"].set_index(["app_key", "measure"])["count"].astype(int)
    mine = C.groupby(["app_key", "friction"]).size()
    mism = 0
    for (app, cls), v in fm.items():
        mv = int(mine.get((app, cls), 0)) if app != MARKET else int((C.friction == cls).sum())
        mism += int(mv != int(v))
    sm_ = sc[(sc.group == "summary") & sc.measure.isin(["quit", "exit_intent"])].set_index(["app_key", "measure"])["count"]
    for (app, meas), v in sm_.items():
        d = C if app == MARKET else C[C.app_key == app]
        mism += int(int(d[meas].sum()) != int(v))
    checks["a8b_scorecard_count_mismatches"] = mism
    assert mism == 0, "counts differ from mart_review_app_scorecard"


def temper(df: pd.DataFrame, head: str, classes: list[str], t: float) -> np.ndarray:
    """Temperature scaling applied to probabilities: softmax(log p / T) = softmax(logits / T)."""
    p = df[[f"{head}__{c}" for c in classes]].to_numpy(np.float64)
    lp = np.log(np.clip(p, 1e-300, None)) / float(t)
    lp -= lp.max(axis=1, keepdims=True)
    e = np.exp(lp)
    return e / e.sum(axis=1, keepdims=True)


def load_silver(Dts: pd.DataFrame, checks: dict) -> pd.DataFrame:
    """Silver labels of the 4,850 labelled reviews + A6 labels of the same rows made without each row's own label."""
    rows = []
    for f in sorted(SILVER_DIR.glob("*.jsonl")):
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    r = json.loads(line)
                    rows.append((r["review_uid"], r["friction"], r["churn_intent"]))    # notes are never read
    S = pd.DataFrame(rows, columns=["review_uid", "friction", "churn_intent"])
    assert len(S) == 4850 and S.review_uid.is_unique, "unexpected silver label set"
    assert set(S.friction) <= set(FRICTION) and set(S.churn_intent) <= set(CHURN), "unknown silver label"
    R = pd.read_parquet(REV / "reviews.parquet", columns=["review_uid", "app_key", "store", "review_date", "rating",
                                                          "lang_flag", "is_low_content"])
    SP = pd.read_parquet(SPLITS, columns=["review_uid", "split", "sel_reason"])
    S = S.merge(R, on="review_uid", how="left", validate="1:1").merge(SP, on="review_uid", how="left", validate="1:1")
    assert S.app_key.notna().all() and S.split.isin(["train_label_set", "val", "test_silver"]).all()
    S["review_date"] = pd.to_datetime(S.review_date).dt.normalize().astype("datetime64[ns]")
    S["week_start"] = week_key(S.review_date)
    for o, s in CONFIG["outcomes"].items():
        S[o] = S.churn_intent.isin(s["classes"]).astype(np.float64)
    S["group"] = S.friction.map(GROUP_OF)
    S["group_credit_inv"] = S.friction.map(GROUP_OF_CREDIT_INV)
    O = pd.concat([pd.read_parquet(f) for f in OOF_FILES], ignore_index=True)
    assert len(O) == 4600 and O.review_uid.is_unique, "unexpected out-of-fold file set"
    assert set(O.review_uid) == set(S.loc[S.split != "test_silver", "review_uid"]), "OOF rows != train+val silver rows"
    rep = O[["review_uid"]].assign(yf=np.array(FRICTION)[O["friction__y"].to_numpy()],
                                   yc=np.array(CHURN)[O["churn_intent__y"].to_numpy()]).merge(
        S[["review_uid", "friction", "churn_intent"]], on="review_uid", validate="1:1")
    assert (rep.yf == rep.friction).all() and (rep.yc == rep.churn_intent).all(), "OOF training labels != silver labels"
    T = json.loads(A6_CONFIG.read_text(encoding="utf-8"))["temperatures"]
    pf = temper(O, "friction", FRICTION, T["friction"])
    pc = temper(O, "churn_intent", CHURN, T["churn_intent"])
    M1 = pd.DataFrame({"review_uid": O.review_uid.to_numpy(), "m_friction": np.array(FRICTION)[pf.argmax(axis=1)],
                       **{f"m_p__{c}": pc[:, j] for j, c in enumerate(CHURN)}, "m_source": "out_of_fold_cv"})
    assert set(Dts.review_uid) == set(S.loc[S.split == "test_silver", "review_uid"]), "test_silver rows differ"
    M2 = pd.DataFrame({"review_uid": Dts.review_uid.to_numpy(), "m_friction": Dts.friction.to_numpy(),
                       **{f"m_p__{c}": Dts[f"churn_intent__{c}"].to_numpy(np.float64) for c in CHURN},
                       "m_source": "final_model_test_silver"})
    S = S.merge(pd.concat([M1, M2], ignore_index=True), on="review_uid", how="left", validate="1:1")
    assert S.m_friction.notna().all()
    for o in CONFIG["outcomes"]:
        S[f"m_{o}"] = model_outcome(S, o, prefix="m_p__")
    S["m_group"] = S.m_friction.map(GROUP_OF)
    S["m_group_credit_inv"] = S.m_friction.map(GROUP_OF_CREDIT_INV)
    S = S.sort_values("review_uid", kind="mergesort").reset_index(drop=True)
    raw_q = int((O["churn_intent__active_quit"].to_numpy(np.float64) > 0.75).sum())
    tp = int(((S.quit == 1) & (S.m_quit == 1)).sum())
    checks["silver"] = dict(
        rows=int(len(S)), by_split=S.split.value_counts().sort_index().to_dict(),
        by_sel_reason=S.sel_reason.fillna("eval_stratified").value_counts().sort_index().to_dict(),
        stores=S.store.value_counts().sort_index().to_dict(), quit=int(S.quit.sum()),
        exit_intent=int(S.exit_intent.sum()), problem_rows=int((S.friction != "no_problem").sum()),
        temperatures_applied_to_oof=dict(friction=T["friction"], churn_intent=T["churn_intent"]),
        oof_quit_rows_raw_probabilities=raw_q,
        oof_quit_rows_tempered=int((S.loc[S.m_source == "out_of_fold_cv", "m_quit"]).sum()),
        same_rows_friction_agreement=round(float((S.m_friction == S.friction).mean()), 4),
        same_rows_quit_model=int(S.m_quit.sum()), same_rows_quit_both=tp,
        same_rows_quit_precision_vs_silver=round(tp / max(int(S.m_quit.sum()), 1), 4),
        same_rows_quit_recall_vs_silver=round(tp / max(int(S.quit.sum()), 1), 4),
        in_common_window_play=int(len(CW.filter_common(S))))
    return S


# ===================================================================================================== logit fitting
def logit_newton(X: np.ndarray, y: np.ndarray):
    """Maximum-likelihood logit by Newton-Raphson with step halving. Returns (beta, mu, inverse Hessian,
    converged, iterations). Column 0 of X must be the constant."""
    cfg = CONFIG["drivers"]["newton"]
    beta = np.zeros(X.shape[1])
    ybar = min(max(float(y.mean()), 1e-6), 1 - 1e-6)
    beta[0] = np.log(ybar / (1 - ybar))

    def loglik(b):
        eta = X @ b
        return float(y @ eta - np.logaddexp(0.0, eta).sum())

    cur, conv, it = loglik(beta), False, 0
    for it in range(1, cfg["max_iter"] + 1):
        mu = expit(X @ beta)
        H = X.T @ (X * (mu * (1 - mu))[:, None])
        step = np.linalg.solve(H, X.T @ (y - mu))
        t = 1.0
        while True:
            nb = beta + t * step
            new = loglik(nb)
            if new >= cur - 1e-9 or t < 1e-8:
                break
            t *= 0.5
        delta = nb - beta
        beta, cur = nb, new
        if float(np.max(np.abs(delta))) < cfg["tol"]:
            conv = True
            break
    mu = expit(X @ beta)
    H = X.T @ (X * (mu * (1 - mu))[:, None])
    return beta, mu, np.linalg.inv(H), conv, it


def sandwich(X: np.ndarray, y: np.ndarray, mu: np.ndarray, bread: np.ndarray, groups: np.ndarray):
    """CR1 cluster-robust covariance: G/(G-1) * (N-1)/(N-K) * bread * meat * bread (statsmodels' correction)."""
    _, gi = np.unique(groups, return_inverse=True)
    G = int(gi.max()) + 1
    S = np.zeros((G, X.shape[1]))
    np.add.at(S, gi, X * (y - mu)[:, None])
    N, K = X.shape
    return G / (G - 1) * (N - 1) / (N - K) * bread @ (S.T @ S) @ bread, G


def fit_core(app, cat, y, levels, ref, extra=None, keys=None):
    """Logit of y on dummies of `cat` (levels; ref omitted) [+ dummies of extra = (array, levels)] with app fixed
    effects. Rows outside levels + ref are dropped, then apps without outcome variation (their fixed effect has no
    finite MLE). Returns None when a term has no events or no non-events."""
    keep = np.isin(cat, list(levels) + [ref])
    app, cat, y = app[keep], cat[keep], y[keep]
    ex = None if extra is None else extra[0][keep]
    kk = None if keys is None else keys[keep]
    ua, inv = np.unique(app, return_inverse=True)
    s = np.bincount(inv, weights=y, minlength=len(ua))
    n = np.bincount(inv, minlength=len(ua))
    good = (s > 0) & (s < n)
    dropped = [str(a) for a in ua[~good]]
    r = good[inv]
    app, cat, y = app[r], cat[r], y[r]
    ex = None if ex is None else ex[r]
    kk = None if kk is None else kk[r]
    terms = [(cat, lv) for lv in levels] + ([] if extra is None else [(ex, lv) for lv in extra[1]])
    names = list(levels) + ([] if extra is None else [f"stars[{lv}]" for lv in extra[1]])
    for arr, lv in terms + [(cat, ref)]:
        m = arr == lv
        e = float(y[m].sum())
        if not m.any() or e == 0 or e == float(m.sum()):
            return None
    ua = np.unique(app)
    if len(ua) < 2:
        return None
    X = np.column_stack([np.ones(len(y))] + [(app == a).astype(float) for a in ua[1:]]
                        + [(arr == lv).astype(float) for arr, lv in terms])
    b, mu, Vm, conv, it = logit_newton(X, y)
    if not conv:
        return None
    k0 = len(ua)
    return dict(beta=b[k0:], b_full=b, names=names, X=X, y=y, mu=mu, Vm=Vm, k0=k0, app=app, cat=cat, ex=ex,
                keys=kk, dropped=dropped, converged=conv, iterations=it)


def fit_model(spec: dict, d: pd.DataFrame, checks: dict) -> tuple[list[dict], dict]:
    """Full fit of one model spec: point estimates, CR1 by app x week (primary), CR1 by app, app jackknife (CV3),
    model-based SEs, leave-one-app-out range, descriptive rates per term. Returns (term rows, fit summary)."""
    levels, ref = spec["levels"], spec["ref"]
    app = d.app_key.to_numpy(object)
    cat = d[spec["cat"]].to_numpy(object)
    y = d[spec["y"]].to_numpy(np.float64)
    keys = (d.app_key + "|" + d.week_start.dt.strftime("%Y-%m-%d")).to_numpy(object)
    extra = None if not spec.get("extra") else (d[spec["extra"][0]].to_numpy(object), spec["extra"][1])
    f = fit_core(app, cat, y, levels, ref, extra, keys)
    assert f is not None, f"{spec['model_id']}: model not estimable"
    X, yy, mu, Vm, k0 = f["X"], f["y"], f["mu"], f["Vm"], f["k0"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        smr = sm.GLM(yy, X, family=sm.families.Binomial()).fit(tol=1e-12, maxiter=200)
        smc = sm.GLM(yy, X, family=sm.families.Binomial()).fit(
            tol=1e-12, maxiter=200, cov_type="cluster", cov_kwds={"groups": pd.factorize(f["keys"], sort=True)[0]})
    V_aw, G_aw = sandwich(X, yy, mu, Vm, f["keys"])
    V_app, G_app = sandwich(X, yy, mu, Vm, f["app"])
    diff_b = float(np.max(np.abs(smr.params - f["b_full"])))
    diff_se = float(np.max(np.abs(np.sqrt(np.diag(V_aw)) / smc.bse - 1)))
    assert diff_b < 1e-6 and diff_se < 1e-6, f"{spec['model_id']}: Newton fit / sandwich differ from statsmodels"
    apps = np.unique(f["app"])
    jk = []
    for a in apps:
        m = f["app"] != a
        r = fit_core(f["app"][m], f["cat"][m], yy[m], levels, ref,
                     None if extra is None else (f["ex"][m], extra[1]))
        jk.append(None if r is None else r["beta"])
    jk_ok = all(v is not None for v in jk)
    b = f["beta"]
    nt = len(b)
    G = len(apps)
    if jk_ok:
        J = np.vstack(jk)
        V_jk = (G - 1) / G * (J - b).T @ (J - b)
    else:
        J, V_jk = np.full((G, nt), np.nan), np.full((nt, nt), np.nan)
    tcrit = float(stats.t.ppf(1 - ALPHA / 2, G - 1))
    sl = slice(k0, k0 + nt)
    se_p = np.sqrt(np.diag(V_aw)[sl])
    se_app = np.sqrt(np.diag(V_app)[sl])
    se_mb = np.sqrt(np.diag(Vm)[sl])
    se_jk = np.sqrt(np.diag(V_jk))
    p_p = 2 * stats.norm.sf(np.abs(b / se_p))
    p_jk = 2 * stats.t.sf(np.abs(b / se_jk), G - 1)
    rows = []
    n_cls_terms = len(levels)
    q = np.full(nt, np.nan)
    q[:n_cls_terms] = bh(p_p[:n_cls_terms])
    term_arrays = [(f["cat"], lv, spec["term_type"]) for lv in levels] + \
        ([] if extra is None else [(f["ex"], lv, "stars") for lv in extra[1]])
    for j, (arr, lv, ttype) in enumerate(term_arrays):
        m = arr == lv
        n_t, e_t = int(m.sum()), float(yy[m].sum())
        lo_r, hi_r = ci_prop(e_t, n_t)
        sig = bool(q[j] < CONFIG["fdr_q"]) if j < n_cls_terms else bool(p_p[j] < ALPHA)
        ci = (np.exp(b[j] - ZCRIT * se_p[j]), np.exp(b[j] + ZCRIT * se_p[j]))
        ci_jk = (np.exp(b[j] - tcrit * se_jk[j]), np.exp(b[j] + tcrit * se_jk[j]))
        ci_app = (np.exp(b[j] - tcrit * se_app[j]), np.exp(b[j] + tcrit * se_app[j]))
        ci_mb = (np.exp(b[j] - ZCRIT * se_mb[j]), np.exp(b[j] + ZCRIT * se_mb[j]))
        sides = [1.0 if c[0] > 1 else (-1.0 if c[1] < 1 else 0.0)
                 for c in ((ci, ci_jk, ci_mb) if jk_ok else (ci, ci_mb))]
        rows.append(dict(
            term=(lv if ttype != "stars" else f"stars_{lv}"), term_type=ttype, is_reference=False,
            n_in_term=n_t, events_in_term=int(e_t), rate_in_term=float(rate(e_t, n_t)), rate_in_term_ci_lo=float(lo_r[0]),
            rate_in_term_ci_hi=float(hi_r[0]), log_odds_ratio=float(b[j]), se_log_or=float(se_p[j]),
            odds_ratio=float(np.exp(b[j])), ci_lo=float(ci[0]), ci_hi=float(ci[1]), p_value=float(p_p[j]),
            q_value=float(q[j]), significant=sig,
            direction=("higher_than_reference" if sig and b[j] > 0 else "lower_than_reference" if sig else
                       "no_significant_difference"),
            ci_lo_jackknife_app=float(ci_jk[0]), ci_hi_jackknife_app=float(ci_jk[1]), p_jackknife_app=float(p_jk[j]),
            ci_lo_cluster_app=float(ci_app[0]), ci_hi_cluster_app=float(ci_app[1]),
            ci_lo_model_based=float(ci_mb[0]), ci_hi_model_based=float(ci_mb[1]),
            or_loao_min=float(np.exp(np.nanmin(J[:, j]))) if jk_ok else np.nan,
            or_loao_max=float(np.exp(np.nanmax(J[:, j]))) if jk_ok else np.nan,
            same_conclusion_all_ci_methods=bool(len(set(sides)) == 1),
            meets_min_events=bool(e_t >= CONFIG["drivers"]["min_events_term"])))
    m0 = f["cat"] == ref
    n0, e0 = int(m0.sum()), float(yy[m0].sum())
    lo0, hi0 = ci_prop(e0, n0)
    rows.append(dict(term=ref, term_type=spec["term_type"], is_reference=True, n_in_term=n0, events_in_term=int(e0),
                     rate_in_term=float(rate(e0, n0)), rate_in_term_ci_lo=float(lo0[0]), rate_in_term_ci_hi=float(hi0[0]),
                     odds_ratio=1.0, significant=False, direction="reference",
                     meets_min_events=bool(e0 >= CONFIG["drivers"]["min_events_term"])))
    if extra is not None:
        ms = f["ex"] == CONFIG["drivers"]["stars_reference"]
        ns_, es_ = int(ms.sum()), float(yy[ms].sum())
        los, his = ci_prop(es_, ns_)
        rows.append(dict(term=f"stars_{CONFIG['drivers']['stars_reference']}", term_type="stars", is_reference=True,
                         n_in_term=ns_, events_in_term=int(es_), rate_in_term=float(rate(es_, ns_)),
                         rate_in_term_ci_lo=float(los[0]), rate_in_term_ci_hi=float(his[0]), odds_ratio=1.0,
                         significant=False, direction="reference", meets_min_events=bool(es_ >= 10)))
    meta = dict(n_reviews=int(len(yy)), n_events=int(yy.sum()), n_apps=int(G), apps_dropped_no_variation=
                "; ".join(f["dropped"]), n_clusters_primary=int(G_aw), n_clusters_app=int(G_app), converged=True,
                jackknife_ok=bool(jk_ok))
    for r in rows:
        r.update(meta)
    summ = dict(levels=list(levels), beta=b[:n_cls_terms].copy(), V=V_aw[sl, sl][:n_cls_terms, :n_cls_terms].copy(),
                se=se_p[:n_cls_terms].copy(), p=p_p[:n_cls_terms].copy(), n=int(len(yy)), events=int(yy.sum()),
                ci_lo=np.exp(b[:n_cls_terms] - ZCRIT * se_p[:n_cls_terms]),
                ci_hi=np.exp(b[:n_cls_terms] + ZCRIT * se_p[:n_cls_terms]))
    checks.setdefault("driver_fits", {})[spec["model_id"]] = dict(
        n=meta["n_reviews"], events=meta["n_events"], apps=meta["n_apps"], dropped=meta["apps_dropped_no_variation"],
        iterations=f["iterations"], clusters_app_week=int(G_aw), statsmodels_max_abs_param_diff=diff_b,
        statsmodels_cluster_se_max_rel_diff=diff_se, jackknife_ok=bool(jk_ok))
    return rows, summ


# ================================================================================== 1. voluntary / involuntary mix
def build_mix(C: pd.DataFrame, apps: pd.DataFrame, checks: dict) -> pd.DataFrame:
    meta = apps.set_index("app_key")
    C = C.assign(app_type=C.app_key.map(meta.app_type))
    units = [("app", a, C[C.app_key == a]) for a in apps.app_key] + \
        [("app_type", t, C[C.app_type == t]) for t in sorted(C.app_type.unique())] + [("market_pooled", MARKET, C)]
    rows = []
    for scope, key, d in units:
        n = len(d)
        npb = int((d.group != "no_problem").sum())
        tot = {o: float(d[o].sum()) for o in CONFIG["outcomes"]}
        for g in GROUPS4:
            m = (d.group == g).to_numpy()
            mc = (d.group_credit_inv == g).to_numpy()
            r = dict(scope=scope, app_key=key, group=g, n_reviews=n, group_count=int(m.sum()), n_problem_reviews=npb,
                     group_count_credit_as_involuntary=int(mc.sum()))
            for o in CONFIG["outcomes"]:
                r[f"n_{o}_reviews"] = int(tot[o])
                r[f"group_{o}_count"] = int(d.loc[m, o].sum())
            rows.append(r)
    M = pd.DataFrame(rows)
    x, n, npb = M.group_count.to_numpy(float), M.n_reviews.to_numpy(float), M.n_problem_reviews.to_numpy(float)
    isprob = (M.group != "no_problem").to_numpy()
    lo, hi = ci_prop(x, n)
    M["share_of_reviews"], M["share_of_reviews_ci_lo"], M["share_of_reviews_ci_hi"] = rate(x, n), lo, hi
    lo, hi = ci_prop(x, npb)
    M["share_of_problems"] = np.where(isprob, rate(x, npb), np.nan)
    M["share_of_problems_ci_lo"], M["share_of_problems_ci_hi"] = np.where(isprob, lo, np.nan), np.where(isprob, hi, np.nan)
    xc = M.group_count_credit_as_involuntary.to_numpy(float)
    lo, hi = ci_prop(xc, npb)
    M["share_of_problems_credit_as_involuntary"] = np.where(isprob, rate(xc, npb), np.nan)
    M["share_of_problems_credit_as_involuntary_ci_lo"] = np.where(isprob, lo, np.nan)
    M["share_of_problems_credit_as_involuntary_ci_hi"] = np.where(isprob, hi, np.nan)
    for o, short in (("quit", "quits"), ("exit_intent", "exits")):
        xo, no = M[f"group_{o}_count"].to_numpy(float), M[f"n_{o}_reviews"].to_numpy(float)
        lo, hi = ci_prop(xo, x)
        M[f"{o}_rate_in_group"], M[f"{o}_rate_in_group_ci_lo"], M[f"{o}_rate_in_group_ci_hi"] = rate(xo, x), lo, hi
        lo, hi = ci_prop(xo, no)
        M[f"share_of_{short}"], M[f"share_of_{short}_ci_lo"], M[f"share_of_{short}_ci_hi"] = rate(xo, no), lo, hi
        M[f"meets_min_cell_{short}"] = no >= CONFIG["min_cell_n"]
    # app vs the other 17 apps pooled (share of problem reviews); other rows get dummy values and are masked
    mk = M[M.scope == "market_pooled"].set_index("group")
    A = (M.scope == "app").to_numpy() & isprob
    rx = M.group.map(mk.group_count).to_numpy(float) - x
    rn = M.group.map(mk.n_problem_reviews).to_numpy(float) - npb
    xa_, na_, xb_, nb_ = (np.where(A, v, 1.0) for v in (x, npb, rx, rn))
    d_, dlo, dhi = newcombe(xa_, na_, xb_, nb_)
    p_ = two_prop_p(xa_, na_, xb_, nb_)
    M["diff_vs_rest_pts"] = np.where(A, 100 * d_, np.nan)
    M["diff_vs_rest_ci_lo"], M["diff_vs_rest_ci_hi"] = np.where(A, 100 * dlo, np.nan), np.where(A, 100 * dhi, np.nan)
    M["p_vs_rest"] = np.where(A, p_, np.nan)
    M["q_vs_rest"] = bh(M.p_vs_rest.to_numpy())
    M["above_market_sig"] = (M.q_vs_rest < CONFIG["fdr_q"]) & (M.diff_vs_rest_pts > 0)
    M["below_market_sig"] = (M.q_vs_rest < CONFIG["fdr_q"]) & (M.diff_vs_rest_pts < 0)
    M["rank_among_apps"] = pd.array([pd.NA] * len(M), dtype="Int64")
    for g, gg in M[A].groupby("group", sort=True):
        o = gg.sort_values(["share_of_problems", "app_key"], ascending=[False, True], kind="mergesort")
        M.loc[o.index, "rank_among_apps"] = np.arange(1, len(o) + 1)
    M["meets_min_cell"] = M.n_reviews >= CONFIG["min_cell_n"]
    M["meets_min_cell_problems"] = M.n_problem_reviews >= CONFIG["min_cell_n"]
    M["n_apps"] = np.where(M.scope == "app", 1, np.where(M.scope == "market_pooled", len(apps),
                                                          M.app_key.map(apps.groupby("app_type").size()))).astype(int)
    # market_app_mean: unweighted mean of the 18 app values (mix columns only)
    am = []
    Ap = M[M.scope == "app"]
    for g in GROUPS4:
        gg = Ap[Ap.group == g]
        r = dict(scope="market_app_mean", app_key=MARKET, group=g, n_reviews=int(gg.n_reviews.sum()),
                 n_problem_reviews=int(gg.n_problem_reviews.sum()), n_apps=int(len(gg)))
        for col, ncol in (("share_of_reviews", "n_reviews"), ("share_of_problems", "n_problem_reviews"),
                          ("share_of_problems_credit_as_involuntary", "n_problem_reviews")):
            p = gg[col].to_numpy(float)
            if np.isnan(p).all():
                continue
            v = (p * (1 - p) / gg[ncol].to_numpy(float)).sum() / len(p) ** 2
            est = float(p.mean())
            r[col], r[col + "_ci_lo"], r[col + "_ci_hi"] = est, max(0.0, est - ZCRIT * np.sqrt(v)), \
                min(1.0, est + ZCRIT * np.sqrt(v))
        am.append(r)
    M = pd.concat([M, pd.DataFrame(am)], ignore_index=True)
    M["app_name"] = M.app_key.map(meta.app_name).fillna(M.app_key.map(TYPE_LABEL)).fillna("All 18 apps")
    M["app_type"] = np.where(M.scope == "app", M.app_key.map(meta.app_type),
                             np.where(M.scope == "app_type", M.app_key, "all"))
    M["group_label"] = M.group.map(GROUP_LABEL)
    M["group_classes"] = M.group.map(lambda g: "; ".join(CONFIG["groups"][g]))
    M["ibm_churn_type"] = M.group.map(IBM_TYPE)
    for c in ("meets_min_cell", "meets_min_cell_problems", "meets_min_cell_quits", "meets_min_cell_exits",
              "above_market_sig", "below_market_sig"):
        M[c] = M[c].astype("boolean")
    M.loc[M.scope == "market_app_mean", ["meets_min_cell", "meets_min_cell_problems"]] = True
    for c in ("group_count", "group_count_credit_as_involuntary", "n_quit_reviews", "group_quit_count",
              "n_exit_intent_reviews", "group_exit_intent_count"):
        M[c] = M[c].astype("Int64")
    M["review_window"] = REVIEW_WINDOW
    M["aggregation"] = "argmax share of the friction head (Wilson CIs); exit outcomes: " + "; ".join(
        f"{o} = {OUTCOME_LABEL[o]}" for o in CONFIG["outcomes"])
    M["config_id"] = CONFIG["config_id"]
    M["definition"] = (
        "One row per scope x friction group, COMMON_WINDOW. Groups apply IBM's churn types to the friction a review "
        "names (argmax of the A6 friction head): involuntary = " + " + ".join(INVOLUNTARY) + " (technical or payment "
        "problems beyond the customer's control); voluntary = " + " + ".join(VOLUNTARY) + " (price, service "
        "experience, the offer or a feature preference); other_problem and no_problem are kept apart. "
        "share_of_reviews = group_count / n_reviews; share_of_problems = group_count / n_problem_reviews (reviews "
        "naming any problem; null for no_problem); *_credit_as_involuntary = the same with credit_decision_limit "
        "moved to involuntary (sensitivity). quit = rage-quit index P(active_quit) > 0.75 (primary); exit_intent = "
        "P(active_quit) + P(considering_switch) > 0.75 (secondary). *_rate_in_group = outcome count / group_count; "
        "share_of_quits / share_of_exits = the group's part of the unit's quit / exit-intent reviews (read only when "
        "meets_min_cell_quits / _exits: n >= 20). Wilson 95% CIs. Scopes: app (18), app_type (apps of one type "
        "pooled), market_pooled (all 18 apps pooled, i.e. review-weighted), market_app_mean (unweighted mean of the 18 "
        "app values with a normal-approximation CI; mix columns only). diff_vs_rest_pts = the app's share_of_problems "
        "minus the other 17 apps pooled (Newcombe CI, z test; q_vs_rest = BH over app x {involuntary, voluntary, "
        "other_problem}). rank_among_apps: 1 = the app with the highest share_of_problems in that group.")
    M["caveat"] = " ".join([CAV["ibm"], CAV["model"], CAV["cells"], CAV["window"]])
    cols = ["scope", "app_key", "app_name", "app_type", "n_apps", "group", "group_label", "group_classes",
            "ibm_churn_type", "n_reviews", "group_count", "share_of_reviews", "share_of_reviews_ci_lo",
            "share_of_reviews_ci_hi", "n_problem_reviews", "share_of_problems", "share_of_problems_ci_lo",
            "share_of_problems_ci_hi", "group_count_credit_as_involuntary", "share_of_problems_credit_as_involuntary",
            "share_of_problems_credit_as_involuntary_ci_lo", "share_of_problems_credit_as_involuntary_ci_hi",
            "n_quit_reviews", "group_quit_count", "quit_rate_in_group", "quit_rate_in_group_ci_lo",
            "quit_rate_in_group_ci_hi", "share_of_quits", "share_of_quits_ci_lo", "share_of_quits_ci_hi",
            "n_exit_intent_reviews", "group_exit_intent_count", "exit_intent_rate_in_group",
            "exit_intent_rate_in_group_ci_lo", "exit_intent_rate_in_group_ci_hi", "share_of_exits",
            "share_of_exits_ci_lo", "share_of_exits_ci_hi", "diff_vs_rest_pts", "diff_vs_rest_ci_lo",
            "diff_vs_rest_ci_hi", "p_vs_rest", "q_vs_rest", "above_market_sig", "below_market_sig", "rank_among_apps",
            "meets_min_cell", "meets_min_cell_problems", "meets_min_cell_quits", "meets_min_cell_exits",
            "review_window", "aggregation", "config_id", "definition", "caveat"]
    order = {"app": 0, "app_type": 1, "market_pooled": 2, "market_app_mean": 3}
    M = M[cols].assign(_s=M.scope.map(order), _g=M.group.map({g: i for i, g in enumerate(GROUPS4)}))
    M = M.sort_values(["_s", "app_key", "_g"], kind="mergesort").drop(columns=["_s", "_g"]).reset_index(drop=True)
    s = M[M.scope.isin(["app", "app_type", "market_pooled"])].groupby(["scope", "app_key"]).share_of_reviews.sum()
    assert np.allclose(s, 1.0, atol=1e-12), "group shares do not add to 1"
    s = M[M.scope.isin(["app", "market_pooled"]) & (M.group != "no_problem")].groupby(["scope", "app_key"]).share_of_problems.sum()
    assert np.allclose(s, 1.0, atol=1e-12), "problem shares do not add to 1"
    mk = M[M.scope == "market_pooled"].set_index("group")
    checks["mix"] = dict(rows=int(len(M)), market_share_of_problems={
        g: round(float(mk.loc[g, "share_of_problems"]), 4) for g in GROUPS4[:3]},
        market_share_of_quits={g: round(float(mk.loc[g, "share_of_quits"]), 4) for g in GROUPS4},
        apps_involuntary_largest_problem_group=int(sum(
            1 for a, gg in M[(M.scope == "app") & (M.group != "no_problem")].groupby("app_key")
            if gg.sort_values("share_of_problems", ascending=False, kind="mergesort").group.iloc[0] == "involuntary")))
    return M


# ================================================================================================ 2. driver models
def driver_specs() -> list[dict]:
    ref, gref = CONFIG["drivers"]["reference_class"], CONFIG["drivers"]["group_reference"]
    glev = [g for g in GROUPS4[:3] if g != gref]
    stars = ("stars_cat", [k for k in CONFIG["drivers"]["stars_levels"] if k != CONFIG["drivers"]["stars_reference"]])
    pop = "A6 model labels (corpus predictions)"
    sil = "silver labels (Claude Opus, RUBRIC v1.3)"
    srm = ("A6 model labels made without each row's own label (5-fold out-of-fold for train+val with the final "
           "temperatures; final model for test_silver)")
    S = []
    for o in CONFIG["outcomes"]:
        sec = o != "quit"
        S += [
            dict(model_id=f"main_{o}", role="secondary_outcome" if sec else "primary", data="pop", y=o, cat="friction",
                 levels=CLASSES7, ref=ref, term_type="friction_class", label_source=pop,
                 sample="COMMON_WINDOW problem reviews", label="Exit intent by friction class, app fixed effects"),
            dict(model_id=f"stars_{o}", role="sensitivity_stars", data="pop", y=o, cat="friction", levels=CLASSES7,
                 ref=ref, term_type="friction_class", extra=stars, label_source=pop,
                 sample="COMMON_WINDOW problem reviews",
                 label="Adds stars (2, 3, 4-5 vs 1): stars mediate friction -> exit, so a sensitivity only"),
            dict(model_id=f"unlabelled_{o}", role="sensitivity_unlabelled_rows", data="pop_unlab", y=o,
                 cat="friction", levels=CLASSES7, ref=ref, term_type="friction_class", label_source=pop,
                 sample="COMMON_WINDOW problem reviews without the silver-labelled rows",
                 label="Drops the window rows that carry silver labels (their predictions are near-silver)"),
            dict(model_id=f"group_{o}", role="group", data="pop", y=o, cat="group", levels=glev, ref=gref,
                 term_type="friction_group", label_source=pop, sample="COMMON_WINDOW problem reviews",
                 label="Exit intent by friction group (reference involuntary), app fixed effects"),
            dict(model_id=f"group_credit_inv_{o}", role="group_credit_sensitivity", data="pop", y=o,
                 cat="group_credit_inv", levels=glev, ref=gref, term_type="friction_group", label_source=pop,
                 sample="COMMON_WINDOW problem reviews",
                 label="As group_*, with credit_decision_limit counted as involuntary"),
            dict(model_id=f"silver_{o}", role="robustness_silver", data="silver", y=o, cat="friction",
                 levels=CLASSES7, ref=ref, term_type="friction_class", label_source=sil,
                 sample="4,850 silver-labelled reviews (all dates, Play and Apple), problem rows",
                 label="Same model on silver labels"),
            dict(model_id=f"silver_group_{o}", role="robustness_silver", data="silver", y=o, cat="group", levels=glev,
                 ref=gref, term_type="friction_group", label_source=sil,
                 sample="4,850 silver-labelled reviews, problem rows", label="Group model on silver labels"),
            dict(model_id=f"silver_group_credit_inv_{o}", role="robustness_silver", data="silver", y=o,
                 cat="group_credit_inv", levels=glev, ref=gref, term_type="friction_group", label_source=sil,
                 sample="4,850 silver-labelled reviews, problem rows",
                 label="Group model on silver labels, credit_decision_limit counted as involuntary"),
            dict(model_id=f"same_rows_model_{o}", role="robustness_same_rows_model", data="silver", y=f"m_{o}",
                 cat="m_friction", levels=CLASSES7, ref=ref, term_type="friction_class", label_source=srm,
                 sample="the 4,850 silver-labelled reviews, rows with a model problem class",
                 label="Same model on model labels of the silver rows (isolates the label source)"),
            dict(model_id=f"same_rows_model_group_{o}", role="robustness_same_rows_model", data="silver", y=f"m_{o}",
                 cat="m_group", levels=glev, ref=gref, term_type="friction_group", label_source=srm,
                 sample="the 4,850 silver-labelled reviews, rows with a model problem class",
                 label="Group model on model labels of the silver rows"),
            dict(model_id=f"silver_cw_{o}", role="sensitivity_silver_subset", data="silver_cw", y=o, cat="friction",
                 levels=CLASSES7, ref=ref, term_type="friction_class", label_source=sil,
                 sample="silver-labelled reviews inside COMMON_WINDOW (Play, Arabic, usable), problem rows",
                 label="Silver labels, main window and store only"),
            dict(model_id=f"silver_nokw_{o}", role="sensitivity_silver_subset", data="silver_nokw", y=o,
                 cat="friction", levels=CLASSES7, ref=ref, term_type="friction_class", label_source=sil,
                 sample="silver-labelled reviews not picked by the quit keyword heuristic, problem rows",
                 label="Silver labels without the stratum selected on an outcome keyword"),
        ]
    return S


def build_drivers(C: pd.DataFrame, S: pd.DataFrame, checks: dict) -> tuple[pd.DataFrame, dict]:
    data = {"pop": C, "pop_unlab": C[~C.is_silver_labelled], "silver": S, "silver_cw": CW.filter_common(S),
            "silver_nokw": S[S.sel_reason != CONFIG["robustness"]["quit_keyword_stratum"]]}
    rows, fits = [], {}
    for spec in driver_specs():
        tr, summ = fit_model(spec, data[spec["data"]], checks)
        for r in tr:
            r.update(model_id=spec["model_id"], model_role=spec["role"], model_label=spec["label"],
                     outcome=spec["y"].removeprefix("m_"), label_source=spec["label_source"], sample=spec["sample"],
                     reference=spec["ref"])
        rows += tr
        fits[spec["model_id"]] = summ
    T = pd.DataFrame(rows)
    T["outcome_rule"] = np.where(T.label_source.str.startswith("silver"), T.outcome.map(SILVER_OUTCOME_LABEL),
                                 T.outcome.map(OUTCOME_LABEL))
    T["term_label"] = [CLASS_LABEL.get(t, GROUP_LABEL.get(t, t.replace("stars_", "stars ").replace("-", " to ")))
                       for t in T.term]
    T["term_group"] = T.term.map(GROUP_OF).where(T.term_type == "friction_class")
    for c in ("significant", "is_reference", "meets_min_events", "converged", "jackknife_ok",
              "same_conclusion_all_ci_methods"):
        T[c] = T[c].astype("boolean")
    T["review_window"] = np.where(T.model_id.str.match(r"^(silver|same_rows)") & ~T.model_id.str.match(r"^silver_cw"),
                                  "silver-labelled reviews (all dates, Play and Apple)", REVIEW_WINDOW)
    T["aggregation"] = "logistic regression (app fixed effects); outcome: see outcome_rule"
    T["config_id"] = CONFIG["config_id"]
    conc = CHECKS_TEXT["credit_concentration"]
    T["definition"] = (
        "One row per model x term. Logistic regression of the exit outcome on friction-class dummies (reference "
        "other_problem, an unspecified complaint) or friction-group dummies (reference involuntary), with app fixed "
        f"effects, on problem reviews only (no_problem holds {CHECKS_TEXT['no_problem_quits']} window quits, so it has "
        "no estimable odds ratio; its rate is in mart_churn_friction_mix). odds_ratio = exp(coefficient): the odds that a review states "
        "exit intent when its main problem is the term, relative to the reference, within the same app. Primary CI "
        "and p: cluster-robust (CR1) by app x Sun-Sat week (n_clusters_primary), so reviews of one app in one week "
        "(an outage, a fee change) may be correlated; z critical values. q_value = Benjamini-Hochberg over the "
        "model's class or group terms; significant = q < 0.05 (stars terms: p < 0.05). Sensitivity CIs: app "
        "jackknife (leave one app out, CV3, t with n_apps - 1 df), CR1 by app (t, n_apps - 1 df) and model-based. "
        f"Clustering by app is NOT the primary: with 18 apps and app fixed effects it understates the uncertainty of "
        f"classes that sit in few apps ({conc}). or_loao_min / or_loao_max = range of the odds ratio when one app is "
        "left out. same_conclusion_all_ci_methods = the primary, app-jackknife and model-based CIs agree on the side "
        "of 1. rate_in_term = crude outcome rate of the term (Wilson CI; app mix not adjusted). meets_min_events = at "
        f"least {CONFIG['drivers']['min_events_term']} events in the term. Apps with no event (or all events) in a "
        "model's sample are dropped from that model (apps_dropped_no_variation). Models: main_* (primary: main_quit), "
        "stars_* (adds star dummies 2, 3, 4-5 vs 1; stars mediate friction -> exit, so this is a sensitivity), "
        "unlabelled_* (without the window rows that carry silver labels), group_* (voluntary and other_problem vs "
        "involuntary), group_credit_inv_* (credit_decision_limit counted as involuntary), silver_* (the 4,850 silver "
        "labels), same_rows_model_* (A6 labels of the same 4,850 rows made without each row's own label), "
        "silver_cw_* (silver rows in COMMON_WINDOW on Play), silver_nokw_* (silver rows not picked by the quit "
        "keyword).")
    T["caveat"] = " ".join([CAV["assoc"], CAV["model"], CAV["measurement"], CAV["silver"], CAV["window"]])
    cols = ["model_id", "model_role", "model_label", "outcome", "outcome_rule", "label_source", "sample",
            "n_reviews", "n_events", "n_apps", "apps_dropped_no_variation", "reference", "term", "term_type",
            "term_label", "term_group", "is_reference", "n_in_term", "events_in_term", "rate_in_term",
            "rate_in_term_ci_lo", "rate_in_term_ci_hi", "odds_ratio", "ci_lo", "ci_hi", "log_odds_ratio", "se_log_or",
            "p_value", "q_value", "significant", "direction", "n_clusters_primary", "ci_lo_jackknife_app",
            "ci_hi_jackknife_app", "p_jackknife_app", "ci_lo_cluster_app", "ci_hi_cluster_app", "n_clusters_app",
            "ci_lo_model_based", "ci_hi_model_based", "or_loao_min", "or_loao_max", "same_conclusion_all_ci_methods",
            "meets_min_events", "converged", "jackknife_ok", "review_window", "aggregation", "config_id", "definition",
            "caveat"]
    mid = {s["model_id"]: i for i, s in enumerate(driver_specs())}
    tord = {t: i for i, t in enumerate(PROBLEMS + GROUPS4[:3])}
    T = T[cols].assign(_m=T.model_id.map(mid), _r=T.is_reference.astype(int),
                       _t=T.term.map(tord).fillna(99), _s=T.term.str.replace("stars_", ""))
    T = T.sort_values(["_m", "_r", "_t", "_s"], kind="mergesort").drop(columns=["_m", "_r", "_t", "_s"]).reset_index(drop=True)
    return T, fits


# ===================================================================================== 3. robustness of the drivers
def paired_bootstrap(S: pd.DataFrame, checks: dict) -> dict:
    """Rows resampled within app; on each draw the silver-label fit and the same-rows model-label fit (class and
    group models). Returns {outcome: {"cls_s", "cls_m", "grp_s", "grp_m"}: arrays (draws x terms)}."""
    pb = CONFIG["robustness"]["paired_bootstrap"]
    ref, gref = CONFIG["drivers"]["reference_class"], CONFIG["drivers"]["group_reference"]
    glev = [g for g in GROUPS4[:3] if g != gref]
    app = S.app_key.to_numpy(object)
    arrs = {k: S[k].to_numpy(object) for k in ("friction", "m_friction", "group", "m_group")}
    idx_by_app = [np.flatnonzero(app == a) for a in np.unique(app)]
    out, fails = {}, {}
    for o in CONFIG["outcomes"]:
        ys, ym = S[o].to_numpy(np.float64), S[f"m_{o}"].to_numpy(np.float64)
        rng = np.random.default_rng(stable_seed(f"paired|{o}", pb["seed"]))
        res = {k: [] for k in ("cls_s", "cls_m", "grp_s", "grp_m")}
        nf = 0
        for _ in range(pb["n"]):
            idx = np.concatenate([ix[rng.integers(0, len(ix), len(ix))] for ix in idx_by_app])
            fits = (fit_core(app[idx], arrs["friction"][idx], ys[idx], CLASSES7, ref),
                    fit_core(app[idx], arrs["m_friction"][idx], ym[idx], CLASSES7, ref),
                    fit_core(app[idx], arrs["group"][idx], ys[idx], glev, gref),
                    fit_core(app[idx], arrs["m_group"][idx], ym[idx], glev, gref))
            if any(f_ is None for f_ in fits):
                nf += 1
                continue
            for k, f_ in zip(("cls_s", "cls_m", "grp_s", "grp_m"), fits):
                res[k].append(f_["beta"])
        out[o] = {k: np.vstack(v) for k, v in res.items()}
        fails[o] = nf
    checks["paired_bootstrap"] = dict(draws=pb["n"], failed_draws=fails, seed=pb["seed"])
    return out


def compare(cid: str, label: str, outcome: str, fa: dict, fb: dict, design: str, draws: dict | None,
            ga: dict | None, gb: dict | None, gdraws: tuple | None) -> list[dict]:
    """Agreement of two fits of the class model (and of the group model when given). a = the reference fit."""
    k = len(fa["levels"])
    ba, bb = fa["beta"], fb["beta"]
    rows = []
    if design == "paired":
        D = draws[1] - draws[0]                       # model minus silver, draws x terms
        lo_d, hi_d = np.quantile(D, [ALPHA / 2, 1 - ALPHA / 2], axis=0)
        p_d = np.minimum(1.0, 2 * np.minimum((D <= 0).mean(axis=0), (D >= 0).mean(axis=0)))
        ci_method = f"paired bootstrap, rows resampled within app ({D.shape[0]} valid draws)"
    elif design == "independent":
        se_d = np.sqrt(fa["se"] ** 2 + fb["se"] ** 2)
        dd = bb - ba
        lo_d, hi_d = dd - ZCRIT * se_d, dd + ZCRIT * se_d
        p_d = 2 * stats.norm.sf(np.abs(dd / se_d))
        ci_method = "z on the difference of log odds ratios, primary SEs, samples treated as independent"
    else:
        lo_d = hi_d = p_d = np.full(k, np.nan)
        ci_method = "not tested (nested samples: the second fit is a subset of the first)"
    ca = ba - np.r_[ba, 0.0].mean()
    cb = bb - np.r_[bb, 0.0].mean()
    for j, lv in enumerate(fa["levels"]):
        sa, sb = np.sign(ba[j]), np.sign(bb[j])
        rows.append(dict(
            comparison=cid, comparison_label=label, outcome=outcome, row_type="term", term=lv,
            term_label=CLASS_LABEL[lv], value_type="odds_ratio_vs_other_problem", value_a=float(np.exp(ba[j])),
            value_a_ci_lo=float(fa["ci_lo"][j]), value_a_ci_hi=float(fa["ci_hi"][j]), value_b=float(np.exp(bb[j])),
            value_b_ci_lo=float(fb["ci_lo"][j]), value_b_ci_hi=float(fb["ci_hi"][j]), n_a=fa["n"], events_a=fa["events"],
            n_b=fb["n"], events_b=fb["events"], contrast_type="ratio b / a", contrast=float(np.exp(bb[j] - ba[j])),
            contrast_ci_lo=float(np.exp(lo_d[j])), contrast_ci_hi=float(np.exp(hi_d[j])), contrast_p=float(p_d[j]),
            contrast_ci_method=ci_method, same_direction=bool(sa == sb),
            significant_a=bool(fa["p"][j] < ALPHA), significant_b=bool(fb["p"][j] < ALPHA),
            both_significant_same_direction=bool(fa["p"][j] < ALPHA and fb["p"][j] < ALPHA and sa == sb),
            same_direction_vs_average=bool(np.sign(ca[j]) == np.sign(cb[j])),
            ci_overlap=bool(fa["ci_lo"][j] <= fb["ci_hi"][j] and fb["ci_lo"][j] <= fa["ci_hi"][j])))
    rho = float(spearman_rows(np.r_[ba, 0.0][None, :], np.r_[bb, 0.0][None, :])[0])
    if design == "paired":
        za = np.c_[draws[0], np.zeros(len(draws[0]))]
        zb = np.c_[draws[1], np.zeros(len(draws[1]))]
        rs = spearman_rows(za, zb)
        rho_lo, rho_hi = (float(v) for v in np.quantile(rs, [ALPHA / 2, 1 - ALPHA / 2]))
        rho_method = "paired bootstrap"
    elif design == "independent":
        ps = CONFIG["robustness"]["param_sim"]
        rng = np.random.default_rng(stable_seed(f"sim|{cid}|{outcome}", ps["seed"]))
        A = rng.multivariate_normal(ba, fa["V"], size=ps["n"], method="svd")
        B = rng.multivariate_normal(bb, fb["V"], size=ps["n"], method="svd")
        rs = spearman_rows(np.c_[A, np.zeros(ps["n"])], np.c_[B, np.zeros(ps["n"])])
        rho_lo, rho_hi = (float(v) for v in np.quantile(rs, [ALPHA / 2, 1 - ALPHA / 2]))
        rho_method = f"simulation from the two fits' primary covariances ({ps['n']} draws)"
    else:
        rho_lo = rho_hi = np.nan
        rho_method = "not computed (nested samples)"
    T = pd.DataFrame(rows)
    summ = dict(comparison=cid, comparison_label=label, outcome=outcome, row_type="summary", term="all_classes",
                term_label="All 7 classes vs other_problem (8 classes for the ranking)", value_type="agreement",
                n_a=fa["n"], events_a=fa["events"], n_b=fb["n"], events_b=fb["events"], contrast_ci_method=ci_method,
                n_terms=k, n_same_direction=int(T.same_direction.sum()),
                n_same_direction_vs_average=int(T.same_direction_vs_average.sum() +
                                                (np.sign(-np.r_[ba, 0.0].mean()) == np.sign(-np.r_[bb, 0.0].mean()))),
                n_classes_ranked=k + 1, spearman_rho=rho, spearman_rho_ci_lo=rho_lo, spearman_rho_ci_hi=rho_hi,
                spearman_rho_ci_method=rho_method,
                median_fold_difference=float(np.exp(np.median(np.abs(bb - ba)))),
                median_ratio_b_over_a=float(np.exp(np.median(bb - ba))), n_ratio_below_1=int((bb < ba).sum()),
                n_ci_overlap=int(T.ci_overlap.sum()),
                n_contrast_significant=int((T.contrast_p < ALPHA).sum()) if design != "nested" else np.nan,
                terms_contrast_significant="; ".join(T.loc[T.contrast_p < ALPHA, "term"]) if design != "nested" else "",
                n_significant_a=int(T.significant_a.sum()), n_significant_b=int(T.significant_b.sum()),
                n_both_significant_same_direction=int(T.both_significant_same_direction.sum()))
    rows = rows + [summ]
    if ga is not None:
        j = ga["levels"].index("voluntary")
        if design == "paired":
            Dg = gdraws[1][:, j] - gdraws[0][:, j]
            glo, ghi = np.quantile(Dg, [ALPHA / 2, 1 - ALPHA / 2])
            gp = float(min(1.0, 2 * min((Dg <= 0).mean(), (Dg >= 0).mean())))
        else:
            sd = np.sqrt(ga["se"][j] ** 2 + gb["se"][j] ** 2)
            dd = gb["beta"][j] - ga["beta"][j]
            glo, ghi, gp = dd - ZCRIT * sd, dd + ZCRIT * sd, float(2 * stats.norm.sf(abs(dd / sd)))
        rows.append(dict(
            comparison=cid, comparison_label=label, outcome=outcome, row_type="group", term="voluntary_vs_involuntary",
            term_label="Voluntary-type vs involuntary-type friction", value_type="odds_ratio_voluntary_vs_involuntary",
            value_a=float(np.exp(ga["beta"][j])), value_a_ci_lo=float(ga["ci_lo"][j]), value_a_ci_hi=float(ga["ci_hi"][j]),
            value_b=float(np.exp(gb["beta"][j])), value_b_ci_lo=float(gb["ci_lo"][j]), value_b_ci_hi=float(gb["ci_hi"][j]),
            n_a=ga["n"], events_a=ga["events"], n_b=gb["n"], events_b=gb["events"], contrast_type="ratio b / a",
            contrast=float(np.exp(gb["beta"][j] - ga["beta"][j])), contrast_ci_lo=float(np.exp(glo)),
            contrast_ci_hi=float(np.exp(ghi)), contrast_p=gp, contrast_ci_method=ci_method,
            same_direction=bool(np.sign(ga["beta"][j]) == np.sign(gb["beta"][j])),
            significant_a=bool(ga["p"][j] < ALPHA), significant_b=bool(gb["p"][j] < ALPHA),
            both_significant_same_direction=bool(ga["p"][j] < ALPHA and gb["p"][j] < ALPHA and
                                                 np.sign(ga["beta"][j]) == np.sign(gb["beta"][j])),
            ci_overlap=bool(ga["ci_lo"][j] <= gb["ci_hi"][j] and gb["ci_lo"][j] <= ga["ci_hi"][j])))
    return rows


def composition_rows(S: pd.DataFrame) -> list[dict]:
    """Share of quit / exit reviews by class on the same silver rows: silver labels vs model labels (the PAF basis
    when the baseline is about zero), with a paired bootstrap CI of the difference."""
    pb = CONFIG["robustness"]["paired_bootstrap"]
    app = S.app_key.to_numpy(object)
    idx_by_app = [np.flatnonzero(app == a) for a in np.unique(app)]
    fs, fm = S.friction.to_numpy(object), S.m_friction.to_numpy(object)
    rows = []
    for o in CONFIG["outcomes"]:
        ys, ym = S[o].to_numpy(np.float64), S[f"m_{o}"].to_numpy(np.float64)

        def shares(ix):
            a = np.array([ys[ix][fs[ix] == c].sum() for c in PROBLEMS]) / max(ys[ix].sum(), 1)
            b = np.array([ym[ix][fm[ix] == c].sum() for c in PROBLEMS]) / max(ym[ix].sum(), 1)
            return a, b

        a0, b0 = shares(np.arange(len(S)))
        rng = np.random.default_rng(stable_seed(f"composition|{o}", pb["seed"]))
        Dd = []
        for _ in range(pb["n"]):
            idx = np.concatenate([ix[rng.integers(0, len(ix), len(ix))] for ix in idx_by_app])
            a, b = shares(idx)
            Dd.append(b - a)
        Dd = np.vstack(Dd)
        lo, hi = np.quantile(Dd, [ALPHA / 2, 1 - ALPHA / 2], axis=0)
        p = np.minimum(1.0, 2 * np.minimum((Dd <= 0).mean(axis=0), (Dd >= 0).mean(axis=0)))
        na, nb = int(ys.sum()), int(ym.sum())
        for j, c in enumerate(PROBLEMS):
            la, ha = ci_prop(a0[j] * na, na)
            lb, hb = ci_prop(b0[j] * nb, nb)
            rows.append(dict(
                comparison="exit_composition_silver_vs_same_rows_model",
                comparison_label="Share of exit reviews by class on the same silver rows: silver vs model labels",
                outcome=o, row_type="composition", term=c, term_label=CLASS_LABEL[c],
                value_type="share_of_exit_reviews", value_a=float(a0[j]), value_a_ci_lo=float(la[0]),
                value_a_ci_hi=float(ha[0]), value_b=float(b0[j]), value_b_ci_lo=float(lb[0]), value_b_ci_hi=float(hb[0]),
                n_a=int(len(S)), events_a=na, n_b=int(len(S)), events_b=nb, contrast_type="difference b - a (share)",
                contrast=float(b0[j] - a0[j]), contrast_ci_lo=float(lo[j]), contrast_ci_hi=float(hi[j]),
                contrast_p=float(p[j]),
                contrast_ci_method=f"paired bootstrap, rows resampled within app ({pb['n']} draws)"))
    return rows


CONSISTENCY_FITS = {   # fits whose odds ratios are checked for a consistent side of 1 (consistency rows)
    "class": ["main", "unlabelled", "silver", "same_rows_model", "silver_cw", "silver_nokw"],
    "voluntary_vs_involuntary": ["group", "silver_group", "same_rows_model_group"],
    "voluntary_vs_involuntary_credit_as_involuntary": ["group_credit_inv", "silver_group_credit_inv"],
}


def consistency_rows(fits: dict) -> list[dict]:
    """Per class (and for the group contrast): on which side of 1 the odds ratio falls in every fit."""
    rows = []
    for o in CONFIG["outcomes"]:
        items = [(lv, CLASS_LABEL[lv], [f"{f}_{o}" for f in CONSISTENCY_FITS["class"]], lv) for lv in CLASSES7]
        items += [(k, GROUP_LABEL["voluntary"] + " vs involuntary" + (" (credit counted as involuntary)"
                                                                     if "credit" in k else ""),
                   [f"{f}_{o}" for f in CONSISTENCY_FITS[k]], "voluntary")
                  for k in ("voluntary_vs_involuntary", "voluntary_vs_involuntary_credit_as_involuntary")]
        for term, lab, ids, lv in items:
            ors, los, his = [], [], []
            for i in ids:
                j = fits[i]["levels"].index(lv)
                ors.append(float(np.exp(fits[i]["beta"][j])))
                los.append(float(fits[i]["ci_lo"][j]))
                his.append(float(fits[i]["ci_hi"][j]))
            ors, los, his = np.array(ors), np.array(los), np.array(his)
            fa = fits[ids[0]]
            j0 = fa["levels"].index(lv)
            rows.append(dict(
                comparison="all_fits_consistency", comparison_label="Side of 1 of the odds ratio in every fit",
                outcome=o, row_type="consistency", term=term, term_label=lab,
                value_type="odds_ratio_vs_other_problem" if term in CLASSES7 else "odds_ratio_voluntary_vs_involuntary",
                value_a=float(ors[0]), value_a_ci_lo=float(los[0]), value_a_ci_hi=float(his[0]), n_a=fa["n"],
                events_a=fa["events"], n_fits=len(ids), n_fits_or_below_1=int((ors < 1).sum()),
                n_fits_ci_below_1=int((his < 1).sum()), n_fits_ci_above_1=int((los > 1).sum()),
                direction_consistent_all_fits=bool((ors < 1).all() or (ors > 1).all()),
                fits_detail="; ".join(f"{i.removesuffix('_' + o)} {v:.2f} [{lo_:.2f}, {hi_:.2f}]"
                                      for i, v, lo_, hi_ in zip(ids, ors, los, his))))
    return rows


def build_robustness(fits: dict, S: pd.DataFrame, draws: dict, checks: dict) -> pd.DataFrame:
    rows = consistency_rows(fits)
    for o in CONFIG["outcomes"]:
        rows += compare("population_vs_silver", "Population (A6 model labels, COMMON_WINDOW) vs silver labels "
                        "(4,850 reviews)", o, fits[f"main_{o}"], fits[f"silver_{o}"], "independent", None,
                        fits[f"group_{o}"], fits[f"silver_group_{o}"], None)
        rows += compare("silver_vs_same_rows_model", "Silver labels vs A6 model labels on the same 4,850 reviews "
                        "(label source only)", o, fits[f"silver_{o}"], fits[f"same_rows_model_{o}"], "paired",
                        (draws[o]["cls_s"], draws[o]["cls_m"]), fits[f"silver_group_{o}"],
                        fits[f"same_rows_model_group_{o}"], (draws[o]["grp_s"], draws[o]["grp_m"]))
        rows += compare("population_vs_silver_common_window", "Population vs silver labels inside COMMON_WINDOW on Play",
                        o, fits[f"main_{o}"], fits[f"silver_cw_{o}"], "independent", None, None, None, None)
        rows += compare("population_vs_silver_without_quit_keyword", "Population vs silver labels without the rows "
                        "picked by a quit keyword", o, fits[f"main_{o}"], fits[f"silver_nokw_{o}"], "independent",
                        None, None, None, None)
        rows += compare("population_vs_unlabelled_rows", "Population vs the same population without the "
                        "silver-labelled rows", o, fits[f"main_{o}"], fits[f"unlabelled_{o}"], "nested", None, None,
                        None, None)
    rows += composition_rows(S)
    R = pd.DataFrame(rows)
    for c in ("same_direction", "significant_a", "significant_b", "both_significant_same_direction",
              "same_direction_vs_average", "ci_overlap", "direction_consistent_all_fits"):
        R[c] = R[c].astype("boolean")
    for c in ("n_terms", "n_same_direction", "n_same_direction_vs_average", "n_classes_ranked", "n_ci_overlap",
              "n_contrast_significant", "n_significant_a", "n_significant_b", "n_both_significant_same_direction",
              "n_ratio_below_1", "n_fits", "n_fits_or_below_1", "n_fits_ci_below_1", "n_fits_ci_above_1",
              "n_b", "events_b"):
        R[c] = pd.array(R[c].to_numpy(dtype=float), dtype="Float64").round().astype("Int64")
    R["review_window"] = "see comparison_label (population fits: " + REVIEW_WINDOW + ")"
    R["aggregation"] = "comparison of logistic-regression odds ratios (app fixed effects) or of exit-review shares"
    R["config_id"] = CONFIG["config_id"]
    R["definition"] = (
        "Robustness of the driver odds ratios (mart_churn_driver_models). a = the reference fit, b = the comparison "
        "fit. Term rows: value_a / value_b = odds ratio vs other_problem with primary 95% CIs; contrast = OR_b / "
        "OR_a with a CI (independent samples: z on the difference of log odds ratios; same rows: paired bootstrap "
        "with rows resampled within app); same_direction = both log odds ratios on the same side of 0; "
        "same_direction_vs_average = both on the same side of the mean of the 8 classes' log odds (a reference-free "
        "reading). Summary rows: n_same_direction of n_terms; n_same_direction_vs_average of n_classes_ranked; "
        "spearman_rho = rank agreement of the 8 classes' exit-proneness (other_problem at 0) with a CI (paired "
        "bootstrap, or simulation from the two fits' covariances); median_fold_difference = median over classes of "
        "exp(|log OR_b - log OR_a|); median_ratio_b_over_a and n_ratio_below_1 give the direction of the gap; "
        "n_ci_overlap; n_contrast_significant = classes whose contrast CI excludes 1; significant_a / _b and "
        "n_significant_* use p < 0.05 of the primary CI. Group rows: odds ratio of voluntary vs involuntary friction. "
        "Composition rows: share of exit reviews per class on the same silver rows under silver (a) and model (b) "
        "labels; contrast = b - a with a paired bootstrap CI. Consistency rows (all_fits_consistency): the odds ratio "
        "of a class (or of voluntary vs involuntary) in every fit listed in fits_detail; value_a = the population "
        "fit; direction_consistent_all_fits = every point estimate on the same side of 1; n_fits_ci_below_1 / "
        "_above_1 = fits whose primary CI excludes 1 on that side. Comparisons: population_vs_silver (requested), "
        "silver_vs_same_rows_model (same rows, isolates the label source), population_vs_silver_common_window and "
        "population_vs_silver_without_quit_keyword (sampling sensitivity), population_vs_unlabelled_rows (nested, "
        "descriptive only).")
    R["caveat"] = " ".join([CAV["silver"], CAV["measurement"], CAV["assoc"]])
    cols = ["comparison", "comparison_label", "outcome", "row_type", "term", "term_label", "value_type", "value_a",
            "value_a_ci_lo", "value_a_ci_hi", "value_b", "value_b_ci_lo", "value_b_ci_hi", "n_a", "events_a", "n_b",
            "events_b", "contrast_type", "contrast", "contrast_ci_lo", "contrast_ci_hi", "contrast_p",
            "contrast_ci_method", "same_direction", "same_direction_vs_average", "significant_a", "significant_b",
            "both_significant_same_direction", "ci_overlap", "n_terms", "n_same_direction",
            "n_same_direction_vs_average", "n_classes_ranked", "spearman_rho", "spearman_rho_ci_lo",
            "spearman_rho_ci_hi", "spearman_rho_ci_method", "median_fold_difference", "n_ci_overlap",
            "n_contrast_significant", "terms_contrast_significant", "n_significant_a", "n_significant_b",
            "n_both_significant_same_direction", "median_ratio_b_over_a", "n_ratio_below_1", "n_fits",
            "n_fits_or_below_1", "n_fits_ci_below_1", "n_fits_ci_above_1", "direction_consistent_all_fits",
            "fits_detail", "review_window", "aggregation", "config_id", "definition", "caveat"]
    for c in cols:
        if c not in R:
            R[c] = np.nan
    corder = {c: i for i, c in enumerate(["all_fits_consistency", "population_vs_silver", "silver_vs_same_rows_model",
                                          "population_vs_silver_common_window",
                                          "population_vs_silver_without_quit_keyword", "population_vs_unlabelled_rows",
                                          "exit_composition_silver_vs_same_rows_model"])}
    rorder = {"consistency": 0, "summary": 0, "group": 1, "term": 2, "composition": 3}
    tord = {t: i for i, t in enumerate(PROBLEMS + ["all_classes", "voluntary_vs_involuntary",
                                                   "voluntary_vs_involuntary_credit_as_involuntary"])}
    R = R[cols].assign(_c=R.comparison.map(corder), _o=R.outcome.map({"quit": 0, "exit_intent": 1}),
                       _r=R.row_type.map(rorder), _t=R.term.map(tord))
    R = R.sort_values(["_c", "_o", "_r", "_t"], kind="mergesort").drop(columns=["_c", "_o", "_r", "_t"]).reset_index(drop=True)
    sm_ = R[R.row_type == "summary"]
    checks["robustness"] = {f"{r.comparison} | {r.outcome}": dict(
        same_direction=f"{r.n_same_direction}/{r.n_terms}", spearman_rho=round(r.spearman_rho, 3),
        rho_ci=[round(r.spearman_rho_ci_lo, 3) if pd.notna(r.spearman_rho_ci_lo) else None,
                round(r.spearman_rho_ci_hi, 3) if pd.notna(r.spearman_rho_ci_hi) else None],
        median_fold_difference=round(r.median_fold_difference, 3), contrast_significant=r.terms_contrast_significant)
        for r in sm_.itertuples()}
    cr = R[R.row_type == "consistency"]
    checks["robustness_consistency"] = {f"{r.outcome} | {r.term}": f"consistent={r.direction_consistent_all_fits}; "
                                        f"{r.fits_detail}" for r in cr.itertuples()}
    return R


# ================================================================================================ 4. fix this first
def build_fix_first(C: pd.DataFrame, apps: pd.DataFrame, checks: dict) -> pd.DataFrame:
    pc = CONFIG["paf"]
    B = pc["bootstrap"]["n"]
    outs = list(CONFIG["outcomes"])
    K = len(FRICTION)
    base = FRICTION.index(pc["baseline_class"])
    assert base == K - 1
    actionable = [c for c in PROBLEMS if c not in pc["not_actionable"]]
    kidx_all = C.friction.map({c: i for i, c in enumerate(FRICTION)}).to_numpy()
    per = {}
    nzero_baseline = 0
    for app in apps.app_key:
        msk = (C.app_key == app).to_numpy()
        g = C[msk]
        kk = kidx_all[msk]
        wk, wu = pd.factorize(g.week_start, sort=True)
        W = len(wu)
        T = np.zeros((W, K, 1 + len(outs)))
        np.add.at(T, (wk, kk, 0), 1.0)
        for j, o in enumerate(outs):
            np.add.at(T, (wk, kk, 1 + j), g[o].to_numpy(np.float64))
        rng = np.random.default_rng(stable_seed(f"paf-week|{app}", pc["bootstrap"]["seed"]))
        Mw = rng.multinomial(W, np.full(W, 1.0 / W), size=B).astype(float)
        TB = np.einsum("bw,wkc->bkc", Mw, T)
        # review-level (iid) bootstrap: multinomial over class x (quit, exit) pattern cells; quit implies exit
        pat = (g.quit.to_numpy(int) + g.exit_intent.to_numpy(int))       # 0 none, 1 exit only, 2 quit (and exit)
        cell = kk * 3 + pat
        cnt = np.bincount(cell, minlength=K * 3).astype(float)
        rng2 = np.random.default_rng(stable_seed(f"paf-iid|{app}", pc["bootstrap"]["seed"]))
        Mi = rng2.multinomial(int(cnt.sum()), cnt / cnt.sum(), size=B).astype(float).reshape(B, K, 3)
        TBi = np.stack([Mi.sum(axis=2), Mi[:, :, 2], Mi[:, :, 1] + Mi[:, :, 2]], axis=2)
        per[app] = (T.sum(axis=0), TB, TBi)
        nzero_baseline += int((TB[:, base, 0] == 0).sum())

    def excess(T, j):
        n, x = T[..., 0], T[..., 1 + j]
        n0, x0 = n[..., base], x[..., base]
        r0 = np.divide(x0, n0, out=np.zeros_like(x0), where=n0 > 0)
        return x[..., :base] - n[..., :base] * r0[..., None], x.sum(axis=-1), r0

    rows = []
    groups = {"involuntary": INVOLUNTARY, "voluntary": VOLUNTARY, "other_problem": ["other_problem"],
              "all_problems": PROBLEMS}
    for j, o in enumerate(outs):
        units = {a: per[a] for a in apps.app_key}
        ex_obs, X_obs, ex_b, X_b, ex_i, X_i, r0_obs, tabs = {}, {}, {}, {}, {}, {}, {}, {}
        for a, (T, TB, TBi) in units.items():
            ex_obs[a], X_obs[a], r0_obs[a] = excess(T, j)
            ex_b[a], X_b[a], _ = excess(TB, j)
            ex_i[a], X_i[a], _ = excess(TBi, j)
            tabs[a] = T
        ex_obs[MARKET] = sum(ex_obs[a] for a in units)
        X_obs[MARKET] = sum(X_obs[a] for a in units)
        ex_b[MARKET] = sum(ex_b[a] for a in units)
        X_b[MARKET] = sum(X_b[a] for a in units)
        ex_i[MARKET] = sum(ex_i[a] for a in units)
        X_i[MARKET] = sum(X_i[a] for a in units)
        tabs[MARKET] = sum(tabs[a] for a in units)
        for key in list(units) + [MARKET]:
            T = tabs[key]
            n_app, X = float(T[:, 0].sum()), float(X_obs[key])
            with np.errstate(invalid="ignore", divide="ignore"):
                paf_o = ex_obs[key] / X if X > 0 else np.full(base, np.nan)
                paf_b = ex_b[key] / X_b[key][:, None]
                paf_i = ex_i[key] / X_i[key][:, None]
            n0, x0 = float(T[base, 0]), float(T[base, 1 + j])
            ranked_app = X >= pc["min_events_app"]
            elig = [c for c in actionable if T[FRICTION.index(c), 0] >= pc["min_n_class"]] if ranked_app else []
            share1, rlo, rhi, robs = {}, {}, {}, {}
            if elig:
                ei = [FRICTION.index(c) for c in elig]
                sub = np.nan_to_num(paf_b[:, ei], nan=-np.inf)
                order = np.argsort(-sub, axis=1, kind="mergesort")
                ranks = np.empty_like(order)
                np.put_along_axis(ranks, order, np.arange(1, len(ei) + 1)[None, :].repeat(len(sub), axis=0), axis=1)
                for q_, c in enumerate(elig):
                    share1[c] = float((ranks[:, q_] == 1).mean())
                    rlo[c] = int(np.quantile(ranks[:, q_], ALPHA / 2, method="lower"))
                    rhi[c] = int(np.quantile(ranks[:, q_], 1 - ALPHA / 2, method="higher"))
                obs = sorted(elig, key=lambda c: (-paf_o[FRICTION.index(c)], FRICTION.index(c)))
                robs = {c: i + 1 for i, c in enumerate(obs)}
            common = dict(outcome=o, scope=("market_pooled" if key == MARKET else "app"), app_key=key,
                          n_reviews_app=int(n_app), n_baseline=int(n0), events_baseline=int(x0),
                          events_app_total=int(X), meets_min_events_app=bool(ranked_app))
            for c in PROBLEMS:
                i = FRICTION.index(c)
                n_i, x_i = float(T[i, 0]), float(T[i, 1 + j])
                rows.append(dict(common, level="class", item=c, group=GROUP_OF[c], is_actionable=c in actionable,
                                 n_item=int(n_i), events_item=int(x_i),
                                 expected_events_at_baseline=float(x_i - ex_obs[key][i]),   # = n_item x baseline
                                 excess_events=float(ex_obs[key][i]),
                                 excess_events_ci_lo=float(np.nanquantile(ex_b[key][:, i], ALPHA / 2)),
                                 excess_events_ci_hi=float(np.nanquantile(ex_b[key][:, i], 1 - ALPHA / 2)),
                                 paf=float(paf_o[i]), paf_ci_lo=float(np.nanquantile(paf_b[:, i], ALPHA / 2)),
                                 paf_ci_hi=float(np.nanquantile(paf_b[:, i], 1 - ALPHA / 2)),
                                 paf_ci_lo_iid=float(np.nanquantile(paf_i[:, i], ALPHA / 2)),
                                 paf_ci_hi_iid=float(np.nanquantile(paf_i[:, i], 1 - ALPHA / 2)),
                                 meets_min_n_item=bool(n_i >= pc["min_n_class"]), ranked=c in robs,
                                 rank_actionable=robs.get(c), boot_share_rank1=share1.get(c), rank_ci_lo=rlo.get(c),
                                 rank_ci_hi=rhi.get(c)))
            gpaf_b = {g: np.nansum(paf_b[:, [FRICTION.index(c) for c in cl]], axis=1) for g, cl in groups.items()}
            gshare = float((gpaf_b["involuntary"] > gpaf_b["voluntary"]).mean())
            for g, cl in groups.items():
                ii = [FRICTION.index(c) for c in cl]
                n_g, x_g = float(T[ii, 0].sum()), float(T[ii, 1 + j].sum())
                gb_ = gpaf_b[g]
                geb = ex_b[key][:, ii].sum(axis=1)
                gi_ = np.nansum(paf_i[:, ii], axis=1)
                rk = None
                if g in ("involuntary", "voluntary") and X > 0:
                    pi_, pv_ = paf_o[[FRICTION.index(c) for c in groups["involuntary"]]].sum(), \
                        paf_o[[FRICTION.index(c) for c in groups["voluntary"]]].sum()
                    rk = (1 if pi_ >= pv_ else 2) if g == "involuntary" else (1 if pv_ > pi_ else 2)
                rows.append(dict(common, level="group", item=g, group=g, is_actionable=g in ("involuntary", "voluntary"),
                                 n_item=int(n_g), events_item=int(x_g),
                                 expected_events_at_baseline=float(x_g - ex_obs[key][ii].sum()),
                                 excess_events=float(ex_obs[key][ii].sum()),
                                 excess_events_ci_lo=float(np.nanquantile(geb, ALPHA / 2)),
                                 excess_events_ci_hi=float(np.nanquantile(geb, 1 - ALPHA / 2)),
                                 paf=float(np.nansum(paf_o[ii])) if X > 0 else np.nan,
                                 paf_ci_lo=float(np.nanquantile(gb_, ALPHA / 2)),
                                 paf_ci_hi=float(np.nanquantile(gb_, 1 - ALPHA / 2)),
                                 paf_ci_lo_iid=float(np.nanquantile(gi_, ALPHA / 2)),
                                 paf_ci_hi_iid=float(np.nanquantile(gi_, 1 - ALPHA / 2)),
                                 meets_min_n_item=bool(n_g >= pc["min_n_class"]),
                                 ranked=bool(rk is not None and ranked_app),
                                 rank_actionable=(rk if ranked_app else None),
                                 boot_share_rank1=((gshare if g == "involuntary" else 1 - gshare)
                                                   if (rk is not None and ranked_app) else None)))
    F = pd.DataFrame(rows)
    nI = F.n_item.to_numpy(float)
    lo, hi = ci_prop(F.events_item, nI)
    F["rate_item"], F["rate_item_ci_lo"], F["rate_item_ci_hi"] = rate(F.events_item, nI), lo, hi
    lo, hi = ci_prop(F.events_baseline, F.n_baseline)
    F["baseline_rate"], F["baseline_rate_ci_lo"], F["baseline_rate_ci_hi"] = rate(F.events_baseline, F.n_baseline), lo, hi
    F["item_share_of_reviews"] = rate(F.n_item, F.n_reviews_app)
    F["boot_share_rank1"] = F.boot_share_rank1.astype(float)
    F["is_fix_first"] = (F.level == "class") & (F.rank_actionable.astype(float) == 1)
    F["fix_first_is_clear"] = F.is_fix_first & (F.boot_share_rank1 >= pc["clear_share_rank1"])
    # the market's expected events use each app's own baseline; its baseline_rate is the pooled no-problem rate
    meta = apps.set_index("app_key")
    F["app_name"] = F.app_key.map(meta.app_name).fillna("All 18 apps")
    F["app_type"] = F.app_key.map(meta.app_type).fillna("all")
    F["item_label"] = F.item.map({**CLASS_LABEL, **GROUP_LABEL})
    F["outcome_rule"] = F.outcome.map(OUTCOME_LABEL)
    F["outcome_role"] = F.outcome.map({o: s["role"] for o, s in CONFIG["outcomes"].items()})
    F["paf_ci_method"] = (f"percentile bootstrap, {B} draws, {pc['bootstrap']['cluster']} resampled (cluster "
                          "bootstrap); *_iid = review-level bootstrap")
    for c in ("rank_actionable", "rank_ci_lo", "rank_ci_hi"):
        F[c] = pd.array(F[c].to_numpy(dtype=float), dtype="Float64").round().astype("Int64")
    for c in ("is_actionable", "meets_min_events_app", "meets_min_n_item", "ranked", "is_fix_first",
              "fix_first_is_clear"):
        F[c] = F[c].fillna(False).astype(bool)
    F["review_window"] = REVIEW_WINDOW
    F["aggregation"] = "counts of argmax friction class x exit outcome; population attributable fraction"
    F["config_id"] = CONFIG["config_id"]
    F["definition"] = (
        "One row per outcome x scope x item. Population attributable fraction (PAF) of exit-intent reviews: for app a "
        "and friction class k, excess_events = events_item - n_item x baseline_rate, where baseline_rate = the app's "
        "exit rate among its no_problem reviews (expected_events_at_baseline = n_item x baseline_rate); paf = "
        "excess_events / events_app_total. It answers: if reviews about class k had the app's no-problem exit rate, "
        "how many of the app's exit-intent reviews would not be there? Almost no no_problem review states exit intent "
        f"({CHECKS_TEXT['baseline']}), so paf is close to the class's share of the app's exit-intent reviews: it grows "
        "with how common the class is (item_share_of_reviews) and how exit-prone it is (rate_item). Group rows add "
        "their classes (all_problems = all eight problem classes). market_pooled rows add the apps' excess events (each "
        "app with its own baseline) over the market's exit reviews; their baseline_rate is the pooled no-problem rate. "
        f"CIs: percentile bootstrap, {B} draws, resampling Sun-Sat weeks within each app (a cluster bootstrap: one "
        "week's burst of complaints moves together); *_iid = a review-level bootstrap for comparison. 'Fix this first' "
        f"ranking: apps with events_app_total >= {pc['min_events_app']} (meets_min_events_app) and classes with "
        f"n_item >= {pc['min_n_class']}, other_problem excluded (not actionable: no specific problem); rank_actionable "
        "1 = largest paf; boot_share_rank1 = share of bootstrap draws in which the class has the largest paf "
        "(group rows: involuntary vs voluntary); rank_ci_lo / _hi = 95% bootstrap range of the rank; is_fix_first = "
        f"rank 1; fix_first_is_clear = rank 1 with boot_share_rank1 >= {pc['clear_share_rank1']}. Outcome quit "
        "(P(active_quit) > 0.75) is primary, exit_intent secondary.")
    F["caveat"] = " ".join([CAV["paf"], CAV["measurement"], CAV["model"], CAV["window"]])
    cols = ["outcome", "outcome_role", "outcome_rule", "scope", "app_key", "app_name", "app_type", "level", "item",
            "item_label", "group", "is_actionable", "n_reviews_app", "n_item", "item_share_of_reviews", "events_item",
            "rate_item", "rate_item_ci_lo", "rate_item_ci_hi", "n_baseline", "events_baseline", "baseline_rate",
            "baseline_rate_ci_lo", "baseline_rate_ci_hi", "events_app_total", "expected_events_at_baseline",
            "excess_events", "excess_events_ci_lo", "excess_events_ci_hi", "paf", "paf_ci_lo", "paf_ci_hi",
            "paf_ci_lo_iid", "paf_ci_hi_iid", "paf_ci_method", "meets_min_events_app", "meets_min_n_item", "ranked",
            "rank_actionable", "rank_ci_lo", "rank_ci_hi", "boot_share_rank1", "is_fix_first", "fix_first_is_clear",
            "review_window", "aggregation", "config_id", "definition", "caveat"]
    iorder = {c: i for i, c in enumerate(PROBLEMS + ["involuntary", "voluntary", "all_problems"])}
    F = F[cols].assign(_o=F.outcome.map({"quit": 0, "exit_intent": 1}), _s=F.scope.map({"app": 0, "market_pooled": 1}),
                       _l=F.level.map({"class": 0, "group": 1}), _i=F.item.map(iorder))
    F = F.sort_values(["_o", "_s", "app_key", "_l", "_i"], kind="mergesort").drop(columns=["_o", "_s", "_l", "_i"]).reset_index(drop=True)
    chk = F[(F.level == "group") & (F.item == "all_problems")]
    cls = F[F.level == "class"].groupby(["outcome", "app_key"]).paf.sum()
    assert np.allclose(chk.set_index(["outcome", "app_key"]).paf.reindex(cls.index).to_numpy(), cls.to_numpy(),
                       equal_nan=True), "class PAFs do not add to the all-problems PAF"
    ff = F[F.is_fix_first & (F.scope == "app")]
    widths = F[(F.level == "class") & F.paf.notna()]
    checks["fix_first"] = dict(
        rows=int(len(F)), bootstrap_draws=B, draws_with_zero_baseline_reviews=nzero_baseline,
        apps_ranked={o: int(F[(F.outcome == o) & (F.scope == "app") & (F.level == "class")]
                            .groupby("app_key").meets_min_events_app.first().sum()) for o in outs},
        fix_first={o: {r.app_key: f"{r.item} {r.paf:.3f} (share rank1 {r.boot_share_rank1:.3f})"
                       for r in ff[ff.outcome == o].itertuples()} for o in outs},
        median_ci_width_cluster_over_iid=round(float(np.nanmedian(
            (widths.paf_ci_hi - widths.paf_ci_lo) / (widths.paf_ci_hi_iid - widths.paf_ci_lo_iid))), 3))
    return F


# ================================================================================================ 5. CES / CSAT proxies
def build_proxies(C: pd.DataFrame, apps: pd.DataFrame, checks: dict) -> pd.DataFrame:
    pr = CONFIG["proxies"]
    meta = apps.set_index("app_key")
    C = C.assign(app_type=C.app_key.map(meta.app_type), ces=(C.friction == pr["ces_class"]).astype(float),
                 prob=(C.friction != "no_problem").astype(float), s1=C.stars.astype(float),
                 s2=C.stars.astype(float) ** 2, top2=(C.stars >= pr["csat_top2_min_stars"]).astype(float))
    units = [("app", a, C[C.app_key == a]) for a in apps.app_key] + \
        [("app_type", t, C[C.app_type == t]) for t in sorted(C.app_type.unique())] + [("market_pooled", MARKET, C)]
    rows = []
    for scope, key, d in units:
        rows.append(dict(scope=scope, app_key=key, n_reviews=int(len(d)), n_problem_reviews=int(d.prob.sum()),
                         ces_proxy_count=int(d.ces.sum()), csat_proxy_top2_count=int(d.top2.sum()),
                         s1=float(d.s1.sum()), s2=float(d.s2.sum()), quit_count=int(d.quit.sum()),
                         exit_intent_count=int(d.exit_intent.sum())))
    P = pd.DataFrame(rows)
    n, npb = P.n_reviews.to_numpy(float), P.n_problem_reviews.to_numpy(float)
    x = P.ces_proxy_count.to_numpy(float)
    lo, hi = ci_prop(x, n)
    P["ces_proxy_share_of_reviews"], P["ces_proxy_share_of_reviews_ci_lo"], P["ces_proxy_share_of_reviews_ci_hi"] = rate(x, n), lo, hi
    lo, hi = ci_prop(x, npb)
    P["ces_proxy_share_of_problems"], P["ces_proxy_share_of_problems_ci_lo"], P["ces_proxy_share_of_problems_ci_hi"] = rate(x, npb), lo, hi
    m, mlo, mhi, var = mean_ci(P.s1, P.s2, n)
    P["csat_proxy_avg_stars"], P["csat_proxy_avg_stars_ci_lo"], P["csat_proxy_avg_stars_ci_hi"] = m, mlo, mhi
    t2 = P.csat_proxy_top2_count.to_numpy(float)
    lo, hi = ci_prop(t2, n)
    P["csat_proxy_top2_share"], P["csat_proxy_top2_share_ci_lo"], P["csat_proxy_top2_share_ci_hi"] = rate(t2, n), lo, hi
    for o in CONFIG["outcomes"]:
        xo = P[f"{o}_count"].to_numpy(float)
        lo, hi = ci_prop(xo, n)
        P[f"{o}_rate"], P[f"{o}_rate_ci_lo"], P[f"{o}_rate_ci_hi"] = rate(xo, n), lo, hi
    A = (P.scope == "app").to_numpy()
    mk = P[P.scope == "market_pooled"].iloc[0]
    rx, rn = mk.ces_proxy_count - x, mk.n_reviews - n
    d_, dlo, dhi = newcombe(x, n, rx, rn)
    P["ces_diff_vs_rest_pts"] = np.where(A, 100 * d_, np.nan)
    P["ces_diff_vs_rest_ci_lo"], P["ces_diff_vs_rest_ci_hi"] = np.where(A, 100 * dlo, np.nan), np.where(A, 100 * dhi, np.nan)
    P["ces_p_vs_rest"] = np.where(A, two_prop_p(x, n, rx, rn), np.nan)
    P["ces_q_vs_rest"] = bh(P.ces_p_vs_rest.to_numpy())
    rs1, rs2 = mk.s1 - P.s1.to_numpy(float), mk.s2 - P.s2.to_numpy(float)
    mr, _, _, vr = mean_ci(rs1, rs2, rn)
    dd, ddlo, ddhi, pp = welch(m, var, n, mr, vr, rn)
    P["csat_diff_vs_rest_stars"] = np.where(A, dd, np.nan)
    P["csat_diff_vs_rest_ci_lo"], P["csat_diff_vs_rest_ci_hi"] = np.where(A, ddlo, np.nan), np.where(A, ddhi, np.nan)
    P["csat_p_vs_rest"] = np.where(A, pp, np.nan)
    P["csat_q_vs_rest"] = bh(P.csat_p_vs_rest.to_numpy())
    for c, col in (("ces_rank_among_apps", "ces_proxy_share_of_reviews"), ("csat_rank_among_apps", "csat_proxy_avg_stars")):
        P[c] = pd.array([pd.NA] * len(P), dtype="Int64")
        o = P[A].sort_values([col, "app_key"], ascending=[False, True], kind="mergesort")
        P.loc[o.index, c] = np.arange(1, len(o) + 1)
    P["n_apps"] = np.where(P.scope == "app", 1, np.where(P.scope == "market_pooled", len(apps),
                                                          P.app_key.map(apps.groupby("app_type").size()))).astype(int)
    # market_app_mean: unweighted mean of the 18 apps (normal-approximation CIs)
    Ap = P[A]
    am = dict(scope="market_app_mean", app_key=MARKET, n_reviews=int(Ap.n_reviews.sum()),
              n_problem_reviews=int(Ap.n_problem_reviews.sum()), n_apps=int(len(Ap)))
    for col, binary, ncol in (("ces_proxy_share_of_reviews", True, "n_reviews"),
                              ("ces_proxy_share_of_problems", True, "n_problem_reviews"),
                              ("csat_proxy_top2_share", True, "n_reviews"), ("quit_rate", True, "n_reviews"),
                              ("exit_intent_rate", True, "n_reviews"), ("csat_proxy_avg_stars", False, "n_reviews")):
        p = Ap[col].to_numpy(float)
        nn = Ap[ncol].to_numpy(float)
        if binary:
            v = (p * (1 - p) / nn).sum() / len(p) ** 2
        else:
            _, _, _, vv = mean_ci(Ap.s1, Ap.s2, Ap.n_reviews)
            v = (vv / nn).sum() / len(p) ** 2
        est = float(p.mean())
        lo_, hi_ = est - ZCRIT * np.sqrt(v), est + ZCRIT * np.sqrt(v)
        am[col], am[col + "_ci_lo"], am[col + "_ci_hi"] = est, (max(0.0, lo_) if binary else lo_), (min(1.0, hi_) if binary else hi_)
    P = pd.concat([P, pd.DataFrame([am])], ignore_index=True)
    P["app_name"] = P.app_key.map(meta.app_name).fillna(P.app_key.map(TYPE_LABEL)).fillna("All 18 apps")
    P["app_type"] = np.where(P.scope == "app", P.app_key.map(meta.app_type), np.where(P.scope == "app_type", P.app_key, "all"))
    P["ces_proxy_label"] = ("Customer-effort PROXY, not a CES survey: share of reviews whose main problem is unresolved "
                            "customer service")
    P["csat_proxy_label"] = ("Satisfaction PROXY, not a CSAT survey: average Google Play star rating (and the share of "
                             "4-5 star reviews)")
    P["meets_min_cell"] = P.n_reviews >= CONFIG["min_cell_n"]
    P["meets_min_cell_problems"] = P.n_problem_reviews >= CONFIG["min_cell_n"]
    for c in ("ces_proxy_count", "csat_proxy_top2_count", "quit_count", "exit_intent_count"):
        P[c] = P[c].astype("Int64")
    P["review_window"] = REVIEW_WINDOW
    P["aggregation"] = ("ces: argmax share of the friction head; csat: mean stars (t CI) and 4-5 star share (Wilson); "
                        "quit / exit_intent: threshold shares (Wilson)")
    P["config_id"] = CONFIG["config_id"]
    P["definition"] = (
        "One row per scope, COMMON_WINDOW. PROXIES ONLY, not survey measures. Customer-effort proxy (stands in for "
        "CES, which needs an effort question after a service interaction): ces_proxy_share_of_reviews / "
        "_of_problems = share of all reviews / of problem reviews whose main problem (friction argmax) is "
        "customer_service_unresolved. Satisfaction proxy (stands in for CSAT, which needs a satisfaction survey): "
        "csat_proxy_avg_stars = mean Google Play star rating (t CI); csat_proxy_top2_share = share of 4-5 star "
        "reviews (the usual 'satisfied' box of a CSAT score). Context: quit_rate = rage-quit index P(active_quit) > "
        "0.75, exit_intent_rate = quit or considering (Wilson CIs). *_diff_vs_rest = the app minus the other 17 apps "
        "pooled (Newcombe CI for the effort share, in points; Welch CI for stars); q = BH within each measure over the "
        "18 apps. ranks: 1 = highest value (ces: most effort complaints; csat: highest stars). market_app_mean = "
        "unweighted mean of the 18 apps (normal-approximation CI); market_pooled = all reviews pooled.")
    P["caveat"] = " ".join([CAV["proxy"], CAV["model"], CAV["cells"], CAV["window"]])
    cols = ["scope", "app_key", "app_name", "app_type", "n_apps", "n_reviews", "n_problem_reviews", "ces_proxy_label",
            "ces_proxy_count", "ces_proxy_share_of_reviews", "ces_proxy_share_of_reviews_ci_lo",
            "ces_proxy_share_of_reviews_ci_hi", "ces_proxy_share_of_problems", "ces_proxy_share_of_problems_ci_lo",
            "ces_proxy_share_of_problems_ci_hi", "ces_diff_vs_rest_pts", "ces_diff_vs_rest_ci_lo",
            "ces_diff_vs_rest_ci_hi", "ces_p_vs_rest", "ces_q_vs_rest", "ces_rank_among_apps", "csat_proxy_label",
            "csat_proxy_avg_stars", "csat_proxy_avg_stars_ci_lo", "csat_proxy_avg_stars_ci_hi",
            "csat_proxy_top2_count", "csat_proxy_top2_share", "csat_proxy_top2_share_ci_lo",
            "csat_proxy_top2_share_ci_hi", "csat_diff_vs_rest_stars", "csat_diff_vs_rest_ci_lo",
            "csat_diff_vs_rest_ci_hi", "csat_p_vs_rest", "csat_q_vs_rest", "csat_rank_among_apps", "quit_count",
            "quit_rate", "quit_rate_ci_lo", "quit_rate_ci_hi", "exit_intent_count", "exit_intent_rate",
            "exit_intent_rate_ci_lo", "exit_intent_rate_ci_hi", "meets_min_cell", "meets_min_cell_problems",
            "review_window", "aggregation", "config_id", "definition", "caveat"]
    order = {"app": 0, "app_type": 1, "market_pooled": 2, "market_app_mean": 3}
    P = P[cols].assign(_s=P.scope.map(order)).sort_values(["_s", "app_key"], kind="mergesort").drop(columns="_s").reset_index(drop=True)
    Aa = P[P.scope == "app"]
    rho = {}
    for nm, col in (("avg_stars", "csat_proxy_avg_stars"), ("ces_share", "ces_proxy_share_of_reviews")):
        for o in CONFIG["outcomes"]:
            r_ = float(stats.spearmanr(Aa[col], Aa[f"{o}_rate"]).statistic)
            z, se = np.arctanh(r_), 1.06 / np.sqrt(len(Aa) - 3)
            rho[f"{nm}_vs_{o}"] = dict(rho=round(r_, 3), ci=[round(float(np.tanh(z - ZCRIT * se)), 3),
                                                              round(float(np.tanh(z + ZCRIT * se)), 3)], n_apps=len(Aa))
    checks["proxies"] = dict(rows=int(len(P)), spearman_across_apps=rho)
    return P


# ================================================================================================= 6. limits table
LIMITS = [
    ("churn_rate", "Churn rate",
     "Customers lost in a period / customers at its start x 100 (IBM's example: 300 of 75,000 = 0.4%).",
     "Customer counts per period and account closures.",
     "proxy",
     "App reviews. A stated quit is not a closed account, reviewers are a self-selected minority, and there are no "
     "customer counts.",
     "Rage-quit index (share of reviews with P(active_quit) > 0.75): mart_review_ragequit_weekly, "
     "mart_churn_cx_proxies.quit_rate",
     "An index of stated intent among reviewers, not a share of customers who left; it under-counts quits (recall "
     "about 0.66).", IBM_SOURCE),
    ("voluntary_involuntary_churn_rates", "Voluntary vs involuntary churn rates",
     "Churn split by cause: a change in preference vs issues often beyond the customer's control (IBM cites Recurly: "
     "4% average churn = 3% voluntary + 1% involuntary).",
     "Churn events with a reason (cancellation reason, failed-payment flag).",
     "proxy",
     "The type of friction named in reviews, and in exit-intent reviews.",
     "mart_churn_friction_mix (share_of_problems, share_of_quits by group)",
     "A mix of complaints and of stated exits, not rates of churned customers; the voluntary / involuntary label is "
     "assigned to the friction class, not observed (credit decisions are debatable).", IBM_SOURCE),
    ("revenue_churn_mrr", "Revenue churn rate / MRR",
     "MRR = subscribers x ARPU; revenue churn rate = revenue lost to churn / MRR x 100.",
     "Revenue per customer and per period.",
     "none",
     "No revenue, balance, fee income or account value; reviews carry no customer identity.",
     "",
     "Fee complaints say nothing about revenue. Revenue impact cannot be estimated.", IBM_SOURCE),
    ("survival_analysis", "Survival analysis (time to churn)",
     "A time-to-event model that predicts when a customer will churn.",
     "Customer-level tenure, the date of churn and censoring for customers still active.",
     "none",
     "One-off, anonymous reviews; no tenure, no follow-up of a reviewer, and reviews must not be linked to people.",
     "",
     "Weekly review series (A8b) are time series of shares, not survival times.", IBM_SOURCE),
    ("predictive_churn_model", "Predictive churn model",
     "Data-based forecasting of which customers will churn.",
     "Customer-level features (usage, balance, products, tenure) with churn labels.",
     "none",
     "A review classifier (A6) that predicts whether a review states exit intent.",
     "",
     "It predicts what a review says, not whether a customer leaves.", IBM_SOURCE),
    ("preventive_churn_model", "Preventive churn model",
     "Maps which interventions (pricing, features, support) reduce churn.",
     "Records of interventions and churn before and after, ideally randomised.",
     "partial",
     "An associational 'what-if' (population attributable fraction) and before / after windows around app releases.",
     "mart_churn_fix_first (paf), mart_review_post_update_events",
     "The PAF assumes the class-exit association is causal and that the reviews would still be written; release "
     "windows overlap and are not experiments.", IBM_SOURCE),
    ("anomaly_detection", "Anomaly detection",
     "Flags unusual events such as rising negative feedback, falling usage or more refund requests.",
     "Feedback, usage and transaction streams.",
     "partial",
     "Feedback only: weekly alerts when an app's rage-quit, complaint or involuntary-failure rate jumps above its "
     "own recent level (C2, false alarms controlled by BH-FDR), plus the weekly rage-quit index and monthly "
     "severe-complaint flags; no usage or refund data.",
     "mart_churn_alert_weekly, mart_churn_alert_events (C2); mart_review_ragequit_weekly, "
     "mart_review_escalation_monthly",
     "Review volume and mix drift, so alerts are screening signals about what reviews say, not about usage or "
     "accounts.", IBM_SOURCE),
    ("csat", "Customer satisfaction score (CSAT)",
     "A satisfaction survey after an interaction; fewer satisfied customers signal churn risk.",
     "Survey responses tied to interactions, with a known sampling frame.",
     "proxy",
     "Public Google Play star ratings.",
     "mart_churn_cx_proxies.csat_proxy_avg_stars, csat_proxy_top2_share",
     "Stars are self-selected and public, not tied to an interaction, and pulled by store prompts and review "
     "campaigns.", IBM_SOURCE),
    ("ces", "Customer effort score (CES)",
     "A customer-service metric: high effort signals churn risk.",
     "An effort question asked after a service interaction.",
     "proxy",
     "The share of reviews whose main problem is unresolved customer service.",
     "mart_churn_cx_proxies.ces_proxy_share_of_reviews, ces_proxy_share_of_problems",
     "Measures how often unresolved service is the main complaint, not how much effort an interaction took; "
     "effort inside other complaints (e.g. repeated login attempts) is not counted.", IBM_SOURCE),
    ("nps", "Net promoter score (NPS)",
     "Willingness to recommend; high scores go with less churn.",
     "A 0-10 'how likely to recommend' survey (promoters minus detractors).",
     "none",
     "No recommend question. Verified praise of, or moves to, a competitor (A8b) is the nearest word-of-mouth signal.",
     "mart_review_migration_matrix (context only)",
     "Stars are not a 0-10 recommend scale and cannot be mapped to promoters and detractors.", IBM_SOURCE),
    ("clv_and_cohorts", "Customer lifetime value and retention cohorts",
     "Value of a customer over the relationship; retention curves by sign-up cohort.",
     "Revenue and tenure per customer, sign-up dates.",
     "none",
     "Nothing at customer level.",
     "",
     "Not estimable.", "standard churn-analysis practice (not on the IBM page)"),
    ("causal_driver_effects", "Causal driver effects",
     "How much churn would fall if a driver were removed.",
     "Randomised or quasi-experimental variation in the driver, at customer level.",
     "none",
     "Within-app associations between the friction a review names and the exit intent it states.",
     "mart_churn_driver_models (odds ratios)",
     "Associational: angrier reviewers may both name a problem and state an exit; model labels add measurement error.",
     "standard churn-analysis practice (not on the IBM page)"),
]


def build_limits() -> pd.DataFrame:
    L = pd.DataFrame(LIMITS, columns=["item_id", "analysis", "what_it_measures", "data_needed", "available_here",
                                      "what_we_have_instead", "proxy_in_marts", "why_not_equivalent", "source"])
    L.insert(0, "item_order", np.arange(1, len(L) + 1))
    L["config_id"] = CONFIG["config_id"]
    L["definition"] = ("One row per IBM-style churn analysis. available_here: none = cannot be done with this data; "
                       "proxy = a review-based stand-in exists (named in proxy_in_marts) but measures something else; "
                       "partial = part of it can be done. FinPulse holds public app reviews and their model labels: "
                       "no customer-level records, no account closures, no revenue, no usage.")
    L["caveat"] = ("IBM definitions are paraphrased from the cited page (accessed 2026-12-23); the last two rows are "
                   "standard practice, not from that page.")
    return L


# ===================================================================================================== headlines
def build_headlines(M: dict, checks: dict) -> pd.DataFrame:
    H = []
    mix = M["mart_churn_friction_mix"]
    mk = mix[mix.scope == "market_pooled"].set_index("group")
    inv, vol, oth = mk.loc["involuntary"], mk.loc["voluntary"], mk.loc["other_problem"]
    am = mix[mix.scope == "market_app_mean"].set_index("group")
    n_inv_top = checks["mix"]["apps_involuntary_largest_problem_group"]
    H.append(dict(
        headline_id="CH1_friction_mix", topic="voluntary vs involuntary",
        statement=(f"Involuntary-type friction (transfer/payment/card failures, login/OTP/Nafath locks, crashes) is "
                   f"{fmt_pct(inv.share_of_problems)} [{fmt_pct(inv.share_of_problems_ci_lo)}, "
                   f"{fmt_pct(inv.share_of_problems_ci_hi)}] of the {int(inv.n_problem_reviews):,} problem reviews; "
                   f"voluntary-type (fees, unresolved service, credit decisions, missing features) "
                   f"{fmt_pct(vol.share_of_problems)} [{fmt_pct(vol.share_of_problems_ci_lo)}, "
                   f"{fmt_pct(vol.share_of_problems_ci_hi)}]; unspecified {fmt_pct(oth.share_of_problems)}. "
                   f"Involuntary is the largest group in {n_inv_top} of 18 apps (app average "
                   f"{fmt_pct(am.loc['involuntary', 'share_of_problems'])})."),
        value=100 * inv.share_of_problems, ci_lo=100 * inv.share_of_problems_ci_lo,
        ci_hi=100 * inv.share_of_problems_ci_hi, p_value=np.nan, n=int(inv.n_problem_reviews),
        unit="% of problem reviews (involuntary)", source_mart="mart_churn_friction_mix",
        source_filter="scope='market_pooled'"))
    H.append(dict(
        headline_id="CH2_exit_composition", topic="voluntary vs involuntary",
        statement=(f"Of the {int(inv.n_quit_reviews)} rage-quit reviews (P(active_quit) > 0.75), involuntary-type "
                   f"friction accounts for {fmt_pct(inv.share_of_quits)} [{fmt_pct(inv.share_of_quits_ci_lo)}, "
                   f"{fmt_pct(inv.share_of_quits_ci_hi)}], voluntary-type for {fmt_pct(vol.share_of_quits)} "
                   f"[{fmt_pct(vol.share_of_quits_ci_lo)}, {fmt_pct(vol.share_of_quits_ci_hi)}] and unspecified "
                   f"problems for {fmt_pct(oth.share_of_quits)}. Quit rate inside the group: involuntary "
                   f"{fmt_pct(inv.quit_rate_in_group, 2)} (n = {int(inv.group_count):,}), voluntary "
                   f"{fmt_pct(vol.quit_rate_in_group, 2)} (n = {int(vol.group_count):,})."),
        value=100 * inv.share_of_quits, ci_lo=100 * inv.share_of_quits_ci_lo, ci_hi=100 * inv.share_of_quits_ci_hi,
        p_value=np.nan, n=int(inv.n_quit_reviews), unit="% of rage-quit reviews (involuntary)",
        source_mart="mart_churn_friction_mix", source_filter="scope='market_pooled'"))
    dm = M["mart_churn_driver_models"]

    def term(model, t):
        return dm[(dm.model_id == model) & (dm.term == t)].iloc[0]

    g, gc = term("group_quit", "voluntary"), term("group_credit_inv_quit", "voluntary")
    sg, sgc = term("silver_group_quit", "voluntary"), term("silver_group_credit_inv_quit", "voluntary")
    H.append(dict(
        headline_id="CH3_voluntary_vs_involuntary_odds", topic="driver strength",
        statement=(f"Within the same app, voluntary-type friction carries odds ratio {fmt_or(g.odds_ratio, g.ci_lo, g.ci_hi)} "
                   f"of a rage-quit vs involuntary-type friction (n = {int(g.n_reviews):,} problem reviews, "
                   f"{int(g.n_events)} quits; p = {g.p_value:.3f}; CI clustered by app-week). It differs by app: the "
                   f"leave-one-app-out jackknife CI is [{g.ci_lo_jackknife_app:.2f}, {g.ci_hi_jackknife_app:.2f}]. In "
                   f"these labels it rests on credit decisions: counting them as involuntary gives "
                   f"{fmt_or(gc.odds_ratio, gc.ci_lo, gc.ci_hi)}. Silver labels: {fmt_or(sg.odds_ratio, sg.ci_lo, sg.ci_hi)} "
                   f"(n = {int(sg.n_reviews):,}, {int(sg.n_events)} quits), and "
                   f"{fmt_or(sgc.odds_ratio, sgc.ci_lo, sgc.ci_hi)} with credit counted as involuntary."),
        value=g.odds_ratio, ci_lo=g.ci_lo, ci_hi=g.ci_hi, p_value=g.p_value, n=int(g.n_reviews),
        unit="odds ratio (voluntary vs involuntary)", source_mart="mart_churn_driver_models",
        source_filter="model_id IN ('group_quit','group_credit_inv_quit','silver_group_quit')"))
    main = dm[(dm.model_id == "main_quit") & ~dm.is_reference.astype(bool)].sort_values(
        ["odds_ratio", "term"], ascending=[False, True], kind="mergesort")
    hi_, lo_ = main.iloc[0], main.iloc[-1]
    ref = dm[(dm.model_id == "main_quit") & dm.is_reference.astype(bool)].iloc[0]
    higher = main[main.direction == "higher_than_reference"].term.map(CLASS_LABEL).tolist()
    lower = main[main.direction == "lower_than_reference"].term.map(CLASS_LABEL).tolist()
    H.append(dict(
        headline_id="CH4_class_drivers", topic="driver strength",
        statement=(f"Against an unspecified complaint (quit rate {fmt_pct(ref.rate_in_term, 1)}, n = "
                   f"{int(ref.n_in_term):,}), the most exit-prone problem is {CLASS_LABEL[hi_.term]}: odds ratio "
                   f"{fmt_or(hi_.odds_ratio, hi_.ci_lo, hi_.ci_hi)} (n = {int(hi_.n_in_term):,}, {int(hi_.events_in_term)} "
                   f"quits); the least is {CLASS_LABEL[lo_.term]}: {fmt_or(lo_.odds_ratio, lo_.ci_lo, lo_.ci_hi)} "
                   f"(n = {int(lo_.n_in_term):,}, {int(lo_.events_in_term)} quits), the most common problem. "
                   f"Significantly higher (BH q < 0.05): {', '.join(higher) or 'none'}; lower: {', '.join(lower) or 'none'}. "
                   f"App fixed effects, CIs clustered by app-week, n = {int(hi_.n_reviews):,} problem reviews, "
                   f"{int(hi_.n_events)} quits. Silver labels do not confirm the credit, fees or customer-service "
                   "positions (CH5)."),
        value=hi_.odds_ratio, ci_lo=hi_.ci_lo, ci_hi=hi_.ci_hi, p_value=hi_.p_value, n=int(hi_.n_reviews),
        unit="odds ratio vs other_problem (most exit-prone class)", source_mart="mart_churn_driver_models",
        source_filter="model_id='main_quit'"))
    rb = M["mart_churn_driver_robustness"]

    def summ(cid, o="quit"):
        return rb[(rb.comparison == cid) & (rb.outcome == o) & (rb.row_type == "summary")].iloc[0]

    ps, sr = summ("population_vs_silver"), summ("silver_vs_same_rows_model")
    sil = checks["silver"]
    con = rb[(rb.row_type == "consistency") & (rb.outcome == "quit") & rb.term.isin(CLASSES7)]
    robust = con[con.direction_consistent_all_fits.astype(bool)].term.map(CLASS_LABEL).tolist()
    flip = con[~con.direction_consistent_all_fits.astype(bool)].term.map(CLASS_LABEL).tolist()
    H.append(dict(
        headline_id="CH5_robustness_silver", topic="robustness",
        statement=(f"On {int(ps.n_b):,} silver-labelled problem reviews ({int(ps.events_b)} silver quits) the class "
                   f"odds ratios point the same way as the population model in {int(ps.n_same_direction)} of "
                   f"{int(ps.n_terms)} classes; the ranking of the 8 classes agrees with Spearman rho "
                   f"{ps.spearman_rho:.2f} [{ps.spearman_rho_ci_lo:.2f}, {ps.spearman_rho_ci_hi:.2f}]. Below an "
                   f"unspecified complaint in all {int(con.n_fits.iloc[0])} fits (population, silver, same-rows model, "
                   f"subsets): {', '.join(robust) or 'none'}; not consistent: {', '.join(flip) or 'none'}. On the same "
                   f"silver rows, model labels made without those rows' labels rank the classes like the silver labels "
                   f"(rho {sr.spearman_rho:.2f} [{sr.spearman_rho_ci_lo:.2f}, {sr.spearman_rho_ci_hi:.2f}]; same "
                   f"direction {int(sr.n_same_direction)} of {int(sr.n_terms)}) but give lower odds ratios for "
                   f"{int(sr.n_ratio_below_1)} of {int(sr.n_terms)} classes (median ratio "
                   f"{sr.median_ratio_b_over_a:.2f}): the quit rule finds {fmt_pct(sil['same_rows_quit_recall_vs_silver'], 0)} "
                   f"of silver quits ({sil['same_rows_quit_both']} of {sil['quit']}), fewer inside specific complaints."),
        value=ps.spearman_rho, ci_lo=ps.spearman_rho_ci_lo, ci_hi=ps.spearman_rho_ci_hi, p_value=np.nan,
        n=int(ps.n_b), unit="Spearman rho, population vs silver class ranking",
        source_mart="mart_churn_driver_robustness", source_filter="row_type='summary' AND outcome='quit'"))
    ff = M["mart_churn_fix_first"]
    q = ff[(ff.outcome == "quit") & (ff.level == "class")]
    mq = q[q.scope == "market_pooled"].sort_values(["paf", "item"], ascending=[False, True], kind="mergesort")
    top3 = mq[mq.is_actionable].head(3)
    fx = q[(q.scope == "app") & q.is_fix_first]
    cnt = fx.groupby("item").size().sort_values(ascending=False, kind="mergesort")
    clear = int(fx.fix_first_is_clear.sum())
    H.append(dict(
        headline_id="CH6_fix_first", topic="fix this first",
        statement=(f"Market-wide, the actionable problems behind the most rage-quit reviews are "
                   + "; ".join(f"{CLASS_LABEL[r.item]} {fmt_pct(r.paf)} [{fmt_pct(r.paf_ci_lo)}, "
                               f"{fmt_pct(r.paf_ci_hi)}]" for r in top3.itertuples())
                   + f" (population attributable fractions of {int(mq.events_app_total.iloc[0])} quits; unspecified "
                     f"problems {fmt_pct(mq[mq.item == 'other_problem'].paf.iloc[0])}). Fix first, in the "
                     f"{len(fx)} apps with at least {CONFIG['paf']['min_events_app']} quits: "
                   + ", ".join(f"{CLASS_LABEL[k]} in {v}" for k, v in cnt.items())
                   + f"; the top class is clear (>= {int(100 * CONFIG['paf']['clear_share_rank1'])}% of bootstrap "
                     f"draws) in {clear} of them. Associational, not causal."),
        value=100 * top3.paf.iloc[0], ci_lo=100 * top3.paf_ci_lo.iloc[0], ci_hi=100 * top3.paf_ci_hi.iloc[0],
        p_value=np.nan, n=int(mq.events_app_total.iloc[0]), unit="% of rage-quit reviews (top actionable class)",
        source_mart="mart_churn_fix_first", source_filter="outcome='quit' AND level='class'"))
    px = M["mart_churn_cx_proxies"]
    pa = px[px.scope == "app"]
    oc = pa.sort_values(["ces_proxy_share_of_reviews", "app_key"], ascending=[False, True], kind="mergesort")
    os_ = pa.sort_values(["csat_proxy_avg_stars", "app_key"], ascending=[False, True], kind="mergesort")
    ch, cl, sh, sl = oc.iloc[0], oc.iloc[-1], os_.iloc[0], os_.iloc[-1]
    rr = checks["proxies"]["spearman_across_apps"]["avg_stars_vs_quit"]
    re_ = checks["proxies"]["spearman_across_apps"]["avg_stars_vs_exit_intent"]
    pm = px[px.scope == "market_pooled"].iloc[0]
    H.append(dict(
        headline_id="CH7_cx_proxies", topic="CES / CSAT proxies",
        statement=(f"Effort PROXY (share of reviews whose main problem is unresolved customer service; not a CES "
                   f"survey): market {fmt_pct(pm.ces_proxy_share_of_reviews)} [{fmt_pct(pm.ces_proxy_share_of_reviews_ci_lo)}, "
                   f"{fmt_pct(pm.ces_proxy_share_of_reviews_ci_hi)}] (n = {int(pm.n_reviews):,}); highest "
                   f"{ch.app_name} {fmt_pct(ch.ces_proxy_share_of_reviews)} (n = {int(ch.n_reviews):,}), lowest "
                   f"{cl.app_name} {fmt_pct(cl.ces_proxy_share_of_reviews)} (n = {int(cl.n_reviews):,}). Satisfaction "
                   f"PROXY (average Play stars; not a CSAT survey): {sh.app_name} {sh.csat_proxy_avg_stars:.2f} "
                   f"[{sh.csat_proxy_avg_stars_ci_lo:.2f}, {sh.csat_proxy_avg_stars_ci_hi:.2f}] to {sl.app_name} "
                   f"{sl.csat_proxy_avg_stars:.2f} [{sl.csat_proxy_avg_stars_ci_lo:.2f}, {sl.csat_proxy_avg_stars_ci_hi:.2f}]; "
                   f"across the 18 apps, average stars correlate with the rage-quit index at Spearman rho "
                   f"{rr['rho']:.2f} [{rr['ci'][0]:.2f}, {rr['ci'][1]:.2f}] and with quit-or-considering at "
                   f"{re_['rho']:.2f} [{re_['ci'][0]:.2f}, {re_['ci'][1]:.2f}]."),
        value=100 * pm.ces_proxy_share_of_reviews, ci_lo=100 * pm.ces_proxy_share_of_reviews_ci_lo,
        ci_hi=100 * pm.ces_proxy_share_of_reviews_ci_hi, p_value=np.nan, n=int(pm.n_reviews),
        unit="% of reviews (effort proxy, market)", source_mart="mart_churn_cx_proxies",
        source_filter="scope='market_pooled'"))   # I1: the value, CI and n come from the market_pooled row
    lim = M["mart_churn_limits"]
    H.append(dict(
        headline_id="CH8_limits", topic="limits",
        statement=(f"Of {len(lim)} IBM-style churn analyses, {int((lim.available_here == 'none').sum())} cannot be done "
                   f"here (" + "; ".join(lim[lim.available_here == "none"].analysis) + "): there is no "
                   "customer-level, revenue or usage data. Churn rate, CSAT, CES and the voluntary / involuntary split "
                   "have review-based proxies only."),
        value=float((lim.available_here == "none").sum()), ci_lo=np.nan, ci_hi=np.nan, p_value=np.nan, n=int(len(lim)),
        unit="analyses not possible", source_mart="mart_churn_limits", source_filter="available_here='none'"))
    h = pd.DataFrame(H)
    h["aggregation"] = "see source mart"
    h["config_id"] = CONFIG["config_id"]
    h["caveat"] = " ".join([CAV["assoc"], CAV["model"]])
    return h[["headline_id", "topic", "statement", "value", "ci_lo", "ci_hi", "p_value", "n", "unit", "source_mart",
              "source_filter", "aggregation", "config_id", "caveat"]]


# =============================================================================================== caveat texts
CAV: dict = {}
CHECKS_TEXT: dict = {}


def set_texts(C: pd.DataFrame, S: pd.DataFrame, checks: dict):
    """Caveats with the numbers of this build (filled before the marts are assembled)."""
    cr = C[C.friction == "credit_decision_limit"]
    top2 = cr.app_key.value_counts().sort_values(ascending=False, kind="mergesort").head(2)
    apps = pd.read_csv(REV / "apps.csv").set_index("app_key").display_name
    CHECKS_TEXT["credit_concentration"] = (
        f"{fmt_pct(top2.sum() / len(cr), 0)} of the {len(cr)} credit_decision_limit reviews are "
        f"{apps[top2.index[0]]} or {apps[top2.index[1]]}")
    b = C[C.friction == "no_problem"]
    CHECKS_TEXT["baseline"] = (f"{int(b.quit.sum())} quit and {int(b.exit_intent.sum())} exit-intent reviews among "
                               f"{len(b):,} no_problem reviews")
    CHECKS_TEXT["no_problem_quits"] = f"{int(b.quit.sum())} of the {int(C.quit.sum())}"
    sil = checks["silver"]
    sp = S[S.friction == "other_problem"]
    cp = C[C.friction == "other_problem"]
    cs_s = S[S.friction == "customer_service_unresolved"]
    cs_m = S[S.m_friction == "customer_service_unresolved"]
    # per-class agreement of the model labels with the silver labels on the same rows (argmax: tempering keeps it)
    cpr = {}
    for k in PROBLEMS:
        both = int(((S.friction == k) & (S.m_friction == k)).sum())
        n_sil, n_mod = int((S.friction == k).sum()), int((S.m_friction == k).sum())
        cpr[k] = {"silver": n_sil, "model": n_mod, "both": both,
                  "precision": round(both / n_mod, 4), "recall": round(both / n_sil, 4)}
    checks["silver"]["same_rows_class_precision_recall"] = cpr
    weak = ["credit_decision_limit", "customer_service_unresolved"]
    rest = [v for k, v in cpr.items() if k not in weak]
    lo = min(min(v["precision"], v["recall"]) for v in rest)
    hi = max(max(v["precision"], v["recall"]) for v in rest)
    weak_txt = "; ".join(f"{k} precision {cpr[k]['precision']:.2f} / recall {cpr[k]['recall']:.2f} "
                         f"({cpr[k]['both']} of {cpr[k]['silver']} silver reviews found)" for k in weak)
    CAV["ibm"] = (
        f"Framing: {IBM_SOURCE}. Voluntary churn relates to a change in preference (switching to a competitor, price, "
        "a bad customer experience); involuntary churn to issues often beyond a customer's control (technical or "
        "payment problems). Here the split is applied to the friction a review names, not to churn events: the data "
        "are app reviews, not customers. credit_decision_limit is a debatable placement (kept voluntary: the product "
        "works and the reviewer judges the offer; the *_credit_as_involuntary columns show the alternative).")
    CAV["model"] = (
        "Labels are predictions of the A6 fine-tuned MARBERTv2 (run marbertv2_s2026), not human labels. On the 200 "
        f"human-verified test_human reviews ({HUMAN_VERIFIED_REPORT}; verified with the AI answers shown, so an upper "
        "bound) the friction head scores macro-F1 0.787 [0.678, 0.839], about 0.79 (per class: transfer / payment / "
        "card 0.535, login 0.698, crash 0.832, fees 0.763, customer service 0.796, missing feature 0.745, other 0.745; "
        "credit has 1 positive) and exit intent F1 0.831 [0.624, 0.965] (12 positives). Against the silver labels of "
        "the 4,850 silver reviews (model labels made without each row's own label) the two weakest classes are "
        f"{weak_txt}; the other problem classes score {lo:.2f}-{hi:.2f}. Probabilities are top-label "
        "calibrated only, so rare classes are counted by argmax or threshold, never as summed probabilities (AUDIT-F).")
    CAV["measurement"] = (
        "Measurement error: misread friction classes blur the class contrasts, and both heads come from one multi-task "
        "model, so their errors can be correlated. The quit rule P(active_quit) > 0.75 has precision about 0.93 but "
        f"finds only {fmt_pct(sil['same_rows_quit_recall_vs_silver'], 0)} of silver quits on the 4,850 silver rows "
        f"({sil['same_rows_quit_both']} of {sil['quit']}), and fewer inside a specific complaint (customer service: "
        f"model quit rate {fmt_pct(cs_m.m_quit.mean())} of {len(cs_m)} vs silver {fmt_pct(cs_s.quit.mean())} of "
        f"{len(cs_s)}), so model-based exit rates of specific classes are understated relative to other_problem: read "
        "the odds ratios for direction and rank more than size.")
    CAV["silver"] = (
        "Silver labels = Claude Opus reading under RUBRIC v1.3 (the family that labelled the A6 training data; not "
        "human gold). The 4,850 silver reviews are not a population sample: 2,400 of the 4,000 training rows were "
        "picked by rare-class keyword heuristics (343 by a quit keyword) and val / test are stratified 50/25/25 by "
        f"stars, so the silver quit rate of the reference class other_problem is {fmt_pct(sp.quit.mean())} "
        f"(n = {len(sp)}) against {fmt_pct(cp.quit.mean())} (n = {len(cp):,}) for model labels in the population. "
        "Compare directions and rankings, not the size of an odds ratio.")
    CAV["assoc"] = ("Associational, not causal: within-app comparisons of what reviews say. No customer-level data, no "
                    "experiment; an angrier reviewer may both name a problem and state an exit.")
    CAV["paf"] = (
        "Assumptions of the population attributable fraction, stated plainly: (1) the friction-exit association is "
        "causal, so fixing the problem would bring those reviewers down to the no-problem exit rate; (2) no other "
        "problem would take its place; (3) the reviews would still be written; (4) the labels are right (see the "
        "measurement caveat: specific classes are likely understated and other_problem overstated); (5) one main "
        "problem per review. None of these is tested here: read the ranking as 'where exit-intent reviews come from', "
        "not as a forecast of saved customers. Exit intent in a review is not a churned account, and reviewers are not "
        "the customer base.")
    CAV["proxy"] = (
        "PROXIES, not CES or CSAT: no survey was run. Reviews are self-selected and public; star ratings are not tied "
        "to a service interaction and are moved by store prompts; the effort proxy counts only reviews whose MAIN "
        "problem is unresolved customer service, not the effort inside other complaints.")
    CAV["cells"] = ("Do not publish a rate whose n is below 20 (SCHEMA rule 1, `meets_min_cell*`): use the pooled "
                    "rows instead.")
    CAV["window"] = ("Cross-app comparisons use COMMON_WINDOW only (Google Play, Arabic, usable reviews); Apple feeds "
                     "are snapshots and are excluded.")


# ============================================================================================== privacy + writing
def privacy_check(marts: dict, S: pd.DataFrame, checks: dict):
    """No forbidden column, no review id, no 6-word run of any review text in any mart string cell."""
    forbidden = {"text", "review_uid", "user", "user_name", "username", "author", "review_id", "reply_text",
                 "dev_reply", "notes", "verdict", "short_reason"}
    hexrun = re.compile(r"[0-9a-f]{16,}")
    uids = set(S.review_uid)
    cells = set()
    for name, df in marts.items():
        bad = forbidden & set(df.columns)
        assert not bad, f"{name} has forbidden columns {bad}"
        for c in df.columns:
            if df[c].dtype == object or str(df[c].dtype) in ("str", "string"):
                for v in df[c].dropna().unique():
                    s = str(v)
                    assert not hexrun.search(s), f"{name}.{c} holds a long hex run (review id?)"
                    assert not any(u in s for u in uids), f"{name}.{c} holds a silver review uid"
                    cells.add(s)

    def shingles(t: str, k: int) -> set:
        w = t.split()
        return {" ".join(w[i:i + k]) for i in range(len(w) - k + 1)}

    mart_sh6 = set().union(*(shingles(AT.normalize(s), 6) for s in cells)) if cells else set()
    T = pd.read_parquet(REV / "reviews.parquet", columns=["text"])
    hits = 0
    for t in T.text.dropna():
        w = AT.normalize(t).split()
        if any(" ".join(w[i:i + 6]) in mart_sh6 for i in range(len(w) - 5)):
            hits += 1
    del T
    checks["privacy"] = dict(string_cells=len(cells), review_texts_sharing_a_6word_run_with_a_mart=hits,
                             silver_uids_checked=len(uids))
    assert hits == 0, "a mart string shares a 6-word run with a review text"


def write_parquet(df: pd.DataFrame, path: Path):
    t = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(t, path, compression="zstd", compression_level=9, write_statistics=True)


def finalize(df: pd.DataFrame) -> pd.DataFrame:
    """Stable dtypes: datetimes -> timestamp[ms]; float32 -> float64."""
    df = df.copy()
    for c in df.columns:
        if str(df[c].dtype).startswith("datetime64"):
            df[c] = df[c].astype("datetime64[ms]")
        elif df[c].dtype == np.float32:
            df[c] = df[c].astype(np.float64)
    return df


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # -I ignores PYTHONIOENCODING; the Windows console is not UTF-8
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(MARTS_OUT))
    ap.add_argument("--checks-json", default=None, help="optional file for the checks, input and mart hashes")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    checks: dict = {}
    apps = load_apps()
    C, Dts = load_corpus(checks)
    check_against_scorecard(C, checks)
    S = load_silver(Dts, checks)
    del Dts
    set_texts(C, S, checks)
    marts: dict[str, pd.DataFrame] = {}
    marts["mart_churn_friction_mix"] = build_mix(C, apps, checks)
    marts["mart_churn_driver_models"], fits = build_drivers(C, S, checks)
    draws = paired_bootstrap(S, checks)
    marts["mart_churn_driver_robustness"] = build_robustness(fits, S, draws, checks)
    marts["mart_churn_fix_first"] = build_fix_first(C, apps, checks)
    marts["mart_churn_cx_proxies"] = build_proxies(C, apps, checks)
    marts["mart_churn_limits"] = build_limits()
    marts["mart_churn_headlines"] = build_headlines(marts, checks)
    marts = {k: finalize(v) for k, v in marts.items()}
    privacy_check(marts, S, checks)
    manifest = {"built_by": "scripts/build_marts_churn_drivers.py (C1)", "config": CONFIG, "marts": {}, "inputs": {},
                "checks": checks}
    for name in sorted(marts):
        df = marts[name]
        p = out / f"{name}.parquet"
        write_parquet(df, p)
        manifest["marts"][name] = dict(rows=int(len(df)), cols=int(df.shape[1]), sha256=sha256(p))
        print(f"[write] {name:34s} {len(df):5d} rows x {df.shape[1]:3d} cols  sha256 {manifest['marts'][name]['sha256'][:16]}")
    for f in [PRED, REV / "reviews.parquet", REV / "apps.csv", SPLITS, A6_CONFIG, SCORECARD,
              ROOT / "scripts" / "common_window.py", ROOT / "scripts" / "ar_text.py"] + OOF_FILES + \
            sorted(SILVER_DIR.glob("*.jsonl")):
        manifest["inputs"][f.relative_to(ROOT).as_posix()] = sha256(f)
    manifest["environment"] = {m: importlib.metadata.version(m) for m in
                               ("pandas", "numpy", "pyarrow", "statsmodels", "scipy")}
    manifest["environment"]["python"] = sys.version.split()[0]
    if a.checks_json:
        Path(a.checks_json).write_text(json.dumps(manifest, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print("checks:", json.dumps(checks, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
