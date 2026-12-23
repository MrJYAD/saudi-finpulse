"""A8b marts: review-label marts for the FinPulse app (Tab 1 churn radar, Tab 3 bridge review side, escalation flag).

Aggregation follows the AUDIT-F rules (work-logs/AUDIT-F.md section 5; PASS-WITH-FIXES):
  * no expected counts (sum of calibrated p) for rare classes: they overstate them 1.3-3.7x on val+test_silver;
  * rage-quit = P(active_quit) > 0.75 (population precision about 0.93); exit intent = P(quit) + P(considering) > 0.75;
  * crash / payment-failure / complaint trends = mean calibrated probability (sum p / n), a common-class measure;
  * escalation and competitor migration = Claude-verified candidate lists only (never model counts);
  * not shown: considering_switch alone, prefers_this_over_competitor, hidden / unclear fees.
Every rule and threshold sits in CONFIG below. Every mart row carries `aggregation` and `config_id`; the manifest
stores the whole CONFIG.

Inputs (all read-only):
  models/a6/20261223-071506/out/predictions/a6_corpus_predictions.parquet  A6 MARBERTv2 (run marbertv2_s2026):
        per head the predicted class, its confidence and the calibrated class probabilities (142,603 usable reviews;
        test_human and its 8 near-duplicate siblings are not in it).
  data/processed/reviews/reviews.parquet  app, store, date, stars, app_version. The PII-masked `text` is read IN MEMORY
        only (candidate regexes, alias match, privacy self-check); no text, user name or review id reaches a mart.
  data/processed/reviews/apps.csv, app_coverage.csv; releases.parquet (consistency check only)
  data/processed/aliases/aliases.csv through scripts/ar_text.py (FIX-C match_policy)
  data/processed/labeling/verified_candidates/{escalation_sama,migration_competitor}_verified.csv  the local-only
        verification pass (uid, verdict, short reason; no text; gitignored; never shipped)
  data/processed/marts/mart_bridge_calendar_weeks.parquet, mart_law_calendar.parquet (A8a)
  data/processed/laws/law_decisions.parquet; articles.parquet (law text parsed in memory for the no-law-text check only)
  data/reference/law_attribution/mcp_verification_a8b.csv  hand-written Saudi Laws MCP log (verdicts, no law text)
  models/a6/20261223-071506/runs/marbertv2_s2026/preds.npz  test_silver/val labels (calibration-in-the-large check)

Marts (Google Play, Arabic, usable reviews in COMMON_WINDOW unless a row says otherwise; every number has its n):
  mart_review_ragequit_weekly       app x Sun-Sat week: rage-quit index P(active_quit) > 0.75, exit intent, stars
  mart_review_post_update_events    app x version change x metric: 14 days after vs 30 days before (all Play coverage)
  mart_review_post_update_summary   basis x app x metric: mean per-event change with bootstrap CI, significant spikes
  mart_review_migration_matrix      reviewed app -> named app: VERIFIED stated moves / comparisons, n and precision
  mart_review_migration_sankey      Sankey links of the verified named flows, app level and app-type level
  mart_review_unmet_needs           app x need (NBO): argmax prevalence and need mix with CIs, rank, lift vs market
  mart_review_escalation_monthly    app x month: verified SAMA / outside-body complaints + severe complaint flag + laws
  mart_review_escalation_law_refs   complaint type x law article (MCP-checked; MCP citation strings, no law text)
  mart_review_bridge_weekly         app x Sun-Sat week: payment-failure mean probability + mart_bridge_calendar_weeks
  mart_review_bridge_peak_test      payday / post-payday / Ramadan / Eid / POS-peak weeks: GLMs + per-app descriptives
  mart_review_app_scorecard         app x measure: friction mix, churn mix, summary measures, stars, n, rank, tests
  mart_review_headlines             key findings, each with n and CI, rebuilt from the marts
Determinism: sorted rows, fixed dtypes, seeded bootstraps, single-threaded BLAS, no timestamps in any output.
Usage: .venv\\Scripts\\python.exe -I scripts\\build_marts_a8b.py [--out DIR] [--no-duckdb]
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
import shutil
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
from sklearn.preprocessing import SplineTransformer

import ar_text as AT          # scripts/ar_text.py: normalize() + the FIX-C alias matcher (match_policy)
import common_window as CW    # scripts/common_window.py: COMMON_WINDOW, filter_common()

FRICTION_PROBLEMS = ["login_otp_nafath_lock", "transfer_payment_card_fail", "app_crash_slow_bug", "fees_charges_refund",
                     "credit_decision_limit", "customer_service_unresolved", "feature_missing_request", "other_problem"]
NEEDS = ["instant_finance_bnpl", "cheaper_fx_international_transfer", "cards_cashback_rewards",
         "limits_bills_autopay_controls", "other_need"]

# =====================================================================================================================
# CONFIG: every rule and threshold of this build (AUDIT-F section 5 applied). Edit here only.
# =====================================================================================================================
CONFIG = {
    "config_id": "A8b-2026-12-23 AUDIT-F rules (PASS-WITH-FIXES)",
    # Measure = a class set inside one head + an aggregation rule:
    #   "mean_prob" = mean calibrated probability per cell (sum p / n). Common classes only: sum p / silver count is
    #                 0.96-1.07 for them (AUDIT-F section 3). CIs: t interval on the per-review probabilities.
    #   "argmax"    = share of reviews whose predicted class is in the set. CIs: Wilson.
    #   "threshold" = share of reviews with P(class set) > threshold (strictly greater). CIs: Wilson.
    # Rare classes never use mean_prob (AUDIT-F F1: SAMA, considering, sharia, credit, fees, prefers).
    "measures": {
        "complaint": {"head": "friction", "classes": FRICTION_PROBLEMS, "rule": "mean_prob"},
        "crash_bug": {"head": "friction", "classes": ["app_crash_slow_bug"], "rule": "mean_prob"},
        "crash_bug_argmax": {"head": "friction", "classes": ["app_crash_slow_bug"], "rule": "argmax"},
        "transfer_fail": {"head": "friction", "classes": ["transfer_payment_card_fail"], "rule": "mean_prob"},
        "transfer_fail_argmax": {"head": "friction", "classes": ["transfer_payment_card_fail"], "rule": "argmax"},
        "transfer_fail_hard": {"head": "friction", "classes": ["transfer_payment_card_fail"], "rule": "threshold",
                               "threshold": 0.75},                      # population precision 1.00 at > 0.75
        "fees": {"head": "friction", "classes": ["fees_charges_refund"], "rule": "argmax"},
        "quit": {"head": "churn_intent", "classes": ["active_quit"], "rule": "threshold", "threshold": 0.75},
        "exit_intent": {"head": "churn_intent", "classes": ["active_quit", "considering_switch"], "rule": "threshold",
                        "threshold": 0.75},                             # "quit or considering"; never considering alone
        "any_need": {"head": "unmet_need", "classes": NEEDS, "rule": "argmax"},
    },
    "mix_rule": "argmax",            # friction mix, churn mix (satisfied / frustrated / quit-or-considering), need mix
    # Verified candidate lists (Claude Opus reading of the masked text under RUBRIC v1.3; local-only files).
    "verified": {
        "dir": "data/processed/labeling/verified_candidates",
        "escalation_file": "escalation_sama_verified.csv",
        "migration_file": "migration_competitor_verified.csv",
        "count_verdicts": ["confirmed"],          # strict: ambiguous and rejected rows are not counted
        # Confirmed migration rows whose reason says the reviewer moves / switches (the others praise the other app,
        # ask for parity with it, or call this app worse than it): shown as verified_move_count beside the total.
        "move_reason_codes": ["moving_to"],
        # SAMA candidates in COMMON_WINDOW = argmax SAMA, or P(SAMA) >= sama_gate_p with a named outside body
        # (AUDIT-F gate), or a named body together with a complaint verb (regex-only recall probe).
        "sama_gate_p": 0.4,
        # Migration candidates in COMMON_WINDOW = competitor argmax praises_or_moving_to_competitor with >= 1 alias
        # hit of another app (ar_text.load_alias_patterns / competitor_hits).
    },
    "ci_level": 0.95,
    "ci_method": "wilson",           # binary shares: "wilson" | "jeffreys"; mean_prob: t interval; differences:
                                     # Newcombe hybrid score (binary) or Welch (mean_prob)
    "min_cell_n": 20,                # SCHEMA rule 1: publish a rate only when n >= 20 (`meets_min_cell`)
    "fdr_q": 0.05,                   # Benjamini-Hochberg level, within each family of tests
    "bootstrap": {"n": 2000, "seed": 20261223, "min_events": 5},
    "ragequit": {"trailing_weeks": 4, "min_cell_n_trailing": 200},     # AUDIT-F: 4-week windows, n >= 200
    "post_update": {"pre_days": 30, "post_days": 14, "min_version_reviews": 5, "min_window_n": 50,   # AUDIT-F >= 50
                    "metrics": ["complaint", "crash_bug", "crash_bug_argmax", "transfer_fail", "quit", "stars"]},
    "unmet": {"min_app_n": 300},     # AUDIT-F: n >= 300 reviews per bank
    "escalation": {
        "components": ["sama", "fees", "transfer_fail"],   # sama = verified; fees / transfer_fail = friction argmax
        "min_month_n": 20,            # an app-month is tested only with >= 20 reviews
        "min_baseline_months": 6,     # the spike test needs >= 6 tested months of the app
        "min_severe_count": 5,        # a cluster / spike needs >= 5 severe reviews
        "min_sama_verified": 1,       # red = flagged and >= 1 verified complaint to SAMA / an outside body
        "component_z": 1.96,          # a component is a driver when its own z >= this
        "cite_per_component": 3, "cite_levels": ["relevant"],
        "candidate_top_k": 8,         # the classifier's top-k high-tier articles per group must be in the MCP log
        "law_min_relevance": 0.7,
        "law_questions": {"sama_escalation": ["q_dispute_timeline", "q_consumer_protection"],
                          "fees": ["q_fee_transparency", "q_consumer_protection"],
                          "transfer_failure": ["q_service_availability", "q_compensation", "q_dispute_timeline"]},
        "component_law_group": {"sama": "sama_escalation", "fees": "fees", "transfer_fail": "transfer_failure"},
    },
    "bridge": {"measure": "transfer_fail", "robustness_measure": "transfer_fail_argmax",
               "high_precision_measure": "transfer_fail_hard", "trailing_weeks": 4, "spline_knots": 4,
               "sensitivity_drop_top_weeks": 2},
    "include_test_human_local_predictions": False,   # True adds the 308 locally scored test_human (+siblings) rows
}

# ---------------------------------------------------------------------------------------------------------- paths
RUN = ROOT / "models" / "a6" / "20261223-071506"
PRED = RUN / "out" / "predictions" / "a6_corpus_predictions.parquet"
PRED_TH = RUN / "test_human_local" / "a6_test_human_predictions.parquet"
PREDS_NPZ = RUN / "runs" / "marbertv2_s2026" / "preds.npz"
REV = ROOT / "data" / "processed" / "reviews"
MARTS_IN = ROOT / "data" / "processed" / "marts"
LAWS = ROOT / "data" / "processed" / "laws"
ALIASES = ROOT / "data" / "processed" / "aliases" / "aliases.csv"
MCP_REF = ROOT / "data" / "reference" / "law_attribution" / "mcp_verification_a8b.csv"
VER_DIR = ROOT / CONFIG["verified"]["dir"]
VER_SAMA = VER_DIR / CONFIG["verified"]["escalation_file"]
VER_MIG = VER_DIR / CONFIG["verified"]["migration_file"]
DB = ROOT / "finpulse.duckdb"
BACKUP = ROOT / "work-logs" / "A8b-backup"
HUMAN_REPORT = ROOT / "reports" / "human-verification.json"   # A13: written by scripts/score_verified.py
BUILT_BY = "scripts/build_marts_a8b.py (A8b)"

HEADS = ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"]
MARKET = "ALL_APPS"
WIN_LO, WIN_HI = pd.Timestamp(CW.COMMON_WINDOW[0]), pd.Timestamp(CW.COMMON_WINDOW[1])
REVIEW_WINDOW = (f"COMMON_WINDOW {CW.COMMON_WINDOW[0]}..{CW.COMMON_WINDOW[1]}: Google Play, Arabic, usable reviews "
                 "(common_window.filter_common)")
ALPHA = 1 - CONFIG["ci_level"]
ZCRIT = float(stats.norm.ppf(1 - ALPHA / 2))

# Named outside body and complaint verb (AUDIT-F f7_thresholds.py / f9_sama_recall.py), on ar_text.normalize() text
BODY = re.compile(r"(ساما|(^|\s)[وبلف]?ل?سما(\s|$)|بنك (السعودي )?المركزي|المركزي السعودي|مؤسسه النقد|موسسه النقد|"
                  r"حمايه المستهلك|وزاره التجاره|وزاره الماليه|النيابه|الشرطه|محكمه|دعوي|دعوه قضائيه|قضيه|محامي|"
                  r"الجهات (المختصه|المعنيه|الرسميه)|sama|central bank)")
VERB = re.compile(r"(شكوي|شكوى|شكاوي|اشتكي|اشتكيت|بشتكي|راح اشتكي|ابلغ|بلغت|بلاغ|رفعت|برفع|ارفع|سارفع|سأرفع|قدمت|بقدم|اقدم|"
                  r"تقدمت)")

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
    "satisfied": "Satisfied (incl. neutral)",
    "frustrated_staying": "Frustrated, staying",
    "exit_intent_argmax": "Quit or considering a switch",
    "instant_finance_bnpl": "Instant finance / BNPL",
    "cheaper_fx_international_transfer": "Cheaper FX / international transfer",
    "cards_cashback_rewards": "Cards / cashback / rewards",
    "limits_bills_autopay_controls": "Limits / bills / autopay / controls",
    "other_need": "Other need (incl. SME / merchant tools, merged at training)",
}
MEASURE_LABEL = {
    "complaint": "Any complaint: mean P(friction other than no_problem)",
    "crash_bug": "App crash / slowness / bug: mean probability",
    "crash_bug_argmax": "App crash / slowness / bug: argmax share (robustness)",
    "transfer_fail": "Transfer / payment / card failure: mean probability",
    "transfer_fail_argmax": "Transfer / payment / card failure: argmax share",
    "transfer_fail_hard": "Transfer / payment / card failure: P > 0.75 (high-precision list)",
    "fees": "Fees / charges / refund: argmax share",
    "quit": "Rage-quit index: P(active_quit) > 0.75",
    "exit_intent": "Quit or considering a switch: P(quit) + P(considering) > 0.75",
    "any_need": "Any unmet need: argmax share",
    "stars": "Average stars (1-5)",
}
LAW_GROUP_LABEL = {"sama_escalation": "Complaint to SAMA or another outside authority",
                   "fees": "Fees and charges",
                   "transfer_failure": "Failed or stuck transfers, payments and cards"}
# human-readable citation labels (A10): the source of the law text and how each article was checked
BOE_URL_PREFIX = "https://laws.boe.gov.sa/"
CITATION_SOURCE = "Bureau of Experts at the Council of Ministers (laws.boe.gov.sa)"
MCP_CHECK_LABEL = {("verified", "read_law_tool"): "verified: article read in the Saudi Laws MCP",
                   ("verified", "search_laws_tool"): "verified: found by search in the Saudi Laws MCP"}
EVIDENCE = {
    "sama": "verified by reading each candidate (see verified precision); candidate recall is not measured",
    "fees": "friction argmax; test_silver F1 0.750 [0.400, 0.941] on 9 positives",
    "transfer_fail": "friction argmax; population precision 0.85 [0.64, 0.94] (AUDIT-F)",
}

CAV = {
    # A13: the silver 4-head mean must stay the first "4-head mean" in this text (export_space_data.py parses it).
    # human_check_caveat() fails the build if the human-verified numbers below differ from reports/human-verification.json.
    "model": ("Labels are predictions of the A6 fine-tuned MARBERTv2 (run marbertv2_s2026), not human labels: test_silver "
              "headline macro-F1 0.767 [0.720, 0.879] (one test row drives that CI; the 4-head mean is 0.834 [0.775, "
              "0.874]; n = 250, Claude-silver references, so agreement is an upper bound). Against human-verified labels "
              "(200 of the 300 test_human reviews, checked with the Claude Opus answers pre-filled, so also an upper "
              "bound: anchoring) the headline is 0.753 [0.695, 0.805] and the 4-head mean 0.784 [0.730, 0.828]; unmet "
              "need is the weak question there (0.545 [0.399, 0.699]), and escalation has no human-verified score (no "
              "SAMA case among the 200; reports/human-verification.md). Probabilities are top-label calibrated only, so "
              "rare classes are counted with thresholds or argmax, never as summed probabilities (AUDIT-F)."),
    "quit": ("Rage-quit index = reviews with P(active_quit) > 0.75: population precision 0.93 [0.70, 0.99] but CV recall "
             "about 0.66, so it under-counts by about 20-35%: an index, not prevalence. Quit or considering = "
             "P(quit) + P(considering) > 0.75 (CV P 0.92, R 0.80); considering_switch alone is never shown."),
    "cells": ("Do not publish a rate whose n is below 20 (SCHEMA rule 1, `meets_min_cell`): use the trailing or "
              "window totals instead."),
    "window": ("Cross-app comparisons use COMMON_WINDOW only (Google Play, Arabic, usable reviews); Apple feeds are "
               "snapshots and are excluded."),
    "verified_sama": ("Escalation counts are VERIFIED counts: every model / regex candidate was read once by Claude Opus "
                      "under RUBRIC v1.3 section 6 (same-family judging, not a human check). Only `confirmed` reviews "
                      "count. Candidates miss reviews the model scored low without the keyword pattern, so counts are "
                      "lower bounds (expected model recall about 0.7-0.8)."),
    "verified_migration": ("Flows are VERIFIED stated moves and comparisons in reviews, not observed account switches or "
                           "market flows: each candidate (competitor argmax praises_or_moving with an alias hit of "
                           "another app) was read once by Claude Opus under RUBRIC v1.3 section 4 and its destination "
                           "app checked. Reviews whose competitor name the alias file does not match (barq as a bare "
                           "word, unnamed 'other banks') are not candidates, so counts are lower bounds."),
    "post_update": ("A version change is the first Play review carrying a new version string (>= 5 reviews, not stale, "
                    "not left-censored; AUDIT-A D6), so the date is a lower bound on adoption, not the store release "
                    "date. Windows of frequent releases overlap (is_isolated marks events with no other release in "
                    "either window). Before/after differences are associations, not causal effects. Some forced-update "
                    "annoyances land in the crash class (AUDIT-L D3)."),
    "law": ("Law references: law_decisions (zero-shot jeb article scores) supplies the candidates and each cited article "
            "was read through the Saudi Laws MCP; only articles judged relevant are cited. The classifier's precision on "
            "these questions is low (FIX-C: fee 1/10, service 1/10, compensation 2/10 in its top 10), so most cited "
            "articles rank below its top 8. Applicability to an app depends on its licence type. SAMA's own rules and "
            "circulars (e.g. its consumer protection principles) are not in the corpus. Not legal advice."),
    "bridge": ("Failure measure = mean probability that a review's main problem is a transfer / payment / card failure: "
               "it measures complaints, not system failure counts. Wallets dominate this class and barq's review share "
               "grew fast, so market series use fixed app weights (market_fixed_weight) and the tests use app fixed "
               "effects. Two Ramadans fall in the window (1446H at its very start)."),
    "needs": ("Needs use the argmax class (AUDIT-F: test macro-F1 0.71; sum p / silver 1.01-1.08). sme_merchant_tools is "
              "not modelled (merged into other_need); cards_cashback_rewards is the weakest class (test F1 0.40, n = 2). "
              "Read a bank only when n >= 300 reviews (`meets_min_app_n`). NBO = next best offer: a need voiced in "
              "reviews, not measured demand."),
}


# ======================================================================================================== helpers
def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stable_seed(key: str) -> int:
    return (int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16) + CONFIG["bootstrap"]["seed"]) % (2 ** 32)


def week_key(d: pd.Series) -> pd.Series:
    """Sunday of the Sun-Sat week (the documented Tab 3 key; DuckDB: review_date - dayofweek(review_date))."""
    return d - pd.to_timedelta((d.dt.day_of_week + 1) % 7, unit="D")


def month_key(d: pd.Series) -> pd.Series:
    return d.dt.to_period("M").dt.to_timestamp()


def ci_prop(x, n):
    """CI for a proportion x/n: Wilson score or Jeffreys (beta)."""
    x = np.atleast_1d(np.asarray(x, dtype=float))
    n = np.atleast_1d(np.asarray(n, dtype=float))
    x, n = np.broadcast_arrays(x, n)
    ok = n > 0
    ns = np.where(ok, n, 1.0)
    p = np.clip(np.where(ok, x / ns, 0.0), 0.0, 1.0)
    if CONFIG["ci_method"] == "wilson":
        z2 = ZCRIT ** 2
        den = 1 + z2 / ns
        c = (p + z2 / (2 * ns)) / den
        h = ZCRIT * np.sqrt(p * (1 - p) / ns + z2 / (4 * ns * ns)) / den
        lo, hi = np.clip(c - h, 0, 1), np.clip(c + h, 0, 1)
    elif CONFIG["ci_method"] == "jeffreys":
        xx = np.clip(x, 0, ns)
        lo = np.where(xx > 0, stats.beta.ppf(ALPHA / 2, xx + 0.5, ns - xx + 0.5), 0.0)
        hi = np.where(xx < ns, stats.beta.ppf(1 - ALPHA / 2, xx + 0.5, ns - xx + 0.5), 1.0)
    else:
        raise ValueError(f"unknown ci_method {CONFIG['ci_method']!r}")
    return np.where(ok, lo, np.nan), np.where(ok, hi, np.nan)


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
    """Difference pa - pb with the Newcombe hybrid score interval (built on ci_prop)."""
    pa, pb = np.atleast_1d(rate(xa, na)), np.atleast_1d(rate(xb, nb))
    la, ua = ci_prop(xa, na)
    lb, ub = ci_prop(xb, nb)
    d = pa - pb
    return d, d - np.sqrt((pa - la) ** 2 + (ub - pb) ** 2), d + np.sqrt((ua - pa) ** 2 + (pb - lb) ** 2)


def two_prop_p(xa, na, xb, nb, alternative="two-sided"):
    xa, na, xb, nb = (np.atleast_1d(np.asarray(v, dtype=float)) for v in (xa, na, xb, nb))
    ok = (na > 0) & (nb > 0)
    pa, pb = rate(xa, na), rate(xb, nb)
    pool = np.where(ok, (xa + xb) / np.where(ok, na + nb, 1.0), np.nan)
    se = np.sqrt(pool * (1 - pool) * (1 / np.where(ok, na, 1.0) + 1 / np.where(ok, nb, 1.0)))
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (pa - pb) / se
    p = stats.norm.sf(z) if alternative == "greater" else 2 * stats.norm.sf(np.abs(z))
    p = np.where(ok & (se == 0), 1.0, p)      # se = 0 only when both rates are 0 or both are 1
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
    p = np.where(ok & (se == 0), np.where(d == 0, 1.0, 0.0), p)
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


# ===================================================================================================== measure rules
def cls_cols(head: str, classes: list[str]) -> list[str]:
    return [f"{head}__{c}" for c in classes]


def is_binary(name: str) -> bool:
    return CONFIG["measures"][name]["rule"] != "mean_prob"


def rule_text(name: str) -> str:
    s = CONFIG["measures"][name]
    if s["rule"] == "mean_prob":
        return f"{name}: mean calibrated probability"
    if s["rule"] == "argmax":
        return f"{name}: argmax share"
    return f"{name}: share with P > {s['threshold']}"


def mvec(D: pd.DataFrame, name: str) -> np.ndarray:
    """Per-review value of a measure under its rule (probability for mean_prob, 0/1 otherwise)."""
    s = CONFIG["measures"][name]
    if s["rule"] == "argmax":
        return D[s["head"]].isin(s["classes"]).to_numpy(np.float64)
    p = D[cls_cols(s["head"], s["classes"])].to_numpy(np.float64).sum(axis=1)
    if s["rule"] == "mean_prob":
        return np.clip(p, 0.0, 1.0)
    if s["rule"] == "threshold":
        return (p > float(s["threshold"])).astype(np.float64)
    raise ValueError(f"unknown rule {s['rule']!r}")


def est_ci(binary: bool, s1, s2, n):
    """(estimate, lo, hi) for a share (Wilson) or a mean probability (t interval, clipped to [0, 1])."""
    if binary:
        lo, hi = ci_prop(s1, n)
        return rate(s1, n), lo, hi
    m, lo, hi, _ = mean_ci(s1, s2, n)
    return m, np.clip(lo, 0, 1), np.clip(hi, 0, 1)


def diff_ci(binary: bool, a: tuple, b: tuple):
    """a - b for (s1, s2, n) tuples: (diff, lo, hi, two-sided p). Newcombe + z test, or Welch."""
    if binary:
        d, lo, hi = newcombe(a[0], a[2], b[0], b[2])
        return d, lo, hi, two_prop_p(a[0], a[2], b[0], b[2])
    ma, _, _, va = mean_ci(*a)
    mb, _, _, vb = mean_ci(*b)
    return welch(ma, va, a[2], mb, vb, b[2])


# ============================================================================================================ inputs
def load_corpus(checks: dict) -> tuple[pd.DataFrame, dict]:
    P = pd.read_parquet(PRED)
    assert len(P) == 142603 and P.review_uid.is_unique, "unexpected corpus prediction file"
    if CONFIG["include_test_human_local_predictions"]:
        T = pd.read_parquet(PRED_TH)
        assert list(T.columns) == list(P.columns), "test_human prediction columns differ"
        assert not (set(T.review_uid) & set(P.review_uid))
        P = pd.concat([P, T], ignore_index=True)
    R = pd.read_parquet(REV / "reviews.parquet", columns=["review_uid", "app_key", "store", "review_date", "rating",
                                                          "app_version", "lang_flag", "is_low_content"])
    D = P.merge(R, on="review_uid", how="left", validate="1:1")
    assert D.app_key.notna().all(), "prediction rows without a review"
    D["review_date"] = pd.to_datetime(D.review_date).dt.normalize().astype("datetime64[ns]")
    heads, prob_err, agree = {}, {}, {}
    for h in HEADS:
        cols = [c for c in P.columns if c.startswith(h + "__")]
        heads[h] = [c.split("__", 1)[1] for c in cols]
        arr = D[cols].to_numpy(np.float64)
        prob_err[h] = float(np.abs(arr.sum(axis=1) - 1).max())
        agree[h] = float((np.array(heads[h])[arr.argmax(axis=1)] == D[h].to_numpy()).mean())
        assert prob_err[h] < 1e-4 and agree[h] == 1.0, (h, prob_err[h], agree[h])
    assert heads["friction"][:-1] == FRICTION_PROBLEMS and heads["unmet_need"][:-1] == NEEDS
    D = D.sort_values("review_uid", kind="mergesort").reset_index(drop=True)
    checks["corpus"] = dict(rows=int(len(D)), apps=int(D.app_key.nunique()),
                            store_counts=D.store.value_counts().sort_index().to_dict(),
                            lang_ar_share=float((D.lang_flag == "ar").mean()), low_content_rows=int(D.is_low_content.sum()),
                            prob_sum_max_abs_err=prob_err, label_equals_argmax=agree,
                            include_test_human_local=CONFIG["include_test_human_local_predictions"])
    return D, heads


def test_human_gap(checks: dict):
    """Reviews missing from the corpus predictions that fall in COMMON_WINDOW on Play (per app)."""
    if CONFIG["include_test_human_local_predictions"]:
        return
    T = pd.read_parquet(PRED_TH, columns=["review_uid"])
    R = pd.read_parquet(REV / "reviews.parquet", columns=["review_uid", "app_key", "store", "review_date", "lang_flag",
                                                          "is_low_content"])
    j = CW.filter_common(T.merge(R, on="review_uid", how="left", validate="1:1"))
    checks["test_human_gap_common_window"] = dict(rows_excluded_total=int(len(T)), rows_in_common_window=int(len(j)),
                                                  by_app=j.app_key.value_counts().sort_index().to_dict())


def human_check_caveat(checks: dict):
    """A13: CAV["model"] quotes the human VERIFY round; stop the build if reports/human-verification.json disagrees."""
    hv = json.loads(HUMAN_REPORT.read_text(encoding="utf-8"))
    w = hv["scores"]["model_vs_human_w"]
    fmt = lambda v, ci: f"{v:.3f} [{ci[0]:.3f}, {ci[1]:.3f}]"
    quoted = {"headline": fmt(w["headline"]["value"], w["headline"]["ci"]),
              "four_head": fmt(w["four_head"]["value"], w["four_head"]["ci"]),
              "unmet_need": fmt(w["unmet_need"]["macro_f1"], w["unmet_need"]["macro_f1_ci"])}
    for k, s in quoted.items():
        assert s in CAV["model"], f"the model caveat does not quote the human-verified {k} {s}"
    st, sama = hv["status"], next(r for r in hv["rare"] if r["key"] == "sama")
    assert not st["partial"] and (st["verified"], hv["design"]["population"]) == (200, 300), st
    assert sama["support"] == 0 and w["escalation"]["macro_f1"] is None, "the caveat says escalation has no human score"
    assert "20261223-071506" in hv["inputs"]["predictions"], "the human check scored another A6 run"
    checks["human_verified_caveat"] = dict(verified=st["verified"], of=hv["design"]["population"], **quoted)


def load_apps() -> tuple[pd.DataFrame, pd.DataFrame]:
    apps = pd.read_csv(REV / "apps.csv")[["app_key", "display_name", "type"]].rename(
        columns={"display_name": "app_name", "type": "app_type"}).sort_values("app_key").reset_index(drop=True)
    cov = pd.read_csv(REV / "app_coverage.csv")
    cov = cov[cov.store == "play"].set_index("app_key")
    cov["first_review_date"] = pd.to_datetime(cov.first_review_date)
    cov["first_full_month"] = pd.to_datetime(cov.first_full_month.astype(str) + "-01")
    return apps, cov


def window_weeks() -> pd.DatetimeIndex:
    first = WIN_LO + pd.Timedelta(days=(6 - WIN_LO.day_of_week) % 7)       # first Sunday on/after the window start
    last_sat = WIN_HI - pd.Timedelta(days=(WIN_HI.day_of_week - 5) % 7)     # last Saturday on/before the window end
    return pd.date_range(first, last_sat - pd.Timedelta(days=6), freq="7D")


def window_months() -> pd.DatetimeIndex:
    return pd.date_range(WIN_LO, WIN_HI, freq="MS")


def app_cols(df: pd.DataFrame, apps: pd.DataFrame, key: str = "app_key") -> pd.DataFrame:
    m = apps.set_index("app_key")
    df["app_name"] = df[key].map(m.app_name).fillna("All 18 apps")
    df["app_type"] = df[key].map(m.app_type).fillna("all")
    return df


def common_meta(df: pd.DataFrame, aggregation: str, definition: str, caveat: str) -> pd.DataFrame:
    df["aggregation"] = aggregation
    df["config_id"] = CONFIG["config_id"]
    df["definition"] = definition
    df["caveat"] = caveat
    return df


def text_of(C: pd.DataFrame) -> list[str]:
    """Normalised masked text of C's rows, in C's order (memory only)."""
    T = pd.read_parquet(REV / "reviews.parquet", columns=["review_uid", "text"])
    T = C[["review_uid"]].merge(T, on="review_uid", how="left", validate="1:1")
    assert T.text.notna().all()
    return [AT.normalize(t) for t in T.text]


# ========================================================================================== verified candidate lists
def candidate_sets(C: pd.DataFrame, norm: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The two candidate lists the verification pass must cover (COMMON_WINDOW rows of C)."""
    p = C["escalation__mentions_sama_or_formal_complaint"].to_numpy(np.float64)
    body = np.array([bool(BODY.search(t)) for t in norm])
    verb = np.array([bool(VERB.search(t)) for t in norm])
    s_arg = (C.escalation == "mentions_sama_or_formal_complaint").to_numpy()
    s_gate = (p >= CONFIG["verified"]["sama_gate_p"]) & body
    s_reg = body & verb
    S = pd.DataFrame({"review_uid": C.review_uid, "app_key": C.app_key, "src_argmax": s_arg, "src_gate": s_gate,
                      "src_regex": s_reg})[s_arg | s_gate | s_reg].reset_index(drop=True)
    rx, _ = AT.load_alias_patterns(ALIASES)
    hits = [sorted(AT.competitor_hits(t, a, rx)) for t, a in zip(norm, C.app_key)]
    praise = (C.competitor == "praises_or_moving_to_competitor").to_numpy()
    M = pd.DataFrame({"review_uid": C.review_uid, "app_key": C.app_key, "alias_hits": [";".join(h) for h in hits],
                      "is_praise_argmax": praise})
    M_all_praise = M[M.is_praise_argmax]
    M = M_all_praise[M_all_praise.alias_hits != ""].reset_index(drop=True)
    return S, M.assign(n_praise_argmax_app=M.app_key.map(M_all_praise.app_key.value_counts()))


