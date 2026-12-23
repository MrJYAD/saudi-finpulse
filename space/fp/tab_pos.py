"""Tab 2: POS engine (SAMA point-of-sale spending: forecasts, calendar effects, cashless scenarios)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import charts, data, ui
from . import tokens as T

NOT_CONFIRMED = ("The monthly calendar gain is NOT confirmed on the 2026 holdout: the no-calendar model scored "
                 "MASE 0.320 against 0.365 for the selected calendar model.")

SQL_HEADLINES = """SELECT headline_id, statement, value, ci_lo, ci_hi, p_value, n, n_unit, rule
FROM mart_pos_headlines
ORDER BY headline_id"""

SQL_HOLDOUT = """SELECT target_id, evaluation, subset, model_role, model_label, mase, mase_snaive, n,
       vs_snaive_mae_change_pct, vs_snaive_ci_lo, vs_snaive_ci_hi, vs_snaive_dm_p,
       vs_twin_mae_change_pct, vs_twin_dm_p
FROM mart_pos_scorecard
WHERE target_id IN ('national_weekly', 'national_monthly')
  AND evaluation = 'holdout_rolling_frozen' AND subset = 'all'
  AND model_role IN ('best', 'no_calendar_twin', 'seasonal_naive')
ORDER BY target_id, model_role"""

SQL_TARGETS = """SELECT DISTINCT target_id, target_label, dimension_type, freq
FROM mart_pos_fan_chart
ORDER BY dimension_type, target_label"""

SQL_SCORE = """SELECT target_id, target_label, dimension_type, evaluation, model_role, model_label, mase, n, n_targets,
       beats_snaive, vs_snaive_mae_change_pct, vs_snaive_ci_lo, vs_snaive_ci_hi, vs_snaive_dm_p,
       smape, mape, rmse_sar_mn, cover80, cover95
FROM mart_pos_scorecard
WHERE subset = 'all' AND model_role IN ('best', 'seasonal_naive')
ORDER BY evaluation, target_id, model_role"""

SQL_ACCURACY = """SELECT target_id, target_label, dimension_type, freq, evaluation, model_label, band95_method, n, n_targets,
       mase, smape, mape, mae_sar_mn, rmse_sar_mn, cover80, cover95, width80_pct, width95_pct
FROM mart_pos_scorecard
WHERE subset = 'all' AND model_role = 'best'
ORDER BY evaluation, dimension_type, target_label"""

NOMINAL = {"cover80": 0.80, "cover95": 0.95}
LOW_BY = 0.10  # coverage this far below nominal is flagged as low

SQL_REGIME = """SELECT target_id, target_label, evaluation, model_label, n_re, n_targets_re, mase_re, n_normal, mase_normal,
       mase_ratio_re_vs_normal, re_gain_vs_twin_mae_change_pct, re_gain_vs_twin_ci_lo, re_gain_vs_twin_ci_hi,
       re_gain_vs_twin_dm_p
FROM mart_pos_regime_errors
WHERE model_role = 'best'
ORDER BY evaluation, target_id"""

SQL_ABLATION = """SELECT freq, learner, fold_design, covid, ablation, ablation_label, level_order, subset, n, n_targets,
       mae_reduction_vs_A0_pct, mae_reduction_vs_A0_ci_lo, mae_reduction_vs_A0_ci_hi, dm_p_vs_A0,
       seasons_improved_vs_A0, n_seasons, holdout_n, holdout_mase, is_headline, headline_id
FROM mart_pos_calendar_ablation
WHERE ((freq = 'W' AND learner = 'ridge' AND fold_design = 'dense_4w')
    OR (freq = 'M' AND learner = 'sarimax' AND covid = 'mask'))
  AND ablation <> 'A0_none'
ORDER BY freq DESC, subset, level_order"""

SQL_CASHLESS_SUMMARY = """SELECT basis, basis_label, scenario, scenario_label, share_now, share_now_month,
       share_2030, share_2030_lo, share_2030_hi, n_fit_months
