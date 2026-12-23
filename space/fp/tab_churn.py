"""Tab 1: Churn radar (common window, Google Play, Arabic reviews, 18 apps)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import charts, data, ui, why_leave
from . import tokens as T

WINDOW = "Google Play, Arabic, Mar 2025 – Nov 2026"

SQL_HEADLINES = """SELECT headline_id, statement, value, ci_lo, ci_hi, n, unit
FROM mart_review_headlines
WHERE tab = 'Tab 1'
ORDER BY headline_id"""

SQL_TILE_NUMBERS = """SELECT
  (SELECT value FROM mart_review_app_scorecard
    WHERE scope = 'market_pooled' AND "group" = 'summary' AND measure = 'quit') AS quit,
  (SELECT value_ci_lo FROM mart_review_app_scorecard
    WHERE scope = 'market_pooled' AND "group" = 'summary' AND measure = 'quit') AS quit_lo,
  (SELECT value_ci_hi FROM mart_review_app_scorecard
    WHERE scope = 'market_pooled' AND "group" = 'summary' AND measure = 'quit') AS quit_hi,
  (SELECT n_reviews FROM mart_review_app_scorecard
    WHERE scope = 'market_pooled' AND "group" = 'summary' AND measure = 'quit') AS n_window,
  (SELECT sum(verified_count) FROM mart_review_migration_sankey WHERE level = 'app') AS flows,
  (SELECT sum(verified_move_count) FROM mart_review_migration_sankey WHERE level = 'app') AS moves,
  (SELECT sum(sama_verified_count) FROM mart_review_escalation_monthly) AS sama_verified,
  (SELECT any_value(sama_verified_precision_overall) FROM mart_review_escalation_monthly) AS esc_prec,
  (SELECT any_value(sama_verified_precision_ci_lo) FROM mart_review_escalation_monthly) AS esc_lo,
  (SELECT any_value(sama_verified_precision_ci_hi) FROM mart_review_escalation_monthly) AS esc_hi,
  (SELECT count(*) FILTER (WHERE flag_level = 'red') FROM mart_review_escalation_monthly) AS red_months,
  (SELECT count(*) FILTER (WHERE tested) FROM mart_review_escalation_monthly) AS tested_months"""

SQL_MIG_PREC = """SELECT scope, verified_precision_from, verified_precision_from_ci_lo, verified_precision_from_ci_hi,
       confirmed_from, confirmed_named_from
FROM mart_review_migration_matrix
WHERE from_app = 'ALL_APPS'
LIMIT 1"""

SQL_SCORECARD = """SELECT app_name, app_type, scope, measure, measure_label, value, value_ci_lo, value_ci_hi,
       market_value, diff_vs_rest_pts, diff_vs_rest_ci_lo, diff_vs_rest_ci_hi, q_vs_rest,
       above_market_sig, below_market_sig, n_reviews, avg_stars
FROM mart_review_app_scorecard
WHERE "group" = 'summary'
ORDER BY scope DESC, app_name, measure"""

SQL_FRICTION = """SELECT app_name, scope, measure, measure_label, value, value_ci_lo, value_ci_hi,
       n_reviews, is_top_friction
FROM mart_review_app_scorecard
WHERE "group" = 'friction_mix'
ORDER BY scope DESC, app_name, measure"""

SQL_QUIT_WEEKLY = """SELECT week_start, quit_rate_trailing, quit_rate_trailing_ci_lo, quit_rate_trailing_ci_hi,
       n_reviews_trailing, quit_rate, n_reviews
FROM mart_review_ragequit_weekly
WHERE scope = 'market_fixed_weight'
ORDER BY week_start"""

SQL_QUIT_APP_WEEKLY = """SELECT app_name, week_start, quit_rate_trailing, quit_rate_trailing_ci_lo,
       quit_rate_trailing_ci_hi, n_reviews_trailing, meets_min_cell_trailing
FROM mart_review_ragequit_weekly
WHERE scope = 'app' AND app_covered
ORDER BY app_name, week_start"""

SQL_SANKEY = """SELECT s.level, s.source_key, s.source_label, s.target_key, s.target_label,
       s.verified_count, s.verified_move_count, s.source_total_verified,
       s.share_of_source, s.share_of_source_ci_lo, s.share_of_source_ci_hi, s.meets_min_cell,
       src.app_type AS source_type, tgt.app_type AS target_type
