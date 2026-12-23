"""Tab 4: Methodology and laws."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import charts, data, ui
from . import tokens as T

SQL_SCHEMA = """SELECT head_order, head_id, head_en, head_ar, question_en, class_order, class_id, class_en, class_ar,
       shown_in_app, how_used, cv_support, cv_f1, cv_f1_ci_lo, cv_f1_ci_hi
FROM space_label_schema
ORDER BY head_order, class_order"""

SQL_QUALITY = """SELECT row_kind, sort_order, head_id, head_en, head_ar, in_headline, in_mean_4_heads,
       test_macro_f1, f1_ci_lo, f1_ci_hi, ece_before, ece_after, ece_after_ci_lo, ece_after_ci_hi,
       temperature, temperature_note, zeroshot_macro_f1, gain_vs_zeroshot, gain_ci_lo, gain_ci_hi, n_test, note
FROM space_model_quality
ORDER BY sort_order"""

SQL_HUMAN = """SELECT row_kind, sort_order, head_id, head_en, head_ar, in_headline, in_mean_4_heads,
       hv_macro_f1, hv_f1_ci_lo, hv_f1_ci_hi, hv_macro_f1_unweighted, hv_unweighted_ci_lo, hv_unweighted_ci_hi,
       silver_macro_f1, silver_f1_ci_lo, silver_f1_ci_hi, hv_minus_silver,
       label_effect, label_effect_ci_lo, label_effect_ci_hi, hv_accuracy,
       reviews_changed, answers_changed, answers_checked, kept_share, kept_ci_lo, kept_ci_hi,
       kappa, kappa_ci_lo, kappa_ci_hi, blind_answers, blind_all_agree, blind_took_ai_answer,
       blind_kept_own_answer, blind_changed_matching_answer, blind_three_different,
       n_checked, n_population, n_silver, note
FROM space_human_verification
ORDER BY sort_order"""

SQL_RELIABILITY_ECE = """SELECT DISTINCT head_order, head_id, head_en, calibration, temperature, temperature_note,
       ece_equal_width, ece_equal_width_ci_lo, ece_equal_width_ci_hi,
       ece_equal_mass, ece_equal_mass_ci_lo, ece_equal_mass_ci_hi,
       ece_change_equal_width, ece_change_equal_width_ci_lo, ece_change_equal_width_ci_hi,
       ece_change_equal_mass, ece_change_equal_mass_ci_lo, ece_change_equal_mass_ci_hi,
       n_bins, n_test, n_boot, note
FROM space_model_reliability
ORDER BY head_order, calibration DESC"""

SQL_RELIABILITY_BINS = """SELECT head_id, head_en, calibration, calibration_label, temperature, bin, n_in_bin, n_correct,
       conf_min, conf_max, mean_confidence, accuracy, accuracy_ci_lo, accuracy_ci_hi, gap,
       ece_equal_mass, ece_equal_width, n_test
FROM space_model_reliability
WHERE head_id = {head}
ORDER BY calibration DESC, bin"""

SQL_CHANGEPOINTS = """SELECT changepoint_id, series_id, cp_kind, cp_period_start, cp_magnitude_pct, cp_tier,
       window_start, window_end, match_status, candidate_rank, citation, source_url, event_type, relevance_tier,
       mcp_check_level, mcp_tool, days_from_cp, interpretation