FROM mart_pos_cashless_summary
ORDER BY basis, scenario"""

SUBSETS = {"ramadan_eid": "Ramadan / Eid periods", "normal": "Normal periods", "all": "All periods"}


def render() -> None:
    ui.section(
        "POS engine",
        "محرك نقاط البيع",
        "Card spending at Saudi points of sale (SAMA weekly and monthly data), forecast with Gregorian and Hijri calendar terms. "
        "Every model is scored against seasonal naive (repeat last year), on rolling backtests and on a 2026 holdout that is "
        "<b>lightly used, not pristine</b>.",
    )
    _tiles()
    _fan()
    c1, c2 = st.columns([1, 1], gap="medium")
    with c1:
        _scorecard()
    with c2:
        _ablation()
    _accuracy()
    _regime_table()
    _elasticity()
    _cashless()


def _tiles() -> None:
    hl = data.q(SQL_HEADLINES).set_index("headline_id")
    ho = data.q(SQL_HOLDOUT)
    cs = data.q(SQL_CASHLESS_SUMMARY)

    def pick(tid, role):
        return ho[(ho.target_id == tid) & (ho.model_role == role)].iloc[0]

    wb, mb, mt = pick("national_weekly", "best"), pick("national_monthly", "best"), pick("national_monthly", "no_calendar_twin")
    h1 = hl.loc[[i for i in hl.index if i.startswith("H1")][0]]
    h2 = hl.loc[[i for i in hl.index if i.startswith("H2")][0]]
    h6 = hl.loc[[i for i in hl.index if i.startswith("H6")][0]]
    vp = cs[cs.basis == "value_pos"].set_index("scenario")
    with ui.chart_card(
        "Headline findings",
        key="pos_tiles",
        sql=SQL_HEADLINES + ";\n\n" + SQL_HOLDOUT + ";\n\n" + SQL_CASHLESS_SUMMARY,
        marts=["mart_pos_headlines", "mart_pos_scorecard", "mart_pos_cashless_summary"],
        n="SAMA POS value · weekly 2020-08 to 2026-12 (333 weeks) · monthly 2016-01 to 2026-11 (131 months)",
        help="Only headlines that passed an independent audit, each with its definition. The monthly holdout figure is shown only with its caveat.",
    ):
        ui.tiles([
            {"k": "Weekly forecast · 2026 holdout", "accent": T.TEAL,
             "v": f"MASE {wb.mase:.2f} <small>vs {wb.mase_snaive:.2f} seasonal naive</small>",
             "d": f"{abs(wb.vs_snaive_mae_change_pct):.0f}% lower MAE (p = {wb.vs_snaive_dm_p:.3f}); "
                  f"{abs(wb.vs_twin_mae_change_pct):.0f}% lower than the same model without calendar terms (p = {wb.vs_twin_dm_p:.3f}).",
             "n": f"n = {ui.n_int(wb.n)} holdout weeks · MASE 1 = as bad as repeating last year"},
            {"k": "Ramadan & Eid weeks", "accent": T.CAL_COLORS["ramadan"],
             "v": f"{h1.value:.0f}% <small>lower error [{h1.ci_lo:.0f}, {h1.ci_hi:.0f}]</small>",
             "d": f"Hijri calendar terms cut weekly forecast error (MAE) in Ramadan/Eid weeks (p = {h1.p_value:.3f}, 3 of 3 seasons).",
             "n": f"n = {ui.n_int(h1.n)} distinct weeks · backtest 2023–25"},
            {"k": "Normal weeks · payday terms", "accent": T.CAL_COLORS["salary_week"],
             "v": f"{h2.value:.0f}% <small>lower error [{h2.ci_lo:.0f}, {h2.ci_hi:.0f}]</small>",
             "d": f"Payday and back-to-school terms cut weekly forecast error in ordinary weeks (p = {h2.p_value:.4f}).",
             "n": f"n = {ui.n_int(h2.n)} distinct weeks · backtest"},
            {"k": "Monthly forecast · 2026 holdout", "accent": T.STATUS_AMBER,
             "v": f"MASE {mb.mase:.3f} <small>vs {mb.mase_snaive:.3f} seasonal naive</small>",
             "d": f"{abs(mb.vs_snaive_mae_change_pct):.0f}% lower MAE (p = {mb.vs_snaive_dm_p:.3f}). <b>But the calendar gain is not confirmed "
                  f"on the holdout:</b> no-calendar MASE {mt.mase:.3f} vs {mb.mase:.3f}.",
             "n": f"n = {ui.n_int(mb.n)} holdout months"},
            {"k": "Next month · national", "accent": T.TEAL,
             "v": f"{h6.value / 1000:.1f} bn <small>SAR ({h6.ci_lo / 1000:.1f}–{h6.ci_hi / 1000:.1f})</small>",
             "d": "Dec 2026 median forecast with its 80% interval; May 2027 is 65.9 bn (62.0–69.9).",
             "n": f"refit on {ui.n_int(h6.n)} monthly observations"},
            {"k": "Card share of card + cash", "accent": T.CAL_COLORS["post_salary_week"],
             "v": f"{ui.pct(vp.loc['trend'].share_now, 0)} <small>→ {ui.pct(vp.loc['slowdown'].share_2030, 0)} / "
                  f"{ui.pct(vp.loc['trend'].share_2030, 0)} / {ui.pct(vp.loc['acceleration'].share_2030, 0)} by 2030</small>",
             "d": "Scenarios (slowdown / trend / acceleration), not forecasts. ATM withdrawals stand in for cash.",
             "n": f"trend fitted on {ui.n_int(vp.loc['trend'].n_fit_months)} monthly points"},
        ], cols=3)
        st.warning(NOT_CONFIRMED + " Show the monthly holdout score only with this sentence.", icon=":material/warning:")
        with st.expander("The headline statements as written in the mart (H1–H7)"):
            for r in data.q(SQL_HEADLINES).itertuples():
                st.markdown(f"**{r.headline_id.split('_')[0]}** · {r.statement}" + (f" _Rule: {r.rule}._" if r.rule else ""))


def _fan() -> None:
    tg = data.q(SQL_TARGETS)
    labels = dict(zip(tg.target_id, tg.target_label))
    ids = tg.target_id.tolist()
    first = ["national_weekly", "national_monthly"]
    ids = first + [i for i in ids if i not in first]
    tid = st.session_state.get("fan_target", "national_weekly")
    if tid not in ids:
        tid = "national_weekly"
    sql = (
        "SELECT period_start, row_type, y_actual, p025, p10, p50, p90, p975, model_label, backtest_n, backtest_mase,\n"
        "       backtest_cover80, holdout_n, holdout_mase, holdout_cover80, is_ramadan_eid, is_preliminary,\n"
        "       calendar_projected, series_note\n"
        "FROM mart_pos_fan_chart\n"
        f"WHERE target_id = {data.lit(tid, ids)}\n"
        "ORDER BY period_start"
    )
    cov_sql = (
        "SELECT evaluation, n, cover80, cover95, width95_pct, band95_method\n"
        "FROM mart_pos_scorecard\n"
        f"WHERE target_id = {data.lit(tid, ids)} AND model_role = 'best' AND subset = 'all'\n"
        "ORDER BY evaluation"
    )
    df = data.q(sql)
    cov = data.q(cov_sql).set_index("evaluation")
    meta = df.iloc[-1]
    weekly = tid == "national_weekly"
    n_act = int((df.row_type == "actual").sum())
    n_fc = int((df.row_type == "forecast").sum())
    with ui.chart_card(
        "Forecast fan chart",
        key="fan",
        sql=cov_sql + ";\n\n" + sql,
        marts=["mart_pos_fan_chart", "mart_pos_scorecard"],
        n=f"n = {n_act} observed {'weeks' if weekly else 'months'} + {n_fc} forecast · backtest n = {ui.n_int(meta.backtest_n)}",
        help="Actual POS value with the selected model's median forecast and 80% / 95% intervals. Shaded: periods with Ramadan or Eid days.",
    ):
        st.selectbox("Series", ids, index=ids.index(tid), format_func=lambda i: labels.get(i, i), key="fan_target",
                     label_visibility="collapsed")
        view = df.copy()
        if weekly:
            view = view[view.period_start >= pd.Timestamp("2023-01-01")]
        xs = view.period_start.dt.strftime("%Y-%m-%d").tolist()
        step = pd.Timedelta(days=7) if weekly else pd.DateOffset(months=1)
        ends = (view.period_start + step).dt.strftime("%Y-%m-%d").tolist()
        spans = charts.runs(view.is_ramadan_eid.fillna(False).astype(bool).tolist(), xs, ends)
        areas = charts.band_areas(spans, T.CAL_COLORS["ramadan"], 0.10)
        spec = charts.fan(view, x="period_start", mark_areas=areas,
                          area_legend=charts.legend("Ramadan or Eid in the " + ("week" if weekly else "month"),
                                                    charts.rgba(T.CAL_COLORS["ramadan"], 0.22), "band"))
        ui.echart(spec, height=400, key="ec_fan",
                  alt="Fan chart of observed POS spending and the forecast median with 80% and 95% intervals.")
        def c95(ev: str) -> str:
            return f", 95% band {ui.pct(cov.loc[ev, 'cover95'], 0)}" if ev in cov.index and ui.is_num(cov.loc[ev, "cover95"]) else ""

        hold = (f"holdout MASE {meta.holdout_mase:.3f} (n = {ui.n_int(meta.holdout_n)}; coverage of the 80% band "
                f"{ui.pct(meta.holdout_cover80, 0)}{c95('holdout_rolling_frozen')})"
                if ui.is_num(meta.holdout_mase) else "no holdout score")
        ui.note(f"Model: <b>{ui.esc(meta.model_label)}</b> · backtest MASE {meta.backtest_mase:.3f} "
                f"(n = {ui.n_int(meta.backtest_n)}; coverage of the 80% band {ui.pct(meta.backtest_cover80, 0)}"
                f"{c95('backtest_quarterly')}) · {hold}. "
                "MASE = forecast error relative to repeating last year (below 1 beats seasonal naive). "
                "The last three holdout weeks are preliminary; 2027 calendar inputs are projections."
                + (" The pick is a toss-up: SARIMAX wins instead under another sector splice ratio." if "Construction" in labels[tid] or "Recreation" in labels[tid] else "")
                + (" " + NOT_CONFIRMED if tid == "national_monthly" else ""))


def _scorecard() -> None:
    sc = data.q(SQL_SCORE)
    ev = st.session_state.get("score_eval") or "Backtest"
    evaluation = "holdout_rolling_frozen" if ev == "2026 holdout" else "backtest_quarterly"
    d = sc[sc.evaluation == evaluation]
    best = d[d.model_role == "best"].set_index("target_id")
    naive = d[d.model_role == "seasonal_naive"].set_index("target_id")
    rows = best[["target_label", "dimension_type", "model_label", "mase", "n", "vs_snaive_mae_change_pct", "vs_snaive_dm_p"]].copy()
    rows["mase_snaive"] = naive["mase"].reindex(rows.index)
    rows = rows.dropna(subset=["mase", "mase_snaive"]).reset_index()
    toss = rows.target_label.str.contains("Construction|Recreation", regex=True)
    rows["label"] = rows["target_label"] + toss.map({True: " (toss-up)", False: ""})
    rows = rows.sort_values(["dimension_type", "mase"]).reset_index(drop=True)
    rows["t1"] = "selected: " + rows["model_label"] + " · MASE " + rows["mase"].map(lambda v: f"{v:.3f}")
    rows["t2"] = "seasonal naive MASE " + rows["mase_snaive"].map(lambda v: f"{v:.3f}")
    rows["t3"] = [f"MAE vs seasonal naive {c:+.0f}% (p = {p:.3f})" if ui.is_num(c) and ui.is_num(p) else "selected model is seasonal naive"
                  for c, p in zip(rows.vs_snaive_mae_change_pct, rows.vs_snaive_dm_p)]
    rows["t4"] = "n = " + rows["n"].map(ui.n_int) + " forecasts"
    extra = best[["smape", "mape", "rmse_sar_mn", "cover80", "cover95"]].reindex(rows.target_id).reset_index(drop=True)
    rows["t5"] = [f"selected: sMAPE {s:.1f}% · MAPE {m:.1f}% · RMSE {ui.n_int(r)} SAR mn"
                  for s, m, r in zip(extra.smape, extra.mape, extra.rmse_sar_mn)]
    rows["t6"] = [f"band coverage: 80% band {ui.pct(c8, 0)} · 95% band {ui.pct(c9, 0)}" for c8, c9 in zip(extra.cover80, extra.cover95)]
    spec = charts.dumbbell(rows, cat="label", a="mase_snaive", b="mase", a_label="Seasonal naive", b_label="Selected model",
                           tips=["t1", "t2", "t3", "t4", "t5", "t6"], x_name="MASE (lower is better; 1 = as bad as repeating last year)",
                           x_fmt="{value}", ref=1.0, ref_label="1.0")
    with ui.chart_card(
        "Scorecard vs seasonal naive",
        key="pos_score",
        sql=SQL_SCORE,
        marts=["mart_pos_scorecard"],
        n=f"22 series · n = {ui.n_int(rows.n.sum())} scored forecasts ({ev.lower()})",
        help="Backtest = rolling origins with quarterly refits (model selection). Holdout = Dec 2025 to Nov/Dec 2026 with parameters frozen.",
    ):
        st.segmented_control("Evaluation", ["Backtest", "2026 holdout"], default="Backtest", key="score_eval",
                             label_visibility="collapsed")
        ui.echart(spec, height=70 + 22 * len(rows), key=f"ec_pos_score_{evaluation}",
                  alt="Dumbbell chart of each series' MASE for the selected model against seasonal naive.")
        ui.note("Construction and Recreation & Culture picks are a toss-up (seasonal naive vs SARIMAX flips under another splice ratio). "
                "The holdout has been looked at three times: lightly used, not pristine.")


def _ablation() -> None:
    ab = data.q(SQL_ABLATION)
    sub_label = st.session_state.get("abl_subset") or SUBSETS["ramadan_eid"]
    subset = {v: k for k, v in SUBSETS.items()}.get(sub_label or SUBSETS["ramadan_eid"], "ramadan_eid")
    d = ab[ab.subset == subset].copy()
    d["design"] = d["freq"].map({"W": "Weekly (Ridge, dense backtest)", "M": "Monthly (SARIMAX, backtest only)"})
    d["label"] = d["freq"].map({"W": "W ", "M": "M "}) + d["ablation_label"]
    d["sig"] = d["freq"]
    d["t1"] = [f"{v:+.1f}% MAE [{a:.1f}, {b:.1f}] · p = {p:.3f}" if ui.is_num(v) else "n/a"
               for v, a, b, p in zip(d.mae_reduction_vs_A0_pct, d.mae_reduction_vs_A0_ci_lo, d.mae_reduction_vs_A0_ci_hi, d.dm_p_vs_A0)]
    d["t2"] = [f"seasons improved {int(s)} of {int(n)}" if ui.is_num(s) and ui.is_num(n) else "" for s, n in zip(d.seasons_improved_vs_A0, d.n_seasons)]
    d["t3"] = d["design"] + " · n = " + d["n"].map(ui.n_int) + " forecasts"
    d["t4"] = ["NOT confirmed on the 2026 holdout (no-calendar MASE 0.320 vs 0.365)" if f == "M" else
               (f"holdout MASE {m:.3f} (n = {int(n)})" if ui.is_num(m) else "") for f, m, n in zip(d.freq, d.holdout_mase, d.holdout_n)]
    spec = charts.dot_ci(d, cat="label", val="mae_reduction_vs_A0_pct", lo="mae_reduction_vs_A0_ci_lo", hi="mae_reduction_vs_A0_ci_hi",
                         tips=["t1", "t2", "t3", "t4"], group="sig",
                         groups=[("W", "Weekly (Ridge, dense backtest)", T.TEAL), ("M", "Monthly (SARIMAX, backtest; not confirmed on holdout)", T.CONTEXT)],
                         ref=0.0, ref_label="no calendar", x_name="% lower MAE than the same model without calendar terms", x_fmt="{value}%")
    with ui.chart_card(
        "Calendar ablation",
        key="ablation",
        sql=SQL_ABLATION,
        marts=["mart_pos_calendar_ablation"],
        n=f"n = {ui.n_int(d[d.freq == 'W'].n.max())} weekly and {ui.n_int(d[d.freq == 'M'].n.max())} monthly backtest forecasts ({sub_label})",
        help="Nested calendar levels, each adding to the previous: +Gregorian, +Hijri/Ramadan, +payday/back-to-school, +school holidays, +official Eid windows. Positive = calendar terms help.",
    ):
        st.segmented_control("Periods", list(SUBSETS.values()), default=SUBSETS["ramadan_eid"], key="abl_subset",
                             label_visibility="collapsed")
        ui.echart(spec, height=420, key=f"ec_ablation_{subset}",
                  alt="Dot plot of the forecast error reduction from each added calendar level, weekly and monthly.")
        st.warning(NOT_CONFIRMED, icon=":material/warning:")
        ui.note("The +school-holidays step is small: −3.5% MAE (p = 0.29) in the primary quarterly design; the dense design shows −7% (p ≈ 0.08).")


def _cover_cell(v, nominal: float) -> str:
    """Coverage as a percent; flagged (amber pill, with the word 'low') when it is more than LOW_BY under nominal."""
    if not ui.is_num(v):
        return "n/a"
    txt = ui.pct(v, 0)
    if v < nominal - LOW_BY - 1e-12:
        return f'<span class="fp-pill warn">{txt} low</span>'
    return txt


def _accuracy() -> None:
    ac = data.q(SQL_ACCURACY)
    ev = st.session_state.get("acc_eval") or "Backtest"
    evaluation = "holdout_rolling_frozen" if ev == "2026 holdout" else "backtest_quarterly"
    d = ac[ac.evaluation == evaluation].copy()
    order = {"national": 0, "city": 1, "sector": 2}
    d = d.assign(_o=d.dimension_type.map(order)).sort_values(["_o", "target_label"]).reset_index(drop=True)
    n_all = int(d.n.sum())
    pooled = {c: float((d[c] * d.n).sum() / n_all) for c in ("cover80", "cover95")}
    covered95 = int(round(float((d.cover95 * d.n).sum())))
    toss = d.target_label.str.contains("Construction|Recreation", regex=True)
    body = []
    for r, t in zip(d.itertuples(), toss):
        body.append(
            f"<tr><td>{ui.esc(r.target_label)}{' (toss-up)' if t else ''}</td><td>{ui.esc(r.model_label)}</td>"
            f'<td class="num">{ui.n_int(r.n)}</td><td class="num">{r.mase:.3f}</td><td class="num">{r.smape:.1f}</td>'
            f'<td class="num">{r.mape:.1f}</td><td class="num">{ui.n_int(round(r.rmse_sar_mn))}</td>'
            f'<td class="num">{_cover_cell(r.cover80, NOMINAL["cover80"])}</td>'
            f'<td class="num">{_cover_cell(r.cover95, NOMINAL["cover95"])}</td>'
            f'<td class="num">{r.width95_pct:.0f}%</td></tr>')
    lo95 = d.loc[d.cover95.idxmin()]
    under = d[d.cover95 < 0.90 - 1e-12]
    full = d[d.cover95 >= 1 - 1e-12]
    nat_full = [lbl.split(",")[1].strip().split(" ")[0] for lbl in full.target_label if lbl.startswith("National")]
    unit = "forecasts"
    with ui.chart_card(
        "Accuracy and interval coverage of the selected models",
        key="pos_accuracy",
        sql=SQL_ACCURACY,
        marts=["mart_pos_scorecard"],
        n=f"{len(d)} series · n = {n_all:,} scored {unit} ({ev.lower()}) · nominal coverage 80% and 95%",
        help="Point errors (MASE, sMAPE, MAPE, RMSE) and how often the actual value fell inside the 80% and 95% forecast "
             "bands. The 95% bands exist for the selected models only.",
    ):
        st.segmented_control("Accuracy evaluation", ["Backtest", "2026 holdout"], default="Backtest", key="acc_eval",
                             label_visibility="collapsed")
        st.html('<div class="fp-scroll" style="max-height:560px"><table class="fp-table"><thead><tr><th>Series</th>'
                '<th>Selected model</th><th class="num">n</th><th class="num">MASE</th><th class="num">sMAPE %</th>'
                '<th class="num">MAPE %</th><th class="num">RMSE (SAR mn)</th><th class="num">In 80% band</th>'
                '<th class="num">In 95% band</th><th class="num">95% band width</th></tr></thead><tbody>'
                + "".join(body) + "</tbody></table></div>")
        nat_txt = (f" (including the national {' and '.join(nat_full)} model{'s' if len(nat_full) > 1 else ''})" if nat_full else "")
        hold = (f" With {d.n.min()}–{d.n.max()} holdout forecasts per series, one miss moves a series' coverage by "
                f"{100 / d.n.min():.0f} points, so read the holdout pooled." if evaluation != "backtest_quarterly" else "")
        ui.note(f"<b>Calibration of the bands.</b> Pooled over the {len(d)} selected models, the 95% bands held "
                f"{covered95:,} of {n_all:,} actual values ({ui.pct(pooled['cover95'], 1)}; nominal 95%) and the 80% bands "
                f"{ui.pct(pooled['cover80'], 1)} (nominal 80%). Per series it is uneven: the 95% band held from "
                f"{ui.pct(lo95.cover95, 0)} ({ui.esc(lo95.target_label.split(': ', 1)[-1])}) to {ui.pct(d.cover95.max(), 0)}"
                + (f"; below 90% for {_names(under)}" if len(under) else "")
                + (f". {len(full)} series kept every actual inside it{nat_txt}, so those bands look wide" if len(full) else "")
                + f".{hold}")
        ui.note("Amber “low”: more than 10 points under the nominal level. Forecasts made from the same origin overlap "
                "(1–3 months or 1–8 weeks ahead), so coverage is noisier than its n suggests. MAPE = mean of |error| / actual; "
                "RMSE (SAR mn) weights large misses more than MAE; 95% band width = mean width of the band as % of the "
                "actual value. 95% bands: SARIMAX exactly from its Gaussian band; Ridge "
                "and seasonal naive re-fitted at every origin, using the 2.5% and 97.5% quantiles of the same residuals as "
                "their 80% band. Construction and Recreation & Culture picks are a toss-up.")


def _names(df: pd.DataFrame) -> str:
    items = [f"{lbl.split(': ', 1)[-1]} ({ui.pct(c, 0)})" for lbl, c in zip(df.target_label, df.cover95)]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _regime_table() -> None:
    rg = data.q(SQL_REGIME)
    ev = st.session_state.get("regime_eval") or "Backtest"
    evaluation = "holdout_rolling_frozen" if ev == "2026 holdout" else "backtest_quarterly"
    d = rg[rg.evaluation == evaluation].copy()
    d["re"] = [f"{m:.2f} (n = {int(n)})" if ui.is_num(m) else "n/a" for m, n in zip(d.mase_re, d.n_re)]
    d["nm"] = [f"{m:.2f} (n = {int(n)})" if ui.is_num(m) else "n/a" for m, n in zip(d.mase_normal, d.n_normal)]
    d["ratio"] = d["mase_ratio_re_vs_normal"].map(lambda v: f"{v:.2f}×" if ui.is_num(v) else "n/a")
    d["gain"] = [f"{v:+.0f}% [{a:+.0f}, {b:+.0f}] · p = {p:.3f}" if ui.is_num(v) and ui.is_num(a) and ui.is_num(p) else
                 (f"{v:+.0f}%" if ui.is_num(v) else "no calendar twin")
                 for v, a, b, p in zip(d.re_gain_vs_twin_mae_change_pct, d.re_gain_vs_twin_ci_lo, d.re_gain_vs_twin_ci_hi, d.re_gain_vs_twin_dm_p)]
    with ui.chart_card(
        "Ramadan / Eid error table",
        key="regime",
        sql=SQL_REGIME,
        marts=["mart_pos_regime_errors"],
        n=f"{len(d)} series · n = {ui.n_int(d.n_re.sum())} Ramadan/Eid and {ui.n_int(d.n_normal.sum())} normal-period forecasts ({ev.lower()})",
        help="The selected model's error in periods with any Ramadan or Eid-holiday day vs normal periods.",
    ):
        st.segmented_control("Regime evaluation", ["Backtest", "2026 holdout"], default="Backtest", key="regime_eval",
                             label_visibility="collapsed")
        ui.html_table(d, [("target_label", "Series", ""), ("model_label", "Selected model", ""), ("re", "MASE, Ramadan/Eid", "num"),
                          ("nm", "MASE, normal", "num"), ("ratio", "Ratio", "num"),
                          ("gain", "Ramadan/Eid MAE vs no-calendar twin [95% CI]", "num")], scroll=True)
        ui.note("Ratio above 1 = Ramadan/Eid periods are harder to forecast. Negative MAE change = calendar terms help. "
                "The 95% CI is a block bootstrap and p a corrected Diebold–Mariano test; with this few Ramadan/Eid periods the two "
                "can disagree (a CI that excludes 0 next to p above 0.05), so read them together. "
                "Holdout Ramadan/Eid subsets are small (3 months, 7 weeks). " + NOT_CONFIRMED)


def _elasticity() -> None:
    view = st.session_state.get("elas_view") or "Sectors (weekly)"
    mart = "mart_pos_elasticity_city_monthly" if view == "Cities (monthly)" else "mart_pos_elasticity_sector_weekly"
    effects = data.q("SELECT DISTINCT effect, effect_label FROM " + data.table_name(mart) + " ORDER BY effect_label")
    labels = dict(zip(effects.effect, effects.effect_label))
    default = "ramadan_last10"
    key = f"elas_effect_{mart}"
    eff = st.session_state.get(key, default)
    if eff not in labels:
        eff = default
    sql = (
        "SELECT dimension_value, is_national_benchmark, effect, effect_label, unit, pct_convention,\n"
        "       uplift_convention_pct, uplift_convention_pct_ci_lo, uplift_convention_pct_ci_hi,\n"
        "       uplift_typical_pct, uplift_typical_pct_ci_lo, uplift_typical_pct_ci_hi,\n"
        "       uplift_linear_pct, uplift_linear_pct_ci_lo, uplift_linear_pct_ci_hi,\n"
        "       reading_range_lo_pct, reading_range_hi_pct, linear_reading_impossible,\n"
        "       typical_exposure, typical_exposure_unit, certainty, q_value_bh, n_obs, n_event_periods, definition\n"
        f"FROM {data.table_name(mart)}\n"
        f"WHERE effect = {data.lit(eff, labels)}\n"
        "ORDER BY is_national_benchmark DESC, dimension_value"
    )
    d = data.q(sql).copy()
    whole = d["unit"].iloc[0].startswith("whole")
    for c in ("typical", "linear"):
        for suf in ("", "_ci_lo", "_ci_hi"):
            col = f"uplift_{c}_pct{suf}"
            d[col] = d[col].fillna(d[f"uplift_convention_pct{suf}"])
    d["reading_range_lo_pct"] = d["reading_range_lo_pct"].fillna(d["uplift_convention_pct"])
    d["reading_range_hi_pct"] = d["reading_range_hi_pct"].fillna(d["uplift_convention_pct"])
    d["sign"] = ["ns" if c == "not_distinguishable_from_0" else ("up" if v > 0 else "down")
                 for c, v in zip(d.certainty, d.uplift_typical_pct)]
    d["label"] = d["dimension_value"].where(~d.is_national_benchmark.fillna(False).astype(bool), "National total")
    d["t1"] = [f"typical reading {v:+.1f}% [{a:+.1f}, {b:+.1f}]" for v, a, b in zip(d.uplift_typical_pct, d.uplift_typical_pct_ci_lo, d.uplift_typical_pct_ci_hi)]
    d["t2"] = [f"convention (full-{'week' if 'weekly' in mart else 'month'}-equivalent) {v:+.1f}% · linear {w:+.1f}%" + (" (impossible)" if imp else "")
               for v, w, imp in zip(d.uplift_convention_pct, d.uplift_linear_pct, d.linear_reading_impossible.fillna(False))]
    d["t3"] = [f"certainty: {c.replace('_', ' ')} · q = {q:.3g}" for c, q in zip(d.certainty, d.q_value_bh)]
    d["t4"] = "n = " + d["n_obs"].map(ui.n_int) + (" weeks" if "weekly" in mart else " months") + ", " + d["n_event_periods"].map(ui.n_int) + " with the event"
    spec = charts.range_bars(d, cat="label", lo="reading_range_lo_pct", hi="reading_range_hi_pct", mid="uplift_typical_pct",
                             mid_lo="uplift_typical_pct_ci_lo", mid_hi="uplift_typical_pct_ci_hi", sign_col="sign",
                             tips=["t1", "t2", "t3", "t4"], x_name="% change in POS value vs an ordinary period of the same season and trend")
    unit_text = ("whole week vs other weeks" if whole else
                 ("per event day vs an ordinary day" if "weekly" in mart else "per event day vs an ordinary day (monthly data)"))
    with ui.chart_card(
        "Calendar effects by " + ("sector" if "sector" in mart else "city"),
        key="elasticity",
        sql=sql,
        marts=[mart],
        n=f"n = {ui.n_int(d.n_obs.max())} {'weeks' if 'weekly' in mart else 'months'} per regression · {len(d)} series · {unit_text}",
        help="One coefficient, three % readings. The bar spans the readings; the dot is the typical-days reading with its 95% CI.",
    ):
        c_view, c_eff = st.columns([1, 1.4])
        with c_view:
            st.segmented_control("Elasticity view", ["Sectors (weekly)", "Cities (monthly)"], default="Sectors (weekly)",
                                 key="elas_view", label_visibility="collapsed")
        with c_eff:
            st.selectbox("Calendar effect", list(labels), index=list(labels).index(eff), format_func=lambda e: labels[e], key=key,
                         label_visibility="collapsed")
        ui.echart(spec, height=70 + 30 * len(d), key=f"ec_elasticity_{mart}",
                  alt="Range bars of the calendar effect on POS spending per sector or city, with the typical reading and its interval.")
        if whole:
            ui.note("<b>How to read the %:</b> whole-week effect, exp(c) − 1: spending in the salary week (or the week after) against the "
                    "other weeks of the same season and trend. Only this one reading applies.")
        else:
            period = "week" if "weekly" in mart else "month"
            ui.note(f"<b>How to read the %</b> (each is a reading of the same coefficient c, per event day against an ordinary day): "
                    f"<b>convention</b> = exp(c) − 1, the full-{period}-equivalent, exact only if the event filled the whole {period}; it "
                    f"overstates gains and understates drops of short events. <b>Typical</b> = the effect per day at the typical number of event "
                    f"days ({'7(exp(c·d/7) − 1)/d' if period == 'week' else '(exp(c·s) − 1)/s'}). <b>Linear</b> = 100·c, the limit for very short "
                    "events. The bar spans the three readings; quote the range, not one number. For one-day events (National Day, "
                    "Founding Day) quote the typical reading.")


def _cashless() -> None:
    bases = data.q("SELECT DISTINCT basis, basis_label FROM mart_pos_cashless_scenarios ORDER BY basis")
    blabels = dict(zip(bases.basis, bases.basis_label))
    b = st.session_state.get("cash_basis", "value_pos")
    if b not in blabels:
        b = "value_pos"
    sql = (
        "SELECT period_start, scenario, scenario_label, is_projection, share, share_lo, share_hi, n_fit_months, fit_window\n"
        "FROM mart_pos_cashless_scenarios\n"
        f"WHERE basis = {data.lit(b, blabels)}\n"
        "ORDER BY scenario, period_start"
    )
    d = data.q(sql)
    wide = d.pivot_table(index="period_start", columns="scenario", values="share", aggfunc="first").reset_index()
    band = d[d.scenario == "trend"][["period_start", "share_lo", "share_hi"]]
    wide = wide.merge(band, on="period_start", how="left")
    wide = wide[wide.period_start >= pd.Timestamp("2019-01-01")]
    ramp = {"slowdown": T.SEQ[4], "trend": T.SEQ[6], "acceleration": T.SEQ[8]}
    extra = [{"type": "line", "name": "Observed", "encode": {"x": "period_start", "y": "observed"}, "showSymbol": False,
              "lineStyle": {"width": 2, "color": T.INK}, "itemStyle": {"color": T.INK}, "z": 5}]
    for sc, lbl in (("slowdown", "Slowdown (half the trend slope)"), ("acceleration", "Acceleration (1.5× the slope)")):
        if sc in wide:
            extra.append({"type": "line", "name": lbl, "encode": {"x": "period_start", "y": sc}, "showSymbol": False,
                          "lineStyle": {"width": 2, "color": ramp[sc], "type": "dashed"}, "itemStyle": {"color": ramp[sc]}})
    spec = charts.line_band(wide, x="period_start", y="trend", lo="share_lo", hi="share_hi", name="Trend scenario",
                            color=ramp["trend"], y_fmt="percent", extra=extra, band_label="95% band on the trend slope")
    cols = [c for c in ("observed", "trend", "slowdown", "acceleration", "share_lo", "share_hi") if c in wide]
    vals = wide[cols].stack()
    y_lo, y_hi, y_step = charts.nice_ticks(float(vals.min()), float(vals.max()))
    spec["yAxis"].update({"min": y_lo, "max": y_hi, "interval": y_step})
    with ui.chart_card(
        "Vision 2030 cashless scenarios",
        key="cashless",
        sql=sql,
        marts=["mart_pos_cashless_scenarios", "mart_pos_cashless_summary"],
        n=f"trend fitted on n = {ui.n_int(d.n_fit_months.dropna().iloc[0])} monthly points ({d.fit_window.dropna().iloc[0]}) · 12-month rolling sums",
        help="Share = card / (card + ATM cash withdrawals). Scenarios extend a logit-linear trend: half, equal or 1.5 times the fitted slope.",
    ):
        st.selectbox("Basis", list(blabels), index=list(blabels).index(b), format_func=lambda k: blabels[k], key="cash_basis",
                     label_visibility="collapsed")
        ui.echart(spec, height=380, key=f"ec_cashless_{b}",
                  alt="Observed card share of card plus cash, with slowdown, trend and acceleration scenarios to 2030.")
        ui.note("Scenarios, not forecasts. ATM withdrawals stand in for cash, so these are not SAMA's official e-payment indicator, "
                "and the band covers slope uncertainty only (a lower bound on uncertainty).")
