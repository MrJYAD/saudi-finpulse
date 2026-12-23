"""Smoke, chart and privacy tests for the Saudi FinPulse Space.

Run either way from the Space folder:
    python -m pytest tests            (if pytest is installed)
    python tests/test_app.py          (plain script; exits 1 on any failure)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pyarrow.ipc as ipc
import pyarrow.parquet as pq
from streamlit.testing.v1 import AppTest

APP_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = APP_DIR / "data"
TABS = ["Churn radar", "POS engine", "Peak-load bridge", "Methodology and laws"]
# the masthead chart (Two clocks) is drawn on every tab
# I1: the Churn radar gained 8 charts in "Why they leave" (mix, gap, drivers, fix first x2, CX proxies x2, alerts)
MIN_CHARTS = {"Churn radar": 17, "POS engine": 6, "Peak-load bridge": 4, "Methodology and laws": 5}
DRAWER_BUTTON = {"Churn radar": "sql_scorecard", "POS engine": "sql_fan", "Peak-load bridge": "sql_forest",
                 "Methodology and laws": "sql_quality"}
# the same column rules the export script enforces
FORBIDDEN_TOKENS = {"text", "user", "username", "uid", "reviewer", "author", "verdict"}
FORBIDDEN_NAMES = {"review_id", "review_uid", "short_reason", "reason_text", "snippet"}
MAX_DATA_BYTES = 50 * 1024 * 1024
# I1 / Jyad's naming rule: public text names no vendor, model or compute provider ("agentic system" instead).
# 'IBM Plex' is the app's font family, not a vendor mention.
PUBLIC_BANNED = re.compile(r"(?i)claude|opus|anthropic|marbert|runpod|\bjeb\b|\bsonnet\b|\bhaiku\b|\bibm\b(?![\s+]+plex)")
CHURN_MARTS = ["mart_churn_headlines", "mart_churn_friction_mix", "mart_churn_driver_models", "mart_churn_driver_robustness",
               "mart_churn_fix_first", "mart_churn_cx_proxies", "mart_churn_limits", "mart_churn_alert_weekly",
               "mart_churn_alert_events", "mart_churn_alert_validation"]


def _run(tab: str) -> AppTest:
    at = AppTest.from_file(str(APP_DIR / "app.py"), default_timeout=180)
    at.query_params["tab"] = tab
    at.run()
    return at


def _dataset_rows(chart) -> int:
    rows = 0
    for ds in chart.proto.datasets:
        rows += ipc.open_stream(ds.data.data).read_all().num_rows
    return rows


def _check_tab(tab: str) -> None:
    at = _run(tab)
    assert not at.exception, f"{tab}: exception {at.exception[0].message[:300]}"
    assert not at.error, f"{tab}: st.error shown"
    charts = at.get("echarts_chart")
    assert len(charts) >= MIN_CHARTS[tab], f"{tab}: {len(charts)} charts, expected {MIN_CHARTS[tab]}"
    for c in charts:
        assert c.alt and c.alt.strip(), f"{tab}: a chart has no alt text"
        spec = c.spec if isinstance(c.spec, dict) else json.loads(c.spec)
        series = spec.get("series") or []
        assert series, f"{tab}: chart without series ({c.alt[:60]})"
        has_series_data = any(s.get("data") or s.get("links") for s in series if isinstance(s, dict))
        assert _dataset_rows(c) > 0 or has_series_data, f"{tab}: empty chart ({c.alt[:60]})"
        assert "_legend" not in spec, f"{tab}: private legend key leaked into the spec"


def test_churn_radar() -> None:
    _check_tab("Churn radar")


def test_pos_engine() -> None:
    _check_tab("POS engine")


def test_peak_load_bridge() -> None:
    _check_tab("Peak-load bridge")


def test_methodology_and_laws() -> None:
    _check_tab("Methodology and laws")


def test_sql_drawer_opens() -> None:
    for tab, key in DRAWER_BUTTON.items():
        at = _run(tab)
        at.button(key=key).click().run()
        assert not at.exception, f"{tab}: drawer raised {at.exception[0].message[:300]}"
        code = "\n".join(c.value for c in at.code)
        assert "SELECT" in code and "CREATE VIEW" in code, f"{tab}: drawer did not show the SQL"


def test_required_caveats_are_on_screen() -> None:
    pos, bridge, method = _run("POS engine"), _run("Peak-load bridge"), _run("Methodology and laws")
    pos_text = " ".join(w.value for w in pos.warning)
    assert "NOT confirmed on the 2026 holdout" in pos_text
    bridge_text = " ".join(w.value for w in bridge.warning)
    assert "driven by Barq" in bridge_text and "p = 0.66" in bridge_text
    method_text = " ".join(w.value for w in method.warning)
    assert "Co-occurrence, not attribution" in method_text
    assert "Human-verified, not blind gold" in method_text and "took the AI answer both times" in method_text


def test_data_columns_and_size() -> None:
    total = 0
    for f in sorted(DATA_DIR.glob("*.parquet")):
        total += f.stat().st_size
        for col in pq.read_schema(f).names:
            low = col.lower()
            assert low not in FORBIDDEN_NAMES, f"{f.name}: forbidden column {col}"
            assert not (set(low.split("_")) & FORBIDDEN_TOKENS), f"{f.name}: forbidden column {col}"
    assert 0 < total < MAX_DATA_BYTES, f"data/ holds {total} bytes"


def test_manifest_privacy_checks() -> None:
    man = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    pc = man["privacy_checks"]
    for k in ("forbidden_columns", "cells_with_local_path", "cells_with_long_hex_run_outside_urls",
              "review_ids_found_in_export", "reviews_sharing_a_6word_run_with_export_excluding_law_titles",
              "law_texts_sharing_a_7word_run_with_export_excluding_titles"):
        assert pc[k] == 0, f"manifest privacy check {k} = {pc[k]}"
    assert pc["reviews_scanned"] > 0 and pc["law_articles_scanned"] > 0
    on_disk = {f.stem for f in DATA_DIR.glob("*.parquet")}
    assert on_disk == set(man["tables"]), "manifest and data/ disagree"


def test_weave_outlines_review_window() -> None:
    """The Two clocks grid outlines the review window (one rectangle per year row it covers)."""
    at = _run("Churn radar")
    specs = [c.spec if isinstance(c.spec, dict) else json.loads(c.spec) for c in at.get("echarts_chart")]
    weave = [s for s in specs if any(isinstance(x, dict) and x.get("type") == "heatmap" for x in s.get("series", []))
             and any(isinstance(x, dict) and x.get("markArea") for x in s.get("series", []))]
    assert weave, "Two clocks: no review-window outline"
    areas = [x["markArea"]["data"] for x in weave[0]["series"] if isinstance(x, dict) and x.get("markArea")][0]
    assert len(areas) == 2, f"Two clocks: expected 2 outlined rows (2025, 2026), got {len(areas)}"
    for a, b in areas:
        assert b["xAxis"] - a["xAxis"] >= 1 and b["yAxis"] - a["yAxis"] == 1, "Two clocks: degenerate outline"


def test_law_citations_are_readable() -> None:
    """Citations are law title + article/instrument + date in Arabic, with a public source link; no raw MCP calls."""
    for f in sorted(DATA_DIR.glob("*.parquet")):
        t = pq.read_table(f)
        for name in t.column_names:
            if str(t.schema.field(name).type) not in ("string", "large_string"):
                continue
            for v in t.column(name).to_pylist():
                if isinstance(v, str):
                    assert not re.search(r"(read_law|search_laws|list_laws)_tool\s*\(", v), f"{f.name}.{name}: raw MCP call"
    cites = {"mart_changepoint_law_attribution": "citation", "mart_review_escalation_law_refs": "citation_ar"}
    for table, col in cites.items():
        t = pq.read_table(DATA_DIR / f"{table}.parquet")
        vals = [v for v in t.column(col).to_pylist() if v]
        assert vals, f"{table}: no citations"
        for v in vals:
            assert not re.search(r"[A-Za-z]", v), f"{table}.{col}: Latin letters inside an Arabic citation"
        for url in t.column("source_url").to_pylist():
            assert url is None or url.startswith("https://laws.boe.gov.sa/"), f"{table}: unexpected source link"
    refs = pq.read_table(DATA_DIR / "mart_review_escalation_law_refs.parquet")
    for col in ("citation_source", "mcp_check_label"):
        assert all(v and v.strip() for v in refs.column(col).to_pylist()), f"law refs: empty {col}"


def test_reliability_table_is_consistent() -> None:
    """Reliability bins: equal-mass, complete, internally consistent, and the same ECE as the model-quality table."""
    rel = pq.read_table(DATA_DIR / "space_model_reliability.parquet").to_pandas()
    mq = pq.read_table(DATA_DIR / "space_model_quality.parquet").to_pandas()
    mq = mq[mq.row_kind == "head"].set_index("head_id")
    assert set(rel.head_id) == set(mq.index), "reliability heads != model-quality heads"
    for (head, cal), g in rel.groupby(["head_id", "calibration"]):
        g = g.sort_values("bin")
        n = int(g.n_test.iloc[0])
        assert cal in ("before", "after") and len(g) == int(g.n_bins.iloc[0]) == g.bin.max(), (head, cal)
        assert int(g.n_in_bin.sum()) == n and g.n_in_bin.max() - g.n_in_bin.min() <= 1, f"{head} {cal}: bins not equal-mass"
        assert (g.mean_confidence.diff().dropna() >= -1e-12).all(), f"{head} {cal}: bins not in confidence order"
        assert ((g.conf_min <= g.mean_confidence + 1e-12) & (g.mean_confidence <= g.conf_max + 1e-12)).all()
        assert ((g.accuracy_ci_lo <= g.accuracy) & (g.accuracy <= g.accuracy_ci_hi)).all(), f"{head} {cal}: Wilson CI"
        assert (abs(g.accuracy - g.n_correct / g.n_in_bin) < 1e-12).all()
        ece_m = float((g.n_in_bin * (g.accuracy - g.mean_confidence).abs()).sum() / n)
        assert abs(ece_m - g.ece_equal_mass.iloc[0]) < 1e-9, f"{head} {cal}: equal-mass ECE does not follow from the bins"
        for col in ("ece_equal_mass", "ece_equal_width", "ece_change_equal_mass", "ece_change_equal_width"):
            assert g[f"{col}_ci_lo"].iloc[0] <= g[f"{col}_ci_hi"].iloc[0], f"{head}: {col} CI reversed"
        published = mq.loc[head, "ece_before" if cal == "before" else "ece_after"]
        assert abs(g.ece_equal_width.iloc[0] - published) < 1e-12, f"{head} {cal}: ECE differs from model quality"
    assert rel.temperature[rel.calibration == "before"].eq(1.0).all()


def test_reliability_diagram_on_screen() -> None:
    at = _run("Methodology and laws")
    specs = [c.spec if isinstance(c.spec, dict) else json.loads(c.spec) for c in at.get("echarts_chart")]
    rel = [s for s in specs if any(isinstance(x, dict) and (x.get("markLine") or {}).get("label", {}).get("formatter")
                                   == "confidence = accuracy" for x in s.get("series", []))]
    assert rel, "no reliability diagram on the Methodology tab"
    lines = [x for x in rel[0]["series"] if isinstance(x, dict) and x.get("type") == "line"]
    assert [x["name"].split(" ")[0] for x in lines] == ["Before", "After"], "reliability: expected before and after lines"
    assert rel[0]["xAxis"]["max"] == 1.0 and rel[0]["xAxis"]["min"] == rel[0]["yAxis"]["min"], "reliability: axes differ"
    text = " ".join(str(getattr(e, "value", "")) for e in at.get("html"))
    assert "Noisy at n = 250" in text and "equal-mass" in text, "reliability: the n = 250 noise caveat is missing"


def test_scorecard_interval_metrics() -> None:
    """MAPE / RMSE for every model; 95% coverage for exactly the selected models; coverage and error invariants."""
    sc = pq.read_table(DATA_DIR / "mart_pos_scorecard.parquet").to_pandas()
    for col in ("mape", "rmse_sar_mn", "cover95", "width95_pct", "band95_method"):
        assert col in sc.columns, f"scorecard: missing {col}"
    best = sc[sc.model_role == "best"]
    assert best.cover95.notna().all() and sc[sc.model_role != "best"].cover95.isna().all()
    assert best[["target_id", "model"]].drop_duplicates().shape[0] == best.target_id.nunique() == 22
    assert set(best.evaluation) == {"backtest_quarterly", "holdout_rolling_frozen"}
    assert ((best.cover95 >= best.cover80) & (best.cover95 <= 1) & (best.cover80 >= 0)).all(), "95% band covers less than 80%"
    assert (best.width95_pct > sc.loc[best.index, "width80_pct"]).all()
    assert (sc.rmse_sar_mn >= sc.mae_sar_mn * (1 - 1e-12)).all() and (sc.mape > 0).all(), "RMSE < MAE or MAPE <= 0"
    assert (best.band95_method.str.len() > 0).all() and (sc[sc.model_role != "best"].band95_method == "").all()


def test_human_verification_table_is_consistent() -> None:
    """A13: the human-check table: complete, internally consistent, CIs around their points, no human score for escalation."""
    hv = pq.read_table(DATA_DIR / "space_human_verification.parquet").to_pandas().set_index("head_id")
    heads = hv[hv.row_kind == "head"]
    assert list(heads.index) == ["friction", "churn_intent", "competitor", "unmet_need", "escalation",
                                 "sharia_fee_transparency"], "human check: heads missing or out of order"
    assert {"HEADLINE", "MEAN_4", "ALL_6"} <= set(hv.index)
    five = heads[heads.in_headline]
    four = heads[heads.in_mean_4_heads]
    assert len(five) == 5 and len(four) == 4
    assert abs(five.hv_macro_f1.mean() - hv.loc["HEADLINE", "hv_macro_f1"]) < 1e-12, "headline != mean of 5 questions"
    assert abs(four.hv_macro_f1.mean() - hv.loc["MEAN_4", "hv_macro_f1"]) < 1e-12, "4-question mean differs"
    assert abs(five.silver_macro_f1.mean() - hv.loc["HEADLINE", "silver_macro_f1"]) < 1e-12, "silver headline differs"
    for pre in ("hv_f1", "silver_f1", "hv_unweighted"):
        val = "hv_macro_f1" if pre == "hv_f1" else "silver_macro_f1" if pre == "silver_f1" else "hv_macro_f1_unweighted"
        r = hv[hv[val].notna()]
        assert ((r[f"{pre}_ci_lo"] <= r[val] + 1e-12) & (r[val] <= r[f"{pre}_ci_hi"] + 1e-12)).all(), f"{pre}: CI"
    assert hv.loc["escalation", ["hv_macro_f1", "silver_macro_f1"]].isna().all(), "escalation must have no F1"
    n = int(hv.loc["ALL_6", "n_checked"])
    assert (hv.n_checked == n).all() and int(hv.loc["ALL_6", "n_population"]) >= n
    assert int(heads.answers_changed.sum()) == int(hv.loc["ALL_6", "answers_changed"]), "changed answers do not add up"
    assert int(hv.loc["ALL_6", "answers_checked"]) == n * len(heads)
    blind = ["blind_all_agree", "blind_took_ai_answer", "blind_kept_own_answer", "blind_changed_matching_answer",
             "blind_three_different"]
    assert (heads[blind].sum(axis=1) == heads.blind_answers).all(), "blind patterns do not add up per question"
    assert (heads[blind].sum() == hv.loc["ALL_6", blind]).all(), "blind totals differ from the per-question counts"
    assert ((hv.kept_share.dropna() >= 0) & (hv.kept_share.dropna() <= 1)).all()


def test_human_check_on_screen() -> None:
    """A13: the human-verified scores reach Tab 4 and the unmet-needs caveat reaches Tab 1; no tab calls the check pending."""
    hv = pq.read_table(DATA_DIR / "space_human_verification.parquet").to_pandas().set_index("head_id")
    method, churn = _run("Methodology and laws"), _run("Churn radar")
    m_html = " ".join(str(getattr(e, "value", "")) for e in method.get("html"))
    hl = hv.loc["HEADLINE"]
    assert f"{hl.hv_macro_f1:.3f} <small>[{hl.hv_f1_ci_lo:.3f}, {hl.hv_f1_ci_hi:.3f}]</small>" in m_html, "human tile"
    um = hv.loc["unmet_need"]
    assert f"{um.hv_macro_f1:.3f} [{um.hv_f1_ci_lo:.3f}, {um.hv_f1_ci_hi:.3f}]" in m_html, "unmet-need note (Tab 4)"
    assert "Escalation stays unmeasured on human labels" in m_html
    c_html = " ".join(str(getattr(e, "value", "")) for e in churn.get("html"))
    assert "Weakest labels in the human check" in c_html and f"{um.hv_macro_f1:.3f}" in c_html, "needs caveat (Tab 1)"
    for tab in TABS:
        at = method if tab == "Methodology and laws" else churn if tab == "Churn radar" else _run(tab)
        text = " ".join(str(getattr(e, "value", "")) for kind in ("html", "markdown", "warning", "caption")
                        for e in at.get(kind))
        assert not re.search(r"(?i)\bpending\b", text), f"{tab}: still says pending"   # \b: 'spending' is fine


def test_new_drawers_open() -> None:
    for tab, key in (("Methodology and laws", "sql_reliability"), ("Methodology and laws", "sql_human"),
                     ("POS engine", "sql_pos_accuracy"), ("Churn radar", "sql_why_alerts"),
                     ("Churn radar", "sql_why_drivers"), ("Churn radar", "sql_why_mix")):
        at = _run(tab)
        at.button(key=key).click().run()
        assert not at.exception, f"{tab}: drawer {key} raised {at.exception[0].message[:300]}"
        code = "\n".join(c.value for c in at.code)
        assert "SELECT" in code and "CREATE VIEW" in code, f"{tab}: drawer {key} did not show the SQL"


def test_limits_name_dialect_slices_and_sama_care() -> None:
    at = _run("Methodology and laws")
    text = " ".join(m.value for m in at.markdown)
    assert "dialect" in text and "Najdi" in text, "limits: dialect slices not stated"
    assert "SAMA Care" in text, "limits: the SAMA Care cross-check is not stated"


def _html_text(at: AppTest) -> str:
    return " ".join(str(getattr(e, "value", "")) for kind in ("html", "markdown", "warning", "caption")
                    for e in at.get(kind))


def _spec_by_alt(at: AppTest, prefix: str):
    for c in at.get("echarts_chart"):
        if c.alt.startswith(prefix):
            return c, (c.spec if isinstance(c.spec, dict) else json.loads(c.spec))
    raise AssertionError(f"no chart whose alt text starts with {prefix!r}")


def _bool(s):
    return s.fillna(False).astype(bool)


def _chart_table(chart):
    tables = [ipc.open_stream(ds.data.data).read_all() for ds in chart.proto.datasets]
    assert tables, "chart without a dataset"
    return tables[0].to_pandas()


def test_why_they_leave_section() -> None:
    """I1: the C1 / C2 section sits after the scorecard and carries its caveats on screen."""
    at = _run("Churn radar")
    assert not at.exception
    html = " ".join(str(getattr(e, "value", "")) for e in at.get("html"))
    assert html.index("mean calibrated probabilities") < html.index("<h3>Why they leave</h3>"), "section not after the scorecard"
    warn = " ".join(w.value for w in at.warning)
    for phrase in ("Associations, not causes", "a lead, not a finding", "fragile", "screening scores"):
        assert phrase in warn, f"Why they leave: caveat missing from the banner: {phrase}"
    text = _html_text(at)
    for phrase in ("Credit decision is a lead, not a finding", "Fragile.", "q-values are screening scores, not proof",
                   "Proxies, labelled as such", "Associational", "a look back, not live monitoring"):
        assert phrase in text, f"Why they leave: missing on screen: {phrase}"
    for alt in ("Dot plot of the customer-effort proxy", "Dot plot of the satisfaction proxy"):
        _, spec = _spec_by_alt(at, alt)
        assert spec["xAxis"]["name"].startswith("PROXY"), f"{alt}: the axis must say PROXY"
    for key in ("why_tiles", "why_mix", "why_gap", "why_drivers", "why_fix_market", "why_fix_apps", "why_cx",
                "why_alerts", "why_limits"):
        at.button(key=f"sql_{key}")  # every card has its SQL / CSV drawer button (KeyError if missing)
    hl = pq.read_table(DATA_DIR / "mart_churn_headlines.parquet").to_pandas().set_index("headline_id")
    mix = hl.loc["CH1_friction_mix"]
    assert f"{mix.value:.1f}%" in text, "involuntary share tile does not match CH1"
    assert f"{hl.loc['CH4_class_drivers', 'value']:.2f}" in text, "credit odds ratio does not match CH4"


def test_why_numbers_match_the_marts() -> None:
    """I1: the alert markers, the alert counts and the fix-first verdicts on screen agree with the marts."""
    wk = pq.read_table(DATA_DIR / "mart_churn_alert_weekly.parquet").to_pandas()
    ev = pq.read_table(DATA_DIR / "mart_churn_alert_events.parquet").to_pandas()
    va = pq.read_table(DATA_DIR / "mart_churn_alert_validation.parquet").to_pandas()
    fdr_total = int(va[(va.section == "alerts") & (va.metric == "all") & (va.statistic == "fdr_alerts")
                       & (va.config == "primary")]["value"].iloc[0])
    wk["fdr"], wk["raw"] = _bool(wk.is_alert_fdr), _bool(wk.is_alert_raw)
    assert fdr_total == int(wk.fdr.sum()) == int((ev.alert_level == "fdr").sum()), "FDR alert counts disagree"
    assert int(wk.raw.sum()) == len(ev), "raw alerts and the event table disagree"
    at = _run("Churn radar")
    chart, _ = _spec_by_alt(at, "Weekly rate for one app and metric")
    shown = _chart_table(chart)
    counts = wk.groupby(["app_key", "metric"]).fdr.sum()
    app_counts = wk.groupby("app_key").fdr.sum().sort_values(ascending=False)
    top_app = app_counts.index[0]
    top_metric = counts.loc[top_app].sort_values(ascending=False).index[0]
    want = int(counts.loc[(top_app, top_metric)])
    assert int(shown.fdr_pt.notna().sum()) == want > 0, "FDR triangles on the chart differ from the mart"
    raw_only = wk[(wk.app_key == top_app) & (wk.metric == top_metric) & wk.raw & ~wk.fdr]
    assert int(shown.raw_pt.notna().sum()) == len(raw_only), "raw-alert dots differ from the mart"
    fx = pq.read_table(DATA_DIR / "mart_churn_fix_first.parquet").to_pandas()
    top = fx[(fx.outcome == "quit") & (fx.scope == "app") & (fx.level == "class") & _bool(fx.ranked) & _bool(fx.is_fix_first)]
    clear = _bool(top.fix_first_is_clear)
    html = " ".join(str(getattr(e, "value", "")) for e in at.get("html"))
    assert html.count('fp-pill ok">Clear<') == int(clear.sum()), "clear verdicts differ from the mart"
    for app in top.app_name:
        assert f"<td class=\"\">{app}</td>" in html, f"fix-first table misses {app}"
    border = top[~clear & (top.boot_share_rank1 >= 0.94)]
    assert html.count('fp-pill warn">Borderline<') == len(border), "borderline verdicts differ"


def test_churn_marts_exported() -> None:
    """I1: the ten C1 / C2 marts ship slimmed; the outside-source framing column is gone."""
    man = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    for m in CHURN_MARTS:
        assert m in man["tables"] and (DATA_DIR / f"{m}.parquet").exists(), f"{m} not exported"
    cols = pq.read_schema(DATA_DIR / "mart_churn_friction_mix.parquet").names
    assert "ibm_churn_type" not in cols and "group_label" in cols
    assert man["tables"]["mart_churn_friction_mix"]["dropped_columns"].get("ibm_churn_type")
    assert len(pq.read_table(DATA_DIR / "mart_churn_headlines.parquet")) == 8


def test_public_text_names_no_vendor_or_model() -> None:
    """Jyad's naming rule: no Claude / Opus / Anthropic / MARBERT / RunPod (or other model names) in what visitors see:
    app code and README, every string cell of every table, the manifest, and the public article and X drafts."""
    files = [APP_DIR / "app.py", APP_DIR / "README.md", APP_DIR / "Dockerfile", APP_DIR / "requirements.txt",
             APP_DIR / ".streamlit" / "config.toml", DATA_DIR / "manifest.json", *sorted((APP_DIR / "fp").glob("*.py"))]
    reports = APP_DIR.parent / "reports"
    files += [p for p in (reports / "hf-article.md", reports / "x-drafts.md") if p.exists()]  # not shipped with the Space
    for f in files:
        if not f.exists():
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            m = PUBLIC_BANNED.search(line)
            assert not m, f"{f.name}:{i}: names a vendor or model ({m.group(0)!r})"
    for f in sorted(DATA_DIR.glob("*.parquet")):
        t = pq.read_table(f)
        for name in t.column_names:
            assert not PUBLIC_BANNED.search(name), f"{f.name}: column {name}"
            if str(t.schema.field(name).type) not in ("string", "large_string"):
                continue
            for v in set(t.column(name).to_pylist()):
                if isinstance(v, str):
                    m = PUBLIC_BANNED.search(v)
                    assert not m, f"{f.name}.{name}: names a vendor or model ({m.group(0)!r})"


def test_app_code_never_reads_private_files() -> None:
    code = "\n".join(p.read_text(encoding="utf-8") for p in [APP_DIR / "app.py", *sorted((APP_DIR / "fp").glob("*.py"))])
    assert "verified_candidates" not in code
    assert ".duckdb" not in re.sub(r"finpulse\.duckdb", "", code), "the app must not open a DuckDB file"
    assert re.search(r"duckdb\.connect\(\s*\"\:memory\:\"", code), "DuckDB must be in-memory"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception as exc:  # noqa: BLE001 - report every failure, keep going
            failed += 1
            print(f"FAIL {name}: {exc}")
    print(f"{len(tests) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
