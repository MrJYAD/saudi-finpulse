"""Copy and slim the FinPulse marts into ``space/data`` for the Streamlit Space (A9).

The Space reads only the Parquet files this script writes. It has no model,
no DuckDB file and no review text. The script is deterministic: the same
inputs give byte-identical outputs (zstd Parquet, source row order, schema
metadata stripped, no timestamps, sorted JSON manifest).

Run from the project root::

    .venv\\Scripts\\python.exe -I scripts\\export_space_data.py
        [--out space/data] [--skip-text-checks]

Reads (read-only):
  data/processed/marts/mart_*.parquet       A8a / A8b marts (copied, slimmed)
  data/processed/marts/_manifest_a8b.json   bridge leave-one-app-out check
  finpulse.duckdb                           view definitions (opened read-only)
  models/a6/<run>/out/metrics/*.json        model-quality numbers (A6)
  data/processed/labeling/label_schema.json head and class names only
  data/processed/reviews/reviews.parquet    in memory only, privacy check
  data/processed/laws/articles.parquet      in memory only, privacy check
It never reads data/processed/labeling/verified_candidates/ and never prints
review or law text: the privacy checks report counts only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
MARTS = ROOT / "data" / "processed" / "marts"
DB_PATH = ROOT / "finpulse.duckdb"
A6_METRICS = ROOT / "models" / "a6" / "20261223-071506" / "out" / "metrics"
LABEL_SCHEMA = ROOT / "data" / "processed" / "labeling" / "label_schema.json"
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
    ("competitor", "praises_or_moving_to_competitor"): ("verified only", "Migration Sankey uses Claude-verified reviews only (442 of 493 candidates confirmed, 89.7%); read as 'compared with or moving to'"),
    ("competitor", "prefers_this_over_competitor"): ("not shown", "No test rows; not shown unless verified"),
    ("competitor", "none"): ("not shown", "Reference class"),
    ("unmet_need", "sme_merchant_tools"): ("merged", "Not modelled: merged into 'Other need' at training"),
    ("unmet_need", "none"): ("not shown", "Reference class"),
    ("escalation", "mentions_sama_or_formal_complaint"): ("verified only", "Escalation flags use Claude-verified complaints only (87 of 127 candidates confirmed, 68.5%); model counts are never shown"),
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
        tables[name] = table
        inputs[src.relative_to(ROOT).as_posix()] = sha256_file(src)
        assert name in views, f"no DuckDB view for {name}"
        meta[name] = {
            "kind": "mart", "source": src.relative_to(ROOT).as_posix(),
            "dropped_columns": dict(sorted(drops.items())),
            "duckdb_view_sql": views[name],
        }

    scorecard = tables["mart_review_app_scorecard"].to_pandas()
    app_names = dict(sorted(zip(scorecard["app_key"], scorecard["app_name"])))
    caveat = tables["mart_review_headlines"].column("caveat").to_pylist()[0] if "caveat" in tables["mart_review_headlines"].column_names else ""
    if "4-head mean" not in (caveat or ""):
        caveat = next(c for c in tables["mart_review_app_scorecard"].column("caveat").to_pylist() if c and "4-head mean" in c)

    derived = {
        "space_model_quality": build_model_quality(caveat),
        "space_label_schema": build_label_schema(),
        "space_bridge_leave_one_out": build_bridge_loo(app_names),
    }
    for name, (table, sources) in derived.items():
        tables[name] = table
        meta[name] = {"kind": "derived", "source": sources, "dropped_columns": {},
                      "duckdb_view_sql": None,
                      "derivation": "Not a view in finpulse.duckdb: built by scripts/export_space_data.py from " + "; ".join(sources)}
    for p in [MARTS / "_manifest_a8b.json", A6_METRICS / "summary.json", A6_METRICS / "posthoc_finetuned_vs_zeroshot.json",
              A6_METRICS / "cv_thin.json", LABEL_SCHEMA]:
        inputs[p.relative_to(ROOT).as_posix()] = sha256_file(p)

    checks = privacy_checks(tables, args.skip_text_checks)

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
    }
    with open(out / "manifest.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print(f"wrote {len(tables)} tables to {out.relative_to(ROOT).as_posix() if out.is_relative_to(ROOT) else out}: "
          f"{total / 1e6:.2f} MB parquet; manifest sha256 {sha256_file(out / 'manifest.json')[:16]}")
    print("privacy checks:", json.dumps(checks, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
