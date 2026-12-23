"""Copy and slim the FinPulse marts into ``space/data`` for the Streamlit Space (A9).

The Space reads only the Parquet files this script writes. It has no model,
no DuckDB file and no review text. The script is deterministic: the same
inputs give byte-identical outputs (zstd Parquet, source row order, schema
metadata stripped, no timestamps, sorted JSON manifest).

Run from the project root::

    .venv\\Scripts\\python.exe -I scripts\\export_space_data.py
        [--out space/data] [--skip-text-checks]

Reads (read-only):
  data/processed/marts/mart_*.parquet       A8a / A8b / C1 / C2 marts (copied, slimmed, public naming applied)
  data/processed/marts/_manifest_a8b.json   bridge leave-one-app-out check
  finpulse.duckdb                           view definitions (opened read-only)
  models/a6/<run>/out/metrics/*.json        model-quality numbers (A6)
  models/a6/<run>/runs/<final>/preds.npz    test_silver labels + logits only (A12b reliability bins;
                                            the uid arrays in the file are never loaded)
  data/processed/labeling/label_schema.json head and class names only
  reports/human-verification.json           A13: aggregate scores of the human VERIFY round (no labels, uids or notes)
  data/processed/reviews/reviews.parquet    in memory only, privacy check
  data/processed/laws/articles.parquet      in memory only, privacy check
It never reads data/processed/labeling/verified_candidates/ and never prints
review or law text: the privacy checks report counts only.

I1 public naming (Jyad, 2026-12-23): the Space names no vendors, models or compute providers. Every exported
string cell passes through PUBLIC_TEXT, a fixed list of phrase rewrites (for example the label model becomes
"the A6 fine-tuned Arabic language model" and its silver labels come "from the agentic system"), and the build
fails if PUBLIC_BANNED still matches any cell or the manifest. The project marts keep their technical wording.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
MARTS = ROOT / "data" / "processed" / "marts"
DB_PATH = ROOT / "finpulse.duckdb"
A6_RUN = ROOT / "models" / "a6" / "20261223-071506"
A6_METRICS = A6_RUN / "out" / "metrics"
A6_FINAL_RUN = "marbertv2_s2026"
A6_PREDS = A6_RUN / "runs" / A6_FINAL_RUN / "preds.npz"
LABEL_SCHEMA = ROOT / "data" / "processed" / "labeling" / "label_schema.json"
HUMAN_REPORT = ROOT / "reports" / "human-verification.json"   # A13: written by scripts/score_verified.py
REVIEWS = ROOT / "data" / "processed" / "reviews" / "reviews.parquet"
ARTICLES = ROOT / "data" / "processed" / "laws" / "articles.parquet"
DEFAULT_OUT = ROOT / "space" / "data"

LAW_PARAPHRASE = "English paraphrase of article content; the Space shows citation strings only, no law text"

# mart -> {column to drop: reason}. A listed column that is missing is an error (schema drift).
MARTS_TO_EXPORT: dict[str, dict[str, str]] = {
    "mart_review_headlines": {},
    "mart_review_app_scorecard": {},
    "mart_review_ragequit_weekly": {},
    "mart_review_migration_sankey": {},
    "mart_review_migration_matrix": {
        "praise_argmax_from": "model praise count: context only, never a migration count (SCHEMA reading rule)",
        "candidates_from": "model candidate count: AUDIT-F says never show model counts of migration",
        "alias_match_share_from": "candidate-stage diagnostic, not a verified quantity",
        "ambiguous_from": "candidate-stage diagnostic, not a verified quantity",
    },
    "mart_review_unmet_needs": {},
    "mart_review_escalation_monthly": {
        "sama_candidate_count": "model candidate count: AUDIT-F says never show model counts of SAMA escalation",
    },
    "mart_review_escalation_law_refs": {
        "topic_en": LAW_PARAPHRASE,
        "scope_en": LAW_PARAPHRASE,
        "note": "free-text verification note that paraphrases article content",
        "mcp_lookup_hint": "internal lookup hint",
        "mcp_call": ("raw MCP call string (local drill-down only; for search-checked articles it returns another unit); "
                     "the Space shows citation_ar, citation_source, source_url and mcp_check_label instead"),
    },
    "mart_review_post_update_summary": {},
    "mart_review_post_update_events": {},
    "mart_review_bridge_weekly": {},
    "mart_review_bridge_peak_test": {},
    "mart_bridge_calendar_weeks": {},
    "mart_pos_headlines": {},
    "mart_pos_fan_chart": {},
    "mart_pos_scorecard": {},
    "mart_pos_regime_errors": {},
    "mart_pos_calendar_ablation": {},
    "mart_pos_elasticity_sector_weekly": {},
    "mart_pos_elasticity_city_monthly": {},
    "mart_pos_cashless_scenarios": {},
    "mart_pos_cashless_summary": {},
    "mart_changepoint_law_attribution": {
        "mcp_note": "free-text verification note that paraphrases article content",
        "relevance_terms": "lexicon keywords used for screening",
    },
    # I1: C1 churn drivers and C2 churn alerts (audited in work-logs/I1-audit.md)
    "mart_churn_friction_mix": {
        "ibm_churn_type": "framing text that cites an outside source page; group_label and group_classes define the groups",
    },
    "mart_churn_driver_models": {},
    "mart_churn_driver_robustness": {},
    "mart_churn_fix_first": {},
    "mart_churn_cx_proxies": {},
    "mart_churn_headlines": {},
    "mart_churn_limits": {},
    "mart_churn_alert_weekly": {},
    "mart_churn_alert_events": {},
    "mart_churn_alert_validation": {},
}
EXCLUDED_MARTS = {
    "mart_law_calendar": "not displayed: the Space shows law events only through the changepoint co-occurrence table",
}

# Shown / not shown, per class (AUDIT-F "Heads safe to show in the app" + SCHEMA reading rules).
# A10: plain-English notes for the Space (no internal audit ids; the CV F1 is appended from cv_thin.json, so it is
# not repeated here).
CLASS_DISPLAY: dict[tuple[str, str], tuple[str, str]] = {
    ("churn_intent", "active_quit"): ("shown", "Rage-quit index: share with P(active quit) > 0.75 (precision about 0.93; an index, not prevalence)"),
    ("churn_intent", "considering_switch"): ("merged", "Never shown alone (0 of 4 right on the validation and test rows). Merged into exit intent: P(quit) + P(considering) > 0.75"),
    ("churn_intent", "frustrated_staying"): ("shown", "Churn mix (argmax share)"),
    ("churn_intent", "satisfied"): ("shown", "Churn mix (argmax share)"),
    ("competitor", "praises_or_moving_to_competitor"): ("verified only", "Migration Sankey uses only reviews that the agentic system verified (442 of 493 candidates confirmed, 89.7%); read as 'compared with or moving to'"),
    ("competitor", "prefers_this_over_competitor"): ("not shown", "No test rows; not shown unless verified"),
    ("competitor", "none"): ("not shown", "Reference class"),
    ("unmet_need", "sme_merchant_tools"): ("merged", "Not modelled: merged into 'Other need' at training"),
    ("unmet_need", "none"): ("not shown", "Reference class"),
    ("escalation", "mentions_sama_or_formal_complaint"): ("verified only", "Escalation flags use only complaints that the agentic system verified (87 of 127 candidates confirmed, 68.5%); model counts are never shown"),
    ("escalation", "none"): ("not shown", "Reference class"),
    ("sharia_fee_transparency", "sharia_compliance_concern"): ("not shown", "Not charted in this Space (BNPL apps only; 5 of 10 right on a blind check of unlabelled reviews)"),
    ("sharia_fee_transparency", "hidden_or_unclear_fees"): ("not shown", "Never shown: too weak to chart"),
    ("sharia_fee_transparency", "none"): ("not shown", "Reference class"),
}
HEAD_DEFAULT_DISPLAY = {
    "friction": ("shown", "Friction mix (argmax share); complaint, crash and transfer failure use the mean calibrated probability"),
    "unmet_need": ("shown", "Unmet-needs ranking (argmax share per app, n >= 300 per app)"),
}

FORBIDDEN_COLUMN_TOKENS = {"text", "user", "username", "uid", "reviewer", "author", "verdict"}
FORBIDDEN_COLUMN_NAMES = {"review_id", "review_uid", "short_reason", "reason_text", "snippet"}
HEX_RUN = re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{10,}(?![0-9A-Za-z])")
LOCAL_PATH = re.compile(r"(?i)(?:[a-z]:[\\/]+users|appdata|jyad)")

# ------------------------------------------------------------------------------------------ I1: public naming
# Jyad (2026-12-23): user-visible Space text names no vendors, models or compute providers; it says "agentic system"
# for the labelling and checking agents and "fine-tuned Arabic language model" for the classifier. The churn framing
# names no company either (the HF article rule). Phrase rewrites, applied in order to every exported string cell.
PUBLIC_TEXT: list[tuple[str, str]] = [
    ("the A6 fine-tuned MARBERTv2 (run marbertv2_s2026)", "the A6 fine-tuned Arabic language model"),
    ("Claude-silver references", "silver references from the agentic system"),
    ("checked with the Claude Opus answers pre-filled", "checked with the agentic system's answers pre-filled"),
    ("was read once by Claude Opus under RUBRIC", "was read once by the agentic system under RUBRIC"),
    ("verified by Claude reading", "verified by the agentic system"),
    ("Silver labels = Claude Opus reading under RUBRIC v1.3 (the family that labelled the A6 training data;",
     "Silver labels = the agentic system's reading under RUBRIC v1.3 (the same system labelled the A6 training data;"),
    ("silver labels (Claude Opus, RUBRIC v1.3)", "silver labels (agentic system, RUBRIC v1.3)"),
    ("zero-shot jeb article scores", "zero-shot classifier article scores"),
    ("Framing: IBM Think, 'What is customer churn?' (Keith O'Brien, Amanda Downie), "
     "https://www.ibm.com/think/topics/customer-churn. ", "Framing: the standard split of voluntary and involuntary churn. "),
    ("IBM Think, 'What is customer churn?' (Keith O'Brien, Amanda Downie), https://www.ibm.com/think/topics/customer-churn",
     "standard churn-analysis framing"),
    ("standard churn-analysis practice (not on the IBM page)", "standard churn-analysis practice"),
    ("IBM definitions are paraphrased from the cited page (accessed 2026-12-23); the last two rows are standard "
     "practice, not from that page.", "Definitions follow standard churn-analysis practice, paraphrased."),
    ("One row per IBM-style churn analysis.", "One row per standard churn analysis."),
    ("Of 12 IBM-style churn analyses", "Of 12 standard churn analyses"),
    ("Groups apply IBM's churn types to", "Groups apply the voluntary / involuntary churn types to"),
    ("(IBM voluntary/involuntary framing;", "(voluntary/involuntary framing;"),
    (" (IBM's example: 300 of 75,000 = 0.4%)", ""),
    (" (IBM cites Recurly: 4% average churn = 3% voluntary + 1% involuntary)", ""),
]
# what must not survive (the coordinator's list plus the other model names and the churn-framing company;
# "IBM Plex" is a font family, so it is allowed)
PUBLIC_BANNED = re.compile(r"(?i)claude|opus|anthropic|marbert|runpod|\bsonnet\b|\bhaiku\b|\bjeb\b|\bibm\b(?!\s+plex)")


def public_text(s: str) -> str:
    for old, new in PUBLIC_TEXT:
        s = s.replace(old, new)
    return s


def apply_public_naming(table: pa.Table) -> tuple[pa.Table, int]:
    """Rewrite every string cell with PUBLIC_TEXT; return the table (same schema) and the number of cells changed."""
    arrays, changed = [], 0
    for i, field in enumerate(table.schema):
        col = table.column(i)
        if pa.types.is_string(field.type) or pa.types.is_large_string(field.type):
            vals = col.to_pylist()
            new = [public_text(v) if isinstance(v, str) else v for v in vals]
            n = sum(1 for a, b in zip(vals, new) if a != b)
            if n:
                changed += n
                col = pa.chunked_array([pa.array(new, type=field.type)])
        arrays.append(col)
    return pa.Table.from_arrays(arrays, schema=table.schema), changed


def public_path(p: Path) -> str:
    """Repo-relative path as shown in the Space: the A6 final-run folder name (it names the model) becomes <final run>."""
    return p.relative_to(ROOT).as_posix().replace(f"/runs/{A6_FINAL_RUN}/", "/runs/<final run>/")

_AR_MARKS = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
_AR_FOLD = str.maketrans({"\u0623": "\u0627", "\u0625": "\u0627", "\u0622": "\u0627", "\u0671": "\u0627",
                          "\u0649": "\u064a", "\u0629": "\u0647", "\u0624": "\u0648", "\u0626": "\u064a"})
_WORD = re.compile(r"\w+")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_tokens(s: str) -> list[str]:
    s = unicodedata.normalize("NFKC", s)
    s = _AR_MARKS.sub("", s).translate(_AR_FOLD).lower()
    return _WORD.findall(s)


def shingles(tokens: list[str], k: int) -> set[tuple[str, ...]]:
    return {tuple(tokens[i:i + k]) for i in range(len(tokens) - k + 1)}


def write_table(table: pa.Table, path: Path) -> None:
    table = table.replace_schema_metadata(None)
    pq.write_table(table, path, compression="zstd", compression_level=9, use_dictionary=True)


def view_definitions() -> tuple[dict[str, str], str]:
    """Stored mart_* view SQL from finpulse.duckdb, with the local root made relative."""
    root_fwd = ROOT.as_posix().rstrip("/") + "/"
    root_back = str(ROOT).rstrip("\\") + "\\"
    try:
        import duckdb

        con = duckdb.connect(str(DB_PATH), read_only=True)
        try:
            rows = con.execute(
                "SELECT view_name, sql FROM duckdb_views() WHERE NOT internal AND view_name LIKE 'mart_%' ORDER BY view_name"
            ).fetchall()
        finally:
            con.close()
        out = {}
        for name, sql in rows:
            sql = re.sub(re.escape(root_fwd), "", sql, flags=re.IGNORECASE)
            sql = re.sub(re.escape(root_back), "", sql, flags=re.IGNORECASE).replace("\\", "/")
            out[name] = sql.strip()
        return out, "finpulse.duckdb (read-only), local project root removed from paths"
    except Exception as exc:  # DB locked or missing: rebuild the same text as scripts/build_duckdb.py
        print(f"[warn] finpulse.duckdb not readable ({type(exc).__name__}); reconstructing view SQL", file=sys.stderr)
        out = {}
        for name in MARTS_TO_EXPORT:
            out[name] = (f"CREATE VIEW {name} AS SELECT * FROM read_parquet(list_value("
                         f"'data/processed/marts/{name}.parquet'), (union_by_name = true));")
        return out, "reconstructed from the scripts/build_duckdb.py template (finpulse.duckdb unavailable)"


def load_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build_model_quality(mart_caveat: str) -> tuple[pa.Table, list[str]]:
    summary = load_json(A6_METRICS / "summary.json")
    posthoc = load_json(A6_METRICS / "posthoc_finetuned_vs_zeroshot.json")
    schema = load_json(LABEL_SCHEMA)
    names = {h["id"]: (h["name_en"], h["name_ar"]) for h in schema["heads"]}
    fr = summary["final_run_metrics"]
    assert fr["run"] == "marbertv2_s2026", fr["run"]
    test, test_uncal, temps = fr["test"], fr["test_uncalibrated"], fr["temperatures"]
    fallback = set(fr.get("temperature_fallback_T1") or [])
    headline_heads = list(test["headline_heads"])
    zs_heads = posthoc["all_rows"]["heads"]
    n_test = int(test["n"])

    rows = []
    order = ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"]
    for i, head in enumerate(order):
        h, hu = test["heads"][head], test_uncal["heads"][head]
        f1, ci = h["macro_f1"], h["macro_f1_ci"]
        zs = zs_heads.get(head)
        if head == "escalation":
            note = "No SAMA rows in test_silver, so test F1 is undefined; 5-fold CV F1 0.775 [0.680, 0.860]. Temperature fit fell back to T = 1"
        elif head == "sharia_fee_transparency":
            note = "Test F1 rests on a handful of positives (one test row drives the headline CI). Findings from this head are not shown"
        elif head == "unmet_need":
            note = "SME / merchant tools merged into 'Other need' at training"
        else:
            note = ""
        rows.append({
            "row_kind": "head", "sort_order": i, "head_id": head,
            "head_en": names[head][0], "head_ar": names[head][1],
            "in_headline": head in headline_heads,
            "in_mean_4_heads": head in ("friction", "churn_intent", "competitor", "unmet_need"),
            "test_macro_f1": f1, "f1_ci_lo": ci[0], "f1_ci_hi": ci[1],
            "ece_before": hu["ece"], "ece_after": h["ece"],
            "ece_after_ci_lo": h["ece_ci"][0], "ece_after_ci_hi": h["ece_ci"][1],
            "temperature": temps[head],
            "temperature_note": "fallback T = 1" if (head in fallback or head == "escalation") else "fitted on val",
            "zeroshot_macro_f1": zs["zeroshot"] if zs else None,
            "gain_vs_zeroshot": zs["diff"] if zs else None,
            "gain_ci_lo": zs["diff_ci95"][0] if zs else None,
            "gain_ci_hi": zs["diff_ci95"][1] if zs else None,
            "n_test": n_test, "note": note,
        })
    hl = posthoc["all_rows"]["headline"]
    rows.append({
        "row_kind": "headline_5_heads", "sort_order": 10, "head_id": "HEADLINE",
        "head_en": "Headline: mean of 5 heads", "head_ar": "المؤشر الرئيسي: متوسط 5 أسئلة",
        "in_headline": True, "in_mean_4_heads": False,
        "test_macro_f1": test["headline"], "f1_ci_lo": test["headline_ci"][0], "f1_ci_hi": test["headline_ci"][1],
        "ece_before": None, "ece_after": None, "ece_after_ci_lo": None, "ece_after_ci_hi": None,
        "temperature": None, "temperature_note": "",
        "zeroshot_macro_f1": hl["zeroshot"], "gain_vs_zeroshot": hl["diff"],
        "gain_ci_lo": hl["diff_ci95"][0], "gain_ci_hi": hl["diff_ci95"][1],
        "n_test": n_test,
        "note": "Friction, churn, competitor, unmet need, sharia/fees. One test row drives the CI: 39% of resamples drop it (AUDIT-F F4)",
    })
    m = re.search(r"4-head mean(?: is)? (0\.\d{3}) \[(0\.\d{3}), (0\.\d{3})\]", mart_caveat)
    assert m, "4-head mean not found in the mart caveat"
    mean4 = sum(test["heads"][h]["macro_f1"] for h in ("friction", "churn_intent", "competitor", "unmet_need")) / 4
    assert f"{mean4:.3f}" == m.group(1), (mean4, m.group(1))
    rows.append({
        "row_kind": "mean_4_heads", "sort_order": 11, "head_id": "MEAN_4",
        "head_en": "Mean of 4 heads (no sharia/fees)", "head_ar": "متوسط 4 أسئلة (دون الشرعية والرسوم)",
        "in_headline": False, "in_mean_4_heads": True,
        "test_macro_f1": mean4, "f1_ci_lo": float(m.group(2)), "f1_ci_hi": float(m.group(3)),
        "ece_before": None, "ece_after": None, "ece_after_ci_lo": None, "ece_after_ci_hi": None,
        "temperature": None, "temperature_note": "",
        "zeroshot_macro_f1": None, "gain_vs_zeroshot": None, "gain_ci_lo": None, "gain_ci_hi": None,
        "n_test": n_test,
        "note": "Friction, churn, competitor, unmet need. CI from the AUDIT-F bootstrap, as quoted in every A8b mart caveat",
    })
    table = pa.Table.from_pylist(rows)
    sources = [str((A6_METRICS / f).relative_to(ROOT).as_posix()) for f in ("summary.json", "posthoc_finetuned_vs_zeroshot.json")]
    return table, sources + ["work-logs/AUDIT-F.md (4-head CI, via the mart caveat)"]


# ------------------------------------------------------------------------------------------ A13: human check
FOUR_HEADS = ["friction", "churn_intent", "competitor", "unmet_need"]
BLIND_PATTERNS = {   # human-verification.json pattern -> column (answers of the 4 blind-labelled reviews)
    "all three agree": "blind_all_agree",
    "AI differed from his blind answer, he took the AI answer": "blind_took_ai_answer",
    "AI differed from his blind answer, he kept his own": "blind_kept_own_answer",
    "AI matched his blind answer, he changed it": "blind_changed_matching_answer",
    "three different answers": "blind_three_different",
}


def build_human_verification(mart_caveat: str) -> tuple[pa.Table, list[str]]:
    """Aggregates of the human VERIFY round, one row per question plus the 5-question headline, the 4-question mean
    and the all-six-answers row.

    Reads only the numbers that scripts/score_verified.py wrote to reports/human-verification.json: no label file,
    no review uid and no note. Before anything is written, the run, the silver numbers and the headline means are
    checked against summary.json, the mart caveat and the per-question values."""
    hv = load_json(HUMAN_REPORT)
    summary = load_json(A6_METRICS / "summary.json")
    schema = load_json(LABEL_SCHEMA)
    names = {h["id"]: (h["name_en"], h["name_ar"]) for h in schema["heads"]}
    status, design = hv["status"], hv["design"]
    assert status["partial"] is False and status["verified"] == status["of"], status
    for k in ("predictions", "summary"):   # the human check must score the same A6 run as the rest of the Space
        assert Path(hv["inputs"][k]).parts[:3] == ("models", "a6", A6_RUN.name), (k, hv["inputs"][k])
    fr = summary["final_run_metrics"]
    assert fr["run"] == A6_FINAL_RUN, fr["run"]
    test = fr["test"]
    sil = hv["silver"]
    assert sil["n"] == int(test["n"]) and abs(sil["headline"] - test["headline"]) < 1e-12, "silver numbers differ"
    m = re.search(r"4-head mean(?: is)? (0\.\d{3}) \[(0\.\d{3}), (0\.\d{3})\]", mart_caveat)
    assert m and [float(m.group(2)), float(m.group(3))] == list(sil["four_head_ci"]), "4-head silver CI differs"
    w, u = hv["scores"]["model_vs_human_w"], hv["scores"]["model_vs_human_u"]
    eff, agree, blind = hv["label_effect"], hv["agreement"], hv["blind_check"]
    assert w["headline"]["heads"] == list(test["headline_heads"]) and w["four_head"]["heads"] == FOUR_HEADS
    for key, heads in (("headline", test["headline_heads"]), ("four_head", FOUR_HEADS)):
        assert abs(w[key]["value"] - float(np.mean([w[h]["macro_f1"] for h in heads]))) < 1e-12, key
    n_checked, n_pop, n_silver = int(status["verified"]), int(design["population"]), int(test["n"])
    assert blind["n_reviews"] == 4 and set(blind["patterns_total"]) == set(BLIND_PATTERNS), blind["patterns_total"]

    def blind_cols(counts: dict | None) -> dict:
        return {col: (int(counts[p]) if counts else None) for p, col in BLIND_PATTERNS.items()}

    def f1_cols(hv_w, hv_u, silver, silver_ci, effect) -> dict:
        return {
            "hv_macro_f1": hv_w["value"], "hv_f1_ci_lo": hv_w["ci"][0], "hv_f1_ci_hi": hv_w["ci"][1],
            "hv_macro_f1_unweighted": hv_u["value"], "hv_unweighted_ci_lo": hv_u["ci"][0], "hv_unweighted_ci_hi": hv_u["ci"][1],
            "silver_macro_f1": silver, "silver_f1_ci_lo": silver_ci[0], "silver_f1_ci_hi": silver_ci[1],
            "hv_minus_silver": (hv_w["value"] - silver) if hv_w["value"] is not None and silver is not None else None,
            "label_effect": effect["diff"], "label_effect_ci_lo": effect["ci"][0], "label_effect_ci_hi": effect["ci"][1],
        }

    sharia_pos = sum(c["support"] for k, c in u["sharia_fee_transparency"]["per_class"].items() if k != "none")
    notes = {
        "unmet_need": ("Weakest question against the human-verified labels. The checker changed no unmet-need answer, so "
                       "the gap to test_silver does not come from human corrections: the reviews differ, and the two CIs "
                       "overlap. Read per-app need shares as a rough ranking"),
        "escalation": ("No review among the checked ones mentions SAMA or another outside authority, so escalation has no "
                       "human-verified score. Its only quality number is the 5-fold CV F1 on silver labels from the "
                       "agentic system"),
        "sharia_fee_transparency": (f"Rests on {sharia_pos} human-labelled positives, so the CI is very wide. Findings from "
                                    "this question are not shown"),
    }
    rows = []
    for i, head in enumerate(HEAD_ORDER):
        th, ag = test["heads"][head], agree[head]
        assert abs((sil["heads"][head]["macro_f1"] or 0) - (th["macro_f1"] or 0)) < 1e-12, head
        rows.append({
            "row_kind": "head", "sort_order": i, "head_id": head, "head_en": names[head][0], "head_ar": names[head][1],
            "in_headline": head in test["headline_heads"], "in_mean_4_heads": head in FOUR_HEADS,
            **f1_cols({"value": w[head]["macro_f1"], "ci": w[head]["macro_f1_ci"]},
                      {"value": u[head]["macro_f1"], "ci": u[head]["macro_f1_ci"]},
                      th["macro_f1"], th["macro_f1_ci"], eff[head]),
            "hv_accuracy": w[head]["acc"],
            "reviews_changed": int(ag["changed"]), "answers_changed": int(ag["changed"]), "answers_checked": n_checked,
            "kept_share": ag["kept_w"], "kept_ci_lo": ag["kept_w_ci"][0], "kept_ci_hi": ag["kept_w_ci"][1],
            "kept_share_unweighted": ag["kept_raw"],
            "kappa": ag["kappa_w"], "kappa_ci_lo": ag["kappa_w_ci"][0], "kappa_ci_hi": ag["kappa_w_ci"][1],
            "kappa_unweighted": ag["kappa_raw"],
            "blind_answers": int(blind["n_reviews"]), **blind_cols(blind["patterns_by_head"][head]),
            "note": notes.get(head, ""),
        })
    mean4_silver = float(np.mean([test["heads"][h]["macro_f1"] for h in FOUR_HEADS]))
    assert f"{mean4_silver:.3f}" == m.group(1), (mean4_silver, m.group(1))
    summary_rows = [
        ("headline_5_heads", 10, "HEADLINE", "Headline: mean of 5 heads", "المؤشر الرئيسي: متوسط 5 أسئلة", True, False,
         "headline", test["headline"], test["headline_ci"],
         "Mean of the five questions with a macro-F1 (escalation has none), weighted to all test_human reviews"),
        ("mean_4_heads", 11, "MEAN_4", "Mean of 4 heads (no sharia/fees)", "متوسط 4 أسئلة (دون الشرعية والرسوم)", False, True,
         "four_head", mean4_silver, sil["four_head_ci"],
         "Friction, churn, competitor and unmet need. The test_silver CI is the AUDIT-F bootstrap, as in the model-quality table"),
    ]
    for kind, order, hid, en, ar, in_hl, in_m4, key, silver, silver_ci, note in summary_rows:
        rows.append({
            "row_kind": kind, "sort_order": order, "head_id": hid, "head_en": en, "head_ar": ar,
            "in_headline": in_hl, "in_mean_4_heads": in_m4,
            **f1_cols(w[key], u[key], silver, silver_ci, eff[key]),
            "hv_accuracy": None, "reviews_changed": None, "answers_changed": None, "answers_checked": None,
            "kept_share": None, "kept_ci_lo": None, "kept_ci_hi": None, "kept_share_unweighted": None,
            "kappa": None, "kappa_ci_lo": None, "kappa_ci_hi": None, "kappa_unweighted": None,
            "blind_answers": None, **blind_cols(None), "note": note,
        })
    rl = hv["review_level"]
    assert rl["n_answers"] == n_checked * len(HEAD_ORDER) and rl["n_answers_changed"] == sum(agree[h]["changed"] for h in HEAD_ORDER)
    assert sum(blind["patterns_total"].values()) == blind["n_reviews"] * len(HEAD_ORDER)
    none6 = {"value": None, "ci": [None, None]}
    rows.append({
        "row_kind": "all_6_answers", "sort_order": 12, "head_id": "ALL_6", "head_en": "All six answers",
        "head_ar": "الإجابات الست كلها", "in_headline": False, "in_mean_4_heads": False,
        **f1_cols(none6, none6, None, [None, None], {"diff": None, "ci": [None, None]}),
        "hv_accuracy": None,
        "reviews_changed": int(rl["n_reviews_changed"]), "answers_changed": int(rl["n_answers_changed"]),
        "answers_checked": int(rl["n_answers"]),
        "kept_share": rl["all_kept_w"], "kept_ci_lo": rl["all_kept_w_ci"][0], "kept_ci_hi": rl["all_kept_w_ci"][1],
        "kept_share_unweighted": rl["all_kept_raw"],
        "kappa": None, "kappa_ci_lo": None, "kappa_ci_hi": None, "kappa_unweighted": None,
        "blind_answers": int(blind["n_reviews"] * len(HEAD_ORDER)), **blind_cols(blind["patterns_total"]),
        "note": "Share of reviews on which the checker kept all six AI answers",
    })
    defn = ("Human check of the label model (the A6 fine-tuned Arabic language model, final run). The project author, a "
            f"native Saudi Arabic speaker, checked {n_checked} of the {n_pop} held-out test_human reviews in VERIFY mode: the "
            "agentic system's answers (rubric v1.3) were pre-filled, and each of the six answers was confirmed or fixed. "
            "hv_macro_f1 = macro-F1 of the "
            "model against these human-verified labels in the A6 evaluation view (the merges and thin classes of "
            f"test_silver), weighted so that each review counts N_h / m_h of its stratum (18 app strata, keyword-flagged "
            f"reviews and earlier blind-labelled reviews; weights {design['weight_min']:.2f} to {design['weight_max']:.2f}, "
            f"Kish effective n {design['n_eff_kish']:.1f}), which estimates the score on all {n_pop} test_human reviews; "
            f"hv_macro_f1_unweighted = the {n_checked} reviews as drawn. CIs: stratified bootstrap, {design['n_boot']:,} "
            f"resamples. silver_* = the same model on test_silver (n = {n_silver}, labels from the agentic system). "
            "label_effect = macro-F1 against the human labels minus macro-F1 against the agentic system's prefill on the "
            "same reviews (paired "
            "resamples). kept_share = weighted share of reviews whose AI answer the checker kept; kappa = Cohen's kappa "
            f"between the AI prefill and the human answer. blind_* = answers on {blind['n_reviews']} reviews the checker "
            "had labelled earlier without seeing the AI answers. Anchoring: the AI answers were on screen, so agreement is "
            "an upper bound and the human-verified labels are not blind gold; the model learned from the agentic system's "
            "labels, so these scores can flatter it where it shares that system's mistakes. Full report: "
            "reports/human-verification.md.")
    for r in rows:
        r["n_checked"], r["n_population"], r["n_silver"] = n_checked, n_pop, n_silver
        r["definition"] = defn
    assert all(set(r) == set(rows[0]) for r in rows), "rows carry different columns"   # from_pylist keys = first row
    assert not any(isinstance(v, float) and v != v for r in rows for v in r.values()), "NaN in the human-check table"
    sources = [HUMAN_REPORT.relative_to(ROOT).as_posix() + " (aggregate scores only)",
               (A6_METRICS / "summary.json").relative_to(ROOT).as_posix() + " (test_silver scores)",
               LABEL_SCHEMA.relative_to(ROOT).as_posix() + " (names only)"]
    return pa.Table.from_pylist(rows), sources


# ------------------------------------------------------------------------------------------ A12b: reliability
REL_BINS = 10            # equal-mass bins for the reliability diagram (25 test reviews each at n = 250)
ECE_WIDTH_BINS = 15      # A6's published ECE: top-label, 15 equal-width bins (scripts/a6/common.py ece_score)
A6_BOOT = (2000, 12345)  # A6's test bootstrap: train.py --bootstrap 2000 --boot-seed 12345 (one draw for all heads)
Z95 = 1.959963984540054
HEAD_ORDER = ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"]


def _softmax(z, temperature: float) -> np.ndarray:
    """Same arithmetic as scripts/a6/common.py softmax (float64, max-shifted)."""
    z = np.asarray(z, dtype=np.float64) / float(temperature)
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def _ece_equal_width(conf: np.ndarray, acc: np.ndarray, n_bins: int = ECE_WIDTH_BINS) -> float:
    b = np.minimum((conf * n_bins).astype(np.int64), n_bins - 1)
    return float(np.abs(np.bincount(b, weights=acc, minlength=n_bins)
                        - np.bincount(b, weights=conf, minlength=n_bins)).sum() / len(acc))


def _mass_bins(conf: np.ndarray, n_bins: int = REL_BINS) -> list[np.ndarray]:
    """Row indices of equal-mass bins: rows sorted by confidence (stable, so ties keep the file order), cut in n_bins."""
    return np.array_split(np.argsort(conf, kind="stable"), n_bins)


def _ece_equal_mass(conf: np.ndarray, acc: np.ndarray, n_bins: int = REL_BINS) -> float:
    return float(sum(abs(acc[b].sum() - conf[b].sum()) for b in _mass_bins(conf, n_bins)) / len(acc))


def _pct_ci(samples: np.ndarray) -> tuple[float, float]:
    """Percentile 95% interval, as scripts/a6/common.py _ci."""
    s = np.asarray(samples, dtype=np.float64)
    s = s[np.isfinite(s)]
    return float(np.percentile(s, 2.5)), float(np.percentile(s, 97.5))


def _wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """Wilson 95% interval (scripts/a6/common.py wilson); the limits at k = 0 and k = n are exactly 0 and 1
    (the formula gives them only up to float rounding)."""
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    lo = 0.0 if k == 0 else max(0.0, float(centre - half))
    hi = 1.0 if k == n else min(1.0, float(centre + half))
    return lo, hi


def build_model_reliability() -> tuple[pa.Table, list[str]]:
    """Reliability bins per question, before and after temperature scaling, on test_silver (aggregates only).

    Reads only the test labels and logits of the final A6 run; the review uids stored in the same file are never
    loaded. Before anything is written, the published A6 ECE (15 equal-width bins) and its bootstrap CI are
    recomputed from these logits, temperatures and resamples and must match summary.json exactly."""
    summary = load_json(A6_METRICS / "summary.json")
    schema = load_json(LABEL_SCHEMA)
    fr = summary["final_run_metrics"]
    assert fr["run"] == A6_FINAL_RUN, fr["run"]
    test, test_uncal, temps = fr["test"], fr["test_uncalibrated"], fr["temperatures"]
    n_boot, seed = A6_BOOT
    assert (int(test["n_boot"]), int(fr["args"]["bootstrap"]), int(fr["args"]["boot_seed"])) == (n_boot, n_boot, seed)
    fallback = set(fr.get("temperature_fallback_T1") or [])
    native = fr["label_space"]["native"]
    names = {h["id"]: (h["name_en"], h["name_ar"], {c["id"]: c["name_en"] for c in h["classes"]}) for h in schema["heads"]}
    with np.load(A6_PREDS, allow_pickle=False) as z:   # lazy archive: only the keys below are read
        ys = {h: np.asarray(z[f"y_test__{h}"]) for h in HEAD_ORDER}
        logits = {h: np.asarray(z[f"logit_test__{h}"]) for h in HEAD_ORDER}
    n = int(test["n"])
    assert all(len(ys[h]) == n and logits[h].shape == (n, len(native[h])) for h in HEAD_ORDER)
    idx = np.random.default_rng(seed).integers(0, n, size=(n_boot, n))   # A6's resamples (common.evaluate)

    rows = []
    for order, head in enumerate(HEAD_ORDER):
        y = ys[head]
        per = {}
        for cal, t in (("before", 1.0), ("after", float(temps[head]))):
            p = _softmax(logits[head], t)
            conf, acc = p.max(1), (p.argmax(1) == y).astype(np.float64)
            per[cal] = {
                "t": t, "conf": conf, "acc": acc,
                "ew": _ece_equal_width(conf, acc), "em": _ece_equal_mass(conf, acc),
                "bw": np.array([_ece_equal_width(conf[ii], acc[ii]) for ii in idx]),
                "bm": np.array([_ece_equal_mass(conf[ii], acc[ii]) for ii in idx]),
            }
        for cal, pub in (("after", test["heads"][head]), ("before", test_uncal["heads"][head])):
            assert abs(per[cal]["ew"] - pub["ece"]) < 1e-12, (head, cal, per[cal]["ew"], pub["ece"])
            assert np.allclose(_pct_ci(per[cal]["bw"]), pub["ece_ci"], rtol=0, atol=1e-12), (head, cal)
        chg_w = _pct_ci(per["after"]["bw"] - per["before"]["bw"])
        chg_m = _pct_ci(per["after"]["bm"] - per["before"]["bm"])
        counts = np.bincount(y, minlength=len(native[head]))
        major = int(counts.argmax())
        notes = []
        if head in fallback:
            notes.append("T = 1 (fallback: too few validation reviews outside the majority class), so before and "
                         "after are the same")
        elif abs(temps[head] - 1) < 0.05:
            notes.append(f"T = {temps[head]:.2f}, so before and after nearly coincide")
        if counts[major] / n >= 0.85:
            notes.append(f"{int(counts[major])} of {n} test reviews have the reference label "
                         f"'{names[head][2][native[head][major]]}', so most bins sit near confidence 1 and say little "
                         "about the rare classes")
        note = "; ".join(notes)
        for cal in ("before", "after"):
            d = per[cal]
            ece_m, ece_w = _pct_ci(d["bm"]), _pct_ci(d["bw"])
            for b, rows_in_bin in enumerate(_mass_bins(d["conf"]), start=1):
                k, m = int(d["acc"][rows_in_bin].sum()), int(len(rows_in_bin))
                lo, hi = _wilson(k, m)
                mean_conf = float(d["conf"][rows_in_bin].mean())
                rows.append({
                    "head_order": order, "head_id": head, "head_en": names[head][0], "head_ar": names[head][1],
                    "calibration": cal,
                    "calibration_label": ("Before temperature scaling (T = 1)" if cal == "before"
                                          else f"After temperature scaling (T = {d['t']:.2f})"),
                    "temperature": d["t"],
                    "temperature_note": ("none (raw softmax)" if cal == "before" else
                                         "fallback T = 1" if head in fallback else "fitted on val"),
                    "n_bins": REL_BINS, "bin": b, "n_in_bin": m, "n_correct": k,
                    "conf_min": float(d["conf"][rows_in_bin].min()), "conf_max": float(d["conf"][rows_in_bin].max()),
                    "mean_confidence": mean_conf, "accuracy": k / m, "accuracy_ci_lo": lo, "accuracy_ci_hi": hi,
                    "gap": k / m - mean_conf,
                    "ece_equal_mass": d["em"], "ece_equal_mass_ci_lo": ece_m[0], "ece_equal_mass_ci_hi": ece_m[1],
                    "ece_equal_width": d["ew"], "ece_equal_width_ci_lo": ece_w[0], "ece_equal_width_ci_hi": ece_w[1],
                    "ece_change_equal_mass": per["after"]["em"] - per["before"]["em"],
                    "ece_change_equal_mass_ci_lo": chg_m[0], "ece_change_equal_mass_ci_hi": chg_m[1],
                    "ece_change_equal_width": per["after"]["ew"] - per["before"]["ew"],
                    "ece_change_equal_width_ci_lo": chg_w[0], "ece_change_equal_width_ci_hi": chg_w[1],
                    "n_test": n, "n_boot": n_boot, "note": note,
                })
    defn = ("Top-label reliability of the selected label model (the A6 fine-tuned Arabic language model, final run) on "
            f"test_silver: n = {n} reviews whose reference labels are silver labels from the agentic system, not human "
            "labels. For each question "
            f"and calibration the {n} reviews are sorted by the model's top-label probability (stable sort) and cut "
            f"into {REL_BINS} equal-mass bins. mean_confidence = mean top-label probability in the bin; accuracy = share "
            "of the bin whose top label equals the reference label (training classes); accuracy_ci = Wilson 95% "
            "interval; gap = accuracy - mean_confidence (negative = overconfident). before = softmax of the logits "
            "(T = 1); after = softmax(logits / T), with T fitted per question on the validation split (600 reviews). "
            "ece_equal_mass = sum over the bins of (n_in_bin / n_test) x |gap|; ece_equal_width = the A6 metric "
            f"({ECE_WIDTH_BINS} equal-width bins), recomputed here and checked against the A6 summary. CIs: percentile "
            f"intervals over the {n_boot:,} bootstrap resamples A6 used for its test metrics; ece_change = after - "
            "before on the same resamples (paired). Each bin holds only a few dozen reviews, so single bins are "
            "noisy, and ECE and its bootstrap CI are biased upward (a point estimate can sit below its own CI).")
    for r in rows:
        r["definition"] = defn
    sources = [public_path(A6_PREDS) + " (test_silver labels and logits only; uid arrays never loaded)",
               (A6_METRICS / "summary.json").relative_to(ROOT).as_posix() + " (temperatures; published ECE check)",
               LABEL_SCHEMA.relative_to(ROOT).as_posix() + " (names only)"]
    return pa.Table.from_pylist(rows), sources


def build_label_schema() -> tuple[pa.Table, list[str]]:
    schema = load_json(LABEL_SCHEMA)
    cv = load_json(A6_METRICS / "cv_thin.json")["thin_classes"]
    rows = []
    for hi, head in enumerate(schema["heads"]):
        for ci, cls in enumerate(head["classes"]):
            key = (head["id"], cls["id"])
            if key in CLASS_DISPLAY:
                status, how = CLASS_DISPLAY[key]
            elif head["id"] in HEAD_DEFAULT_DISPLAY:
                status, how = HEAD_DEFAULT_DISPLAY[head["id"]]
            else:
                raise AssertionError(f"no display rule for {key}")
            t = cv.get(f"{head['id']}:{cls['id']}")
            rows.append({
                "head_order": hi, "head_id": head["id"], "head_en": head["name_en"], "head_ar": head["name_ar"],
                "question_en": head["question_en"], "question_ar": head["question_ar"],
                "class_order": ci, "class_id": cls["id"], "class_en": cls["name_en"], "class_ar": cls["name_ar"],
                "shown_in_app": status, "how_used": how,
                "cv_support": int(t["support"]) if t else None,
                "cv_f1": float(t["f1"]) if t else None,
                "cv_f1_ci_lo": float(t["f1_ci"][0]) if t else None,
                "cv_f1_ci_hi": float(t["f1_ci"][1]) if t else None,
            })
    sources = [str(LABEL_SCHEMA.relative_to(ROOT).as_posix()) + " (names and questions only)",
               str((A6_METRICS / "cv_thin.json").relative_to(ROOT).as_posix())]
    return pa.Table.from_pylist(rows), sources


def build_bridge_loo(app_names: dict[str, str]) -> tuple[pa.Table, list[str]]:
    manifest = load_json(MARTS / "_manifest_a8b.json")
    loo = manifest["checks"]["bridge_leave_one_app_out"]
    labels = {"salary_week": "Payday week", "post_salary_week": "Week after payday", "pos_peak_week": "POS peak week",
              "ramadan_week": "Ramadan week", "eid_week": "Eid week"}   # A10: same wording as the forest plot
    order = list(labels)
    rows = []
    for key in sorted(loo, key=lambda k: (order.index(k.split(" ")[0]), k)):
        contrast, spec = key.split(" [")
        spec = spec.rstrip("]")
        v = loo[key]
        rows.append({
            "contrast": contrast, "contrast_label": labels[contrast], "model_spec": spec,
            "n_fits": int(v["n_fits"]), "n_fits_p_below_0_05": int(v["n_fits_p_below_alpha"]),
            "odds_ratio_min": float(v["odds_ratio_min"]), "odds_ratio_max": float(v["odds_ratio_max"]),
            "p_max": float(v["p_max"]), "app_dropped_at_p_max": v["app_dropped_at_p_max"],
            "app_dropped_at_p_max_name": app_names.get(v["app_dropped_at_p_max"], v["app_dropped_at_p_max"]),
            "definition": ("Leave-one-app-out refits of the pooled binomial GLM (app fixed effects; month fixed effects or a week spline; "
                           "cluster-robust SEs by week): one fit per app left out. p_max is the largest p-value across the 18 fits, "
                           "and app_dropped_at_p_max is the app whose removal produced it."),
        })
    return pa.Table.from_pylist(rows), ["data/processed/marts/_manifest_a8b.json (checks.bridge_leave_one_app_out)"]


def string_cells(tables: dict[str, pa.Table]) -> list[str]:
    cells = set()
    for t in tables.values():
        for col in t.columns:
            if pa.types.is_string(col.type) or pa.types.is_large_string(col.type) or pa.types.is_dictionary(col.type):
                for v in col.to_pylist():
                    if isinstance(v, str) and v.strip():
                        cells.add(v)
    return sorted(cells)


def privacy_checks(tables: dict[str, pa.Table], skip_text: bool) -> dict:
    result: dict = {}
    bad_cols = []
    for name, t in tables.items():
        for c in t.column_names:
            toks = set(c.lower().split("_"))
            if c.lower() in FORBIDDEN_COLUMN_NAMES or toks & FORBIDDEN_COLUMN_TOKENS:
                bad_cols.append(f"{name}.{c}")
    assert not bad_cols, f"forbidden columns: {bad_cols}"
    result["forbidden_columns"] = 0
    cells = string_cells(tables)
    result["distinct_string_cells"] = len(cells)
    hex_hits = sum(1 for s in cells if not s.startswith("https://") and HEX_RUN.search(s))
    assert hex_hits == 0, f"{hex_hits} string cells carry a long hex run"
    result["cells_with_long_hex_run_outside_urls"] = 0
    path_hits = sum(1 for s in cells if LOCAL_PATH.search(s))
    assert path_hits == 0, f"{path_hits} string cells carry a local path"
    result["cells_with_local_path"] = 0
    if skip_text:
        result["text_checks"] = "skipped (--skip-text-checks)"
        return result

    # Public law titles (and article headings) are not review or law *text*: a review may quote a
    # title, e.g. one that carries the King's name. Shingles that lie inside a title are excluded.
    arts = pq.read_table(ARTICLES, columns=["law_title", "article_heading", "article_title", "article_text", "original_text"])
    title_sh6: set = set()
    title_sh7: set = set()
    for col in ("law_title", "article_heading", "article_title"):
        for v in set(arts.column(col).to_pylist()):
            if isinstance(v, str) and v:
                toks = norm_tokens(v)
                title_sh6 |= shingles(toks, 6)
                title_sh7 |= shingles(toks, 7)

    cell_tokens = [norm_tokens(s) for s in cells]
    sh6_all = set().union(*(shingles(t, 6) for t in cell_tokens))
    sh6 = sh6_all - title_sh6
    sh7 = set().union(*(shingles(t, 7) for t in cell_tokens))
    result["export_6word_runs_inside_law_titles_excluded"] = len(sh6_all) - len(sh6)
    vocab = {w for sh in sh6 for w in sh}
    raw_tokens = {w.lower() for s in cells for w in _WORD.findall(s)}

    pf = pq.ParquetFile(REVIEWS)
    n_reviews = hits6 = uid_hits = 0
    for batch in pf.iter_batches(columns=["review_uid", "text"], batch_size=20000):
        uids = batch.column(0).to_pylist()
        uid_hits += sum(1 for u in uids if u and str(u).lower() in raw_tokens)
        for text in batch.column(1).to_pylist():
            n_reviews += 1
            if not text:
                continue
            toks = norm_tokens(text)
            if sum(1 for w in toks if w in vocab) < 6:
                continue
            if any(tuple(toks[i:i + 6]) in sh6 for i in range(len(toks) - 5)):
                hits6 += 1
    assert uid_hits == 0, f"{uid_hits} review ids appear in the export"
    assert hits6 == 0, f"{hits6} reviews share a 6-word run with the export"
    result["reviews_scanned"] = n_reviews
    result["review_ids_found_in_export"] = 0
    result["reviews_sharing_a_6word_run_with_export_excluding_law_titles"] = 0

    sh7_body = sh7 - title_sh7
    law_hits = 0
    for col in ("article_text", "original_text"):
        for v in arts.column(col).to_pylist():
            if isinstance(v, str) and v:
                toks = norm_tokens(v)
                if any(tuple(toks[i:i + 7]) in sh7_body for i in range(len(toks) - 6)):
                    law_hits += 1
    assert law_hits == 0, f"{law_hits} law article texts share a 7-word run with the export (titles excluded)"
    result["law_articles_scanned"] = arts.num_rows
    result["law_texts_sharing_a_7word_run_with_export_excluding_titles"] = 0
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--skip-text-checks", action="store_true", help="skip the review/law text overlap checks")
    args = ap.parse_args()
    out: Path = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    views, views_source = view_definitions()
    tables: dict[str, pa.Table] = {}
    meta: dict[str, dict] = {}
    inputs: dict[str, str] = {}

    for name, drops in MARTS_TO_EXPORT.items():
        src = MARTS / f"{name}.parquet"
        table = pq.read_table(src)
        missing = [c for c in drops if c not in table.column_names]
        assert not missing, f"{name}: columns to drop are missing: {missing}"
        table = table.drop_columns(list(drops)) if drops else table
        table, reworded = apply_public_naming(table)   # I1: public naming
        tables[name] = table
        inputs[src.relative_to(ROOT).as_posix()] = sha256_file(src)
        assert name in views, f"no DuckDB view for {name}"
        meta[name] = {
            "kind": "mart", "source": src.relative_to(ROOT).as_posix(),
            "dropped_columns": dict(sorted(drops.items())),
            "duckdb_view_sql": views[name],
            "reworded_cells": reworded,
        }

    scorecard = tables["mart_review_app_scorecard"].to_pandas()
    app_names = dict(sorted(zip(scorecard["app_key"], scorecard["app_name"])))
    caveat = tables["mart_review_headlines"].column("caveat").to_pylist()[0] if "caveat" in tables["mart_review_headlines"].column_names else ""
    if "4-head mean" not in (caveat or ""):
        caveat = next(c for c in tables["mart_review_app_scorecard"].column("caveat").to_pylist() if c and "4-head mean" in c)

    derived = {
        "space_model_quality": build_model_quality(caveat),
        "space_model_reliability": build_model_reliability(),   # A12b
        "space_label_schema": build_label_schema(),
        "space_bridge_leave_one_out": build_bridge_loo(app_names),
        "space_human_verification": build_human_verification(caveat),   # A13
    }
    for name, (table, sources) in derived.items():
        table, reworded = apply_public_naming(table)   # I1: public naming (the builders already write neutral text)
        tables[name] = table
        meta[name] = {"kind": "derived", "source": sources, "dropped_columns": {},
                      "duckdb_view_sql": None, "reworded_cells": reworded,
                      "derivation": "Not a view in finpulse.duckdb: built by scripts/export_space_data.py from " + "; ".join(sources)}
    for p in [MARTS / "_manifest_a8b.json", A6_METRICS / "summary.json", A6_METRICS / "posthoc_finetuned_vs_zeroshot.json",
              A6_METRICS / "cv_thin.json", LABEL_SCHEMA, A6_PREDS, HUMAN_REPORT]:
        inputs[public_path(p)] = sha256_file(p)

    # I1: public naming check over every exported string cell (the manifest text is checked after it is written)
    named = sorted({f"{n}.{c}" for n, t in tables.items() for c in t.column_names
                    if (pa.types.is_string(t.schema.field(c).type) or pa.types.is_large_string(t.schema.field(c).type))
                    and any(isinstance(v, str) and PUBLIC_BANNED.search(v) for v in t.column(c).to_pylist())})
    assert not named, f"string cells still name a vendor or model (extend PUBLIC_TEXT): {named}"
    checks = privacy_checks(tables, args.skip_text_checks)
    checks["cells_naming_a_vendor_or_model"] = 0

    keep = set()
    total = 0
    for name, table in tables.items():
        path = out / f"{name}.parquet"
        write_table(table, path)
        keep.add(path.name)
        size = path.stat().st_size
        total += size
        meta[name].update({"file": path.name, "rows": table.num_rows, "columns": table.column_names,
                           "bytes": size, "sha256": sha256_file(path)})
    for stale in out.glob("*.parquet"):
        if stale.name not in keep and (stale.name.startswith("mart_") or stale.name.startswith("space_")):
            stale.unlink()

    manifest = {
        "built_by": "scripts/export_space_data.py (A9)",
        "format": "Parquet, zstd level 9, source row order, schema metadata stripped; no build time recorded",
        "view_sql_source": views_source,
        "tables": meta,
        "excluded_marts": EXCLUDED_MARTS,
        "inputs_sha256": dict(sorted(inputs.items())),
        "privacy_checks": checks,
        "total_parquet_bytes": total,
        "never_read": ["data/processed/labeling/verified_candidates/"],
        "public_naming": ("Space text names no vendors, models or compute providers: string cells pass through "
                          "PUBLIC_TEXT in scripts/export_space_data.py (project repo); reworded_cells per table counts "
                          "the cells it changed. The A6 final-run folder is written as <final run>."),
    }
    text = json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    assert not PUBLIC_BANNED.search(text), f"manifest names a vendor or model: {PUBLIC_BANNED.search(text).group(0)!r}"
    with open(out / "manifest.json", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"wrote {len(tables)} tables to {out.relative_to(ROOT).as_posix() if out.is_relative_to(ROOT) else out}: "
          f"{total / 1e6:.2f} MB parquet; manifest sha256 {sha256_file(out / 'manifest.json')[:16]}")
    print("privacy checks:", json.dumps(checks, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