FROM mart_review_migration_sankey AS s
LEFT JOIN (SELECT DISTINCT app_key, app_type FROM mart_review_app_scorecard) AS src ON src.app_key = s.source_key
LEFT JOIN (SELECT DISTINCT app_key, app_type FROM mart_review_app_scorecard) AS tgt ON tgt.app_key = s.target_key
ORDER BY s.level, s.verified_count DESC, s.source_label, s.target_label"""

SQL_NEEDS = """SELECT app_name, scope, need, need_label, prevalence, prevalence_ci_lo, prevalence_ci_hi,
       n_reviews, need_count, is_top_specific_need, top_specific_need_is_clear,
       market_prevalence, lift_vs_market, above_market_sig
FROM mart_review_unmet_needs
ORDER BY scope DESC, app_name, need"""

SQL_HUMAN_UNMET = """SELECT hv_macro_f1, hv_f1_ci_lo, hv_f1_ci_hi, silver_macro_f1, silver_f1_ci_lo, silver_f1_ci_hi, n_checked
FROM space_human_verification
WHERE head_id = 'unmet_need'"""

SQL_ESCALATION = """SELECT app_name, month_start, flag_level, tested, n_reviews, severe_count, severe_rate,
       severe_rest_of_market_rate, severe_ratio_vs_market, severe_q_cluster,
       sama_verified_count, drivers, law_groups, law_citations_ar
FROM mart_review_escalation_monthly
ORDER BY app_name, month_start"""

SQL_LAW_REFS = """SELECT law_group_label, cite_rank, citation_ar, citation_source, source_url, mcp_check_label, relevance
FROM mart_review_escalation_law_refs
WHERE is_cited
ORDER BY law_group, cite_rank"""

SQL_APP_N = """SELECT min(n_reviews) AS n_min, max(n_reviews) AS n_max, count(*) AS n_apps
FROM mart_review_app_scorecard
WHERE scope = 'app' AND "group" = 'summary' AND measure = 'complaint'"""

SQL_POST_UPDATE = """SELECT basis, scope, app_name, app_type, n_events, n_apps, mean_change,
       mean_change_ci_lo, mean_change_ci_hi, ci_method, n_sig_increase, n_sig_decrease
FROM mart_review_post_update_summary
WHERE metric = 'complaint'
  AND basis IN ('common_window', 'common_window_isolated')
  AND (scope = 'market_pooled' OR (basis = 'common_window' AND n_events >= 5))