def load_verified(S: pd.DataFrame, M: pd.DataFrame, checks: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    vs = pd.read_csv(VER_SAMA, dtype=str, keep_default_na=False)
    vm = pd.read_csv(VER_MIG, dtype=str, keep_default_na=False)
    for name, v, cand in (("escalation", vs, S), ("migration", vm, M)):
        assert v.review_uid.is_unique, f"{name}: duplicate uids in the verification file"
        miss = sorted(set(cand.review_uid) - set(v.review_uid))
        extra = sorted(set(v.review_uid) - set(cand.review_uid))
        assert not miss and not extra, (f"{name}: the verification file does not match today's candidate list "
                                        f"({len(miss)} unverified, {len(extra)} stale): re-run the verification pass")
        assert set(v.verdict) <= {"confirmed", "rejected", "ambiguous"}, name
        assert (v.set_index("review_uid").app_key.reindex(cand.review_uid).to_numpy() == cand.app_key.to_numpy()).all()
    keys = set(pd.read_csv(REV / "apps.csv").app_key) | {"other", "unnamed"}
    conf = vm[vm.verdict.isin(CONFIG["verified"]["count_verdicts"])]
    assert conf.verified_key.isin(keys).all() and not (conf.verified_key == conf.app_key).any()
    S = S.merge(vs[["review_uid", "verdict", "reason_code"]], on="review_uid", validate="1:1")
    M = M.merge(vm[["review_uid", "verdict", "verified_key", "reason_code"]], on="review_uid", validate="1:1")
    S["counted"] = S.verdict.isin(CONFIG["verified"]["count_verdicts"])
    M["counted"] = M.verdict.isin(CONFIG["verified"]["count_verdicts"])

    def prec(df):
        k, n = int(df.counted.sum()), int(len(df))
        lo, hi = ci_prop(k, n)
        len_ = int(df.verdict.isin(["confirmed", "ambiguous"]).sum())
        return dict(candidates=n, confirmed=k, ambiguous=int((df.verdict == "ambiguous").sum()),
                    rejected=int((df.verdict == "rejected").sum()), precision_strict=round(k / n, 4),
                    ci=[round(float(lo[0]), 4), round(float(hi[0]), 4)], precision_lenient=round(len_ / n, 4))

    S["source"] = np.select([S.src_argmax, S.src_gate], ["model_argmax", "model_gate_p>=0.4"], "regex_only")
    checks["verification"] = dict(
        escalation=dict(overall=prec(S), by_source={k: prec(g) for k, g in S.groupby("source", sort=True)},
                        files_sha256=sha256(VER_SAMA)),
        migration=dict(overall=prec(M), confirmed_keys=M[M.counted].verified_key.value_counts().sort_index().to_dict(),
                       destination_not_among_alias_hits=int(sum(k not in h.split(";") for k, h in
                                                                zip(M[M.counted].verified_key, M[M.counted].alias_hits))),
                       files_sha256=sha256(VER_MIG)))
    return S, M


# ================================================================================ 1. weekly rage-quit index (per app)
def fixed_weight_rows(panel: pd.DataFrame, weights: pd.Series, specs: dict, n_col: str) -> pd.DataFrame:
    """Market rows per week as fixed-weight averages of app rates (weights = each app's share of window reviews;
    apps with no review that week drop out and the rest are renormalised). specs: out_prefix -> (binary, s1, s2)."""
    rows = []
    for wk, g in panel.groupby("week_start", sort=True):
        g = g[g[n_col] > 0]
        w = g.app_key.map(weights).to_numpy(float)
        w = w / w.sum()
        r = {"week_start": wk, "n_apps": int(len(g)), n_col: int(g[n_col].sum())}
        n = g[n_col].to_numpy(float)
        for out, (binary, c1, c2) in specs.items():
            s1 = g[c1].to_numpy(float)
            m = s1 / n
            if binary:
                v = m * (1 - m) / n
            else:
                s2 = g[c2].to_numpy(float)
                v = np.where(n > 1, np.clip((s2 - s1 ** 2 / n) / np.maximum(n - 1, 1), 0, None), 0) / n
            est = float((w * m).sum())
            se = float(np.sqrt((w ** 2 * v).sum()))
            r[out], r[out + "_ci_lo"], r[out + "_ci_hi"] = est, max(0.0, est - ZCRIT * se), min(1.0, est + ZCRIT * se)
        rows.append(r)
    return pd.DataFrame(rows)


def build_ragequit_weekly(C: pd.DataFrame, apps: pd.DataFrame, cov: pd.DataFrame, checks: dict) -> pd.DataFrame:
    rq = CONFIG["ragequit"]
    k, min_tr = rq["trailing_weeks"], rq["min_cell_n_trailing"]
    weeks = window_weeks()
    W = C[C.week_start.isin(weeks)].copy()
    W["quit"] = mvec(W, "quit")
    W["exit_intent"] = mvec(W, "exit_intent")
    W["_s1"] = W.rating.astype(float)
    W["_s2"] = W._s1 ** 2
    cols = ["quit", "exit_intent", "_s1", "_s2"]
    g = W.groupby(["app_key", "week_start"], sort=True)
    a = g[cols].sum()
    a["n_reviews"] = g.size()
    idx = pd.MultiIndex.from_product([apps.app_key.tolist(), weeks], names=["app_key", "week_start"])
    a = a.reindex(idx, fill_value=0).reset_index()
    a["scope"] = "app"
    m = a.groupby("week_start", sort=True)[cols + ["n_reviews"]].sum().reset_index()
    m["app_key"], m["scope"] = MARKET, "market_pooled"
    m["n_apps_pool"] = m.week_start.map(a[a.n_reviews > 0].groupby("week_start").size()).fillna(0).astype(int)
    out = pd.concat([a, m], ignore_index=True).sort_values(["app_key", "week_start"], kind="mergesort").reset_index(drop=True)
    for c in cols + ["n_reviews"]:
        out[c + "_tr"] = out.groupby("app_key", sort=False)[c].transform(lambda s: s.rolling(k, min_periods=1).sum())
    out["n_weeks_trailing"] = out.groupby("app_key", sort=False).cumcount().clip(upper=k - 1) + 1
    first = out.app_key.map(cov.first_review_date)
    out["app_covered"] = np.where(out.scope == "app", out.week_start >= first, True).astype(bool)
    n, nt = out.n_reviews.to_numpy(float), out.n_reviews_tr.to_numpy(float)
    mk = out[out.scope == "market_pooled"]
    market_rate = float(mk.quit.sum() / mk.n_reviews.sum())
    res = pd.DataFrame({"scope": out.scope, "app_key": out.app_key, "week_start": out.week_start,
                        "week_end": out.week_start + pd.Timedelta(days=6), "app_covered": out.app_covered,
                        "n_apps": np.where(out.scope == "app", 1, out.n_apps_pool.fillna(0)).astype(int),
                        "n_reviews": out.n_reviews.astype(int), "meets_min_cell": n >= CONFIG["min_cell_n"]})
    for c in ("quit", "exit_intent"):
        x = out[c].to_numpy(float)
        lo, hi = ci_prop(x, n)
        res[f"{c}_count"] = x.astype(int)
        res[f"{c}_rate"], res[f"{c}_rate_ci_lo"], res[f"{c}_rate_ci_hi"] = rate(x, n), lo, hi
    res["quit_index_vs_market"] = 100 * res.quit_rate / market_rate
    res["market_quit_rate_window"] = market_rate
    s_m, s_lo, s_hi, _ = mean_ci(out._s1, out._s2, n)
    res["avg_stars"], res["avg_stars_ci_lo"], res["avg_stars_ci_hi"] = s_m, s_lo, s_hi
    res["trailing_weeks"] = k
    res["n_weeks_trailing"] = out.n_weeks_trailing.astype(int)
    res["n_reviews_trailing"] = nt.astype(int)
    res["meets_min_cell_trailing"] = nt >= min_tr
    for c in ("quit", "exit_intent"):
        x = out[f"{c}_tr"].to_numpy(float)
        lo, hi = ci_prop(x, nt)
        res[f"{c}_rate_trailing"], res[f"{c}_rate_trailing_ci_lo"], res[f"{c}_rate_trailing_ci_hi"] = rate(x, nt), lo, hi
    res["quit_index_vs_market_trailing"] = 100 * res.quit_rate_trailing / market_rate
    # fixed-weight market rows (weights = app shares of window reviews), weekly and trailing
    A = out[out.scope == "app"]
    wts = A.groupby("app_key").n_reviews.sum() / A.n_reviews.sum()
    fw = fixed_weight_rows(A, wts, {"quit_rate": (True, "quit", None), "exit_intent_rate": (True, "exit_intent", None)},
                           "n_reviews")
    At = A.assign(n_reviews=A.n_reviews_tr, quit=A.quit_tr, exit_intent=A.exit_intent_tr)
    fwt = fixed_weight_rows(At, wts, {"quit_rate_trailing": (True, "quit", None),
                                      "exit_intent_rate_trailing": (True, "exit_intent", None)}, "n_reviews")
    fw = fw.merge(fwt.drop(columns=["n_apps"]).rename(columns={"n_reviews": "n_reviews_trailing"}), on="week_start")
    fw["scope"], fw["app_key"], fw["app_covered"] = "market_fixed_weight", MARKET, True
    fw["week_end"] = fw.week_start + pd.Timedelta(days=6)
    fw["meets_min_cell"] = fw.n_reviews >= CONFIG["min_cell_n"]
    fw["meets_min_cell_trailing"] = fw.n_reviews_trailing >= min_tr
    fw["quit_index_vs_market"] = 100 * fw.quit_rate / market_rate
    fw["quit_index_vs_market_trailing"] = 100 * fw.quit_rate_trailing / market_rate
    fw["market_quit_rate_window"], fw["trailing_weeks"] = market_rate, k
    fw["n_weeks_trailing"] = res[res.scope == "market_pooled"].n_weeks_trailing.to_numpy()
    res = pd.concat([res, fw], ignore_index=True)
    for c in res.columns:
        if c.endswith(("_rate", "_ci_lo", "_ci_hi", "_trailing", "avg_stars", "_vs_market")) and res[c].dtype.kind == "f":
            res.loc[~res.app_covered.astype(bool), c] = np.nan
    res = app_cols(res, apps)
    res["review_window"] = REVIEW_WINDOW
    res = common_meta(res, f"{rule_text('quit')}; {rule_text('exit_intent')}; stars: mean", (
        "One row per app x full Sun-Sat week inside COMMON_WINDOW (2025-03-02..2026-11-28, 91 weeks), plus two market "
        "rows per week: market_pooled (all reviews pooled: totals) and market_fixed_weight (app rates averaged with fixed "
        "weights = each app's share of window reviews; use it for charts, since app mix moves the pooled series). "
        f"quit = rage-quit index: reviews with P(active_quit) > {CONFIG['measures']['quit']['threshold']} (the plan's hard "
        f"rule); exit_intent = P(active_quit) + P(considering_switch) > {CONFIG['measures']['exit_intent']['threshold']} "
        "('quit or considering'). Rates = count / n_reviews with "
        f"{int(100 * CONFIG['ci_level'])}% {CONFIG['ci_method']} CIs (fixed-weight rows: normal approximation). "
        f"*_trailing = the {k} weeks ending with this week pooled; read them when meets_min_cell_trailing "
        f"(n >= {min_tr}, AUDIT-F). quit_index_vs_market = 100 x rate / the pooled window rate. app_covered = false before "
        "the app's first Play review (vision_bank: 2025-10-25); rates are null there."),
        " ".join([CAV["quit"], CAV["model"], CAV["cells"], CAV["window"]]))
    cols_out = ["scope", "app_key", "app_name", "app_type", "week_start", "week_end", "app_covered", "n_apps", "n_reviews",
                "meets_min_cell", "quit_count", "quit_rate", "quit_rate_ci_lo", "quit_rate_ci_hi", "quit_index_vs_market",
                "market_quit_rate_window", "exit_intent_count", "exit_intent_rate", "exit_intent_rate_ci_lo",
                "exit_intent_rate_ci_hi", "avg_stars", "avg_stars_ci_lo", "avg_stars_ci_hi", "trailing_weeks",
                "n_weeks_trailing", "n_reviews_trailing", "meets_min_cell_trailing", "quit_rate_trailing",
                "quit_rate_trailing_ci_lo", "quit_rate_trailing_ci_hi", "quit_index_vs_market_trailing",
                "exit_intent_rate_trailing", "exit_intent_rate_trailing_ci_lo", "exit_intent_rate_trailing_ci_hi",
                "review_window", "aggregation", "config_id", "definition", "caveat"]
    res = res[cols_out].sort_values(["scope", "app_key", "week_start"], kind="mergesort").reset_index(drop=True)
    for c in ("quit_count", "exit_intent_count"):
        res[c] = res[c].astype("Int64")
    assert int(a.n_reviews.sum()) == len(W)
    checks["ragequit_weekly"] = dict(
        rows=int(len(res)), weeks=int(len(weeks)), reviews_in_full_weeks=int(len(W)), quit_count=int(W.quit.sum()),
        exit_intent_count=int(W.exit_intent.sum()), market_quit_rate=market_rate,
        app_cells_meeting_min_n=int(res[(res.scope == "app")].meets_min_cell.sum()),
        app_cells_meeting_trailing_min_n=int(res[(res.scope == "app")].meets_min_cell_trailing.sum()),
        app_cells=int((res.scope == "app").sum()))
    return res


# ======================================================================================== 2. post-update spike (Play)
def version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", str(v)))


def detect_version_events(checks: dict) -> pd.DataFrame:
    """Version changes from the review data's app_version field (Play, all reviews incl. non-Arabic/low-content)."""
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
    checks["releases_recompute"] = dict(
        versions=int(len(g)), only_in_reviews=int((cmp._merge == "left_only").sum()),
        only_in_releases=int((cmp._merge == "right_only").sum()),
        first_seen_mismatch=int((pd.to_datetime(both.first_seen_date).dt.normalize() != both.first_seen).sum()),
        n_mismatch=int((both.n_reviews != both.n_version_reviews).sum()))
    g["vt"] = g.app_version.map(version_tuple)
    stale = np.zeros(len(g), dtype=bool)
    for app, d in g.groupby("app_key", sort=True):
        for i, (fs, vt) in zip(d.index, zip(d.first_seen, d.vt)):
            earlier = d.vt[d.first_seen < fs]
            stale[i] = bool(len(earlier)) and max(earlier) > vt
    g["is_stale"] = stale
    g["is_left_censored"] = g.first_seen == g.app_key.map(first_play)
    pu = CONFIG["post_update"]
    g["qualifies"] = (g.n_version_reviews >= pu["min_version_reviews"]) & ~g.is_stale & ~g.is_left_censored
    q = g[g.qualifies].sort_values(["app_key", "first_seen", "vt"], kind="mergesort").copy()
    q["n_versions_same_day"] = q.groupby(["app_key", "first_seen"]).app_version.transform("size")
    q = q.groupby(["app_key", "first_seen"], sort=True).tail(1).copy()      # same day: keep the highest version
    q["prev_version"] = q.groupby("app_key").app_version.shift(1)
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
    q["app_first_play_date"] = q.app_key.map(first_play)
    checks["version_detection"] = dict(
        versions=int(len(g)), stale=int(g.is_stale.sum()), left_censored=int(g.is_left_censored.sum()),
        below_min_reviews=int((g.n_version_reviews < pu["min_version_reviews"]).sum()),
        qualifying_versions=int(g.qualifies.sum()), events_after_same_day_dedup=int(len(q)))
    return q.reset_index(drop=True)


def build_post_update(D: pd.DataFrame, apps: pd.DataFrame, checks: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    pu = CONFIG["post_update"]
    pre_d, post_d, min_n = pu["pre_days"], pu["post_days"], pu["min_window_n"]
    mets = [m for m in pu["metrics"] if m != "stars"]
    ev = detect_version_events(checks)
    Dp = D[D.store == "play"].copy()
    data_end = Dp.review_date.max()
    vcols = []
    for m in mets:
        Dp[m] = mvec(Dp, m)
        Dp[m + "__sq"] = Dp[m] ** 2
        vcols += [m, m + "__sq"]
    Dp["stars"] = Dp.rating.astype(float)
    Dp["stars__sq"] = Dp.stars ** 2
    Dp["_one"] = 1.0
    vcols += ["stars", "stars__sq", "_one"]
    day0 = Dp.review_date.min()
    rows = []
    for app, d in Dp.groupby("app_key", sort=True):
        d = d.sort_values("review_date", kind="mergesort")
        days = ((d.review_date - day0).dt.days).to_numpy()
        nd = int(((data_end - day0).days)) + 2
        cs = np.zeros((nd + 1, len(vcols)))
        np.add.at(cs[1:], days, d[vcols].to_numpy(float))
        cs = np.cumsum(cs, axis=0)
        ver = d.app_version.astype(str).where(d.app_version.notna(), "").to_numpy()
        e = ev[ev.app_key == app].sort_values("first_seen")
        edays = ((e.first_seen - day0).dt.days).to_numpy()
        for r, t in zip(e.itertuples(), edays):
            a0, a1, b0, b1 = t - pre_d, t - 1, t, t + post_d - 1
            if not ((r.first_seen - pd.Timedelta(days=pre_d) >= r.app_first_play_date) and
                    (r.first_seen + pd.Timedelta(days=post_d - 1) <= data_end)):
                continue
            pre = cs[a1 + 1] - cs[max(a0, 0)]
            post = cs[b1 + 1] - cs[b0]
            lo_i, hi_i = np.searchsorted(days, b0, "left"), np.searchsorted(days, b1, "right")
            vs = ver[lo_i:hi_i]
            n_ver = int((vs != "").sum())
            rows.append(dict(
                app_key=app, event_date=r.first_seen, version=r.app_version, prev_version=r.prev_version,
                version_level=r.version_level, n_version_reviews=int(r.n_version_reviews),
                n_versions_same_day=int(r.n_versions_same_day),
                n_other_events_pre=int(((edays >= a0) & (edays <= a1)).sum()),
                n_other_events_post=int(((edays > t) & (edays <= b1)).sum()),
                share_post_on_new_version=(float((vs == r.app_version).sum()) / n_ver) if n_ver else np.nan,
                n_post_with_version=n_ver,
                in_common_window=bool(r.first_seen - pd.Timedelta(days=pre_d) >= WIN_LO and
                                      r.first_seen + pd.Timedelta(days=post_d - 1) <= WIN_HI),
                **{f"pre__{c}": float(v) for c, v in zip(vcols, pre)}, **{f"post__{c}": float(v) for c, v in zip(vcols, post)}))
    E = pd.DataFrame(rows)
    E["is_isolated"] = (E.n_other_events_pre == 0) & (E.n_other_events_post == 0)
    E["pre_window_start"] = E.event_date - pd.Timedelta(days=pre_d)
    E["post_window_end"] = E.event_date + pd.Timedelta(days=post_d - 1)
    npre, npost = E["pre___one"].to_numpy(), E["post___one"].to_numpy()
    guard = (npre >= min_n) & (npost >= min_n)
    L = []
    for met in pu["metrics"]:
        x = E[["app_key", "event_date", "version", "prev_version", "version_level", "n_version_reviews",
               "n_versions_same_day", "pre_window_start", "post_window_end", "n_other_events_pre", "n_other_events_post",
               "is_isolated", "share_post_on_new_version", "n_post_with_version", "in_common_window"]].copy()
        x["metric"] = met
        x["n_pre"], x["n_post"] = npre.astype(int), npost.astype(int)
        x["meets_min_n"] = guard
        binary = met != "stars" and is_binary(met)
        a = (E[f"pre__{met}"], E[f"pre__{met}__sq"], npre)
        b = (E[f"post__{met}"], E[f"post__{met}__sq"], npost)
        x["pre_value"], x["pre_ci_lo"], x["pre_ci_hi"] = est_ci(binary, *a)
        x["post_value"], x["post_ci_lo"], x["post_ci_hi"] = est_ci(binary, *b)
        if met == "stars":
            for c in ("pre_ci_lo", "pre_ci_hi", "post_ci_lo", "post_ci_hi"):
                x[c] = mean_ci(*(a if c.startswith("pre") else b))[1 if c.endswith("lo") else 2]
        d, dlo, dhi, p = diff_ci(binary, b, a)
        scale = 1.0 if met == "stars" else 100.0
        x["change"], x["change_ci_lo"], x["change_ci_hi"], x["p_value"] = scale * d, scale * dlo, scale * dhi, p
        x["change_unit"] = "stars" if met == "stars" else "percentage_points"
        x["pre_count"] = E[f"pre__{met}"].round().astype(int) if binary else np.nan
        x["post_count"] = E[f"post__{met}"].round().astype(int) if binary else np.nan
        x["aggregation"] = "stars: mean" if met == "stars" else rule_text(met)
        for c in ("change", "change_ci_lo", "change_ci_hi", "p_value"):
            x.loc[~guard, c] = np.nan
        x["q_value_all"] = bh(x.p_value.to_numpy())
        x["q_value_common"] = bh(np.where(x.in_common_window, x.p_value.to_numpy(), np.nan))
        L.append(x)
    X = pd.concat(L, ignore_index=True)
    X["is_significant_increase_common"] = (X.q_value_common < CONFIG["fdr_q"]) & (X.change > 0)
    X["is_significant_increase_all"] = (X.q_value_all < CONFIG["fdr_q"]) & (X.change > 0)
    X["metric_label"] = X.metric.map(MEASURE_LABEL)
    X = app_cols(X, apps)
    X["config_id"] = CONFIG["config_id"]
    X["definition"] = (
        "One row per app x version change x metric (Google Play, Arabic usable reviews, the app's whole Play coverage). "
        f"Event = first review carrying a version string that has >= {pu['min_version_reviews']} reviews, is not stale "
        "(no higher version seen earlier) and not left-censored; same-day versions keep the highest. pre = the "
        f"{pre_d} days before the event date, post = the event day and the {post_d - 1} days after. Metrics: complaint, "
        "crash_bug and transfer_fail = mean calibrated probability (t intervals; change with a Welch CI); crash_bug_argmax "
        "= argmax share (robustness); quit = share with P(active_quit) > 0.75 (Wilson; change with a Newcombe CI and a z "
        f"test); stars = mean (Welch). Change = post - pre in percentage points (stars: stars); nulls when n_pre or n_post "
        f"< {min_n} (AUDIT-F). q_value_all: Benjamini-Hochberg within metric over all events; q_value_common: over events "
        "whose two windows lie inside COMMON_WINDOW (use these for cross-app views). n_other_events_* = other qualifying "
        "releases inside the windows.")
    X["caveat"] = " ".join([CAV["post_update"], CAV["model"], CAV["window"]])
    cols = ["app_key", "app_name", "app_type", "event_date", "version", "prev_version", "version_level",
            "n_version_reviews", "n_versions_same_day", "metric", "metric_label", "pre_window_start", "post_window_end",
            "n_pre", "n_post", "meets_min_n", "pre_count", "pre_value", "pre_ci_lo", "pre_ci_hi", "post_count",
            "post_value", "post_ci_lo", "post_ci_hi", "change", "change_ci_lo", "change_ci_hi", "change_unit", "p_value",
            "q_value_all", "q_value_common", "is_significant_increase_all", "is_significant_increase_common",
            "n_other_events_pre", "n_other_events_post", "is_isolated", "share_post_on_new_version", "n_post_with_version",
            "in_common_window", "aggregation", "config_id", "definition", "caveat"]
    X = X[cols].sort_values(["app_key", "event_date", "metric"], kind="mergesort").reset_index(drop=True)
    for c in ("pre_count", "post_count"):
        X[c] = X[c].astype("Int64")
    checks["post_update_events"] = dict(
        events=int(len(E)), events_in_common_window=int(E.in_common_window.sum()),
        events_meeting_min_n=int(guard.sum()), events_common_meeting_min_n=int((E.in_common_window & guard).sum()),
        isolated_common_meeting_min_n=int((E.in_common_window & E.is_isolated & guard).sum()), data_end=str(data_end.date()))
    return X, build_post_update_summary(X, apps)


def build_post_update_summary(X: pd.DataFrame, apps: pd.DataFrame) -> pd.DataFrame:
    B, min_ev = CONFIG["bootstrap"]["n"], CONFIG["bootstrap"]["min_events"]
    bases = {"common_window": (X.in_common_window & X.meets_min_n, "q_value_common"),
             "common_window_isolated": (X.in_common_window & X.meets_min_n & X.is_isolated, "q_value_common"),
             "all_coverage": (X.meets_min_n, "q_value_all")}
    rows = []
    for basis, (mask, qcol) in bases.items():
        S = X[mask]
        for met, sm_ in S.groupby("metric", sort=True):
            per_app = {a: g for a, g in sm_.groupby("app_key", sort=True)}
            for app in apps.app_key.tolist() + [MARKET]:
                g = sm_ if app == MARKET else per_app.get(app)
                n_ev = 0 if g is None else len(g)
                r = dict(basis=basis, app_key=app, metric=met, n_events=n_ev,
                         n_apps=(sm_.app_key.nunique() if app == MARKET else int(n_ev > 0)), n_sig_increase=0,
                         n_sig_decrease=0, ci_method=f"not computed (fewer than {min_ev} events)")
                if n_ev:
                    vals = g.change.to_numpy(float)
                    r.update(mean_change=float(vals.mean()), median_change=float(np.median(vals)),
                             mean_pre=float(g.pre_value.mean()), mean_post=float(g.post_value.mean()),
                             median_n_pre=float(g.n_pre.median()), median_n_post=float(g.n_post.median()),
                             n_sig_increase=int(((g[qcol] < CONFIG["fdr_q"]) & (g.change > 0)).sum()),
                             n_sig_decrease=int(((g[qcol] < CONFIG["fdr_q"]) & (g.change < 0)).sum()))
                    r["share_sig_increase"] = r["n_sig_increase"] / n_ev
                    rng = np.random.default_rng(stable_seed(f"{basis}|{app}|{met}"))
                    if app == MARKET:
                        keys = sorted(per_app)
                        sums = np.array([per_app[k].change.sum() for k in keys])
                        cnts = np.array([len(per_app[k]) for k in keys], dtype=float)
                        if len(keys) >= 2:
                            idx = rng.integers(0, len(keys), size=(B, len(keys)))
                            bm = sums[idx].sum(axis=1) / cnts[idx].sum(axis=1)
                            r["mean_change_ci_lo"], r["mean_change_ci_hi"] = (float(v) for v in np.quantile(bm, [ALPHA / 2, 1 - ALPHA / 2]))
                            r["ci_method"] = f"cluster bootstrap over apps ({B} draws)"
                    elif n_ev >= min_ev:
                        idx = rng.integers(0, n_ev, size=(B, n_ev))
                        bm = vals[idx].mean(axis=1)
                        r["mean_change_ci_lo"], r["mean_change_ci_hi"] = (float(v) for v in np.quantile(bm, [ALPHA / 2, 1 - ALPHA / 2]))
                        r["ci_method"] = f"bootstrap over events ({B} draws)"
                rows.append(r)
    S = pd.DataFrame(rows)
    for c in ("mean_change", "mean_change_ci_lo", "mean_change_ci_hi", "median_change", "mean_pre", "mean_post",
              "median_n_pre", "median_n_post", "share_sig_increase"):
        if c not in S:
            S[c] = np.nan
    S["scope"] = np.where(S.app_key == MARKET, "market_pooled", "app")
    S["metric_label"] = S.metric.map(MEASURE_LABEL)
    S["significant_mean_increase"] = S.mean_change_ci_lo > 0
    S["change_unit"] = np.where(S.metric == "stars", "stars", "percentage_points")
    S = app_cols(S, apps)
    S["aggregation"] = [("stars: mean" if m == "stars" else rule_text(m)) for m in S.metric]
    S["config_id"] = CONFIG["config_id"]
    S["definition"] = (
        "One row per basis x app (ALL_APPS = all events pooled) x metric: the mean and median of the per-event changes "
        "(post 14 days - pre 30 days; percentage points, stars for 'stars') over events meeting the n guard (>= "
        f"{CONFIG['post_update']['min_window_n']} reviews per window). basis common_window = both windows inside "
        "COMMON_WINDOW (use for cross-app comparison); common_window_isolated = the same, without other releases in either "
        "window; all_coverage = the app's whole Play coverage (per-app reading only). Mean CI: bootstrap over events (apps: "
        f">= {min_ev} events) or cluster bootstrap over apps (ALL_APPS). n_sig_increase / decrease = events with BH q < "
        f"{CONFIG['fdr_q']} (q_value_common for the common bases, q_value_all otherwise). mean_pre / mean_post = mean of the "
        "per-event window values (windows of close releases overlap, so they are not independent).")
    S["caveat"] = " ".join([CAV["post_update"], CAV["model"], CAV["window"]])
    cols = ["basis", "scope", "app_key", "app_name", "app_type", "metric", "metric_label", "n_events", "n_apps",
            "mean_change", "mean_change_ci_lo", "mean_change_ci_hi", "ci_method", "significant_mean_increase",
            "median_change", "change_unit", "mean_pre", "mean_post", "median_n_pre", "median_n_post", "n_sig_increase",
            "n_sig_decrease", "share_sig_increase", "aggregation", "config_id", "definition", "caveat"]
    S["significant_mean_increase"] = S.significant_mean_increase.astype(bool)
    return S[cols].sort_values(["basis", "scope", "app_key", "metric"], kind="mergesort").reset_index(drop=True)


# ============================================================================ 3. migration matrix + Sankey (verified)
def build_migration(C: pd.DataFrame, M: pd.DataFrame, apps: pd.DataFrame, checks: dict):
    keys = apps.app_key.tolist()
    targets = keys + ["other", "unnamed"]
    n_from = C.groupby("app_key").size()
    praise_from = C[C.competitor == "praises_or_moving_to_competitor"].groupby("app_key").size()
    cand_from = M.groupby("app_key").size()
    conf = M[M.counted]
    conf_from = conf.groupby("app_key").size()
    amb_from = M[M.verdict == "ambiguous"].groupby("app_key").size()
    conf = conf.assign(is_move=conf.reason_code.isin(CONFIG["verified"]["move_reason_codes"]))
    rc = conf.reason_code.value_counts()
    assert set(rc.index) <= {"moving_to", "praises_other", "parity", "worse_than_other"}, f"new reason codes {set(rc.index)}"
    mix_note = (f"Of the {len(conf)} confirmed reviews, {int(conf.is_move.sum())} state a move or switch, "
                f"{int(rc.get('praises_other', 0))} praise the other app, {int(rc.get('parity', 0))} ask for parity with it "
                f"and {int(rc.get('worse_than_other', 0))} call this app worse than it: read a flow as 'compared with or "
                "moving to', not as a switch.")
    cell = conf.groupby(["app_key", "verified_key"]).size()
    mcell = conf[conf.is_move].groupby(["app_key", "verified_key"]).size()

    def cell_count(s: pd.Series, f: str, t: str) -> int:
        if f == MARKET:
            return int(s.xs(t, level="verified_key").sum()) if t in s.index.get_level_values(1) else 0
        return int(s.get((f, t), 0))

    rows = []
    for f in keys + [MARKET]:
        for t in targets:
            if t == f:
                continue
            rows.append(dict(from_app=f, to_key=t, verified_count=cell_count(cell, f, t),
                             verified_move_count=cell_count(mcell, f, t)))
    Mx = pd.DataFrame(rows)

    def per_from(s: pd.Series, f: str) -> int:
        return int(s.sum()) if f == MARKET else int(s.get(f, 0))

    for col, s in (("n_reviews_from", n_from), ("praise_argmax_from", praise_from), ("candidates_from", cand_from),
                   ("confirmed_from", conf_from), ("ambiguous_from", amb_from)):
        Mx[col] = [per_from(s, f) for f in Mx.from_app]
    named = Mx.to_key.isin(keys)
    Mx["confirmed_named_from"] = Mx.from_app.map(Mx[named].groupby("from_app").verified_count.sum()).fillna(0).astype(int)
    x, nf = Mx.verified_count.to_numpy(float), Mx.n_reviews_from.to_numpy(float)
    lo, hi = ci_prop(x, nf)
    Mx["rate_per_1000_reviews"], Mx["rate_per_1000_ci_lo"], Mx["rate_per_1000_ci_hi"] = 1000 * rate(x, nf), 1000 * lo, 1000 * hi
    nc = Mx.confirmed_from.to_numpy(float)
    lo, hi = ci_prop(x, nc)
    Mx["share_of_from_verified"], Mx["share_of_from_verified_ci_lo"], Mx["share_of_from_verified_ci_hi"] = rate(x, nc), lo, hi
    nn = Mx.confirmed_named_from.to_numpy(float)
    lo, hi = ci_prop(x, nn)
    Mx["share_of_named"] = np.where(named, rate(x, nn), np.nan)
    Mx["share_of_named_ci_lo"], Mx["share_of_named_ci_hi"] = np.where(named, lo, np.nan), np.where(named, hi, np.nan)
    lo, hi = ci_prop(Mx.confirmed_from, Mx.candidates_from)
    Mx["verified_precision_from"] = rate(Mx.confirmed_from, Mx.candidates_from)
    Mx["verified_precision_from_ci_lo"], Mx["verified_precision_from_ci_hi"] = lo, hi
    Mx["alias_match_share_from"] = rate(Mx.candidates_from, Mx.praise_argmax_from)
    Mx["meets_min_cell"] = Mx.confirmed_from >= CONFIG["min_cell_n"]
    meta = apps.set_index("app_key")
    Mx["from_name"] = Mx.from_app.map(meta.app_name).fillna("All 18 apps")
    Mx["from_type"] = Mx.from_app.map(meta.app_type).fillna("all")
    Mx["to_name"] = Mx.to_key.map(meta.app_name).fillna(Mx.to_key.map(
        {"other": "Another named provider outside the 18", "unnamed": "Unnamed other banks / apps"}))
    Mx["to_type"] = Mx.to_key.map(meta.app_type).fillna(Mx.to_key)
    Mx["to_group"] = np.where(named, "named_app", Mx.to_key)
    Mx["scope"] = np.where(Mx.from_app == MARKET, "market_pooled", "app")
    Mx["review_window"] = REVIEW_WINDOW
    Mx = common_meta(Mx, "verified candidates (confirmed only)", (
        "One row per reviewed app (from_app; ALL_APPS = all 18 pooled) x destination (the 17 other apps, other, "
        "unnamed), COMMON_WINDOW. verified_count = reviews of from_app read and confirmed as praising, or moving / "
        "thinking of moving to, the destination (RUBRIC v1.3 section 4, destination checked by the reader; a review "
        "naming several apps counts once, for the first named one presented as better). Candidates = competitor argmax "
        "praises_or_moving_to_competitor with an alias hit of another app (praise_argmax_from = all argmax praise "
        "reviews of from_app; alias_match_share_from = candidates / that). rate_per_1000_reviews: n = n_reviews_from; "
        "share_of_from_verified: n = confirmed_from; share_of_named: n = confirmed_named_from; "
        f"verified_precision_from = confirmed / candidates; all with {CONFIG['ci_method']} CIs. meets_min_cell = "
        f"confirmed_from >= {CONFIG['min_cell_n']}. verified_move_count = the part of verified_count whose reviewer states "
        "a move or switch to the destination (reason moving_to); the rest praise it, ask for parity with it, or call "
        "this app worse than it."),
        " ".join([CAV["verified_migration"], mix_note, CAV["model"], CAV["cells"], CAV["window"]]))
    cols = ["scope", "from_app", "from_name", "from_type", "to_key", "to_name", "to_type", "to_group", "verified_count",
            "verified_move_count",
            "rate_per_1000_reviews", "rate_per_1000_ci_lo", "rate_per_1000_ci_hi", "share_of_from_verified",
            "share_of_from_verified_ci_lo", "share_of_from_verified_ci_hi", "share_of_named", "share_of_named_ci_lo",
            "share_of_named_ci_hi", "n_reviews_from", "praise_argmax_from", "candidates_from", "alias_match_share_from",
            "confirmed_from", "confirmed_named_from", "ambiguous_from", "verified_precision_from",
            "verified_precision_from_ci_lo", "verified_precision_from_ci_hi", "meets_min_cell", "review_window",
            "aggregation", "config_id", "definition", "caveat"]
    Mx = Mx[cols].sort_values(["scope", "from_app", "to_key"], kind="mergesort").reset_index(drop=True)
    # Sankey: verified named flows only
    A = conf[conf.verified_key.isin(keys)].copy()
    A["from_type"] = A.app_key.map(meta.app_type)
    A["to_type"] = A.verified_key.map(meta.app_type)
    links = []
    for level, src, tgt in (("app", "app_key", "verified_key"), ("app_type", "from_type", "to_type")):
        L = A.groupby([src, tgt], sort=True).agg(verified_count=("is_move", "size"),
                                                  verified_move_count=("is_move", "sum")).reset_index()
        links.append(L.rename(columns={src: "source_key", tgt: "target_key"}).assign(level=level))
    S = pd.concat(links, ignore_index=True)
    tot = S.groupby(["level", "source_key"]).verified_count.transform("sum")
    S["source_total_verified"] = tot
    S["share_of_source"] = rate(S.verified_count, tot)
    lo, hi = ci_prop(S.verified_count, tot)
    S["share_of_source_ci_lo"], S["share_of_source_ci_hi"] = lo, hi
    S["source_id"], S["target_id"] = "from:" + S.source_key, "to:" + S.target_key
    lab = dict(zip(apps.app_key, apps.app_name))
    tlab = {"bank": "Banks", "digital_bank": "Digital banks", "wallet": "Wallets", "bnpl": "BNPL apps"}
    S["source_label"] = [lab.get(k, tlab.get(k, k)) for k in S.source_key]
    S["target_label"] = [lab.get(k, tlab.get(k, k)) for k in S.target_key]
    S["meets_min_cell"] = S.source_total_verified >= CONFIG["min_cell_n"]
    S = common_meta(S, "verified candidates (confirmed only)", (
        "Sankey links of the verified named flows of mart_review_migration_matrix (COMMON_WINDOW). level app: reviewed app "
        "-> named destination app; level app_type: bank / digital_bank / wallet / bnpl -> the destination's type. value = "
        "verified_count; share_of_source = value / the source's verified named total, with a CI (n = that total). Node "
        "ids carry from: / to: so a two-way pair is not a cycle. Only links with at least one verified review. "
        "verified_move_count = the part of the link whose reviewer states a move or switch (reason moving_to)."),
        " ".join([CAV["verified_migration"], mix_note, CAV["window"]]))
    S["verified_move_count"] = S.verified_move_count.astype("int64")
    S = S[["level", "source_id", "source_key", "source_label", "target_id", "target_key", "target_label", "verified_count",
           "verified_move_count",
           "source_total_verified", "share_of_source", "share_of_source_ci_lo", "share_of_source_ci_hi", "meets_min_cell",
           "aggregation", "config_id", "definition", "caveat"]]
    S = S.sort_values(["level", "source_key", "target_key"], kind="mergesort").reset_index(drop=True)
    tot_named = int(conf.verified_key.isin(keys).sum())
    assert int(Mx[(Mx.scope == "app") & (Mx.to_group == "named_app")].verified_count.sum()) == tot_named
    assert int(S[S.level == "app"].verified_count.sum()) == tot_named
    assert int(Mx[Mx.scope == "app"].verified_move_count.sum()) == int(conf.is_move.sum())
    checks["migration"] = dict(praise_argmax_window=int(praise_from.sum()), candidates=int(len(M)),
                               confirmed=int(len(conf)), confirmed_named_18=tot_named, sankey_links=int(len(S)),
                               confirmed_by_reason=conf.reason_code.value_counts().sort_index().to_dict())
    return Mx, S


# ======================================================================================== 4. unmet needs per app (NBO)
def build_unmet(C: pd.DataFrame, apps: pd.DataFrame, checks: dict) -> pd.DataFrame:
    X = C[["app_key"]].copy()
    for c in NEEDS:
        X[c] = (C.unmet_need == c).to_numpy(np.float64)
    X["any_need"] = mvec(C, "any_need")
    g = X.groupby("app_key", sort=True)
    a = g[NEEDS + ["any_need"]].sum()
    a["n_reviews"] = g.size()
    a.loc[MARKET] = a.sum()
    rows = []
    for app, r in a.iterrows():
        for c in NEEDS + ["any_need"]:
            rows.append(dict(app_key=app, need=c, need_count=int(r[c]), n_reviews=int(r.n_reviews),
                             any_need_count=int(r.any_need)))
    U = pd.DataFrame(rows)
    lo, hi = ci_prop(U.need_count, U.n_reviews)
    U["prevalence"], U["prevalence_ci_lo"], U["prevalence_ci_hi"] = rate(U.need_count, U.n_reviews), lo, hi
    isn = U.need != "any_need"
    lo, hi = ci_prop(U.need_count, U.any_need_count)
    U["share_of_needs"] = np.where(isn, rate(U.need_count, U.any_need_count), np.nan)
    U["share_of_needs_ci_lo"], U["share_of_needs_ci_hi"] = np.where(isn, lo, np.nan), np.where(isn, hi, np.nan)
    mk = U[U.app_key == MARKET].set_index("need")
    U["market_prevalence"] = U.need.map(mk.prevalence)
    U["lift_vs_market"] = U.prevalence / U.market_prevalence
    rest_x = U.need.map(mk.need_count) - U.need_count
    rest_n = U.need.map(mk.n_reviews) - U.n_reviews
    U["p_vs_rest"] = np.where(U.app_key == MARKET, np.nan, two_prop_p(U.need_count, U.n_reviews, rest_x, rest_n))
    U["q_vs_rest"] = bh(np.where(isn, U.p_vs_rest, np.nan))
    U["above_market_sig"] = (U.q_vs_rest < CONFIG["fdr_q"]) & (U.lift_vs_market > 1)
    spec = isn & (U.need != "other_need")
    for tag, mask in (("", isn), ("_specific", spec)):
        U[f"rank_in_app{tag}"] = np.nan
        U[f"is_top{tag}_need"] = False
        U[f"top{tag}_need_is_clear"] = pd.array([pd.NA] * len(U), dtype="boolean")
        for app, g_ in U[mask].groupby("app_key", sort=True):
            o = g_.sort_values(["prevalence", "need"], ascending=[False, True], kind="mergesort")
            U.loc[o.index, f"rank_in_app{tag}"] = np.arange(1, len(o) + 1)
            U.loc[o.index[0], f"is_top{tag}_need"] = True
            U.loc[o.index[0], f"top{tag}_need_is_clear"] = bool(o.prevalence_ci_lo.iloc[0] > o.prevalence_ci_hi.iloc[1])
    U["need_label"] = U.need.map({**CLASS_LABEL, "any_need": "Any unmet need"})
    U["meets_min_cell"] = U.n_reviews >= CONFIG["min_cell_n"]
    U["meets_min_app_n"] = U.n_reviews >= CONFIG["unmet"]["min_app_n"]
    U["meets_min_need_cell"] = U.any_need_count >= CONFIG["min_cell_n"]
    U["scope"] = np.where(U.app_key == MARKET, "market_pooled", "app")
    U = app_cols(U, apps)
    U["review_window"] = REVIEW_WINDOW
    U = common_meta(U, f"{CONFIG['mix_rule']} share (unmet_need head)", (
        "One row per app (ALL_APPS = 18 pooled) x unmet need (unmet_need head, argmax class; any_need = any of the five), "
        "COMMON_WINDOW. prevalence = need_count / n_reviews (share of all reviews voicing the need); share_of_needs = "
        "need_count / any_need_count (the need mix). Wilson CIs. rank_in_app by prevalence over the five needs; "
        "rank_in_app_specific over the four named needs (other_need left out: it is a catch-all); top_*need_is_clear = "
        "rank 1's CI lies above rank 2's. lift_vs_market = prevalence / ALL_APPS prevalence; p_vs_rest = two-sided z test against "
        "the other 17 apps pooled, q_vs_rest = BH over app x need. Read a bank only when meets_min_app_n (n >= "
        f"{CONFIG['unmet']['min_app_n']})."),
        " ".join([CAV["needs"], CAV["model"], CAV["cells"], CAV["window"]]))
    cols = ["scope", "app_key", "app_name", "app_type", "need", "need_label", "n_reviews", "need_count", "prevalence",
            "prevalence_ci_lo", "prevalence_ci_hi", "any_need_count", "share_of_needs", "share_of_needs_ci_lo",
            "share_of_needs_ci_hi", "rank_in_app", "is_top_need", "top_need_is_clear", "rank_in_app_specific",
            "is_top_specific_need", "top_specific_need_is_clear", "market_prevalence",
            "lift_vs_market", "p_vs_rest", "q_vs_rest", "above_market_sig", "meets_min_cell", "meets_min_app_n",
            "meets_min_need_cell", "review_window", "aggregation", "config_id", "definition", "caveat"]
    U = U[cols].sort_values(["scope", "app_key", "need"], kind="mergesort").reset_index(drop=True)
    U["rank_in_app"] = U.rank_in_app.astype("Int64")
    U["rank_in_app_specific"] = U.rank_in_app_specific.astype("Int64")
    s = U[U.need != "any_need"].groupby("app_key").need_count.sum()
    t = U[U.need == "any_need"].set_index("app_key").need_count
    assert (s.sort_index() == t.sort_index()).all(), "need classes do not add up to any_need"
    checks["unmet"] = dict(rows=int(len(U)), market_any_need_rate=float(U[(U.app_key == MARKET) & (U.need == "any_need")].prevalence.iloc[0]),
                           apps_meeting_min_n=int(U[(U.scope == "app") & (U.need == "any_need")].meets_min_app_n.sum()))
    return U


# ============================================================================== 5. escalation flag + law references
def load_mcp_log() -> pd.DataFrame:
    m = pd.read_csv(MCP_REF, dtype=str, keep_default_na=False)
    need = ["law_id", "article_key", "filename", "mcp_tool", "mcp_query", "check_level", "served_heading",
            "rel_sama_escalation", "rel_fees", "rel_transfer_failure", "topic_en", "scope_en", "note", "checked_on"]
    assert list(m.columns) == need, f"MCP log columns {list(m.columns)}"
    assert set(m.check_level) <= {"verified", "mis_resolved", "heading_only", "not_checked"}
    for c in ("rel_sama_escalation", "rel_fees", "rel_transfer_failure"):
        assert set(m[c]) <= {"relevant", "partial", "not_relevant"}, c
    assert not m.duplicated(["law_id", "article_key"]).any(), "duplicate MCP log rows"
    rel_any = (m[["rel_sama_escalation", "rel_fees", "rel_transfer_failure"]] != "not_relevant").any(axis=1)
    assert (m[rel_any].check_level == "verified").all(), "a relevant/partial article without a verified MCP check"
    return m


def build_law_refs(checks: dict) -> pd.DataFrame:
    es = CONFIG["escalation"]
    log = load_mcp_log()
    ld = pd.read_parquet(LAWS / "law_decisions.parquet")
    yes = ld[ld.option_id == "yes"].copy()
    yes["article_key"] = yes.article_key.astype(str)
    assert not yes.duplicated(["law_id", "article_key", "question_id"]).any()
    lc = pd.read_parquet(MARTS_IN / "mart_law_calendar.parquet")
    info = lc.groupby("law_id", sort=True).agg(law_title=("law_title", "first"), relevance_score=("relevance_score", "max"),
                                               relevance_tier=("relevance_tier", "first"), filename=("filename", "first"),
                                               source_url=("source_url", "first"))
    iss = lc[lc.event_type == "issue"].sort_values("date_lo").groupby("law_id").first()
    eff = lc[lc.event_type == "effective_est"].groupby("law_id").date_hi.max()
    amd = lc[lc.event_type == "amendment"][["law_id", "article_keys", "date_lo"]].copy()
    amd["article_key"] = amd.article_keys.astype(str).str.split(",")
    amd = amd.explode("article_key")
    amd["article_key"] = amd.article_key.str.strip()
    last_amd = amd.groupby(["law_id", "article_key"]).date_lo.max()
    bad = log[log.law_id.map(info.filename) != log.filename]
    assert bad.empty, f"MCP log file names differ from mart_law_calendar: {bad[['law_id', 'filename']].values.tolist()}"
    known = set(zip(yes.law_id, yes.article_key))
    missing = [k for k in zip(log.law_id, log.article_key) if k not in known]
    assert not missing, f"MCP log rows not in law_decisions: {missing}"
    rows, cover = [], {}
    logged = set(zip(log.law_id, log.article_key))
    for grp, qs in es["law_questions"].items():
        s = yes[yes.question_id.isin(qs)].sort_values(["law_id", "article_key", "prob", "question_id"],
                                                      ascending=[True, True, False, True], kind="mergesort")
        best = s.groupby(["law_id", "article_key"], sort=True).first()[["question_id", "prob"]].reset_index()
        best = best.sort_values(["prob", "law_id", "article_key"], ascending=[False, True, True], kind="mergesort").reset_index(drop=True)
        best["classifier_rank"] = np.arange(1, len(best) + 1)
        best["relevance_score"] = best.law_id.map(info.relevance_score)
        hi_tier = best[best.relevance_score >= es["law_min_relevance"]].head(es["candidate_top_k"])
        unc = [k for k in zip(hi_tier.law_id, hi_tier.article_key) if k not in logged]
        assert not unc, f"{grp}: classifier top-{es['candidate_top_k']} high-tier articles missing from the MCP log: {unc}"
        lk = log.set_index(["law_id", "article_key"])
        cover[grp] = dict(top_k=es["candidate_top_k"], n_ranked=int(len(best)),
                          top_k_relevant=int((lk.loc[list(zip(hi_tier.law_id, hi_tier.article_key)), f"rel_{grp}"] == "relevant").sum()))
        col = f"rel_{grp}"
        L = log[log[col].isin(["relevant", "partial"])].merge(best, on=["law_id", "article_key"], how="left", validate="1:1")
        L["relevance"] = L[col]
        L["_lv"] = L.relevance.map({"relevant": 0, "partial": 1})
        L = L.sort_values(["_lv", "prob", "law_id", "article_key"], ascending=[True, False, True, True], kind="mergesort")
        L["cite_rank"] = np.nan
        cited = L[L.relevance.isin(es["cite_levels"])].head(es["cite_per_component"]).index
        L.loc[cited, "cite_rank"] = np.arange(1, len(cited) + 1)
        L["law_group"] = grp
        L["n_articles_ranked"] = len(best)
        rows.append(L)
    R = pd.concat(rows, ignore_index=True)
    R["is_cited"] = R.cite_rank.notna()
    R["cite_rank"] = R.cite_rank.astype("Int64")
    R["law_title"] = R.law_id.map(info.law_title)
    R["law_relevance_tier"] = R.law_id.map(info.relevance_tier)
    R["source_url"] = R.law_id.map(info.source_url)
    R["law_issue_date"] = R.law_id.map(iss.date_lo)
    R["law_issue_instrument"] = R.law_id.map(iss.instrument_ref)
    R["law_issue_date_hijri"] = R.law_id.map(iss.date_hijri)
    R["law_effective_est_to"] = R.law_id.map(eff)
    R["in_force_from"] = R[["law_issue_date", "law_effective_est_to"]].max(axis=1)
    R["article_last_amended"] = [last_amd.get((l, a), pd.NaT) for l, a in zip(R.law_id, R.article_key)]
    R["citation_ar"] = R.law_title + "، المادة (" + R.article_key + ")"
    # A10 (2026-12-23): a human-readable source label and check label next to the citation, so a display never needs
    # the raw MCP call string (mcp_call stays as the local drill-down for MCP users; the Space export drops it).
    assert R.source_url.str.startswith(BOE_URL_PREFIX).all(), "law refs: a source_url is not a laws.boe.gov.sa page"
    R["citation_source"] = CITATION_SOURCE
    R["mcp_check_label"] = [MCP_CHECK_LABEL.get((lv, tool), f"{lv} ({tool})")
                            for lv, tool in zip(R.check_level, R.mcp_tool)]
    R["mcp_call"] = 'read_law_tool(filename="' + R.filename + '", article="' + R.article_key + '")'
    R["mcp_lookup_hint"] = np.where(R.mcp_tool == "search_laws_tool",
                                    "read_law_tool may return a different unit for this article (MCP numbering); "
                                    "search the article's heading or wording in this file instead", "")
    R["law_group_label"] = R.law_group.map(LAW_GROUP_LABEL)
    R["classifier_question"] = R.question_id
    R["classifier_prob"] = R.prob.astype(float)
    R = R.rename(columns={"article_key": "article_no", "check_level": "mcp_check_level", "mcp_tool": "mcp_check_tool",
                          "checked_on": "mcp_checked_on"})
    R = common_meta(R, "MCP-checked law articles (not review counts)", (
        "One row per complaint type (law_group) x law article judged relevant or partly relevant after reading it through "
        "the Saudi Laws MCP (log: data/reference/law_attribution/mcp_verification_a8b.csv; verdicts only, no law text). "
        "classifier_* = the article's best law_decisions P(yes) over the group's questions "
        f"({json.dumps(es['law_questions'], ensure_ascii=False)}) and its rank among all scored articles. "
        f"Cited (cite_rank 1..{es['cite_per_component']}) = the relevant articles with the highest classifier score; these "
        "are attached to flagged months of mart_review_escalation_monthly. citation_ar = law title + article number; "
        "citation_source = the publisher of the law text (source_url is the law's page there); mcp_check_label = how "
        "the article was checked, in plain words; mcp_call = the raw MCP lookup (local drill-down only; for "
        "search-checked articles read_law_tool may return another unit); in_force_from = issue date or the end of "
        "the estimated entry-into-force window "
        "(mart_law_calendar); article_last_amended from the amendment panels."), CAV["law"])
    cols = ["law_group", "law_group_label", "cite_rank", "is_cited", "relevance", "law_id", "law_title", "article_no",
            "citation_ar", "citation_source", "mcp_check_label",
            "mcp_call", "mcp_lookup_hint", "mcp_check_tool", "mcp_check_level", "mcp_checked_on", "topic_en",
            "scope_en", "classifier_question", "classifier_prob", "classifier_rank", "n_articles_ranked",
            "law_relevance_tier", "law_issue_date", "law_issue_instrument", "law_issue_date_hijri", "law_effective_est_to",
            "in_force_from", "article_last_amended", "source_url", "note", "aggregation", "config_id", "definition", "caveat"]
    R = R[cols].sort_values(["law_group", "relevance", "classifier_rank", "law_id", "article_no"], kind="mergesort").reset_index(drop=True)
    for c in ("law_issue_date", "law_effective_est_to", "in_force_from", "article_last_amended"):
        R[c] = pd.to_datetime(R[c]).astype("datetime64[ms]")
    R["classifier_rank"] = R.classifier_rank.astype("Int64")
    checks["law_refs"] = dict(rows=int(len(R)), mcp_log_rows=int(len(log)),
                              cited={g: [f"{r.law_id} Art {r.article_no} (classifier rank {r.classifier_rank})"
                                         for r in R[(R.law_group == g) & R.is_cited].sort_values("cite_rank").itertuples()]
                                     for g in sorted(R.law_group.unique())},
                              classifier_top_k_coverage=cover,
                              mcp_check_levels=log.check_level.value_counts().sort_index().to_dict())
    return R


def _z_above(x, n, rx, rn):
    """z of the rate x/n against the rate rx/rn (pooled binomial SE); NaN when undefined."""
    x, n, rx, rn = (np.asarray(v, dtype=float) for v in (x, n, rx, rn))
    ok = (n > 0) & (rn > 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        pool = (x + rx) / (n + rn)
        se = np.sqrt(pool * (1 - pool) * (1 / n + 1 / rn))
        z = (x / n - rx / rn) / se
    return np.where(ok & (se > 0), z, np.nan)


def build_escalation(C: pd.DataFrame, S: pd.DataFrame, apps: pd.DataFrame, cov: pd.DataFrame, refs: pd.DataFrame,
                     checks: dict) -> pd.DataFrame:
    es = CONFIG["escalation"]
    comps = es["components"]
    allm = comps + ["severe"]
    cz, fq = es["component_z"], CONFIG["fdr_q"]
    months = window_months()
    X = C[["review_uid", "app_key", "month_start"]].copy()
    conf = set(S[S.counted].review_uid)
    X["sama"] = X.review_uid.isin(conf).astype(float)
    X["sama_candidates"] = X.review_uid.isin(set(S.review_uid)).astype(float)
    X["fees"] = mvec(C, "fees")
    X["transfer_fail"] = mvec(C, "transfer_fail_argmax")
    X["severe"] = ((X.sama + X.fees + X.transfer_fail) > 0).astype(float)
    g = X.groupby(["app_key", "month_start"], sort=True)
    a = g[allm + ["sama_candidates"]].sum()
    a["n_reviews"] = g.size()
    idx = pd.MultiIndex.from_product([apps.app_key.tolist(), months], names=["app_key", "month_start"])
    a = a.reindex(idx, fill_value=0).reset_index()
    a["app_covered"] = a.month_start >= a.app_key.map(cov.first_full_month)
    a["tested"] = a.app_covered & (a.n_reviews >= es["min_month_n"])
    nt = a[a.tested].groupby("app_key").size()
    a["spike_tested"] = a.tested & (a.app_key.map(nt).fillna(0) >= es["min_baseline_months"])
    n = a.n_reviews.to_numpy(float)
    tested, st = a.tested.to_numpy(), a.spike_tested.to_numpy()
    mtot = a.groupby("month_start")[allm + ["n_reviews"]].sum()
    for m in allm:
        x = a[m].to_numpy(float)
        lo, hi = ci_prop(x, n)
        a[f"{m}_rate"], a[f"{m}_rate_ci_lo"], a[f"{m}_rate_ci_hi"] = rate(x, n), lo, hi
        rx = a.month_start.map(mtot[m]).to_numpy(float) - x
        rn = a.month_start.map(mtot["n_reviews"]).to_numpy(float) - n
        a[f"{m}_z_market"] = np.where(tested, _z_above(x, n, rx, rn), np.nan)
        if m == "severe":
            a["severe_rest_of_market_rate"] = np.where(tested, rate(rx, rn), np.nan)
        T = a[a.spike_tested].groupby("app_key")[[m, "n_reviews"]].sum()
        X_, N_ = a.app_key.map(T[m]).to_numpy(float), a.app_key.map(T["n_reviews"]).to_numpy(float)
        with np.errstate(divide="ignore", invalid="ignore"):
            pbar = X_ / N_
            chi = (x - n * pbar) ** 2 / (n * pbar * (1 - pbar))
        chi = np.where(st & np.isfinite(chi), chi, np.nan)
        chi_s = pd.Series(chi).groupby(a.app_key.to_numpy()).sum(min_count=1)
        k = a[a.spike_tested].groupby("app_key").size()
        phi = (chi_s / (k.reindex(chi_s.index) - 1)).clip(lower=1.0).fillna(1.0)
        ph = a.app_key.map(phi).to_numpy(float)
        nb = N_ - n
        with np.errstate(divide="ignore", invalid="ignore"):
            pb = (X_ - x) / nb
            se = np.sqrt(ph * pbar * (1 - pbar) * (1 / n + 1 / nb))
            z = (x / n - pb) / se
        a[f"{m}_z_own"] = np.where(st & np.isfinite(z), z, np.nan)
        if m == "severe":
            a["severe_own_baseline_rate"] = np.where(st, pb, np.nan)
            a["severe_overdispersion"] = np.where(st, ph, np.nan)
    a["severe_ratio_vs_market"] = a.severe_rate / a.severe_rest_of_market_rate
    a["severe_p_cluster"] = np.where(tested, stats.norm.sf(a.severe_z_market), np.nan)
    a["severe_q_cluster"] = bh(a.severe_p_cluster.to_numpy())
    a["is_cluster"] = (a.severe_q_cluster < fq) & (a.severe >= es["min_severe_count"]) & a.tested
    a["severe_ratio_vs_own_baseline"] = a.severe_rate / a.severe_own_baseline_rate
    a["severe_p_spike"] = np.where(st, stats.norm.sf(a.severe_z_own), np.nan)
    a["severe_q_spike"] = bh(a.severe_p_spike.to_numpy())
    a["is_spike"] = (a.severe_q_spike < fq) & (a.severe >= es["min_severe_count"]) & a.spike_tested
    a["has_verified_sama"] = a.sama >= es["min_sama_verified"]
    flagged = a.is_cluster | a.is_spike
    a["flag_level"] = np.select([~a.tested, flagged & a.has_verified_sama, flagged], ["not_tested", "red", "amber"], "none")
    a["flag_basis"] = np.select([a.is_cluster & a.is_spike, a.is_cluster, a.is_spike], ["cluster+spike", "cluster", "spike"], "")
    drivers = []
    for r in a.itertuples():
        if r.flag_level not in ("red", "amber"):
            drivers.append([])
            continue
        zs = []
        for m in comps:
            cands = ([getattr(r, f"{m}_z_market")] if r.is_cluster else []) + ([getattr(r, f"{m}_z_own")] if r.is_spike else [])
            cands = [v for v in cands if np.isfinite(v)]
            if cands:
                zs.append((max(cands), m))
        zs.sort(key=lambda t: (-t[0], t[1]))
        d = [m for z_, m in zs if z_ >= cz] or [zs[0][1]]
        if r.has_verified_sama and "sama" not in d:
            d.append("sama")
        drivers.append(d)
    a["drivers"] = ["; ".join(d) for d in drivers]
    a["driver_evidence"] = [" | ".join(f"{m}: {EVIDENCE[m]}" for m in d) for d in drivers]
    cited = refs[refs.is_cited].sort_values(["law_group", "cite_rank"])
    groups, cites, ids, nref = [], [], [], []
    for r, d in zip(a.itertuples(), drivers):
        grps = list(dict.fromkeys(es["component_law_group"][m] for m in d))
        c = cited[cited.law_group.isin(grps) & (cited.in_force_from <= r.month_start)].drop_duplicates(["law_id", "article_no"])
        groups.append("; ".join(grps))
        cites.append(" | ".join(c.citation_ar))
        ids.append("; ".join(c.law_id + ":" + c.article_no))
        nref.append(len(c))
    a["law_groups"], a["law_citations_ar"], a["law_ref_ids"], a["n_law_refs"] = groups, cites, ids, nref
    ov = checks["verification"]["escalation"]["overall"]
    a["sama_verified_precision_overall"] = ov["precision_strict"]
    a["sama_verified_precision_ci_lo"], a["sama_verified_precision_ci_hi"] = ov["ci"]
    a["sama_candidates_overall"] = ov["candidates"]
    a["meets_min_cell"] = a.n_reviews >= CONFIG["min_cell_n"]
    a = app_cols(a, apps)
    a["review_window"] = REVIEW_WINDOW
    a = a.rename(columns={"sama": "sama_verified_count", "sama_rate": "sama_verified_rate",
                          "sama_rate_ci_lo": "sama_verified_rate_ci_lo", "sama_rate_ci_hi": "sama_verified_rate_ci_hi",
                          "sama_z_market": "sama_verified_z_market", "sama_z_own": "sama_verified_z_own",
                          "sama_candidates": "sama_candidate_count", "fees": "fees_count", "transfer_fail": "transfer_fail_count",
                          "severe": "severe_count"})
    a = common_meta(a, "sama: verified candidates (confirmed only); fees, transfer_fail: friction argmax; severe: any of the three", (
        "One row per app x calendar month in COMMON_WINDOW (2025-03..2026-11). sama_verified_count = reviews read and "
        "confirmed as the reviewer's own complaint, done or announced, to SAMA or another named outside authority (RUBRIC "
        "v1.3 section 6); sama_candidate_count = all candidates read that month (model argmax SAMA, P >= "
        f"{CONFIG['verified']['sama_gate_p']} with a named body, or a named body with a complaint verb). fees_count / "
        "transfer_fail_count = friction argmax fees_charges_refund / transfer_payment_card_fail. severe = a review with any "
        "of the three. Rates with Wilson CIs. tested = covered month with n >= "
        f"{es['min_month_n']}. Cluster (level) test: the app's severe rate vs the other 17 apps pooled in the same month, "
        "one-sided z (*_z_market), BH q over all tested app-months. Spike (change) test, apps with >= "
        f"{es['min_baseline_months']} tested months (spike_tested): the month vs the same app's other tested months "
        "(leave-one-out), z with an app-level quasi-binomial overdispersion factor (*_z_own), one-sided, BH q over all "
        f"spike-tested app-months. is_cluster / is_spike = q < {fq} and severe_count >= {es['min_severe_count']}. "
        f"flag_level: red = cluster or spike with >= {es['min_sama_verified']} verified SAMA / outside-body complaint that "
        "month; amber = cluster or spike without one; none; not_tested (flag_basis says which test fired). drivers "
        f"(flagged rows) = components with z >= {cz} in the test(s) that fired (else the largest), plus sama when verified "
        "complaints exist; law_citations_ar / law_ref_ids = the cited articles of mart_review_escalation_law_refs for the "
        "drivers' complaint types, in force by that month. sama_verified_precision_overall = confirmed / candidates over "
        "the whole window, with its CI."),
        " ".join([CAV["verified_sama"], CAV["model"], CAV["law"], CAV["cells"], CAV["window"],
                  "A flag is a screening signal about what reviews say, not evidence of a regulatory breach."]))
    base = ["app_key", "app_name", "app_type", "month_start", "app_covered", "tested", "spike_tested", "n_reviews",
            "meets_min_cell", "sama_candidate_count"]
    comp_cols = []
    for m, nm in (("sama", "sama_verified"), ("fees", "fees"), ("transfer_fail", "transfer_fail"), ("severe", "severe")):
        comp_cols += [f"{nm}_count", f"{nm}_rate" if m != "sama" else "sama_verified_rate",
                      f"{nm}_rate_ci_lo", f"{nm}_rate_ci_hi", f"{nm}_z_market", f"{nm}_z_own"]
    tail = ["severe_rest_of_market_rate", "severe_ratio_vs_market", "severe_p_cluster", "severe_q_cluster", "is_cluster",
            "severe_own_baseline_rate", "severe_overdispersion", "severe_ratio_vs_own_baseline", "severe_p_spike",
            "severe_q_spike", "is_spike", "has_verified_sama", "flag_level", "flag_basis", "drivers", "driver_evidence",
            "law_groups", "law_citations_ar", "law_ref_ids", "n_law_refs", "sama_verified_precision_overall",
            "sama_verified_precision_ci_lo", "sama_verified_precision_ci_hi", "sama_candidates_overall", "review_window",
            "aggregation", "config_id", "definition", "caveat"]
    a = a[base + comp_cols + tail].sort_values(["app_key", "month_start"], kind="mergesort").reset_index(drop=True)
    for c in ("sama_candidate_count", "sama_verified_count", "fees_count", "transfer_fail_count", "severe_count"):
        a[c] = a[c].astype(int)
    assert int(a.sama_verified_count.sum()) == len(conf) and int(a.sama_candidate_count.sum()) == len(S)
    fl = a[a.flag_level.isin(["red", "amber"])]
    checks["escalation"] = dict(
        rows=int(len(a)), tested=int(a.tested.sum()), spike_tested=int(a.spike_tested.sum()),
        clusters=int(a.is_cluster.sum()), spikes=int(a.is_spike.sum()), red=int((a.flag_level == "red").sum()),
        amber=int((a.flag_level == "amber").sum()), flagged_by_app=fl.groupby("app_key").size().to_dict(),
        verified_sama_total=int(a.sama_verified_count.sum()), min_q_spike=float(np.nanmin(a.severe_q_spike)),
        min_q_cluster=float(np.nanmin(a.severe_q_cluster)))
    return a


# ============================================================================================ 6. Tab 3 bridge (reviews)
def build_bridge(C: pd.DataFrame, apps: pd.DataFrame, cov: pd.DataFrame, checks: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    br = CONFIG["bridge"]
    pm, rm, hm = br["measure"], br["robustness_measure"], br["high_precision_measure"]
    assert not is_binary(pm) and is_binary(rm) and is_binary(hm)
    k = br["trailing_weeks"]
    weeks = window_weeks()
    W = C[C.week_start.isin(weeks)].copy()
    W["fail"] = mvec(W, pm)
    W["fail_sq"] = W.fail ** 2
    W["fail_argmax"] = mvec(W, rm)
    W["fail_hard"] = mvec(W, hm)
    vc = ["fail", "fail_sq", "fail_argmax", "fail_hard"]
    g = W.groupby(["app_key", "week_start"], sort=True)
    a = g[vc].sum()
    a["n_reviews"] = g.size()
    idx = pd.MultiIndex.from_product([apps.app_key.tolist(), weeks], names=["app_key", "week_start"])
    a = a.reindex(idx, fill_value=0).reset_index()
    a["scope"] = "app"
    m = a.groupby("week_start", sort=True)[vc + ["n_reviews"]].sum().reset_index()
    m["app_key"], m["scope"] = MARKET, "market_pooled"
    m["n_apps_pool"] = m.week_start.map(a[a.n_reviews > 0].groupby("week_start").size()).fillna(0).astype(int)
    B = pd.concat([a, m], ignore_index=True).sort_values(["app_key", "week_start"], kind="mergesort").reset_index(drop=True)
    for c in vc + ["n_reviews"]:
        B[c + "_tr"] = B.groupby("app_key", sort=False)[c].transform(lambda s: s.rolling(k, min_periods=1).sum())
    first = B.app_key.map(cov.first_review_date)
    B["app_covered"] = np.where(B.scope == "app", B.week_start >= first, True).astype(bool)
    A = B[B.scope == "app"]
    wts = A.groupby("app_key").n_reviews.sum() / A.n_reviews.sum()
    fw = fixed_weight_rows(A, wts, {"failure_mean_prob": (False, "fail", "fail_sq"),
                                    "failure_argmax_share": (True, "fail_argmax", None),
                                    "failure_hard_share": (True, "fail_hard", None)}, "n_reviews")
    At = A.assign(n_reviews=A.n_reviews_tr, fail=A.fail_tr, fail_sq=A.fail_sq_tr)
    fwt = fixed_weight_rows(At, wts, {"failure_mean_prob_trailing": (False, "fail", "fail_sq")}, "n_reviews")
    fw = fw.merge(fwt.drop(columns=["n_apps"]).rename(columns={"n_reviews": "n_reviews_trailing"}), on="week_start")
    n, nt = B.n_reviews.to_numpy(float), B.n_reviews_tr.to_numpy(float)
    out = pd.DataFrame({"scope": B.scope, "app_key": B.app_key, "week_start": B.week_start, "app_covered": B.app_covered,
                        "n_apps": np.where(B.scope == "app", 1, B.n_apps_pool.fillna(0)).astype(int),
                        "n_reviews": B.n_reviews.astype(int)})
    out["failure_mean_prob"], out["failure_mean_prob_ci_lo"], out["failure_mean_prob_ci_hi"] = est_ci(False, B.fail, B.fail_sq, n)
    out["failure_argmax_count"] = B.fail_argmax.astype(int)
    out["failure_argmax_share"], out["failure_argmax_share_ci_lo"], out["failure_argmax_share_ci_hi"] = est_ci(True, B.fail_argmax, None, n)
    out["failure_hard_count"] = B.fail_hard.astype(int)
    out["failure_hard_share"], out["failure_hard_share_ci_lo"], out["failure_hard_share_ci_hi"] = est_ci(True, B.fail_hard, None, n)
    out["n_reviews_trailing"] = nt.astype(int)
    out["failure_mean_prob_trailing"], out["failure_mean_prob_trailing_ci_lo"], out["failure_mean_prob_trailing_ci_hi"] = \
        est_ci(False, B.fail_tr, B.fail_sq_tr, nt)
    fw["scope"], fw["app_key"], fw["app_covered"] = "market_fixed_weight", MARKET, True
    out = pd.concat([out, fw], ignore_index=True)
    out["week_end"] = out.week_start + pd.Timedelta(days=6)
    out["meets_min_cell"] = out.n_reviews >= CONFIG["min_cell_n"]
    out["meets_min_cell_trailing"] = out.n_reviews_trailing >= CONFIG["min_cell_n"]
    out["trailing_weeks"] = k
    mk = B[B.scope == "market_pooled"]
    out["market_failure_mean_prob_window"] = float(mk.fail.sum() / mk.n_reviews.sum())
    cal = pd.read_parquet(MARTS_IN / "mart_bridge_calendar_weeks.parquet")
    cal["week_start"] = pd.to_datetime(cal.week_start).astype("datetime64[ns]")
    keep = ["week_start", "bridge_event", "event_window_id", "peak_type", "is_peak", "is_trough", "expected_uplift_pct",
            "expected_uplift_ci_lo_pct", "expected_uplift_ci_hi_pct", "observed_uplift_pct", "pos_value_sar_mn",
            "payday_date", "has_payday", "post_payday_week", "salary_window_days", "ram_main_days", "last10_days",
            "eid_fitr_days", "post_eid_days", "pre_adha_days", "eid_adha_days", "in_review_common_window"]
    out = out.merge(cal[keep], on="week_start", how="left", validate="many_to_one")
    assert out.bridge_event.notna().all() and out.in_review_common_window.all(), "bridge weeks outside the calendar mart"
    out = out.drop(columns=["in_review_common_window"])
    out["is_salary_week"] = out.has_payday == 1
    out["is_post_salary_week"] = out.post_payday_week == 1
    out["is_ramadan_week"] = (out.ram_main_days + out.last10_days) > 0
    out["is_eid_week"] = (out.eid_fitr_days + out.eid_adha_days) > 0
    out["is_pos_peak_week"] = out.is_peak.astype(bool)
    for c in [c for c in out.columns if c.startswith("failure_") and out[c].dtype.kind == "f"]:
        out.loc[~out.app_covered.astype(bool), c] = np.nan
    out["join_key"] = ("week_start = review_date - dayofweek(review_date) (DuckDB, Sunday = 0) = "
                       "mart_bridge_calendar_weeks.week_start")
    out = app_cols(out, apps)
    out["review_window"] = REVIEW_WINDOW
    out = common_meta(out, f"{rule_text(pm)} (primary); {rule_text(rm)}; {rule_text(hm)}", (
        "Tab 3, review side: one row per app x full Sun-Sat week in COMMON_WINDOW (91 weeks), plus market rows: "
        "market_pooled (all reviews pooled: totals) and market_fixed_weight (app values averaged with fixed weights = each "
        "app's share of window reviews; apps without a review that week drop out and the rest are renormalised; normal "
        "approximation CIs): chart the fixed-weight series, not the pooled one (AUDIT-F). failure_mean_prob = mean "
        "calibrated P(transfer_payment_card_fail) (primary, t CI); failure_argmax_share = argmax share (robustness, "
        "Wilson); failure_hard_share = share with P > 0.75 (high-precision list, precision 1.00 in AUDIT-F's sample, "
        f"recall about 0.57). *_trailing = the {k} weeks ending here pooled. Calendar columns come from "
        "mart_bridge_calendar_weeks through the documented week key (join_key). is_salary_week = has_payday (the week "
        "holding the government payday); is_post_salary_week = post_payday_week; is_ramadan_week = any Ramadan day; "
        "is_eid_week = any Eid holiday day; is_pos_peak_week = the calendar mart's POS peak."),
        " ".join([CAV["bridge"], CAV["model"], CAV["cells"], CAV["window"]]))
    cols = ["scope", "app_key", "app_name", "app_type", "week_start", "week_end", "app_covered", "n_apps", "n_reviews",
            "meets_min_cell", "failure_mean_prob", "failure_mean_prob_ci_lo", "failure_mean_prob_ci_hi",
            "failure_argmax_count", "failure_argmax_share", "failure_argmax_share_ci_lo", "failure_argmax_share_ci_hi",
            "failure_hard_count", "failure_hard_share", "failure_hard_share_ci_lo", "failure_hard_share_ci_hi",
            "trailing_weeks", "n_reviews_trailing", "meets_min_cell_trailing", "failure_mean_prob_trailing",
            "failure_mean_prob_trailing_ci_lo", "failure_mean_prob_trailing_ci_hi", "market_failure_mean_prob_window"] + \
        keep[1:-1] + ["is_salary_week", "is_post_salary_week", "is_ramadan_week", "is_eid_week", "is_pos_peak_week",
                      "join_key", "review_window", "aggregation", "config_id", "definition", "caveat"]
    out = out[cols].sort_values(["scope", "app_key", "week_start"], kind="mergesort").reset_index(drop=True)
    for c in ("failure_argmax_count", "failure_hard_count"):
        out[c] = out[c].astype("Int64")
    B = B[B.scope == "app"].merge(out[out.scope == "app"][["app_key", "week_start", "is_salary_week", "is_post_salary_week",
                                                             "is_ramadan_week", "is_eid_week", "is_pos_peak_week"]],
                                  on=["app_key", "week_start"], validate="1:1")
    test = build_bridge_tests(B[B.app_covered].copy(), apps, checks)
    checks["bridge_weekly"] = dict(rows=int(len(out)), reviews=int(len(W)),
                                   market_failure_mean_prob=float(out.market_failure_mean_prob_window.iloc[0]),
                                   market_failure_argmax_share=float(W.fail_argmax.mean()),
                                   market_failure_hard_share=float(W.fail_hard.mean()))
    return out, test


def _glm(df: pd.DataFrame, y_col: str, treat: list[str], time: str):
    """Binomial GLM (logit) on app-week cells: [y, n - y] ~ app FE + time controls + treatments; y may be a sum of
    probabilities (quasi-likelihood). Cluster-robust SEs by calendar week (all apps share a week's shocks)."""
    d = df[df.n_reviews > 0].copy()
    Xp = [pd.get_dummies(d.app_key, prefix="app", drop_first=True, dtype=float)]
    if time == "month_fe":
        Xp.append(pd.get_dummies(d.week_start.dt.to_period("M").astype(str), prefix="m", drop_first=True, dtype=float))
    else:
        t = ((d.week_start - window_weeks()[0]).dt.days // 7).to_numpy().reshape(-1, 1).astype(float)
        st = SplineTransformer(n_knots=CONFIG["bridge"]["spline_knots"], degree=3, include_bias=False)
        st.fit(np.arange(len(window_weeks()), dtype=float).reshape(-1, 1))
        Xp.append(pd.DataFrame(st.transform(t), index=d.index, columns=[f"s{i}" for i in range(st.n_features_out_)]))
    Xp.append(d[treat].astype(float))
    X = sm.add_constant(pd.concat(Xp, axis=1))
    y = np.column_stack([d[y_col].to_numpy(float), (d.n_reviews - d[y_col]).to_numpy(float)])
    groups = pd.factorize(d.week_start)[0]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = sm.GLM(y, X, family=sm.families.Binomial()).fit(cov_type="cluster", cov_kwds={"groups": groups})
    return res, d


def build_bridge_tests(B: pd.DataFrame, apps: pd.DataFrame, checks: dict) -> pd.DataFrame:
    br = CONFIG["bridge"]
    rows = []
    sal = ["is_salary_week", "is_post_salary_week"]
    joint = sal + ["is_ramadan_week", "is_eid_week"]
    d_sal = "app FE + calendar-month FE + payday-week and post-payday-week dummies (vs the other weeks of the same month)"
    d_joint = "app FE + cubic spline in time + payday-week, post-payday-week, Ramadan and Eid dummies (joint model)"
    d_pos_s = "app FE + cubic spline in time + POS peak-week dummy"
    d_pos_m = "app FE + calendar-month FE + POS peak-week dummy (vs the other weeks of the same month)"
    specs = [("salary_week", "is_salary_week", sal, "month_fe", d_sal),
             ("post_salary_week", "is_post_salary_week", sal, "month_fe", d_sal),
             ("salary_week", "is_salary_week", joint, "spline", d_joint),
             ("post_salary_week", "is_post_salary_week", joint, "spline", d_joint),
             ("ramadan_week", "is_ramadan_week", joint, "spline", d_joint),
             ("eid_week", "is_eid_week", joint, "spline", d_joint),
             ("pos_peak_week", "is_pos_peak_week", ["is_pos_peak_week"], "spline", d_pos_s),
             ("pos_peak_week", "is_pos_peak_week", ["is_pos_peak_week"], "month_fe", d_pos_m)]
    k_drop = br["sensitivity_drop_top_weeks"]
    wk = B.groupby("week_start")[["fail", "n_reviews"]].sum()
    top = sorted((wk.fail / wk.n_reviews).sort_values(ascending=False, kind="mergesort").index[:k_drop])
    top_txt = ", ".join(str(t.date()) for t in top)
    variants = [("pooled_model", "fail", B, "", specs),
                ("pooled_model_sensitivity", "fail", B[~B.week_start.isin(top)],
                 f"excluding the {k_drop} weeks with the highest pooled failure probability ({top_txt}); ", specs),
                ("pooled_model_robustness", "fail_argmax", B, "argmax failure counts; ",
                 [s for s in specs if s[3] == "month_fe"])]
    for scope, ycol, data, prefix, sp in variants:
        fits = {}
        for contrast, tcol, treat, time, desc in sp:
            key = (tuple(treat), time)
            if key not in fits:
                fits[key] = _glm(data, ycol, treat, time)
            res, d = fits[key]
            b, se = float(res.params[tcol]), float(res.bse[tcol])
            inn, out_ = d[d[tcol]], d[~d[tcol]]
            rows.append(dict(scope=scope, app_key=MARKET, contrast=contrast, method="binomial_glm_logit",
                             measure=("transfer_fail (mean probability)" if ycol == "fail" else "transfer_fail_argmax"),
                             model_spec=f"{time}: {prefix}{desc}", estimate_type="odds_ratio", estimate=float(np.exp(b)),
                             ci_lo=float(np.exp(b - ZCRIT * se)), ci_hi=float(np.exp(b + ZCRIT * se)),
                             p_value=float(res.pvalues[tcol]), rate_in=float(inn[ycol].sum() / inn.n_reviews.sum()),
                             rate_out=float(out_[ycol].sum() / out_.n_reviews.sum()), n_reviews_in=int(inn.n_reviews.sum()),
                             n_reviews_out=int(out_.n_reviews.sum()), n_weeks_in=int(inn.week_start.nunique()),
                             n_weeks_out=int(out_.week_start.nunique()), n_app_weeks=int(len(d)),
                             n_clusters=int(d.week_start.nunique()), converged=bool(res.converged)))
    loao = {}
    for contrast, tcol, treat, time, desc in specs:
        ors, ps = [], []
        for app in sorted(B.app_key.unique()):
            res, _ = _glm(B[B.app_key != app], "fail", treat, time)
            ors.append(float(np.exp(res.params[tcol])))
            ps.append((float(res.pvalues[tcol]), app))
        loao[f"{contrast} [{time}]"] = dict(odds_ratio_min=round(min(ors), 4), odds_ratio_max=round(max(ors), 4),
                                            p_max=round(max(ps)[0], 4), app_dropped_at_p_max=max(ps)[1],
                                            n_fits_p_below_alpha=int(sum(p_ < ALPHA for p_, _ in ps)), n_fits=len(ps))
    checks["bridge_leave_one_app_out"] = loao
    checks["bridge_sensitivity_dropped_weeks"] = top_txt
    for contrast, tcol in (("salary_week", "is_salary_week"), ("post_salary_week", "is_post_salary_week"),
                           ("ramadan_week", "is_ramadan_week"), ("eid_week", "is_eid_week"),
                           ("pos_peak_week", "is_pos_peak_week")):
        for app, d in [(MARKET, B)] + [(a_, g_) for a_, g_ in B.groupby("app_key", sort=True)]:
            inn, out_ = d[d[tcol]], d[~d[tcol]]
            ta = (inn.fail.sum(), inn.fail_sq.sum(), inn.n_reviews.sum())
            tb = (out_.fail.sum(), out_.fail_sq.sum(), out_.n_reviews.sum())
            dd, dlo, dhi, p = diff_ci(False, ta, tb)
            rows.append(dict(scope="pooled_descriptive" if app == MARKET else "app_descriptive", app_key=app,
                             contrast=contrast, method="welch_mean_difference", measure="transfer_fail (mean probability)",
                             model_spec="mean failure probability in the contrast weeks minus all other weeks (review level)",
                             estimate_type="mean_diff_pts", estimate=float(100 * dd[0]), ci_lo=float(100 * dlo[0]),
                             ci_hi=float(100 * dhi[0]), p_value=float(p[0]), rate_in=float(rate(ta[0], ta[2])),
                             rate_out=float(rate(tb[0], tb[2])), n_reviews_in=int(ta[2]), n_reviews_out=int(tb[2]),
                             n_weeks_in=int(inn.week_start.nunique()), n_weeks_out=int(out_.week_start.nunique()),
                             n_app_weeks=int(len(d)), n_clusters=np.nan, converged=True))
    T = pd.DataFrame(rows)
    fam = (T.scope == "app_descriptive").to_numpy()
    T["q_value"] = T.p_value
    T.loc[fam, "q_value"] = bh(T.loc[fam, "p_value"].to_numpy())
    T["significant"] = np.where(fam, T.q_value < CONFIG["fdr_q"], T.p_value < ALPHA)
    up = np.where(T.estimate_type == "odds_ratio", T.estimate > 1, T.estimate > 0)
    T["direction"] = np.select([T.significant & up, T.significant], ["higher_in_contrast_weeks", "lower_in_contrast_weeks"],
                               "no_significant_difference")
    T["meets_min_cell"] = (T.n_reviews_in >= CONFIG["min_cell_n"]) & (T.n_reviews_out >= CONFIG["min_cell_n"])
    T = app_cols(T, apps)
    T["review_window"] = REVIEW_WINDOW
    T = common_meta(T, f"{rule_text(br['measure'])} (primary); {rule_text(br['robustness_measure'])} (robustness rows)", (
        "Tests whether the transfer / payment / card failure measure is higher in payday (salary) weeks, the week after "
        "payday, Ramadan, Eid or POS-peak weeks (full Sun-Sat weeks of COMMON_WINDOW, app-weeks with reviews; vision_bank "
        "only after its Play coverage starts). pooled_model: binomial GLM (logit, quasi-likelihood on summed "
        "probabilities) on app-week cells with app fixed effects and time controls (calendar-month fixed effects, or a "
        f"cubic B-spline in week with {br['spline_knots']} knots), cluster-robust SEs by week; estimate = odds ratio with a "
        f"Wald CI. pooled_model_sensitivity: the same without the {br['sensitivity_drop_top_weeks']} weeks with the highest "
        "pooled failure probability. pooled_model_robustness: month-FE models on argmax counts. pooled_descriptive / "
        "app_descriptive: mean failure probability in the contrast weeks minus all other weeks, percentage points, Welch CI "
        "at review level (ignores within-week clustering, so optimistic); app rows: q_value = BH over all app x contrast "
        "rows (other rows: q_value = p_value, pre-specified contrasts). significant: p < 0.05 (pooled rows) or q < "
        f"{CONFIG['fdr_q']} (app rows). Non-significance is a valid result."),
        " ".join([CAV["bridge"], CAV["model"], CAV["window"]]))
    cols = ["scope", "app_key", "app_name", "app_type", "contrast", "method", "measure", "model_spec", "estimate_type",
            "estimate", "ci_lo", "ci_hi", "p_value", "q_value", "significant", "direction", "rate_in", "rate_out",
            "n_reviews_in", "n_reviews_out", "n_weeks_in", "n_weeks_out", "n_app_weeks", "n_clusters", "converged",
            "meets_min_cell", "review_window", "aggregation", "config_id", "definition", "caveat"]
    T = T[cols].sort_values(["scope", "contrast", "app_key", "model_spec"], kind="mergesort").reset_index(drop=True)
    pmd = T[T.scope.str.startswith("pooled_model")]
    checks["bridge_tests"] = {f"{r.scope} | {r.contrast} [{r.model_spec.split(':')[0]}]": dict(
        odds_ratio=round(r.estimate, 4), ci=[round(r.ci_lo, 4), round(r.ci_hi, 4)], p=round(r.p_value, 4),
        converged=r.converged) for r in pmd.itertuples()}
    return T


# ============================================================================================== 7. app scorecard
def build_scorecard(C: pd.DataFrame, heads: dict, apps: pd.DataFrame, checks: dict) -> pd.DataFrame:
    X = C[["app_key"]].copy()
    items = []   # (group, measure, binary, value column)
    for c in heads["friction"]:
        X[f"friction:{c}"] = (C.friction == c).to_numpy(np.float64)
        items.append(("friction_mix", c, True))
    X["churn:satisfied"] = (C.churn_intent == "satisfied").to_numpy(np.float64)
    X["churn:frustrated_staying"] = (C.churn_intent == "frustrated_staying").to_numpy(np.float64)
    X["churn:exit_intent_argmax"] = C.churn_intent.isin(["active_quit", "considering_switch"]).to_numpy(np.float64)
    items += [("churn_mix", "satisfied", True), ("churn_mix", "frustrated_staying", True),
              ("churn_mix", "exit_intent_argmax", True)]
    for m in ("complaint", "crash_bug", "transfer_fail", "transfer_fail_hard", "quit", "exit_intent"):
        X[f"summary:{m}"] = mvec(C, m)
        items.append(("summary", m, is_binary(m)))
    vcols = [c for c in X.columns if ":" in c]
    for c in vcols:
        X[c + "__sq"] = X[c] ** 2
    X["_s1"] = C.rating.astype(float).to_numpy()
    X["_s2"] = X._s1 ** 2
    g = X.groupby("app_key", sort=True)
    a = g[vcols + [c + "__sq" for c in vcols] + ["_s1", "_s2"]].sum()
    a["n_reviews"] = g.size()
    a.loc[MARKET] = a.sum()
    sm_, slo, shi, _ = mean_ci(a._s1, a._s2, a.n_reviews)
    a["avg_stars"], a["avg_stars_ci_lo"], a["avg_stars_ci_hi"] = sm_, slo, shi
    rows = []
    for grp, meas, binary in items:
        col = {"friction_mix": "friction", "churn_mix": "churn", "summary": "summary"}[grp] + ":" + meas
        s1, s2, n = a[col].to_numpy(float), a[col + "__sq"].to_numpy(float), a.n_reviews.to_numpy(float)
        est, lo, hi = est_ci(binary, s1, s2, n)
        mi = list(a.index).index(MARKET)
        rest = (s1[mi] - s1, s2[mi] - s2, n[mi] - n)
        d, dlo, dhi, p = diff_ci(binary, (s1, s2, n), rest)
        for i, app in enumerate(a.index):
            rows.append(dict(app_key=app, group=grp, measure=meas, binary=binary, n_reviews=int(n[i]),
                             count=(int(round(s1[i])) if binary else np.nan), value=float(est[i]), value_ci_lo=float(lo[i]),
                             value_ci_hi=float(hi[i]), diff_vs_rest_pts=float(100 * d[i]) if app != MARKET else np.nan,
                             diff_vs_rest_ci_lo=float(100 * dlo[i]) if app != MARKET else np.nan,
                             diff_vs_rest_ci_hi=float(100 * dhi[i]) if app != MARKET else np.nan,
                             p_vs_rest=float(p[i]) if app != MARKET else np.nan,
                             avg_stars=float(a.avg_stars.iloc[i]), avg_stars_ci_lo=float(a.avg_stars_ci_lo.iloc[i]),
                             avg_stars_ci_hi=float(a.avg_stars_ci_hi.iloc[i])))
    S = pd.DataFrame(rows)
    mk = S[S.app_key == MARKET].set_index(["group", "measure"]).value
    S["market_value"] = [mk[(g_, m_)] for g_, m_ in zip(S.group, S.measure)]
    S["q_vs_rest"] = bh(S.p_vs_rest.to_numpy())
    S["above_market_sig"] = (S.q_vs_rest < CONFIG["fdr_q"]) & (S.diff_vs_rest_pts > 0)
    S["below_market_sig"] = (S.q_vs_rest < CONFIG["fdr_q"]) & (S.diff_vs_rest_pts < 0)
    S["rank_among_apps"] = np.nan
    for (g_, m_), gg in S[S.app_key != MARKET].groupby(["group", "measure"], sort=True):
        o = gg.sort_values(["value", "app_key"], ascending=[False, True], kind="mergesort")
        S.loc[o.index, "rank_among_apps"] = np.arange(1, len(o) + 1)
    S["rank_among_apps"] = S.rank_among_apps.astype("Int64")
    S["is_top_friction"] = False
    fr = S[(S.group == "friction_mix") & (S.measure != "no_problem")]
    for app, gg in fr.groupby("app_key", sort=True):
        o = gg.sort_values(["value", "measure"], ascending=[False, True], kind="mergesort")
        S.loc[o.index[0], "is_top_friction"] = True
    S["measure_label"] = S.measure.map({**CLASS_LABEL, **MEASURE_LABEL})
    S["group_label"] = S.group.map({"friction_mix": "Friction mix (main problem, argmax)",
                                    "churn_mix": "Churn mix (argmax; quit and considering merged)",
                                    "summary": "Summary measures"})
    S["aggregation"] = [("argmax share" if g_ != "summary" else rule_text(m_)) for g_, m_ in zip(S.group, S.measure)]
    S["value_unit"] = np.where(S.binary, "share of reviews", "mean probability")
    S["meets_min_cell"] = S.n_reviews >= CONFIG["min_cell_n"]
    S["scope"] = np.where(S.app_key == MARKET, "market_pooled", "app")
    S = app_cols(S, apps)
    S["review_window"] = REVIEW_WINDOW
    S["config_id"] = CONFIG["config_id"]
    S["definition"] = (
        "One row per app (ALL_APPS = 18 pooled) x measure, COMMON_WINDOW. friction_mix: argmax share of each of the 9 "
        "friction classes (adds to 1); churn_mix: argmax shares of satisfied, frustrated_staying and quit-or-considering "
        "(active_quit + considering_switch merged; adds to 1); summary: complaint, crash_bug, transfer_fail = mean "
        "calibrated probability (t CI; diff by Welch); transfer_fail_hard = share with P > 0.75; quit = rage-quit index "
        "P(active_quit) > 0.75; exit_intent = P(quit) + P(considering) > 0.75 (Wilson; diff by Newcombe and a z test). "
        "diff_vs_rest_pts = the app minus the other 17 apps pooled, percentage points; q_vs_rest = BH over all app x "
        "measure rows. rank_among_apps: 1 = highest value. is_top_friction = the app's largest problem class. avg_stars "
        "with a t CI (same n).")
    S["caveat"] = " ".join([CAV["model"], CAV["quit"], CAV["cells"], CAV["window"]])
    cols = ["scope", "app_key", "app_name", "app_type", "group", "group_label", "measure", "measure_label", "n_reviews",
            "count", "value", "value_ci_lo", "value_ci_hi", "value_unit", "market_value", "diff_vs_rest_pts",
            "diff_vs_rest_ci_lo", "diff_vs_rest_ci_hi", "p_vs_rest", "q_vs_rest", "above_market_sig", "below_market_sig",
            "rank_among_apps", "is_top_friction", "avg_stars", "avg_stars_ci_lo", "avg_stars_ci_hi", "meets_min_cell",
            "review_window", "aggregation", "config_id", "definition", "caveat"]
    S = S[cols].sort_values(["scope", "app_key", "group", "measure"], kind="mergesort").reset_index(drop=True)
    S["count"] = S["count"].astype("Int64")
    for grp in ("friction_mix", "churn_mix"):
        s = S[S.group == grp].groupby("app_key").value.sum()
        assert np.allclose(s, 1.0, atol=1e-9), f"{grp} does not add to 1"
    checks["scorecard"] = dict(rows=int(len(S)), window_reviews=int(a.loc[MARKET, "n_reviews"]))
    return S


# ================================================================================================= headlines
def fmt_pct(v, d=1):
    return f"{100 * v:.{d}f}%"


def build_headlines(M: dict, checks: dict) -> pd.DataFrame:
    H = []
    sc = M["mart_review_app_scorecard"]
    mk = sc[sc.scope == "market_pooled"].set_index("measure")
    q, ex = mk.loc["quit"], mk.loc["exit_intent"]
    H.append(dict(headline_id="R1_market_ragequit_index", tab="Tab 1",
                  statement=(f"Rage-quit index: {fmt_pct(q.value, 2)} of Play reviews in the common window carry a "
                             f"confident quit (P(active_quit) > 0.75) [{fmt_pct(q.value_ci_lo, 2)}, {fmt_pct(q.value_ci_hi, 2)}], "
                             f"n = {int(q.n_reviews):,}; quit or considering a switch: {fmt_pct(ex.value, 2)} "
                             f"[{fmt_pct(ex.value_ci_lo, 2)}, {fmt_pct(ex.value_ci_hi, 2)}]. An index, not prevalence "
                             "(it under-counts by about 20-35%)."),
                  value=100 * q.value, ci_lo=100 * q.value_ci_lo, ci_hi=100 * q.value_ci_hi, p_value=np.nan,
                  n=int(q.n_reviews), unit="% of reviews", source_mart="mart_review_app_scorecard",
                  source_filter="scope='market_pooled' AND measure IN ('quit','exit_intent')"))
    ap = sc[(sc.scope == "app") & (sc.measure == "quit")].sort_values(["value", "app_key"], ascending=[False, True])
    top, bot = ap.iloc[0], ap.iloc[-1]
    H.append(dict(headline_id="R2_ragequit_range", tab="Tab 1",
                  statement=(f"Rage-quit index by app ranges from {fmt_pct(bot.value)} ({bot.app_name}, n = {int(bot.n_reviews):,}, "
                             f"CI {fmt_pct(bot.value_ci_lo)}-{fmt_pct(bot.value_ci_hi)}) to {fmt_pct(top.value)} ({top.app_name}, "
                             f"n = {int(top.n_reviews):,}, CI {fmt_pct(top.value_ci_lo)}-{fmt_pct(top.value_ci_hi)})."),
                  value=100 * top.value, ci_lo=100 * top.value_ci_lo, ci_hi=100 * top.value_ci_hi, p_value=top.p_vs_rest,
                  n=int(top.n_reviews), unit="% of reviews (highest app)", source_mart="mart_review_app_scorecard",
                  source_filter="scope='app' AND measure='quit'"))
    s = M["mart_review_post_update_summary"]

    def pu(basis, metric):
        return s[(s.basis == basis) & (s.app_key == MARKET) & (s.metric == metric)].iloc[0]

    r, ri, rc = pu("common_window", "complaint"), pu("common_window_isolated", "complaint"), pu("common_window", "crash_bug")
    H.append(dict(headline_id="R3_post_update", tab="Tab 1",
                  statement=(f"In the 14 days after a new app version, the mean complaint probability moves by "
                             f"{r.mean_change:+.2f} pts vs the 30 days before (95% CI {r.mean_change_ci_lo:+.2f} to "
                             f"{r.mean_change_ci_hi:+.2f}; {int(r.n_events)} releases of {int(r.n_apps)} apps, >= 50 reviews "
                             f"per window); crash / bug {rc.mean_change:+.2f} pts [{rc.mean_change_ci_lo:+.2f}, "
                             f"{rc.mean_change_ci_hi:+.2f}]. {int(r.n_sig_increase)} releases show a significant complaint "
                             f"rise and {int(r.n_sig_decrease)} a significant fall (BH q < {CONFIG['fdr_q']}). Releases with no "
                             f"other release in either window are few: {int(ri.n_events)} releases of {int(ri.n_apps)} apps, "
                             f"{ri.mean_change:+.2f} pts [{ri.mean_change_ci_lo:+.2f}, {ri.mean_change_ci_hi:+.2f}]."),
                  value=r.mean_change, ci_lo=r.mean_change_ci_lo, ci_hi=r.mean_change_ci_hi, p_value=np.nan,
                  n=int(r.n_events), unit="percentage points (mean over releases)", source_mart="mart_review_post_update_summary",
                  source_filter="basis LIKE 'common_window%' AND app_key='ALL_APPS'"))
    mm = M["mart_review_migration_matrix"]
    pool = mm[(mm.scope == "market_pooled") & (mm.to_group == "named_app")].sort_values(["verified_count", "to_key"], ascending=[False, True])
    t1, t2 = pool.iloc[0], pool.iloc[1]
    vm = checks["verification"]["migration"]["overall"]
    H.append(dict(headline_id="R4_verified_migration", tab="Tab 1",
                  statement=(f"Verified stated moves and comparisons naming one of the 18 apps: {int(t1.confirmed_named_from)} "
                             f"reviews, {int(pool.verified_move_count.sum())} of them stating a move or switch "
                             f"(of {vm['candidates']} candidates read, verified precision {fmt_pct(vm['precision_strict'])} "
                             f"[{fmt_pct(vm['ci'][0])}, {fmt_pct(vm['ci'][1])}]; n = {int(t1.n_reviews_from):,} reviews). Most named: "
                             f"{t1.to_name} {fmt_pct(t1.share_of_named)} [{fmt_pct(t1.share_of_named_ci_lo)}, "
                             f"{fmt_pct(t1.share_of_named_ci_hi)}], then {t2.to_name} {fmt_pct(t2.share_of_named)}. A lower bound: "
                             "reviews without a matched app name are not candidates."),
                  value=100 * t1.share_of_named, ci_lo=100 * t1.share_of_named_ci_lo, ci_hi=100 * t1.share_of_named_ci_hi,
                  p_value=np.nan, n=int(t1.confirmed_named_from), unit="% of verified named flows",
                  source_mart="mart_review_migration_matrix", source_filter="scope='market_pooled' AND to_group='named_app'"))
    un = M["mart_review_unmet_needs"]
    tops = un[(un.scope == "app") & un.is_top_specific_need & un.meets_min_app_n]
    clear = tops[tops.top_specific_need_is_clear.fillna(False).astype(bool)]
    cnt = clear.groupby("need").size().sort_values(ascending=False, kind="mergesort")
    n_other_top = int(un[(un.scope == "app") & un.is_top_need & (un.need == "other_need")].shape[0])
    mkn = un[(un.scope == "market_pooled") & (un.need == "any_need")].iloc[0]
    H.append(dict(headline_id="R5_top_needs", tab="Tab 1",
                  statement=(f"Top named unmet need per app where it is clear (its CI lies above the runner-up's), "
                             f"{len(clear)} of {len(tops)} apps with n >= {CONFIG['unmet']['min_app_n']}: "
                             + ", ".join(f"{CLASS_LABEL[k].split(' (')[0]} in {v}" for k, v in cnt.items())
                             + f"; in the other {len(tops) - len(clear)} apps the top two overlap. The catch-all 'other need' "
                               f"ranks first in {n_other_top} apps"
                             + f". Any unmet need: {fmt_pct(mkn.prevalence)} of reviews [{fmt_pct(mkn.prevalence_ci_lo)}, "
                               f"{fmt_pct(mkn.prevalence_ci_hi)}] (argmax, n = {int(mkn.n_reviews):,})."),
                  value=100 * mkn.prevalence, ci_lo=100 * mkn.prevalence_ci_lo, ci_hi=100 * mkn.prevalence_ci_hi,
                  p_value=np.nan, n=int(mkn.n_reviews), unit="% of reviews (any need)", source_mart="mart_review_unmet_needs",
                  source_filter="is_top_specific_need AND top_specific_need_is_clear AND meets_min_app_n"))
    e = M["mart_review_escalation_monthly"]
    vs = checks["verification"]["escalation"]["overall"]
    fl = e[e.flag_level.isin(["red", "amber"])]
    H.append(dict(headline_id="R6_escalation", tab="Tab 1",
                  statement=(f"Verified complaints to SAMA or another outside authority: {vs['confirmed']} reviews in the common "
                             f"window ({vs['candidates']} candidates read, verified precision {fmt_pct(vs['precision_strict'])} "
                             f"[{fmt_pct(vs['ci'][0])}, {fmt_pct(vs['ci'][1])}]; n = {int(e.n_reviews.sum()):,} reviews). "
                             f"Severe-complaint flags (verified SAMA + fees + transfer failures, BH q < {CONFIG['fdr_q']}): "
                             f"{int(e.is_cluster.sum())} app-months above the rest of the market, {int(e.is_spike.sum())} above "
                             f"the app's own baseline, of {int(e.tested.sum())} tested; {int((e.flag_level == 'red').sum())} red "
                             f"(with a verified outside-body complaint). Flagged months by app: "
                             # A10: display names, not app keys (the statement is shown verbatim in the Space)
                             + (", ".join(f"{fl.loc[fl.app_key == k, 'app_name'].iloc[0]} {v}" for k, v in
                                          fl.groupby('app_key').size().sort_values(ascending=False, kind='mergesort').items()) or "none")
                             + ". Screening signal, verified by Claude reading, not a human check."),
                  value=float(vs["confirmed"]), ci_lo=np.nan, ci_hi=np.nan, p_value=np.nan, n=int(e.n_reviews.sum()),
                  unit="verified reviews", source_mart="mart_review_escalation_monthly",
                  source_filter="flag_level IN ('red','amber')"))
    bt = M["mart_review_bridge_peak_test"]

    def pick(scope, contrast, spec):
        return bt[(bt.scope == scope) & (bt.contrast == contrast) & bt.model_spec.str.startswith(spec)].iloc[0]

    def orf(r):
        return f"OR {r.estimate:.2f} [{r.ci_lo:.2f}, {r.ci_hi:.2f}], p = {r.p_value:.3f}"

    sal, post = pick("pooled_model", "salary_week", "month_fe"), pick("pooled_model", "post_salary_week", "month_fe")
    sal_s, post_s = pick("pooled_model_sensitivity", "salary_week", "month_fe"), pick("pooled_model_sensitivity", "post_salary_week", "month_fe")
    ram, pk = pick("pooled_model", "ramadan_week", "spline"), pick("pooled_model", "pos_peak_week", "month_fe")
    loo = checks["bridge_leave_one_app_out"]["post_salary_week [month_fe]"]
    names = bt[bt.app_key.notna()].drop_duplicates("app_key").set_index("app_key").app_name
    H.append(dict(headline_id="R7_bridge_failures", tab="Tab 3",
                  statement=(f"Payment-failure complaints vs the other weeks of the same month: payday week {orf(sal)} "
                             f"({int(sal.n_weeks_in)} weeks); the week after payday {orf(post)} ({int(post.n_weeks_in)} weeks); "
                             f"POS peak weeks {orf(pk)} ({int(pk.n_weeks_in)} weeks); {int(sal.n_app_weeks):,} app-weeks, "
                             f"{int(sal.n_reviews_in + sal.n_reviews_out):,} reviews. Without the "
                             f"{CONFIG['bridge']['sensitivity_drop_top_weeks']} highest-failure weeks: payday week {orf(sal_s)}, "
                             f"week after {orf(post_s)}. Leaving one app out, the week-after effect keeps p < {ALPHA:.2f} in "
                             f"{loo['n_fits_p_below_alpha']} of {loo['n_fits']} fits, but not without "
                             f"{names.get(loo['app_dropped_at_p_max'], loo['app_dropped_at_p_max'])} (p = {loo['p_max']:.2f}). "
                             f"Ramadan weeks (time-spline model): {orf(ram)} ({int(ram.n_weeks_in)} weeks)."),
                  value=post.estimate, ci_lo=post.ci_lo, ci_hi=post.ci_hi, p_value=post.p_value,
                  n=int(post.n_reviews_in + post.n_reviews_out), unit="odds ratio (week after payday)",
                  source_mart="mart_review_bridge_peak_test", source_filter="scope LIKE 'pooled_model%'"))
    cp = sc[(sc.scope == "app") & (sc.measure == "complaint")].sort_values(["value", "app_key"], ascending=[False, True])
    c1, cn = cp.iloc[0], cp.iloc[-1]
    H.append(dict(headline_id="R8_complaint_range", tab="Tab 1",
                  statement=(f"Mean complaint probability: highest {c1.app_name} {fmt_pct(c1.value)} [{fmt_pct(c1.value_ci_lo)}, "
                             f"{fmt_pct(c1.value_ci_hi)}] (n = {int(c1.n_reviews):,}, {c1.avg_stars:.2f} stars), lowest "
                             f"{cn.app_name} {fmt_pct(cn.value)} [{fmt_pct(cn.value_ci_lo)}, {fmt_pct(cn.value_ci_hi)}] "
                             f"(n = {int(cn.n_reviews):,}, {cn.avg_stars:.2f} stars); market {fmt_pct(mk.loc['complaint'].value)}."),
                  value=100 * c1.value, ci_lo=100 * c1.value_ci_lo, ci_hi=100 * c1.value_ci_hi, p_value=c1.p_vs_rest,
                  n=int(c1.n_reviews), unit="mean probability, % (highest app)", source_mart="mart_review_app_scorecard",
                  source_filter="scope='app' AND measure='complaint'"))
    h = pd.DataFrame(H)
    h["aggregation"] = "see source mart"
    h["config_id"] = CONFIG["config_id"]
    h["caveat"] = CAV["model"]
    return h[["headline_id", "tab", "statement", "value", "ci_lo", "ci_hi", "p_value", "n", "unit", "source_mart",
              "source_filter", "aggregation", "config_id", "caveat"]]


# ============================================================================================ checks without marts
def calibration_in_the_large(D: pd.DataFrame, heads: dict, checks: dict):
    """Labels vs argmax vs sum of calibrated p on test_silver / val (labels from preds.npz in the models folder)."""
    z = np.load(PREDS_NPZ, allow_pickle=False)
    out = {}
    for split, key in (("test_silver", "test"), ("val", "val")):
        uid = pd.Series(z[f"uid_{key}"]).astype(str)
        sub = D.set_index("review_uid").reindex(uid)
        assert sub.app_key.notna().all(), f"{split} uids missing from the corpus predictions"
        res = {}
        for name, spec in CONFIG["measures"].items():
            h, classes = spec["head"], spec["classes"]
            y = z[f"y_{key}__{h}"]
            ci = [heads[h].index(c) for c in classes]
            p = sub[cls_cols(h, classes)].to_numpy(np.float64).sum(axis=1)
            res[name] = dict(n=int(len(uid)), labels=int(np.isin(y, ci).sum()), sum_p=round(float(p.sum()), 2),
                             argmax=int(sub[h].isin(classes).sum()), above_075=int((p > 0.75).sum()),
                             rule=spec["rule"], rule_value=round(float(mvec(sub.reset_index(), name).sum()), 2))
        res["_label_order_check_argmax_agreement"] = {
            h: round(float((np.array(heads[h])[z[f"logit_{key}__{h}"].argmax(axis=1)] == sub[h].to_numpy()).mean()), 4)
            for h in HEADS}
        out[split] = res
    checks["calibration_in_the_large"] = out


def sensitivity(C: pd.DataFrame, checks: dict):
    """Market-level shares in COMMON_WINDOW of each measure's class set under each rule (for the record)."""
    res = {}
    for name, spec in CONFIG["measures"].items():
        p = C[cls_cols(spec["head"], spec["classes"])].to_numpy(np.float64).sum(axis=1)
        res[name] = dict(mean_prob=round(float(p.mean()), 5), argmax=round(float(C[spec["head"]].isin(spec["classes"]).mean()), 5),
                         p_above_075=round(float((p > 0.75).mean()), 5), used=spec["rule"])
    checks["aggregation_sensitivity_market_shares"] = res


def week_key_duckdb_check(checks: dict):
    import duckdb
    d = pd.DataFrame({"review_date": pd.date_range(WIN_LO - pd.Timedelta(days=7), WIN_HI + pd.Timedelta(days=7), freq="D")})
    con = duckdb.connect()
    try:
        con.register("d", d)
        k = con.execute("SELECT review_date, CAST(review_date AS DATE) - CAST(dayofweek(review_date) AS INTEGER) AS wk "
                        "FROM d ORDER BY review_date").df()
    finally:
        con.close()
    mism = int((pd.to_datetime(k.wk).to_numpy() != week_key(d.review_date).to_numpy()).sum())
    checks["week_key_duckdb_vs_pandas_mismatches"] = mism
    assert mism == 0


def privacy_and_law_text_check(marts: dict, checks: dict):
    """No forbidden column, no review id, no 6-word run of any review text, no 7-word run of any law article."""
    forbidden = {"text", "review_uid", "user", "user_name", "username", "author", "review_id", "reply_text", "dev_reply",
                 "verdict", "short_reason"}
    hexrun = re.compile(r"[0-9a-f]{16,}")
    uids = set(pd.read_csv(VER_SAMA, usecols=["review_uid"]).review_uid) | \
        set(pd.read_csv(VER_MIG, usecols=["review_uid"]).review_uid)
    cells = set()
    for name, df in marts.items():
        bad = forbidden & set(df.columns)
        assert not bad, f"{name} has forbidden columns {bad}"
        for c in df.columns:
            if df[c].dtype == object or str(df[c].dtype) in ("str", "string"):
                for v in df[c].dropna().unique():
                    s = str(v)
                    assert not hexrun.search(s), f"{name}.{c} holds a long hex run (review id?)"
                    assert not any(u in s for u in uids if len(u) >= 8), f"{name}.{c} holds a verified uid"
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
    A = pd.read_parquet(LAWS / "articles.parquet", columns=["law_title", "article_text"])
    titles = set(A.law_title.dropna().unique()) | set(pd.read_parquet(MARTS_IN / "mart_law_calendar.parquet",
                                                                      columns=["law_title"]).law_title.dropna())
    mart_sh7 = set().union(*(shingles(AT.normalize(s), 7) for s in cells)) if cells else set()
    mart_sh7 -= set().union(*(shingles(AT.normalize(t), 7) for t in titles))      # law titles are metadata, not text
    law_hits = 0
    for t in A.article_text.dropna():
        w = AT.normalize(str(t)).split()
        if any(" ".join(w[i:i + 7]) in mart_sh7 for i in range(len(w) - 6)):
            law_hits += 1
    del A
    checks["privacy"] = dict(string_cells=len(cells), review_texts_sharing_a_6word_run_with_a_mart=hits,
                             law_articles_sharing_a_7word_run_with_a_mart_excluding_titles=law_hits,
                             verified_uids_checked=len(uids))
    assert hits == 0, "a mart string shares a 6-word run with a review text"
    assert law_hits == 0, "a mart string shares a 7-word run with a law article"


# =============================================================================================== writing
def write_parquet(df: pd.DataFrame, path: Path):
    t = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(t, path, compression="zstd", compression_level=9, write_statistics=True)


SAFE_VIEW = re.compile(r"^mart_review_[a-z0-9_]{1,60}$")


def register_duckdb(paths: dict[str, Path]):
    """Views over the mart Parquet files (build_duckdb.py convention: view name = file stem). Names are validated
    against SAFE_VIEW and path literals are quote-escaped (DuckDB cannot bind identifiers or paths in CREATE VIEW)."""
    import duckdb
    BACKUP.mkdir(parents=True, exist_ok=True)
    pre = BACKUP / "finpulse.duckdb.pre-A8b"
    if not pre.exists():
        shutil.copy2(DB, pre)
    shutil.copy2(DB, BACKUP / "finpulse.duckdb.before-last-A8b-run")
    con = duckdb.connect(str(DB))
    try:
        for name, p in sorted(paths.items()):
            if not SAFE_VIEW.match(name):
                raise ValueError(f"unsafe view name {name!r}")
            lit = p.resolve().as_posix().replace("'", "''")
            # Reviewed: `name` is validated against SAFE_VIEW (this script's fixed mart list) and `lit` is an escaped
            # literal of a path this script wrote; DuckDB cannot bind parameters inside CREATE VIEW.
            ddl = "CREATE OR REPLACE VIEW " + name + " AS SELECT * FROM read_parquet(['" + lit + "'], union_by_name=true)"
            con.execute(ddl)  # nosemgrep
            n = con.execute("SELECT count(*) FROM " + name).fetchone()[0]  # nosemgrep
            print(f"[duckdb] {name:38s} {n:6d} rows")
    finally:
        con.close()


def finalize(df: pd.DataFrame) -> pd.DataFrame:
    """Stable dtypes: datetimes -> timestamp[ms]; float32 -> float64; numpy bool kept."""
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
    ap.add_argument("--out", default=str(ROOT / "data" / "processed" / "marts"))
    ap.add_argument("--no-duckdb", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    checks: dict = {}
    D, heads = load_corpus(checks)
    test_human_gap(checks)
    human_check_caveat(checks)   # A13
    apps, cov = load_apps()
    C = CW.filter_common(D).copy()
    C["week_start"] = week_key(C.review_date)
    C["month_start"] = month_key(C.review_date)
    C = C.sort_values("review_uid", kind="mergesort").reset_index(drop=True)
    checks["common_window"] = dict(rows=int(len(C)), by_app=C.app_key.value_counts().sort_index().to_dict(),
                                   first=str(C.review_date.min().date()), last=str(C.review_date.max().date()))
    week_key_duckdb_check(checks)
    calibration_in_the_large(D, heads, checks)
    sensitivity(C, checks)
    norm = text_of(C)
    S_cand, M_cand = candidate_sets(C, norm)
    del norm
    S_ver, M_ver = load_verified(S_cand, M_cand, checks)
    marts: dict[str, pd.DataFrame] = {}
    marts["mart_review_ragequit_weekly"] = build_ragequit_weekly(C, apps, cov, checks)
    marts["mart_review_post_update_events"], marts["mart_review_post_update_summary"] = build_post_update(D, apps, checks)
    marts["mart_review_migration_matrix"], marts["mart_review_migration_sankey"] = build_migration(C, M_ver, apps, checks)
    marts["mart_review_unmet_needs"] = build_unmet(C, apps, checks)
    refs = build_law_refs(checks)
    marts["mart_review_escalation_law_refs"] = refs
    marts["mart_review_escalation_monthly"] = build_escalation(C, S_ver, apps, cov, refs, checks)
    marts["mart_review_bridge_weekly"], marts["mart_review_bridge_peak_test"] = build_bridge(C, apps, cov, checks)
    marts["mart_review_app_scorecard"] = build_scorecard(C, heads, apps, checks)
    marts["mart_review_headlines"] = build_headlines(marts, checks)
    marts = {k: finalize(v) for k, v in marts.items()}
    privacy_and_law_text_check(marts, checks)
    paths, manifest = {}, {"built_by": BUILT_BY, "config": copy.deepcopy(CONFIG), "marts": {}, "inputs": {}, "checks": checks}
    for name in sorted(marts):
        df = marts[name]
        p = out / f"{name}.parquet"
        write_parquet(df, p)
        paths[name] = p
        manifest["marts"][name] = dict(rows=int(len(df)), cols=int(df.shape[1]), sha256=sha256(p))
        print(f"[write] {name:38s} {len(df):6d} rows x {df.shape[1]:3d} cols")
    for f in (PRED, PRED_TH, PREDS_NPZ, REV / "reviews.parquet", REV / "apps.csv", REV / "app_coverage.csv",
              REV / "releases.parquet", ALIASES, ROOT / "scripts" / "ar_text.py", ROOT / "scripts" / "common_window.py",
              VER_SAMA, VER_MIG, MARTS_IN / "mart_bridge_calendar_weeks.parquet", MARTS_IN / "mart_law_calendar.parquet",
              LAWS / "law_decisions.parquet", LAWS / "articles.parquet", MCP_REF, HUMAN_REPORT):
        manifest["inputs"][f.relative_to(ROOT).as_posix()] = sha256(f)
    manifest["environment"] = {m: importlib.metadata.version(m) for m in
                               ("pandas", "numpy", "pyarrow", "statsmodels", "scikit-learn", "scipy", "duckdb")}
    manifest["environment"]["python"] = sys.version.split()[0]
    (out / "_manifest_a8b.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    if not a.no_duckdb:
        register_duckdb(paths)
    print("checks:", json.dumps(checks, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