FROM mart_changepoint_law_attribution
ORDER BY cp_period_start, series_id, candidate_rank"""

# how each law event was checked, in plain words (mcp_check_level x mcp_tool)
CHECK_LABEL = {("verified", "search_laws_tool"): "verified (MCP search)", ("verified", "read_law_tool"): "verified (MCP article read)",
               ("partial", "search_laws_tool"): "partly verified (MCP search)", ("partial", "read_law_tool"): "partly verified (MCP article read)",
               ("not_checked", ""): "not checked"}

LANES = [
    ("Reviews", "processed locally, never published", T.TEAL,
     [("App-store reviews", "302,426 · 18 apps"), ("Clean + mask", "Arabic, usable"),
      ("Silver labels from an agentic system", "4,850 reviews · two passes + adjudication"),
      ("Fine-tuned Arabic language model", "6 questions · temperature scaling"),
      ("Predictions", "142,603 reviews"), ("Agentic-system check of rare classes", "escalation and migration candidates")],
     ("Review marts", "aggregates only")),
    ("Card spending", "public SAMA tables", T.CAL_COLORS["salary_week"],
     [("SAMA POS, weekly + monthly", "ATM withdrawals stand in for cash"), ("Hijri + Gregorian calendar", "payday rules 2015–2027"),
      ("Forecasts + backtests", "SARIMAX · Ridge · LightGBM")],
     ("POS marts", "forecasts, scores, effects")),
    ("Saudi laws", "514 laws and regulations (Bureau of Experts texts)", T.CAL_COLORS["ramadan"],
     [("Article checks", "citations checked with the Saudi Laws MCP"), ("Changepoint windows", "co-occurrence only")],
     ("Citations", "law, article and date; no law text")),
]


def render() -> None:
    ui.section(
        "Methodology and laws",
        "المنهجية والأنظمة",
        "How the numbers were made, how good the labels are, what is deliberately not shown, and how laws enter the story "
        "(as context and co-occurrence, never as causes).",
    )
    _pipeline()
    _rubric()
    _quality()
    _human()
    _reliability()
    _changepoints()
    _limits()
    _inventory()


def _pipeline() -> None:
    man = data.manifest()
    lanes = []
    for name, sub, color, steps, out in LANES:
        items = "".join(f'<li><div class="step">{ui.esc(a)}<small>{ui.esc(b)}</small></div></li>' for a, b in steps)
        lanes.append(
            f'<div class="lane" style="--lane:{color}"><div class="lab"><b>{ui.esc(name)}</b><span>{ui.esc(sub)}</span></div>'
            f'<ol>{items}</ol><div class="out"><div>{ui.esc(out[0])}<small>{ui.esc(out[1])}</small></div></div></div>')
    space = (f'<div class="space">This Space<small>{len(man["tables"])} Parquet tables · '
             f'{man["total_parquet_bytes"] / 1e6:.1f} MB · in-memory DuckDB · no model and no review text at runtime</small></div>')
    with st.card("Pipeline", icon=":material/account_tree:", caption="From raw reviews and SAMA tables to the Parquet files this Space reads",
                 key="card_pipeline"):
        st.html(f'<div class="fp-pipe" role="img" aria-label="Pipeline: reviews, card spending and laws feed the marts this Space reads">'
                f'{"".join(lanes)}{space}</div>')
        ui.note("Review text, user names and review IDs stay on the local machine. The Space ships small Parquet tables "
                "(aggregates and model metrics) exported by <code>scripts/export_space_data.py</code>.")


def _rubric() -> None:
    sc = data.q(SQL_SCHEMA).copy()
    with ui.chart_card(
        "Label rubric: six questions per review",
        key="rubric",
        sql=SQL_SCHEMA,
        marts=["space_label_schema"],
        n="6 questions · 28 answer classes · rubric v1.3",
        help="Each review answers six questions. The status column says how each class reaches the charts.",
    ):
        status_cls = {"shown": "ok", "merged": "warn", "verified only": "warn", "not shown": "no"}
        rows = []
        for _, g in sc.groupby("head_order", sort=True):
            first = g.iloc[0]
            counts = g["how_used"].value_counts()
            common = counts.index[0] if counts.iloc[0] >= 2 else None
            classes = []
            for r in g.itertuples():
                cv = f"CV F1 {r.cv_f1:.2f} [{r.cv_f1_ci_lo:.2f}, {r.cv_f1_ci_hi:.2f}]" if ui.is_num(r.cv_f1) else ""
                use = "" if r.how_used == common else r.how_used
                detail = " · ".join(x for x in (use, cv) if x)
                classes.append(
                    f'<tr><td>{ui.esc(r.class_en)}</td><td class="ar" dir="rtl" lang="ar">{ui.esc(r.class_ar)}</td>'
                    f'<td><span class="fp-pill {status_cls.get(r.shown_in_app, "")}">{ui.esc(r.shown_in_app)}</span></td>'
                    f'<td style="color:#5C6762">{ui.esc(detail)}</td></tr>')
            used = f'<br/><span style="color:#16201C">Used as: {ui.esc(common)}</span>' if common else ""
            rows.append(
                f'<tr><td colspan="4" style="padding-top:.8rem;border-bottom:1px solid #DCE1DA">'
                f'<b>{ui.esc(first.head_en)}</b> · <span class="fp-ar" dir="rtl" lang="ar">{ui.esc(first.head_ar)}</span>'
                f'<br/><span style="color:#5C6762">{ui.esc(first.question_en)}</span>{used}</td></tr>' + "".join(classes))
        st.html('<div class="fp-scroll" style="max-height:520px"><table class="fp-table"><thead><tr><th>Class</th>'
                '<th class="ar" dir="rtl">الفئة</th><th>In this Space</th><th>Notes</th></tr></thead><tbody>'
                + "".join(rows) + "</tbody></table></div>")
        ui.note("Not shown by design, because the model audit found them too weak or too noisy: considering a switch on its own, "
                "‘prefers this app over a competitor’, hidden fees, and any model count of SAMA escalation or migration. "
                "Rare classes are never summed as probabilities.")


def _quality() -> None:
    mq = data.q(SQL_QUALITY)
    heads = mq[mq.row_kind == "head"].copy()
    hl = mq[mq.row_kind == "headline_5_heads"].iloc[0]
    m4 = mq[mq.row_kind == "mean_4_heads"].iloc[0]
    hv = data.q(SQL_HUMAN)
    hh = hv[hv.row_kind == "headline_5_heads"].iloc[0]
    with ui.chart_card(
        "Model quality",
        key="quality",
        sql=SQL_QUALITY,
        marts=["space_model_quality", "space_human_verification"],
        n=f"n = {int(hl.n_test)} test reviews with silver reference labels from the agentic system · fine-tuned Arabic language model",
        help="Macro-F1 on test_silver, whose reference labels come from the agentic system. The last tile scores the same "
             "model against human-verified labels; the human check below has the details.",
    ):
        ui.tiles([
            {"k": "Headline macro-F1 · 5 questions", "accent": T.TEAL,
             "v": f"{hl.test_macro_f1:.3f} <small>[{hl.f1_ci_lo:.3f}, {hl.f1_ci_hi:.3f}]</small>",
             "d": "Mean over friction, churn, competitor, unmet need and sharia/fees. One test row drives the wide CI.",
             "n": f"n = {int(hl.n_test)} · bootstrap 95% CI"},
            {"k": "Mean of 4 questions", "accent": T.TEAL,
             "v": f"{m4.test_macro_f1:.3f} <small>[{m4.f1_ci_lo:.3f}, {m4.f1_ci_hi:.3f}]</small>",
             "d": "Same, without the sharia/fees question (whose findings are not shown). Quote it next to the headline.",
             "n": f"n = {int(m4.n_test)} · bootstrap 95% CI"},
            {"k": "Gain over zero-shot", "accent": T.CAL_COLORS["post_salary_week"],
             "v": f"+{hl.gain_vs_zeroshot:.3f} <small>[{hl.gain_ci_lo:.3f}, {hl.gain_ci_hi:.3f}]</small>",
             "d": f"Fine-tuned {hl.test_macro_f1:.3f} vs {hl.zeroshot_macro_f1:.3f} for the zero-shot base encoder (paired bootstrap).",
             "n": f"n = {int(hl.n_test)} · same test rows"},
            {"k": "Human-verified headline", "accent": T.STATUS_AMBER,
             "v": f"{hh.hv_macro_f1:.3f} <small>[{hh.hv_f1_ci_lo:.3f}, {hh.hv_f1_ci_hi:.3f}]</small>",
             "d": f"Same model against {int(hh.n_checked)} held-out reviews that a native speaker checked with the AI "
                  "answers on screen. An upper bound: see the human check below.",
             "n": f"n = {int(hh.n_checked)} of {int(hh.n_population)} test_human · weighted · bootstrap 95% CI"},
        ])
        c1, c2 = st.columns(2, gap="medium")
        with c1:
            d = heads[heads.zeroshot_macro_f1.notna()].copy()
            d["label"] = d["head_en"]
            d["t1"] = [f"fine-tuned {v:.3f} [{a:.3f}, {b:.3f}]" for v, a, b in zip(d.test_macro_f1, d.f1_ci_lo, d.f1_ci_hi)]
            d["t2"] = [f"zero-shot {z:.3f} · gain {g:+.3f} [{a:+.3f}, {b:+.3f}]" for z, g, a, b in zip(d.zeroshot_macro_f1, d.gain_vs_zeroshot, d.gain_ci_lo, d.gain_ci_hi)]
            spec = charts.dumbbell(d, cat="label", a="zeroshot_macro_f1", b="test_macro_f1", a_label="Zero-shot base encoder",
                                   b_label="Fine-tuned (95% CI)", tips=["t1", "t2"], b_lo="f1_ci_lo", b_hi="f1_ci_hi",
                                   x_name="macro-F1 on test_silver", x_fmt="{value}", x_min=0.0, x_max=1.0)
            st.markdown("**Macro-F1 by question** · zero-shot → fine-tuned")
            ui.echart(spec, height=300, key="ec_quality_f1",
                      alt="Dumbbell chart of macro-F1 per question, zero-shot against fine-tuned with 95% intervals.")
            ui.note("Escalation has no SAMA rows in test_silver or in the human-checked reviews, so its test F1 is undefined "
                    "(5-fold CV F1 0.775 [0.680, 0.860], on silver labels). "
                    "The zero-shot encoder is degenerate on several questions (it put every friction review in one class).")
        with c2:
            e = heads.copy()
            e["label"] = e["head_en"]
            e["t1"] = [f"ECE before {a:.3f} → after {b:.3f}" for a, b in zip(e.ece_before, e.ece_after)]
            e["t2"] = [f"temperature T = {t:.2f} ({n})" for t, n in zip(e.temperature, e.temperature_note)]
            spec = charts.dumbbell(e, cat="label", a="ece_before", b="ece_after", a_label="Before temperature scaling",
                                   b_label="After", tips=["t1", "t2"], x_name="expected calibration error (lower is better)",
                                   x_fmt="{value}", x_min=0.0, x_max=0.10)
            st.markdown("**Calibration** · expected calibration error, before → after")
            ui.echart(spec, height=300, key="ec_quality_ece",
                      alt="Dumbbell chart of expected calibration error per question before and after temperature scaling.")
            ui.note("Temperature scaling corrects top-label confidence, not class priors: summed probabilities still overstate rare "
                    "classes 1.3–3.7×, which is why rare classes use thresholds or verified counts. Escalation kept T = 1.")


def _f1_ci(v, lo, hi) -> str:
    return "n/a" if not ui.is_num(v) else f"{ui.num(v, 3)} {ui.ci(lo, hi, 3)}"


def _sgn(v) -> str:
    """Signed 3-decimal number; an exact zero stays unsigned."""
    return "0.000" if ui.is_num(v) and v == 0 else ui.num(v, 3, True)


def _human() -> None:
    """A13: the human VERIFY round, aggregated in space_human_verification (scripts/export_space_data.py)."""
    hv = data.q(SQL_HUMAN).copy()
    heads = hv[hv.row_kind == "head"].copy()
    hl = hv[hv.row_kind == "headline_5_heads"].iloc[0]
    a6 = hv[hv.row_kind == "all_6_answers"].iloc[0]
    um = heads[heads.head_id == "unmet_need"].iloc[0]
    n, pop, n_sil = int(hl.n_checked), int(hl.n_population), int(hl.n_silver)
    n_blind = int(a6.blind_answers) // len(heads)
    differed = int(a6.blind_took_ai_answer + a6.blind_kept_own_answer + a6.blind_three_different)
    took = int(a6.blind_took_ai_answer)
    took_txt = ("both times" if took == differed == 2 else "every time" if took == differed
                else f"{took} of {differed} times")
    with ui.chart_card(
        "Human check: the model against human-verified labels",
        key="human",
        sql=SQL_HUMAN,
        marts=["space_human_verification"],
        n=f"n = {n} of the {pop} held-out test_human reviews, weighted to all {pop} · VERIFY mode, AI answers pre-filled",
        help="The author, a native Saudi Arabic speaker, read each review with the agentic system's answers on screen and "
             "kept or fixed each of the six answers. Weights by app stratum make the scores stand for all test_human reviews.",
    ):
        st.warning(
            f"**Human-verified, not blind gold.** The checker saw the agentic system's answers first and kept all six on "
            f"{n - int(a6.reviews_changed)} of {n} reviews ({int(a6.answers_changed)} of {int(a6.answers_checked):,} "
            f"answers changed). On {n_blind} reviews the checker had labelled blind beforehand, the AI answer differed "
            f"{differed} times, and the checker took the AI answer {took_txt}. Read the agreement as an upper bound. "
            "The model learned from the agentic system's labels, so these scores can flatter it where it shares that "
            "system's mistakes.",
            icon=":material/visibility:")
        c1, c2 = st.columns([1, 1.15], gap="medium")
        with c1:
            d = pd.concat([heads[heads.hv_macro_f1.notna()], hv[hv.row_kind.isin(["headline_5_heads", "mean_4_heads"])]])
            d["label"] = d["head_en"].replace({"Headline: mean of 5 heads": "Headline (5 questions)",
                                               "Mean of 4 heads (no sharia/fees)": "Mean of 4 (no Sharia/fees)"})
            d["t1"] = [f"human-verified {_f1_ci(v, a, b)} (n = {n}, weighted)"
                       for v, a, b in zip(d.hv_macro_f1, d.hv_f1_ci_lo, d.hv_f1_ci_hi)]
            d["t2"] = [f"test_silver {_f1_ci(v, a, b)} (n = {n_sil}, silver labels)"
                       for v, a, b in zip(d.silver_macro_f1, d.silver_f1_ci_lo, d.silver_f1_ci_hi)]
            d["t3"] = [f"difference {_sgn(x)} · label effect {_sgn(e)}" for x, e in zip(d.hv_minus_silver, d.label_effect)]
            spec = charts.dumbbell(d, cat="label", a="silver_macro_f1", b="hv_macro_f1",
                                   a_label=f"test_silver, silver labels (n = {n_sil})",
                                   b_label=f"Human-verified (n = {n}, 95% CI)", tips=["t1", "t2", "t3"],
                                   b_lo="hv_f1_ci_lo", b_hi="hv_f1_ci_hi", x_name="macro-F1 of the label model",
                                   x_fmt="{value}", x_min=0.0, x_max=1.0)
            st.markdown("**Macro-F1 by question** · silver-labelled test set → human-verified")
            ui.echart(spec, height=320, key="ec_human_f1",
                      alt="Dumbbell chart of the label model's macro-F1 per question on the silver-labelled test set and "
                          "against human-verified labels, with 95% intervals on the human-verified scores.")
        with c2:
            ag = pd.concat([heads, hv[hv.row_kind == "all_6_answers"]]).copy()
            ag["changed"] = [f"{int(c)} of {int(k):,}" for c, k in zip(ag.answers_changed, ag.answers_checked)]
            ag["kept"] = [f"{ui.pct(v, 1)} {ui.pct_ci(a, b, 1)}" for v, a, b in zip(ag.kept_share, ag.kept_ci_lo, ag.kept_ci_hi)]
            ag["kap"] = [ui.num(v, 3) for v in ag.kappa]
            ag["blind"] = ["–" if t + k + x == 0 else f"{int(t)} of {int(t + k + x)}" for t, k, x in
                           zip(ag.blind_took_ai_answer, ag.blind_kept_own_answer, ag.blind_three_different)]
            st.markdown("**How often the checker changed the AI answer**")
            ui.html_table(ag, [("head_en", "Question", ""), ("changed", "Answers changed", "num"),
                               ("kept", "Kept, weighted [95% CI]", "num"), ("kap", "κ", "num"),
                               ("blind", "Blind check", "num")])
            ui.note(f"Last row: all six answers together; its kept share counts reviews with every AI answer kept. "
                    "κ = Cohen's kappa between the AI answer and the checker's, weighted (n/a where the AI gave one "
                    f"answer to every review; CIs in the CSV). Blind check: on the {n_blind} reviews labelled blind "
                    "beforehand, how often the checker took the AI answer where it differed from the blind one.")
        tb = d.copy()
        tb["silver"] = [_f1_ci(v, a, b) for v, a, b in zip(tb.silver_macro_f1, tb.silver_f1_ci_lo, tb.silver_f1_ci_hi)]
        tb["human"] = [_f1_ci(v, a, b) for v, a, b in zip(tb.hv_macro_f1, tb.hv_f1_ci_lo, tb.hv_f1_ci_hi)]
        tb["diff"] = [_sgn(x) for x in tb.hv_minus_silver]
        tb["effect"] = [f"{_sgn(e)} [{_sgn(a)}, {_sgn(b)}]" for e, a, b in
                        zip(tb.label_effect, tb.label_effect_ci_lo, tb.label_effect_ci_hi)]
        st.markdown("**The same numbers with both intervals** · escalation has no score on either test set")
        ui.html_table(tb, [("label", "Question", ""), ("silver", f"test_silver, silver labels (n = {n_sil}) [95% CI]", "num"),
                           ("human", f"Human-verified, weighted (n = {n}) [95% CI]", "num"),
                           ("diff", "Difference", "num"), ("effect", "Label effect [95% CI]", "num")])
        ui.note(f"<b>Unmet need is the weak question here:</b> {_f1_ci(um.hv_macro_f1, um.hv_f1_ci_lo, um.hv_f1_ci_hi)} "
                f"against {ui.num(um.silver_macro_f1, 3)} on test_silver. The checker changed no unmet-need answer, so the "
                "drop comes from the different reviews, not from human corrections, and the two intervals overlap. The "
                "unmet-needs chart in the Churn radar tab carries this caveat.")
        ui.note(f"<b>Escalation stays unmeasured on human labels:</b> none of the {n} checked reviews mentions SAMA or "
                "another outside authority. Its only quality number is the 5-fold CV F1 on silver labels from the "
                "agentic system.")
        ui.note(f"<b>Label effect</b> = the model scored against the human labels minus the model scored against the "
                f"agentic system's prefill on the same reviews. For the headline it is {_sgn(hl.label_effect)}: the human "
                f"fixes barely moved the score, so the gap to test_silver comes from the different review sample. "
                f"Unweighted, the headline is {ui.num(hl.hv_macro_f1_unweighted, 3)} "
                f"{ui.ci(hl.hv_unweighted_ci_lo, hl.hv_unweighted_ci_hi, 3)}. Full report: "
                "<code>reports/human-verification.md</code> in the project repo.")


def _val_ci(v, lo, hi, d: int = 3, signed: bool = False) -> str:
    return f'{ui.num(v, d, signed)}<br/><small style="color:#5C6762">{ui.ci(lo, hi, d) if not signed else _signed_ci(lo, hi, d)}</small>'


def _signed_ci(lo, hi, d: int = 3) -> str:
    return f"[{ui.num(lo, d, True)}, {ui.num(hi, d, True)}]"


def _reliability() -> None:
    ece = data.q(SQL_RELIABILITY_ECE)
    heads = ece.drop_duplicates("head_id")
    ids, labels = heads.head_id.tolist(), dict(zip(heads.head_id, heads.head_en))
    hid = st.session_state.get("rel_head", "friction")
    if hid not in ids:
        hid = ids[0]
    sql = SQL_RELIABILITY_BINS.format(head=data.lit(hid, ids))
    b = data.q(sql).copy()
    n_test, n_bins = int(b.n_test.iloc[0]), int(len(b) // 2)
    per_bin = sorted(set(b.n_in_bin.astype(int)))
    per_bin_txt = f"{per_bin[0]}" if len(per_bin) == 1 else f"{per_bin[0]}–{per_bin[-1]}"
    t_after = float(b[b.calibration == "after"].temperature.iloc[0])
    with ui.chart_card(
        "Reliability diagram: is the model's confidence honest?",
        key="reliability",
        sql=SQL_RELIABILITY_ECE + ";\n\n" + sql,
        marts=["space_model_reliability"],
        n=f"n = {n_test} test reviews with silver reference labels · {n_bins} equal-mass bins of {per_bin_txt} · "
          "before and after temperature scaling",
        help="Top-label reliability on test_silver. In each bin the model's mean confidence is set against the share it got "
             "right. Equal-mass bins: every dot is the same number of reviews.",
    ):
        c1, c2 = st.columns([1.05, 1], gap="medium")
        with c1:
            st.selectbox("Question", ids, index=ids.index(hid), format_func=lambda i: labels[i], key="rel_head",
                         label_visibility="collapsed")
            b["t1"] = [f"bin {i} of {n_bins} · {m} reviews · confidence {ui.num(a, 2)}–{ui.num(z, 2)}"
                       for i, m, a, z in zip(b.bin, b.n_in_bin, b.conf_min, b.conf_max)]
            b["t2"] = [f"mean confidence {ui.num(c, 3)} · accuracy {ui.num(a, 2)} {ui.ci(lo, hi, 2)} ({k} of {m} right)"
                       for c, a, lo, hi, k, m in zip(b.mean_confidence, b.accuracy, b.accuracy_ci_lo, b.accuracy_ci_hi,
                                                     b.n_correct, b.n_in_bin)]
            b["t3"] = [f"gap {ui.num(g, 3, signed=True)}" + (" (overconfident)" if g < 0 else " (underconfident)" if g > 0 else "")
                       for g in b.gap]
            spec = charts.reliability(
                b, group="calibration",
                groups=[("before", "Before scaling (T = 1)", T.CONTEXT), ("after", f"After scaling (T = {t_after:.2f})", T.TEAL)],
                x="mean_confidence", y="accuracy", lo="accuracy_ci_lo", hi="accuracy_ci_hi", tips=["t1", "t2", "t3"],
                title_col="calibration_label", x_name="model confidence (mean top-label probability in the bin)",
                y_name="accuracy (share right)")
            ui.echart(spec, height=400, key=f"ec_reliability_{hid}",
                      alt=f"Reliability diagram for {labels[hid]}: accuracy against model confidence in {n_bins} equal-mass "
                          "bins, before and after temperature scaling, with a diagonal for perfect calibration.")
        rows, unclear = [], []
        for _, g in ece.groupby("head_order", sort=True):
            bf, af = g[g.calibration == "before"].iloc[0], g[g.calibration == "after"].iloc[0]
            rows.append(
                f'<tr><td><b>{ui.esc(bf.head_en)}</b><br/><small style="color:#5C6762">T = {af.temperature:.2f} · '
                f'{ui.esc(af.temperature_note)}</small></td>'
                f'<td class="num">{_val_ci(bf.ece_equal_width, bf.ece_equal_width_ci_lo, bf.ece_equal_width_ci_hi)}</td>'
                f'<td class="num">{_val_ci(af.ece_equal_width, af.ece_equal_width_ci_lo, af.ece_equal_width_ci_hi)}</td>'
                f'<td class="num">{_val_ci(af.ece_change_equal_width, af.ece_change_equal_width_ci_lo, af.ece_change_equal_width_ci_hi, signed=True)}</td>'
                f'<td class="num">{_val_ci(bf.ece_equal_mass, bf.ece_equal_mass_ci_lo, bf.ece_equal_mass_ci_hi)}</td>'
                f'<td class="num">{_val_ci(af.ece_equal_mass, af.ece_equal_mass_ci_lo, af.ece_equal_mass_ci_hi)}</td>'
                f'<td class="num">{_val_ci(af.ece_change_equal_mass, af.ece_change_equal_mass_ci_lo, af.ece_change_equal_mass_ci_hi, signed=True)}</td></tr>')
            fitted = af.temperature_note == "fitted on val" and abs(af.temperature - 1) >= 0.05
            if fitted and all(lo <= 0 <= hi for lo, hi in ((af.ece_change_equal_width_ci_lo, af.ece_change_equal_width_ci_hi),
                                                          (af.ece_change_equal_mass_ci_lo, af.ece_change_equal_mass_ci_hi))):
                unclear.append(bf.head_en.lower())
        hw = ((b.accuracy_ci_hi - b.accuracy_ci_lo) / 2)
        n_boot = int(ece.n_boot.iloc[0])
        with c2:
            ui.note(f"<b>How to read:</b> each dot is one bin of {per_bin_txt} test reviews with similar confidence. On the "
                    "dashed diagonal, confidence equals accuracy; dots below it mean the model was overconfident. Whiskers: "
                    "Wilson 95% interval of the bin's accuracy.")
            ui.note(f"<b>Noisy at n = {n_test}.</b> With {per_bin_txt} reviews per bin, a bin's accuracy is uncertain by "
                    f"about ±{hw.min():.2f} to ±{hw.max():.2f} here, so read the overall pattern, not single dots. ECE also moves "
                    "with the binning (two binnings in the table below) and is biased upward at this sample size.")
            sel_note = ece[ece.head_id == hid].note.iloc[0]
            if sel_note:
                ui.note(f"<b>{ui.esc(labels[hid])}:</b> {ui.esc(sel_note)}.")
            ui.note("Reference labels are the silver labels of test_silver, written by the agentic system; the human check "
                    "above did not re-measure calibration. Calibration by dialect is not measured (see the limits below).")
        st.markdown("**Expected calibration error by question** · before → after temperature scaling, with bootstrap 95% CIs")
        st.html('<div class="fp-hs"><table class="fp-table"><thead>'
                '<tr><th rowspan="2">Question · temperature T</th>'
                '<th colspan="3" style="text-align:center">15 equal-width bins (the ECE shown above)</th>'
                f'<th colspan="3" style="text-align:center">{n_bins} equal-mass bins (this chart)</th></tr>'
                '<tr><th class="num">Before</th><th class="num">After</th><th class="num">Change</th>'
                '<th class="num">Before</th><th class="num">After</th><th class="num">Change</th></tr></thead><tbody>'
                + "".join(rows) + "</tbody></table></div>")
        gain = (f" For {_join(unclear)}, whose temperature was fitted on validation data, the 95% CI of the change includes 0 "
                f"under both binnings: the gain from scaling is not clear at n = {n_test}, even where the top bins move onto the "
                "diagonal." if unclear else "")
        ui.note(f"Change = after − before on the same {n_boot:,} bootstrap resamples (paired).{gain} An ECE point estimate can "
                "sit below its own CI because the bootstrap inherits the upward bias.")


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


EVENT_TYPE = {"issue": "issued", "amendment": "amended", "effective_est": "in force (est.)"}


def _changepoints() -> None:
    cp = data.q(SQL_CHANGEPOINTS).copy()
    n_cp = cp["changepoint_id"].nunique()
    groups = []
    for _, g in cp.groupby("changepoint_id", sort=False):
        f = g.iloc[0]
        series = {"national_monthly": "National monthly", "national_weekly": "National weekly"}.get(f.series_id, f.series_id)
        size = f"{f.cp_magnitude_pct:+.1f}%" if ui.is_num(f.cp_magnitude_pct) else ""
        relevant = f.match_status == "relevant_cooccurrence"
        status = ('<span class="fp-pill warn">relevant law in window</span>' if relevant
                  else '<span class="fp-pill">only low-relevance laws</span>')
        head = (f'<tr><td colspan="5" style="padding-top:.75rem;border-bottom:1px solid #DCE1DA">'
                f'<b>{ui.esc(series)} · {pd.Timestamp(f.cp_period_start):%Y-%m-%d}</b> · {ui.esc(str(f.cp_kind).replace("_", " "))} '
                f'{ui.esc(size)} · <span class="fp-mono">window {pd.Timestamp(f.window_start):%Y-%m-%d} → '
                f'{pd.Timestamp(f.window_end):%Y-%m-%d}</span> · {status}</td></tr>')
        body = []
        for r in g.itertuples():
            muted = ' class="muted"' if r.relevance_tier in ("none", "low") else ""
            level, tool = (r.mcp_check_level or ""), (r.mcp_tool or "")
            check = CHECK_LABEL.get((level, tool), (level.replace("_", " ") + (f" ({tool})" if tool else "")).strip())
            body.append(f'<tr{muted}><td class="ar" dir="rtl" lang="ar">{ui.esc(ui.ltr_dates(r.citation))}</td>'
                        f'<td>{ui.esc(EVENT_TYPE.get(r.event_type, r.event_type))}</td><td>{ui.esc(r.relevance_tier)}</td>'
                        f'<td>{ui.esc(check)}</td><td class="link">{ui.link(r.source_url, "laws.boe.gov.sa ↗")}</td></tr>')
        groups.append(head + "".join(body))
    with ui.chart_card(
        "Changepoints and laws in the same window",
        key="changepoints",
        sql=SQL_CHANGEPOINTS,
        marts=["mart_changepoint_law_attribution"],
        n=(f"{n_cp} changepoints · {len(cp)} law-event matches ({cp.loc[cp.candidate_rank > 0, 'citation'].nunique()} "
           "distinct events; a few fall in two windows) dated inside their windows"),
        help="Temporal co-occurrence only: a law event dated inside the window is not evidence that it caused the changepoint.",
    ):
        st.warning("**Co-occurrence, not attribution.** Changepoint dates come from a descriptive scan of full-sample residuals "
                   "(holdout included) and are unattributed. A law listed here only falls inside the window. Each citation gives "
                   "the law, its instrument or article and the date, taken from the Bureau of Experts texts and checked with the "
                   "Saudi Laws MCP where marked; no law text is shown.", icon=":material/info:")
        st.html('<div class="fp-scroll" style="max-height:520px"><table class="fp-table"><thead><tr>'
                '<th class="ar" dir="rtl">Law event (law, instrument or article, date)</th><th>Event</th><th>Relevance</th>'
                '<th>How it was checked</th><th>Source</th></tr></thead><tbody>' + "".join(groups) + "</tbody></table></div>")
        ui.note("Greyed rows: low or no topical relevance to card spending. ‘in force (est.)’ dates are estimated from the "
                "law's own entry-into-force clause; where it counts from publication, publication is assumed 0–30 days after "
                "the instrument. Source links open the law's official page (laws.boe.gov.sa).")


def _limits() -> None:
    hv = data.q(SQL_HUMAN)
    um = hv[hv.head_id == "unmet_need"].iloc[0]
    n = int(um.n_checked)
    with st.card("Limits, privacy and PDPL", icon=":material/policy:", caption="Read these before quoting any number",
                 key="card_limits"):
        st.markdown(
            "- **Aggregates only.** This Space holds counts, shares, model metrics and citation strings. It has no review text, "
            "no user names, no review IDs and no law text. Review processing stayed local, with personal data minimised in line "
            "with the Personal Data Protection Law (PDPL).\n"
            "- **One agentic system labels and checks.** The training labels are silver labels from an agentic system, and "
            "the same system checked the escalation and migration candidates, so its blind spots can repeat in both "
            f"places. The human check covered {n} "
            "held-out reviews with the AI answers on screen, so its agreement is an upper bound (anchoring), and it did "
            "not cover the escalation and migration readings.\n"
            "- **Weak or unmeasured questions.** Unmet need is the weakest question against human-verified labels "
            f"(macro-F1 {ui.num(um.hv_macro_f1, 3)}, against {ui.num(um.silver_macro_f1, 3)} on silver labels), so read "
            "the per-app needs as a rough ranking. Escalation has no human-verified score: none of the "
            f"{n} checked reviews mentions SAMA or another outside authority.\n"
            "- **Play-only common window.** Cross-app comparisons use Google Play, Arabic reviews from Mar 2025 to Nov 2026 "
            "(62,559 reviews). App Store reviews and earlier years are outside these comparisons.\n"
            "- **No SAMA circulars.** The law corpus holds statutes, not SAMA circulars or rulebooks, so the legal context is partial. "
            "Law references are context, not a compliance finding, and nothing here is legal advice.\n"
            "- **Indexes, not prevalence.** Rare classes (quit, escalation, migration) are thresholded or verified counts and are "
            "lower bounds. Reviews are self-selected and do not represent all customers.\n"
            "- **Forecast caveats.** The 2026 holdout was looked at three times (lightly used, not pristine). " +
            "The monthly calendar gain is not confirmed on it. 95% forecast bands exist only for the selected models; "
            "pooled they hold close to 95% of actual values, but per series they are uneven (too narrow for some sectors "
            "and cities, wide for the national series). Cash shares use ATM withdrawals as a proxy.\n"
            "- **Not measured: dialect slices.** Calibration and errors are not broken down by dialect (Najdi, Hijazi, MSA, "
            "Arabizi), because the project has no dialect tagger; the reliability diagram pools all test reviews. There is "
            "no sarcasm error analysis either.\n"
            "- **Not done: SAMA Care cross-check.** Review spikes are not checked against SAMA Care or other official "
            "complaint statistics, which would need published complaint aggregates. Escalation counts here are "
            "reviews verified by the agentic system, not official complaint data."
        )


def _inventory() -> None:
    man = data.manifest()
    rows = []
    for name, m in sorted(man["tables"].items()):
        rows.append({"table": name, "kind": m["kind"], "rows": f"{m['rows']:,}", "cols": len(m["columns"]),
                     "kb": f"{m['bytes'] / 1024:.0f}", "dropped": ", ".join(m.get("dropped_columns", {}).keys())})
    inv = pd.DataFrame(rows)
    pc = man.get("privacy_checks", {})
    with st.expander(f"Data inventory: {len(rows)} tables, {man['total_parquet_bytes'] / 1e6:.1f} MB of Parquet"):
        ui.html_table(inv, [("table", "Table", "mono"), ("kind", "Kind", ""), ("rows", "Rows", "num"), ("cols", "Columns", "num"),
                            ("kb", "KB", "num"), ("dropped", "Columns removed for the Space", "mono")], scroll=True)
        ui.note(f"Export checks at build time: {pc.get('reviews_scanned', 0):,} reviews scanned, "
                f"{pc.get('reviews_sharing_a_6word_run_with_export_excluding_law_titles', 'n/a')} share a 6-word run with any exported text; "
                f"{pc.get('law_articles_scanned', 0):,} law articles scanned, "
                f"{pc.get('law_texts_sharing_a_7word_run_with_export_excluding_titles', 'n/a')} share a 7-word run outside titles; "
                f"{pc.get('review_ids_found_in_export', 'n/a')} review IDs found.")