ORDER BY basis, scope DESC, mean_change"""

FRICTION_SHORT = {
    "login_otp_nafath_lock": "Login / OTP",
    "transfer_payment_card_fail": "Transfer fail",
    "app_crash_slow_bug": "Crash / slow",
    "fees_charges_refund": "Fees / refund",
    "credit_decision_limit": "Credit decision",
    "customer_service_unresolved": "Customer service",
    "feature_missing_request": "Missing feature",
    "other_problem": "Other problem",
    "no_problem": "No problem",
}
SUMMARY_SHORT = {
    "complaint": "Any complaint",
    "crash_bug": "Crash / bug",
    "transfer_fail": "Transfer fail",
    "transfer_fail_hard": "Transfer fail, P > 0.75",
    "quit": "Rage-quit index",
    "exit_intent": "Quit or considering",
}
NEED_SHORT = {
    "any_need": "Any unmet need",
    "limits_bills_autopay_controls": "Limits / bills / controls",
    "cheaper_fx_international_transfer": "Cheaper FX / intl transfer",
    "instant_finance_bnpl": "Instant finance / BNPL",
    "cards_cashback_rewards": "Cards / cashback",
    "other_need": "Other need",
}
ALL = "All 18 apps"
DRIVER_LABEL = {"sama": "verified outside-body complaint", "fees": "fees", "transfer_fail": "transfer failure"}


def _per_app_n() -> str:
    """'n = 316 to 13,929 reviews per app', read from the scorecard (A10: this was a hard-coded 13,950)."""
    r = data.q(SQL_APP_N).iloc[0]
    return f"n = {ui.n_int(r.n_min)} to {ui.n_int(r.n_max)} reviews per app"


def _app_order() -> list[str]:
    sc = data.q(SQL_SCORECARD)
    apps = sc[(sc.scope == "app") & (sc.measure == "complaint")].sort_values("value", ascending=False)
    return [ALL] + apps["app_name"].tolist()


def render() -> None:
    ui.section(
        "Churn radar",
        "رادار التسرّب",
        "Who is leaving which app, what pushes them, where they say they are going, and what they ask for. "
        f"All cross-app numbers use one window ({WINDOW}), so apps are compared on equal terms. "
        "Every rate carries its n and a 95% interval.",
    )
    _tiles()
    _scorecard()
    why_leave.render(WINDOW)  # I1: churn drivers (C1) and early-warning alerts (C2)
    ui.section("Quit trends, moves, needs and escalation", "اتجاهات الترك والانتقال والاحتياجات والتصعيد",
               "How often reviews quit week by week, where they say they go, what they ask for, and when they escalate.")
    c1, c2 = st.columns([1, 1.25], gap="medium")
    with c1:
        _quit_by_app()
    with c2:
        _quit_weekly()
    _friction_mix()
    _sankey()
    _needs()
    _escalation()
    _post_update()


def _tiles() -> None:
    t = data.q(SQL_TILE_NUMBERS).iloc[0]
    mp = data.q(SQL_MIG_PREC).iloc[0]
    sc = data.q(SQL_SCORECARD)
    quit = sc[(sc.scope == "app") & (sc.measure == "quit")].sort_values("value")
    lo_app, hi_app = quit.iloc[0], quit.iloc[-1]
    pu = data.q(SQL_POST_UPDATE)
    mk = pu[(pu.basis == "common_window") & (pu.scope == "market_pooled")].iloc[0]
    with ui.chart_card(
        "Headline findings",
        key="churn_tiles",
        sql=SQL_HEADLINES,
        marts=["mart_review_headlines", "mart_review_app_scorecard", "mart_review_migration_sankey",
               "mart_review_escalation_monthly", "mart_review_post_update_summary"],
        n=f"n = {ui.n_int(t.n_window)} reviews · {WINDOW}",
        help="Each tile is rebuilt from the marts at load time; the drawer shows the headline mart.",
    ):
        ui.tiles([
            {"k": "Rage-quit index", "k_ar": "مؤشر الترك", "accent": T.TEAL,
             "v": f"{ui.pct(t.quit, 2)} <small>{ui.pct_ci(t.quit_lo, t.quit_hi, 2)}</small>",
             "d": "of reviews carry a confident quit (P(active quit) &gt; 0.75). An index, not prevalence: it under-counts by about 20–35%.",
             "n": f"n = {ui.n_int(t.n_window)} reviews"},
            {"k": "Range across apps", "k_ar": "التفاوت بين التطبيقات", "accent": T.TEAL,
             "v": f"{ui.pct(lo_app.value)} <small>to</small> {ui.pct(hi_app.value)}",
             "d": f"{ui.esc(lo_app.app_name)} {ui.pct_ci(lo_app.value_ci_lo, lo_app.value_ci_hi)} to "
                  f"{ui.esc(hi_app.app_name)} {ui.pct_ci(hi_app.value_ci_lo, hi_app.value_ci_hi)}.",
             "n": f"n = {ui.n_int(lo_app.n_reviews)} and {ui.n_int(hi_app.n_reviews)} reviews"},
            {"k": "Compared with or moving to", "k_ar": "المقارنة أو الانتقال", "accent": T.APP_TYPE_COLORS["digital_bank"],
             "v": f"{ui.n_int(t.flows)} <small>reviews</small>",
             "d": f"name another of the 18 apps as better or as where they went; {ui.n_int(t.moves)} state a move. "
                  f"Verified precision {ui.pct(mp.verified_precision_from)} "
                  f"{ui.pct_ci(mp.verified_precision_from_ci_lo, mp.verified_precision_from_ci_hi)}.",
             "n": "verified by the agentic system · a lower bound"},
            {"k": "Complaints to SAMA or an authority", "k_ar": "التصعيد", "accent": T.STATUS_RED,
             "v": f"{ui.n_int(t.sama_verified)} <small>verified reviews</small>",
             "d": f"Verified precision {ui.pct(t.esc_prec)} {ui.pct_ci(t.esc_lo, t.esc_hi)}. "
                  f"{ui.n_int(t.red_months)} red app-months of {ui.n_int(t.tested_months)} tested.",
             "n": "screening signal · a lower bound"},
            {"k": "After an app update", "k_ar": "بعد التحديث", "accent": T.CONTEXT,
             "v": f"{ui.num(mk.mean_change, 2, signed=True)} <small>pts {ui.ci(mk.mean_change_ci_lo, mk.mean_change_ci_hi)}</small>",
             "d": "mean change in complaint probability, 14 days after vs 30 days before a release: no detectable rise.",
             "n": f"{ui.n_int(mk.n_events)} releases of {ui.n_int(mk.n_apps)} apps"},
        ])
        with st.expander("The headline statements as written in the mart (R1–R8)"):
            hl = data.q(SQL_HEADLINES)
            for r in hl.itertuples():
                st.markdown(f"**{r.headline_id.split('_')[0]}** · {r.statement}")


def _scorecard() -> None:
    sc = data.q(SQL_SCORECARD).copy()
    order = _app_order()
    sc["row"] = sc["app_name"].where(sc.scope == "app", ALL)
    sc["col"] = sc["measure"].map(SUMMARY_SHORT)
    sc["code"] = 0
    sc.loc[sc.above_market_sig.fillna(False).astype(bool), "code"] = 1
    sc.loc[sc.below_market_sig.fillna(False).astype(bool), "code"] = -1
    sc.loc[sc.scope != "app", "code"] = 0
    arrow = sc["code"].map({1: " ▲", -1: " ▼", 0: ""})
    sc["lbl"] = sc["value"].map(lambda v: ui.pct(v, 1)) + arrow
    sc["t1"] = sc["measure_label"] + ": " + sc["value"].map(lambda v: ui.pct(v, 2)) + " " + [
        ui.pct_ci(a, b, 2) for a, b in zip(sc.value_ci_lo, sc.value_ci_hi)]
    sc["t2"] = [
        (f"vs the other 17 apps: {d:+.1f} pts {ui.ci(a, b, 1)} · q = {q:.2g}")
        if s == "app" and ui.is_num(d) else "Market: all 18 apps pooled"
        for s, d, a, b, q in zip(sc.scope, sc.diff_vs_rest_pts, sc.diff_vs_rest_ci_lo, sc.diff_vs_rest_ci_hi, sc.q_vs_rest)]
    sc["t3"] = "n = " + sc["n_reviews"].map(ui.n_int) + " reviews · " + sc["avg_stars"].map(lambda v: f"{v:.2f} stars avg")
    x_order = list(SUMMARY_SHORT.values())
    spec = charts.heatmap(
        sc, x="col", y="row", value="code", label="lbl", tips=["t1", "t2", "t3"],
        x_order=x_order, y_order=order, title_cat="row",
        pieces=[
            {"value": 1, "label": "Worse than the other 17 apps (q < 0.05)", "color": T.TINT_NEG, "icon": "▲"},
            {"value": -1, "label": "Better than the other 17 apps (q < 0.05)", "color": T.TINT_POS, "icon": "▼"},
            {"value": 0, "label": "No clear difference, or the market row", "color": T.TINT_MID},
        ],
    )
    with ui.chart_card(
        "App scorecard",
        key="scorecard",
        sql=SQL_SCORECARD,
        marts=["mart_review_app_scorecard"],
        n=f"{_per_app_n()} · {WINDOW}",
        help="Rows are sorted by mean complaint probability. Colour marks a difference from the other 17 apps pooled (BH q < 0.05).",
    ):
        ui.echart(spec, height=charts.heatmap_height(spec, len(order)), key="ec_scorecard",
                  alt="Heatmap of six complaint and churn measures for 18 apps, coloured where an app differs from the rest of the market.")
        ui.note("Complaint, crash and transfer failure are <b>mean calibrated probabilities</b> (common classes). "
                "Rage-quit and transfer fail P &gt; 0.75 are <b>thresholded shares</b> (rare classes are never summed). "
                "‘Quit or considering’ merges the two classes; considering a switch is never shown alone.")


def _quit_by_app() -> None:
    sc = data.q(SQL_SCORECARD)
    df = sc[(sc.scope == "app") & (sc.measure == "quit")].sort_values("value", ascending=False).copy()
    market = sc[(sc.scope != "app") & (sc.measure == "quit")].iloc[0]
    df["t1"] = "Rage-quit index " + df["value"].map(lambda v: ui.pct(v, 2)) + " " + [
        ui.pct_ci(a, b, 2) for a, b in zip(df.value_ci_lo, df.value_ci_hi)]
    df["t2"] = "n = " + df["n_reviews"].map(ui.n_int) + " reviews · " + df["app_type"].map(T.APP_TYPE_LABELS)
    groups = [(k, T.APP_TYPE_LABELS[k], c) for k, c in T.APP_TYPE_COLORS.items() if k in set(df.app_type)]
    spec = charts.dot_ci(df, cat="app_name", val="value", lo="value_ci_lo", hi="value_ci_hi", tips=["t1", "t2"],
                         group="app_type", groups=groups, ref=float(market.value),
                         ref_label=f"All apps {ui.pct(market.value, 2)}", x_name="share of reviews with P(quit) > 0.75")
    with ui.chart_card(
        "Rage-quit index by app",
        key="quit_app",
        sql=SQL_SCORECARD,
        marts=["mart_review_app_scorecard"],
        n=f"n = {ui.n_int(market.n_reviews)} reviews, 18 apps · 95% Wilson CIs",
        help="Share of an app's reviews with P(active quit) > 0.75 (precision about 0.93, recall about 0.66).",
    ):
        ui.echart(spec, height=520, key="ec_quit_app",
                  alt="Dot plot of the rage-quit index per app with 95% intervals and the all-app reference line.")


def _quit_weekly() -> None:
    mk = data.q(SQL_QUIT_WEEKLY)
    apps = data.q(SQL_QUIT_APP_WEEKLY)
    with ui.chart_card(
        "Rage-quit index, week by week",
        key="quit_week",
        sql=SQL_QUIT_WEEKLY + ";\n\n-- optional app overlay\n" + SQL_QUIT_APP_WEEKLY,
        marts=["mart_review_ragequit_weekly"],
        n=f"n = {ui.n_int(mk.n_reviews.sum())} reviews · 91 Sun–Sat weeks · trailing 4 weeks",
        help="Market line = fixed app weights (each app's share of window reviews), so app mix cannot move it. App cells need n ≥ 200 over 4 weeks.",
    ):
        names = ["(market only)"] + sorted(apps.app_name.unique().tolist())
        pick = st.selectbox("Compare an app", names, index=0, key="quit_week_app", label_visibility="collapsed")
        extra = []
        if pick != "(market only)":
            a = apps[(apps.app_name == pick) & apps.meets_min_cell_trailing.fillna(False).astype(bool)].copy()
            a = a.rename(columns={"quit_rate_trailing": "app_rate"})[["week_start", "app_rate"]]
            mk = mk.merge(a, on="week_start", how="left")
            extra.append({"type": "line", "name": pick, "encode": {"x": "week_start", "y": "app_rate"}, "showSymbol": False,
                          "connectNulls": False, "lineStyle": {"width": 2, "color": T.APP_TYPE_COLORS["wallet"]},
                          "itemStyle": {"color": T.APP_TYPE_COLORS["wallet"]}, "z": 4})
        spec = charts.line_band(mk, x="week_start", y="quit_rate_trailing", lo="quit_rate_trailing_ci_lo",
                                hi="quit_rate_trailing_ci_hi", name="All 18 apps (fixed weights)", color=T.MARKET,
                                y_fmt="percent", extra=extra)
        ui.echart(spec, height=420, key="ec_quit_week",
                  alt="Weekly trailing four-week rage-quit index for the market with a 95% band, optionally with one app.")
        ui.note("Gaps in an app line are weeks below n = 200 reviews over the trailing four weeks.")


def _friction_mix() -> None:
    fx = data.q(SQL_FRICTION).copy()
    order = _app_order()
    fx["row"] = fx["app_name"].where(fx.scope == "app", ALL)
    fx["col"] = fx["measure"].map(FRICTION_SHORT)
    fx["lbl"] = fx["value"].map(lambda v: f"{v * 100:.0f}%") + fx["is_top_friction"].fillna(False).astype(bool).map({True: " •", False: ""})
    fx["t1"] = fx["measure_label"] + ": " + fx["value"].map(lambda v: ui.pct(v, 1)) + " " + [
        ui.pct_ci(a, b, 1) for a, b in zip(fx.value_ci_lo, fx.value_ci_hi)]
    fx["t2"] = "n = " + fx["n_reviews"].map(ui.n_int) + " reviews"
    spec = charts.heatmap(fx, x="col", y="row", value="value", label="lbl", tips=["t1", "t2"], x_order=list(FRICTION_SHORT.values()),
                          y_order=order, vmin=0.0, vmax=0.6, colors=T.SEQ[:6], title_cat="row")
    with ui.chart_card(
        "Friction mix: the main problem in each review",
        key="friction",
        sql=SQL_FRICTION,
        marts=["mart_review_app_scorecard"],
        n=f"{_per_app_n()} · {WINDOW} · each row adds to 100%",
        help="Argmax share of the friction question per app. • marks the app's most common problem.",
    ):
        ui.echart(spec, height=charts.heatmap_height(spec, len(order)), key="ec_friction",
                  alt="Heatmap of the share of reviews per main problem for each app.")
        ui.note("• = the app's most common problem other than ‘no problem’. Darker = larger share (one hue from 0 to 60%; shares above 60% take the darkest step).")


def _sankey() -> None:
    sk = data.q(SQL_SANKEY)
    t = data.q(SQL_TILE_NUMBERS).iloc[0]
    with ui.chart_card(
        "Compared with or moving to",
        key="sankey",
        sql=SQL_SANKEY,
        marts=["mart_review_migration_sankey", "mart_review_app_scorecard"],
        n=f"n = {ui.n_int(t.flows)} verified reviews naming one of the 18 apps · {ui.n_int(t.moves)} state a move",
        help="Verified stated moves and comparisons in reviews, not observed account switches.",
    ):
        level = st.segmented_control("Level", ["Apps", "App types"], default="Apps", key="sankey_level",
                                     label_visibility="collapsed")
        lv = "app_type" if level == "App types" else "app"
        d = sk[sk.level == lv].copy()
        type_of_label = {}
        nodes, seen = [], set()
        for side in ("source", "target"):
            for _, r in d.iterrows():
                key = r[f"{side}_key"]
                typ = key if lv == "app_type" else r[f"{side}_type"]
                name = r[f"{side}_label"] if side == "source" else "→ " + r[f"{side}_label"]
                if name in seen:
                    continue
                seen.add(name)
                type_of_label[name] = typ
                nodes.append({"name": name, "itemStyle": {"color": T.APP_TYPE_COLORS.get(typ, T.CONTEXT)}})
        links = [{"source": r.source_label, "target": "→ " + r.target_label, "value": int(r.verified_count)} for r in d.itertuples()]
        spec = charts.sankey(nodes, links)
        spec["_legend"] = [charts.legend(T.APP_TYPE_LABELS[k], c, "square") for k, c in T.APP_TYPE_COLORS.items()]
        n_side = max(d["source_label"].nunique(), d["target_label"].nunique())
        ui.echart(spec, height=charts.sankey_height(n_side, float(d["verified_count"].sum())), key=f"ec_sankey_{lv}",
                  alt="Sankey of verified reviews from the reviewed app to the app it was compared with or moved to.")
        mp = data.q(SQL_MIG_PREC).iloc[0]
        ui.note(
            "Read every flow as <b>‘compared with or moving to’</b>, not as a switch: a review counts when it names another app as better, "
            "asks for parity with it, calls this app worse, or states a move. "
            f"Counts are reviews the agentic system confirmed (verified precision {ui.pct(mp.verified_precision_from)} "
            f"{ui.pct_ci(mp.verified_precision_from_ci_lo, mp.verified_precision_from_ci_hi)}), and they are lower bounds: "
            "a review needs a model hit and a recognised app name to be read at all.")
        top = d.sort_values(["verified_count", "verified_move_count"], ascending=False).head(14).copy()
        top["from"] = top["source_label"]
        top["to"] = top["target_label"]
        top["share"] = [f"{ui.pct(s, 0)} {ui.pct_ci(a, b, 0)}" for s, a, b in zip(top.share_of_source, top.share_of_source_ci_lo, top.share_of_source_ci_hi)]
        top["small"] = ~top["meets_min_cell"].fillna(False).astype(bool)
        ui.html_table(top, [("from", "From (reviewed app)", ""), ("to", "Compared with or moving to", ""),
                            ("verified_count", "Verified reviews", "num"), ("verified_move_count", "Stated moves", "num"),
                            ("share", "Share of the source's verified flows", "num")], muted_col="small")
        ui.note("Greyed rows: the source app has fewer than 20 confirmed reviews, so its shares are unstable.")


def _needs() -> None:
    nd = data.q(SQL_NEEDS).copy()
    order = _app_order()
    nd["row"] = nd["app_name"].where(nd.scope == "app", ALL)
    nd["col"] = nd["need"].map(NEED_SHORT)
    clear = nd["is_top_specific_need"].fillna(False).astype(bool) & nd["top_specific_need_is_clear"].fillna(False).astype(bool)
    nd["lbl"] = nd["prevalence"].map(lambda v: f"{v * 100:.1f}%") + clear.map({True: " ◆", False: ""})
    nd["t1"] = nd["need_label"] + ": " + nd["prevalence"].map(lambda v: ui.pct(v, 2)) + " " + [
        ui.pct_ci(a, b, 2) for a, b in zip(nd.prevalence_ci_lo, nd.prevalence_ci_hi)]
    nd["t2"] = "market " + nd["market_prevalence"].map(lambda v: ui.pct(v, 2)) + " · lift " + nd["lift_vs_market"].map(lambda v: f"{v:.2f}×" if ui.is_num(v) else "n/a")
    nd["t3"] = "n = " + nd["n_reviews"].map(ui.n_int) + " reviews"
    spec = charts.heatmap(nd, x="col", y="row", value="prevalence", label="lbl", tips=["t1", "t2", "t3"],
                          x_order=list(NEED_SHORT.values()), y_order=order, vmin=0.0, vmax=0.12, colors=T.SEQ[:6],
                          title_cat="row")
    hu = data.q(SQL_HUMAN_UNMET).iloc[0]
    with ui.chart_card(
        "Unmet needs per app (next best offer)",
        key="needs",
        sql=SQL_NEEDS,
        marts=["mart_review_unmet_needs", "space_human_verification"],
        n=f"{_per_app_n()} (all ≥ 300) · {WINDOW}",
        help="Share of reviews whose main unmet need is each capability (argmax). Unmet need is the weakest label "
             "question on the human check; read the shares as a rough ranking.",
    ):
        ui.echart(spec, height=charts.heatmap_height(spec, len(order)), key="ec_needs",
                  alt="Heatmap of unmet-need shares per app; diamonds mark a clear top named need.")
        n_clear = int(clear[nd.scope == "app"].sum())
        n_apps = int(nd.loc[nd.scope == "app", "app_name"].nunique())
        ui.note(f"◆ = the app's top named need is clear: its 95% CI lies above the runner-up's ({n_clear} of {n_apps} apps). "
                "‘Other need’ is the catch-all and includes SME / merchant tools, which were merged at training.")
        ui.note(f"<b>Weakest labels in the human check.</b> Against {int(hu.n_checked)} human-verified test reviews, "
                f"the model's unmet-need macro-F1 is {ui.num(hu.hv_macro_f1, 3)} {ui.ci(hu.hv_f1_ci_lo, hu.hv_f1_ci_hi, 3)}, "
                f"against {ui.num(hu.silver_macro_f1, 3)} {ui.ci(hu.silver_f1_ci_lo, hu.silver_f1_ci_hi, 3)} on the "
                "test set labelled by the agentic system. Treat each app's need shares as a rough ranking of what reviewers ask for, "
                "not as precise rates, and check a need against the reviews before building an offer on it.")


def _escalation() -> None:
    es = data.q(SQL_ESCALATION).copy()
    es["month"] = pd.to_datetime(es["month_start"]).dt.strftime("%b %y")
    months = list(dict.fromkeys(es.sort_values("month_start")["month"]))
    flagged = es.groupby("app_name")["flag_level"].apply(lambda s: (s == "red").sum() * 100 + (s == "amber").sum())
    apps = flagged.sort_values(ascending=False).index.tolist()
    code = {"red": 3, "amber": 2, "none": 1, "not_tested": 0}
    es["code"] = es["flag_level"].map(code).fillna(0)
    es["lbl"] = es["flag_level"].map({"red": "▲", "amber": "●"}).fillna("")
    flag_text = {"red": "Red: cluster with ≥ 1 verified outside-body complaint", "amber": "Amber: cluster vs the rest of the market",
                 "none": "No flag", "not_tested": "Not tested (fewer than 20 reviews)"}
    es["t1"] = es["month"] + " · " + es["flag_level"].map(flag_text)
    es["t2"] = ["n = " + ui.n_int(n) + " reviews · severe " + (ui.pct(r, 1) if ui.is_num(r) else "n/a") +
                " vs market " + (ui.pct(m, 1) if ui.is_num(m) else "n/a")
                for n, r, m in zip(es.n_reviews, es.severe_rate, es.severe_rest_of_market_rate)]
    es["t3"] = "verified SAMA / authority complaints: " + es["sama_verified_count"].map(ui.n_int) + \
        es["drivers"].fillna("").map(lambda s: " · drivers: " + ", ".join(DRIVER_LABEL.get(x.strip(), x.strip()) for x in s.split(";"))
                                     if s else "")
    es["t4"] = es["law_citations_ar"].fillna("").map(lambda s: ui.rtl(s.split(" | ")[0]) if s else "")
    spec = charts.heatmap(
        es, x="month", y="app_name", value="code", label="lbl", tips=["t1", "t2", "t3", "t4"], x_order=months, y_order=apps,
        pieces=[{"value": 3, "label": "Red: cluster + verified outside-body complaint", "color": T.STATUS_RED, "icon": "▲"},
                {"value": 2, "label": "Amber: cluster against the market", "color": T.STATUS_AMBER, "icon": "●"},
                {"value": 1, "label": "No flag", "color": "#E6E9E4"},
                {"value": 0, "label": "Not tested (fewer than 20 reviews)", "color": "#FFFFFF"}],
        x_rotate=45, label_size=10,
    )
    t = data.q(SQL_TILE_NUMBERS).iloc[0]
    with ui.chart_card(
        "Escalation flags by app and month",
        key="escalation",
        sql=SQL_ESCALATION,
        marts=["mart_review_escalation_monthly", "mart_review_escalation_law_refs"],
        n=f"n = {ui.n_int(es.n_reviews.sum())} reviews · {ui.n_int(t.tested_months)} app-months tested · {len(months)} months",
        help="Severe = verified SAMA/outside-body complaint, fees, or transfer failure (friction argmax). Cluster = above the rest of the market that month (BH q < 0.05, ≥ 5 severe reviews).",
    ):
        ui.echart(spec, height=charts.heatmap_height(spec, len(apps)), key="ec_escalation",
                  alt="Grid of apps by month showing red and amber escalation flags.")
        ui.note(
            f"Escalation counts are <b>verified only</b>: {ui.n_int(t.sama_verified)} reviews say they complained to SAMA or another outside "
            f"authority (verified precision {ui.pct(t.esc_prec)} {ui.pct_ci(t.esc_lo, t.esc_hi)}; checked by the agentic system, not by a human). "
            "They are a lower bound. A flag is a screening signal for a monthly cluster against the market: no app-month rose above "
            "its own baseline. The law references are context for the complaint types, not a compliance finding, and SAMA circulars "
            "are not in the corpus.")
        refs = data.q(SQL_LAW_REFS).copy()
        refs["source"] = "laws.boe.gov.sa ↗"
        ui.html_table(refs, [("law_group_label", "Complaint type", ""), ("citation_ar", "Article cited (law and article)", "ar"),
                             ("source", "Source", "link:source_url"), ("mcp_check_label", "How it was checked", "")])
        src = refs["citation_source"].dropna().unique()
        ui.note(f"Source of the law texts: {ui.esc(src[0] if len(src) else 'the Bureau of Experts')}; each link opens the law's "
                "official page. Every cited article was read through the Saudi Laws MCP. No law text is shown here.")


def _post_update() -> None:
    pu = data.q(SQL_POST_UPDATE).copy()
    mk = pu[(pu.scope == "market_pooled") & (pu.basis == "common_window")]
    iso = pu[(pu.scope == "market_pooled") & (pu.basis == "common_window_isolated")]
    apps = pu[(pu.scope == "app") & (pu.basis == "common_window")].sort_values("mean_change", ascending=False)
    rows = pd.concat([
        mk.assign(label=f"All apps ({int(mk.n_events.iloc[0])} releases)"),
        iso.assign(label=f"Isolated releases only ({int(iso.n_events.iloc[0])})"),
        apps.assign(label=apps.app_name + " (" + apps.n_events.astype(int).astype(str) + ")"),
    ], ignore_index=True)
    sig = []
    for lo, hi in zip(rows.mean_change_ci_lo, rows.mean_change_ci_hi):
        sig.append("up" if ui.is_num(lo) and lo > 0 else "down" if ui.is_num(hi) and hi < 0 else "ns")
    rows["sig"] = sig
    rows["t1"] = "mean change " + rows["mean_change"].map(lambda v: ui.num(v, 2, signed=True)) + " pts " + [
        ui.ci(a, b, 2) for a, b in zip(rows.mean_change_ci_lo, rows.mean_change_ci_hi)]
    rows["t2"] = rows["ci_method"]
    spec = charts.dot_ci(
        rows, cat="label", val="mean_change", lo="mean_change_ci_lo", hi="mean_change_ci_hi", tips=["t1", "t2"],
        group="sig", groups=[("up", "Complaints rose (CI above 0)", T.DIV_NEG), ("down", "Complaints fell (CI below 0)", T.DIV_POS),
                             ("ns", "No clear change", T.CONTEXT)],
        ref=0.0, ref_label="no change", x_name="change in mean complaint probability, pts", x_fmt="{value}",
    )
    with ui.chart_card(
        "Complaints after an app update",
        key="post_update",
        sql=SQL_POST_UPDATE,
        marts=["mart_review_post_update_summary", "mart_review_post_update_events"],
        n=f"n = {int(mk.n_events.iloc[0])} releases of {int(mk.n_apps.iloc[0])} apps · ≥ 50 reviews in each window",
        help="14 days after a new version vs the 30 days before. Apps with at least 5 releases in the window are shown.",
    ):
        ui.echart(spec, height=60 + 30 * len(rows), key="ec_post_update",
                  alt="Dot plot of the mean change in complaint probability after app updates, overall and per app.")
        ui.note(f"Releases often overlap, so most windows contain other releases; only {int(iso.n_events.iloc[0])} releases are "
                "isolated. CIs come from a bootstrap over releases (per app) or a cluster bootstrap over apps (all apps).")
