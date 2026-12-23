"""Tab 1, section 'Why they leave': churn drivers (C1 marts) and early-warning alerts (C2 marts).

Every number on screen is read from the marts at load time. The caveats travel with the charts: the results are
associations, credit decisions are a lead rather than a finding, the voluntary-versus-involuntary gap is fragile,
and alert q-values are screening scores.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import charts, data, ui
from . import tokens as T

GC = T.FRICTION_GROUP_COLORS
GL = T.FRICTION_GROUP_LABELS
CLASS_SHORT = {
    "login_otp_nafath_lock": "Login / OTP",
    "transfer_payment_card_fail": "Transfer fail",
    "app_crash_slow_bug": "Crash / slow",
    "fees_charges_refund": "Fees / refund",
    "credit_decision_limit": "Credit decision",
    "customer_service_unresolved": "Customer service",
    "feature_missing_request": "Missing feature",
    "other_problem": "Unspecified problem",
}
OUTCOMES = {"quit": "Rage-quit (primary)", "exit_intent": "Quit or considering"}
NOUN = {"quit": "rage-quit reviews", "exit_intent": "quit-or-considering reviews"}
EVENTS = {"quit": "quits", "exit_intent": "exit reviews"}
RATE = {"quit": "quit rate", "exit_intent": "exit-intent rate"}
METRICS = {"involuntary_failure": "Involuntary failure", "complaint": "Any complaint", "quit": "Rage-quit index"}
CLEAR_CUT, BORDER_BAND = 0.95, 0.01  # C1 rule: clear = ranked first in >= 95% of draws; borderline = within 1 pt below

SQL_CH = """SELECT headline_id, topic, statement, value, ci_lo, ci_hi, p_value, n, unit, source_mart, source_filter
FROM mart_churn_headlines
ORDER BY headline_id"""

SQL_MIX = """SELECT scope, app_key, app_name, app_type, "group", group_label, n_reviews, n_problem_reviews, group_count,
       share_of_problems, share_of_problems_ci_lo, share_of_problems_ci_hi,
       group_count_credit_as_involuntary, share_of_problems_credit_as_involuntary,
       share_of_problems_credit_as_involuntary_ci_lo, share_of_problems_credit_as_involuntary_ci_hi,
       n_quit_reviews, group_quit_count, share_of_quits, share_of_quits_ci_lo, share_of_quits_ci_hi,
       n_exit_intent_reviews, group_exit_intent_count, share_of_exits, share_of_exits_ci_lo, share_of_exits_ci_hi,
       meets_min_cell_problems, meets_min_cell_quits, meets_min_cell_exits
FROM mart_churn_friction_mix
WHERE scope IN ('market_pooled', 'app')
ORDER BY scope DESC, app_name, "group\""""

SQL_GAP = """SELECT model_id, model_role, outcome, label_source, sample, n_reviews, n_events,
       odds_ratio, ci_lo, ci_hi, p_value, ci_lo_jackknife_app, ci_hi_jackknife_app,
       ci_lo_cluster_app, ci_hi_cluster_app, or_loao_min, or_loao_max
FROM mart_churn_driver_models
WHERE term = 'voluntary'
ORDER BY outcome, model_id"""

SQL_CLASS = """SELECT p.outcome, p.term, p.term_label, p.term_group, p.n_in_term, p.events_in_term, p.rate_in_term,
       p.odds_ratio, p.ci_lo, p.ci_hi, p.q_value, p.ci_lo_jackknife_app, p.ci_hi_jackknife_app,
       s.n_in_term AS silver_n, s.events_in_term AS silver_events, s.odds_ratio AS silver_or,
       s.ci_lo AS silver_ci_lo, s.ci_hi AS silver_ci_hi,
       c.n_fits, c.n_fits_ci_below_1, c.n_fits_ci_above_1, c.direction_consistent_all_fits
FROM mart_churn_driver_models AS p
JOIN mart_churn_driver_models AS s
  ON s.model_id = 'silver_' || p.outcome AND s.term = p.term
LEFT JOIN mart_churn_driver_robustness AS c
  ON c.comparison = 'all_fits_consistency' AND c.outcome = p.outcome
 AND c.value_type = 'odds_ratio_vs_other_problem' AND c.term = p.term
WHERE p.model_id IN ('main_quit', 'main_exit_intent')
ORDER BY p.outcome, p.is_reference DESC, p.odds_ratio DESC"""

SQL_REF = """SELECT model_id, outcome, n_in_term, events_in_term, rate_in_term, n_reviews, n_events, n_clusters_primary
FROM mart_churn_driver_models
WHERE model_id IN ('main_quit', 'main_exit_intent') AND is_reference"""

SQL_FIX = """SELECT outcome, scope, app_key, app_name, app_type, item, item_label, "group", is_actionable, n_item,
       events_item, events_app_total, paf, paf_ci_lo, paf_ci_hi, paf_ci_method, rank_actionable, rank_ci_lo,
       rank_ci_hi, boot_share_rank1, is_fix_first, fix_first_is_clear, ranked, meets_min_events_app
FROM mart_churn_fix_first
WHERE level = 'class'
ORDER BY outcome, scope DESC, app_name, rank_actionable"""

SQL_CX = """SELECT scope, app_name, app_type, n_reviews, n_problem_reviews, ces_proxy_label, ces_proxy_count,
       ces_proxy_share_of_reviews, ces_proxy_share_of_reviews_ci_lo, ces_proxy_share_of_reviews_ci_hi, ces_q_vs_rest,
       csat_proxy_label, csat_proxy_avg_stars, csat_proxy_avg_stars_ci_lo, csat_proxy_avg_stars_ci_hi,
       csat_proxy_top2_share, csat_q_vs_rest, quit_rate, exit_intent_rate
FROM mart_churn_cx_proxies
WHERE scope IN ('market_pooled', 'app')
ORDER BY scope, app_name"""

SQL_ALERT_COUNTS = """SELECT app_key, app_name, metric,
       count(*) FILTER (WHERE is_tested) AS tested_weeks,
       count(*) FILTER (WHERE is_alert_raw) AS raw_alerts,
       count(*) FILTER (WHERE is_alert_fdr) AS fdr_alerts,
       sum(n_reviews) AS n_reviews
FROM mart_churn_alert_weekly
GROUP BY app_key, app_name, metric
ORDER BY app_key, metric"""

SQL_ALERT_WEEKS = """SELECT week_start, week_end, n_reviews, meets_min_cell, is_tested, not_tested_reason,
       observed_rate, observed_rate_ci_lo, observed_rate_ci_hi, baseline_rate, band_lo, band_hi, band_hi_fdr,
       p_value, q_value, is_alert_raw, is_alert_fdr, excess_pts, placebo_fdr_share
FROM mart_churn_alert_weekly
WHERE app_key = {app} AND metric = {metric}
ORDER BY week_start"""

SQL_ALERT_EVENTS = """SELECT rank_effect_fdr, rank_effect_all, alert_level, metric, app_key, app_name, week_start,
       n_reviews, observed_rate, baseline_rate, excess_pts, excess_pts_ci_lo, excess_pts_ci_hi, effect_h,
       q_value, placebo_fdr_share, volume_ratio_vs_baseline, release_versions, is_salary_week, is_post_salary_week,
       is_ramadan_week, is_eid_week, other_apps_alert_same_week, coincides_with
FROM mart_churn_alert_events
ORDER BY alert_level, rank_effect_fdr, rank_effect_all"""

SQL_ALERT_STATS = """SELECT section, metric, statistic, value, ci_lo, ci_hi, n, n_unit
FROM mart_churn_alert_validation
WHERE config = 'primary' AND section IN ('alerts', 'placebo')
ORDER BY section, metric, statistic"""

SQL_PAYDAY_SHARE = """SELECT avg(CAST(is_salary_week OR is_post_salary_week AS DOUBLE)) AS payday_share, count(*) AS n_weeks
FROM (SELECT DISTINCT week_start, is_salary_week, is_post_salary_week FROM mart_churn_alert_weekly)"""

SQL_LIMITS = """SELECT item_order, analysis, what_it_measures, data_needed, available_here, what_we_have_instead,
       why_not_equivalent
FROM mart_churn_limits
ORDER BY item_order"""

C1_MARTS = ["mart_churn_headlines", "mart_churn_friction_mix", "mart_churn_driver_models", "mart_churn_driver_robustness",
            "mart_churn_fix_first", "mart_churn_cx_proxies", "mart_churn_limits"]


def _b(s: pd.Series) -> pd.Series:
    return s.fillna(False).astype(bool)


def _or(v, lo, hi) -> str:
    return f"{ui.num(v, 2)} {ui.ci(lo, hi, 2)}"


def _q(v) -> str:
    return "n/a" if not ui.is_num(v) else "< 0.001" if v < 0.001 else f"{v:.2g}"


# ---------------------------------------------------------------- numbers shared by the tiles, banner and notes


def _numbers() -> dict:
    mix = data.q(SQL_MIX)
    gap = data.q(SQL_GAP).set_index("model_id")
    cls = data.q(SQL_CLASS)
    fix = data.q(SQL_FIX)
    st_ = data.q(SQL_ALERT_STATS)
    mk = mix[(mix.scope == "market_pooled")].set_index("group")
    apps = mix[mix.scope == "app"]
    piv = apps[apps["group"].isin(["involuntary", "voluntary", "other_problem"])].pivot_table(
        index="app_name", columns="group", values="share_of_problems")
    credit = cls[(cls.outcome == "quit") & (cls.term == "credit_decision_limit")].iloc[0]
    cr = fix[(fix.outcome == "quit") & (fix.scope == "app") & (fix["item"] == "credit_decision_limit")]
    bnpl_share = float(cr.loc[cr.app_type == "bnpl", "n_item"].sum() / cr["n_item"].sum())
    fq = fix[(fix.outcome == "quit")]
    top = fq[(fq.scope == "app") & _b(fq.is_fix_first)]
    market_top = fq[(fq.scope == "market_pooled") & _b(fq.is_fix_first)].iloc[0]
    top_class_n = top["item"].value_counts()

    def stat(section, metric, statistic):
        r = st_[(st_.section == section) & (st_.metric == metric) & (st_.statistic == statistic)]
        return r.iloc[0]

    placebo = st_[(st_.section == "placebo") & (st_.statistic == "fdr_alerts_per_shuffle")]
    return {
        "inv": mk.loc["involuntary"], "vol": mk.loc["voluntary"], "oth": mk.loc["other_problem"],
        "inv_largest": int((piv.idxmax(axis=1) == "involuntary").sum()), "n_apps": int(len(piv)),
        "gap": gap.loc["group_quit"], "gap_credit": gap.loc["group_credit_inv_quit"], "gap_silver": gap.loc["silver_group_quit"],
        "credit": credit, "bnpl_share": bnpl_share,
        "market_top": market_top, "n_ranked": int(len(top)), "n_clear": int(_b(top.fix_first_is_clear).sum()),
        "top_class": top_class_n.index[0], "top_class_apps": int(top_class_n.iloc[0]),
        "fdr": stat("alerts", "all", "fdr_alerts"), "tested": stat("alerts", "all", "tested_app_weeks"),
        # the 'all' row sums app-week x metric tests; every tested app-week is tested on all three metrics
        "tested_aw": stat("alerts", "quit", "tested_app_weeks"),
        "raw_rate": stat("alerts", "all", "raw_alert_rate"), "fdr_apps": stat("alerts", "all", "apps_with_fdr_alert"),
        "placebo_fdr": float(placebo["value"].sum()),
    }


# ---------------------------------------------------------------- render


def render(window: str) -> None:
    nb = _numbers()
    ui.section(
        "Why they leave",
        "لماذا يغادرون",
        "Which problems sit behind the reviews that say they are leaving, which problem to fix first in each app, "
        "and which weeks stood out against an app's own recent past. Problem reviews only; "
        f"same window as above ({window}).",
    )
    cr = nb["credit"]
    st.warning(
        "**Associations, not causes.** Every chart below compares what reviews say inside the same app; there is no "
        "customer-level data and no experiment. Credit decisions are **a lead, not a finding**: the model labels give "
        f"odds ratio {_or(cr.odds_ratio, cr.ci_lo, cr.ci_hi)} for a rage-quit, the silver labels "
        f"{_or(cr.silver_or, cr.silver_ci_lo, cr.silver_ci_hi)}. The voluntary-versus-involuntary gap is **fragile**: "
        f"moving credit decisions to the involuntary group takes it to "
        f"{_or(nb['gap_credit'].odds_ratio, nb['gap_credit'].ci_lo, nb['gap_credit'].ci_hi)}. "
        "Alert q-values are **screening scores**, not proof.",
        icon=":material/info:",
    )
    _tiles(nb)
    outcome = st.segmented_control("Exit outcome for the driver charts below", list(OUTCOMES), format_func=OUTCOMES.get,
                                   default="quit", key="why_outcome") or "quit"
    c1, c2 = st.columns([1.1, 1], gap="medium")
    with c1:
        _mix(outcome, window)
    with c2:
        _gap(outcome)
    c1, c2 = st.columns([1.1, 1], gap="medium")
    with c1:
        _drivers(outcome)
    with c2:
        _fix_market(outcome)
    _fix_apps(outcome)
    _cx(window)
    _alerts()
    _limits()


def _tiles(nb: dict) -> None:
    inv, gap, gcr, cr, mt = nb["inv"], nb["gap"], nb["gap_credit"], nb["credit"], nb["market_top"]
    with ui.chart_card(
        "Churn drivers and alerts at a glance",
        key="why_tiles",
        sql=SQL_CH,
        marts=C1_MARTS + ["mart_churn_alert_validation"],
        n=f"n = {ui.n_int(inv.n_problem_reviews)} problem reviews · {ui.n_int(nb['tested']['value'])} app-week tests "
          f"({ui.n_int(nb['tested_aw']['value'])} app-weeks × {len(METRICS)} metrics)",
        help="Each tile is rebuilt from the marts at load time; the drawer shows the C1 headline mart.",
    ):
        ui.tiles([
            {"k": "Involuntary-type problems", "k_ar": "أعطال خارجة عن إرادة العميل", "accent": GC["involuntary"],
             "v": f"{ui.pct(inv.share_of_problems)} <small>{ui.pct_ci(inv.share_of_problems_ci_lo, inv.share_of_problems_ci_hi)}</small>",
             "d": f"of problem reviews name a failed transfer or payment, a login lock or a crash. The largest group in "
                  f"{nb['inv_largest']} of {nb['n_apps']} apps.",
             "n": f"n = {ui.n_int(inv.n_problem_reviews)} problem reviews"},
            {"k": "Voluntary vs involuntary", "k_ar": "الطوعي مقابل غير الطوعي", "accent": GC["voluntary"],
             "v": f"{ui.num(gap.odds_ratio, 2)} <small>{ui.ci(gap.ci_lo, gap.ci_hi, 2)}</small>",
             "d": "odds ratio of a rage-quit, voluntary-type against involuntary-type, inside the same app. Fragile: "
                  f"{ui.ci(gap.ci_lo_jackknife_app, gap.ci_hi_jackknife_app, 2)} across apps, and "
                  f"{ui.num(gcr.odds_ratio, 2)} with credit counted as involuntary.",
             "n": f"n = {ui.n_int(gap.n_reviews)} problem reviews, {ui.n_int(gap.n_events)} quits"},
            {"k": "Credit decisions", "k_ar": "قرارات الائتمان", "accent": GC["voluntary"],
             "v": f"{ui.num(cr.odds_ratio, 2)} <small>{ui.ci(cr.ci_lo, cr.ci_hi, 2)}</small>",
             "d": "odds ratio against an unspecified complaint, the most exit-prone class. A lead, not a finding: silver "
                  f"labels give {_or(cr.silver_or, cr.silver_ci_lo, cr.silver_ci_hi)}, and {ui.pct(nb['bnpl_share'], 0)} "
                  "of these reviews come from the two BNPL apps.",
             "n": f"n = {ui.n_int(cr.n_in_term)} reviews, {ui.n_int(cr.events_in_term)} quits"},
            {"k": "Fix this first", "k_ar": "ابدأ الإصلاح هنا", "accent": GC["involuntary"],
             "v": f"{ui.esc(CLASS_SHORT[nb['top_class']])}",
             "d": f"tops the fix list in {nb['top_class_apps']} of the {nb['n_ranked']} apps with enough rage-quit reviews. "
                  f"Market-wide, {ui.esc(CLASS_SHORT[mt['item']])} sits behind {ui.pct(mt.paf)} "
                  f"{ui.pct_ci(mt.paf_ci_lo, mt.paf_ci_hi)} of them. The app's top class is clear in {nb['n_clear']} of the "
                  f"{nb['n_ranked']}.",
             "n": f"{nb['n_ranked']} apps with ≥ 20 quits · associational"},
            {"k": "Early-warning alerts", "k_ar": "إنذارات مبكرة", "accent": T.STATUS_RED,
             "v": f"{ui.n_int(nb['fdr']['value'])} <small>alerts</small>",
             "d": f"of {ui.n_int(nb['tested']['value'])} app-week tests pass the false-discovery cut, in "
                  f"{ui.n_int(nb['fdr_apps']['value'])} apps. Shuffled weeks still give about {nb['placebo_fdr']:.0f} per run, "
                  "so q-values are screening scores.",
             "n": "3 metrics · a look back, not live monitoring"},
        ], cols=5)
        with st.expander("The driver headlines as written in the mart (CH1–CH8)"):
            for r in data.q(SQL_CH).itertuples():
                st.markdown(f"**{r.headline_id.split('_')[0]}** · {r.statement}")


# ---------------------------------------------------------------- C1: mix, gap, class drivers, fix first


def _mix(outcome: str, window: str) -> None:
    mx = data.q(SQL_MIX)
    views = {"problems": "Problem reviews", "credit_inv": "Credit as involuntary",
             "exits": "Rage-quit reviews" if outcome == "quit" else "Quit-or-considering reviews"}
    view = st.session_state.get("why_mix_view") or "problems"
    if view == "problems":
        share, lo, hi, cnt, n, ok = ("share_of_problems", "share_of_problems_ci_lo", "share_of_problems_ci_hi",
                                     "group_count", "n_problem_reviews", "meets_min_cell_problems")
    elif view == "credit_inv":
        share = "share_of_problems_credit_as_involuntary"
        lo, hi = share + "_ci_lo", share + "_ci_hi"
        cnt, n, ok = "group_count_credit_as_involuntary", "n_problem_reviews", "meets_min_cell_problems"
    elif outcome == "quit":
        share, lo, hi, cnt, n, ok = ("share_of_quits", "share_of_quits_ci_lo", "share_of_quits_ci_hi",
                                     "group_quit_count", "n_quit_reviews", "meets_min_cell_quits")
    else:
        share, lo, hi, cnt, n, ok = ("share_of_exits", "share_of_exits_ci_lo", "share_of_exits_ci_hi",
                                     "group_exit_intent_count", "n_exit_intent_reviews", "meets_min_cell_exits")
    unit = {"problems": "problem reviews", "credit_inv": "problem reviews", "exits": NOUN[outcome]}[view]
    d = mx[mx["group"].isin(["involuntary", "voluntary", "other_problem"])].copy()
    d["row"] = d["app_name"].where(d.scope == "app", "All 18 apps")
    keep = d[(d.scope == "market_pooled") | _b(d[ok])]["row"].unique().tolist()
    dropped = sorted(set(d.loc[d.scope == "app", "row"]) - set(keep))
    d = d[d.row.isin(keep)]
    wide = d.pivot_table(index="row", columns="group", values=share, aggfunc="first")
    order = ["All 18 apps"] + wide.drop(index="All 18 apps").sort_values("involuntary", ascending=False).index.tolist()
    rows = pd.DataFrame({"row": order})
    for g, key in (("involuntary", "inv"), ("voluntary", "vol"), ("other_problem", "oth")):
        sub = d[d["group"] == g].set_index("row")
        rows[key] = rows.row.map(sub[share]).fillna(0.0)
        rows[f"{key}_txt"] = rows[key].map(lambda v: f"{v * 100:.0f}%" if v >= 0.09 else "")
        rows[f"{key}_tip"] = [
            f"{GL[g]}: {ui.pct(sub.loc[r, share])} {ui.pct_ci(sub.loc[r, lo], sub.loc[r, hi])} · "
            f"{ui.n_int(sub.loc[r, cnt])} of {ui.n_int(sub.loc[r, n])} {unit}" for r in rows.row]
    spec = charts.stacked_share(rows, cat="row", segments=[
        {"col": "inv", "label": "Involuntary-type: transfer, login, crash", "color": GC["involuntary"], "text": "inv_txt",
         "text_color": "#FFFFFF", "tip": "inv_tip"},
        {"col": "vol", "label": "Voluntary-type: fees, service, credit, missing feature", "color": GC["voluntary"],
         "text": "vol_txt", "text_color": T.INK, "tip": "vol_tip"},
        {"col": "oth", "label": "Unspecified problem", "color": GC["other_problem"], "text": "oth_txt", "text_color": T.INK,
         "tip": "oth_tip"},
    ], x_name=f"share of {unit}")
    market = d[(d.scope == "market_pooled") & (d["group"] == "involuntary")].iloc[0]
    with ui.chart_card(
        "Voluntary or involuntary problems",
        key="why_mix",
        sql=SQL_MIX,
        marts=["mart_churn_friction_mix"],
        n=f"n = {ui.n_int(market[n])} {unit} · {window}",
        help="Each review counts once, under its main problem. The split applies the voluntary / involuntary churn "
             "types to the problem a review names, not to churn events.",
    ):
        st.segmented_control("Mix view", list(views), format_func=views.get, default="problems", key="why_mix_view",
                             label_visibility="collapsed")
        ui.echart(spec, height=6 + 24 * len(rows) + 52, key=f"ec_why_mix_{view}_{outcome}",
                  alt="Stacked bars of involuntary-type, voluntary-type and unspecified problems per app, market first.")
        notes = ["Rows sorted by the involuntary share. Credit decisions sit in the voluntary group (the product works "
                 "and the reviewer judges the offer); the second view moves them to involuntary."]
        if view == "exits":
            nop = mx[(mx.scope == "market_pooled") & (mx["group"] == "no_problem")].iloc[0]
            nop_cnt = nop["group_quit_count" if outcome == "quit" else "group_exit_intent_count"]
            notes.append(f"{len(dropped)} apps with fewer than 20 {NOUN[outcome]} are left out. "
                         f"{ui.n_int(nop_cnt)} of the market's {ui.n_int(market[n])} names no problem and is not shown.")
        ui.note(" ".join(notes))


def _gap_rows(outcome: str) -> pd.DataFrame:
    g = data.q(SQL_GAP)
    g = g[g.outcome == outcome].set_index("model_id")
    o = outcome
    spec = [
        (f"group_{o}", "ci", "Primary: CI by app-week"),
        (f"group_{o}", "jack", "Primary: CI across apps"),
        (f"group_credit_inv_{o}", "ci", "Credit as involuntary"),
        (f"silver_group_{o}", "ci", "Silver labels"),
        (f"silver_group_credit_inv_{o}", "ci", "Silver, credit as involuntary"),
        (f"same_rows_model_group_{o}", "ci", "Model labels, silver rows"),
    ]
    rows = []
    for mid, kind, label in spec:
        r = g.loc[mid]
        lo, hi = (r.ci_lo_jackknife_app, r.ci_hi_jackknife_app) if kind == "jack" else (r.ci_lo, r.ci_hi)
        rows.append({"label": label, "model_id": mid, "or": r.odds_ratio, "lo": lo, "hi": hi,
                     "n_reviews": int(r.n_reviews), "n_events": int(r.n_events),
                     "sig": "above" if lo > 1 else "below" if hi < 1 else "ns",
                     "loao_min": r.or_loao_min, "loao_max": r.or_loao_max,
                     "clo": r.ci_lo_cluster_app, "chi": r.ci_hi_cluster_app})
    df = pd.DataFrame(rows)
    df["t1"] = ["odds ratio " + _or(v, a, b) for v, a, b in zip(df["or"], df.lo, df.hi)]
    df["t2"] = "n = " + df.n_reviews.map(ui.n_int) + " problem reviews, " + df.n_events.map(ui.n_int) + " " + EVENTS[outcome]
    df["est"] = [_or(v, a, b) for v, a, b in zip(df["or"], df.lo, df.hi)]
    df["n_reviews_s"] = df.n_reviews.map(ui.n_int)
    df["n_events_s"] = df.n_events.map(ui.n_int)
    return df


def _gap(outcome: str) -> None:
    df = _gap_rows(outcome)
    groups = [("above", "95% CI above 1: voluntary-type carries more " + EVENTS[outcome], GC["voluntary"]),
              ("ns", "95% CI includes 1", T.CONTEXT),
              ("below", "95% CI below 1: involuntary-type carries more " + EVENTS[outcome], GC["involuntary"])]
    groups = [g for g in groups if g[0] in set(df.sig)]
    x_min, x_max = charts.log2_extent(list(df.lo) + list(df.hi))
    spec = charts.dot_ci(df, cat="label", val="or", lo="lo", hi="hi", tips=["t1", "t2"], group="sig", groups=groups,
                         ref=1.0, ref_label="1 = no gap", x_name="odds ratio (log scale)",
                         x_fmt=None, include_zero=False, log=True, log_base=2, x_min=x_min, x_max=x_max)
    p = df.iloc[0]
    n_above = int((df.sig == "above").sum())
    with ui.chart_card(
        "Do voluntary problems carry more exits?",
        key="why_gap",
        sql=SQL_GAP,
        marts=["mart_churn_driver_models"],
        n=f"n = {ui.n_int(p.n_reviews)} problem reviews, {ui.n_int(p.n_events)} {EVENTS[outcome]} · 6 estimates",
        help="Logistic regression with app fixed effects: the odds of an exit statement when the main problem is "
             "voluntary-type, against involuntary-type, inside the same app.",
    ):
        ui.echart(spec, height=60 + 34 * len(df), key=f"ec_why_gap_{outcome}",
                  alt="Forest plot of six estimates of the voluntary versus involuntary odds ratio, with 95% intervals.")
        ui.note(f"<b>Fragile.</b> {n_above} of {len(df)} estimates have a 95% CI above 1. Leaving one app out moves the "
                f"primary estimate between {ui.num(p.loao_min, 2)} and {ui.num(p.loao_max, 2)}; clustering by app instead "
                f"of app-week gives {ui.ci(p.clo, p.chi, 2)}. Moving credit decisions to the involuntary group gives "
                f"{df.iloc[2].est}. The silver labels cover reviews picked to train and test the model, not a population "
                "sample. Primary = model labels with CIs clustered by app-week; across apps = leave-one-app-out jackknife.")
        ui.html_table(df, [("label", "Estimate", ""), ("est", "Odds ratio [95% CI]", "num"),
                           ("n_reviews_s", "Problem reviews", "num"), ("n_events_s", EVENTS[outcome].capitalize(), "num")])


def _drivers(outcome: str) -> None:
    cl = data.q(SQL_CLASS)
    ref = data.q(SQL_REF)
    ref = ref[ref.outcome == outcome].iloc[0]
    d = cl[(cl.outcome == outcome) & (cl.term != "other_problem")].reset_index(drop=True)
    rows = []
    for i, r in d.iterrows():
        short = CLASS_SHORT[r.term]
        rows.append({"label": short, "grp": r.term_group, "or": r.odds_ratio, "lo": r.ci_lo, "hi": r.ci_hi,
                     "t1": f"{r.term_label}, model labels: odds ratio {_or(r.odds_ratio, r.ci_lo, r.ci_hi)}",
                     "t2": f"{ui.n_int(r.events_in_term)} {EVENTS[outcome]} of {ui.n_int(r.n_in_term)} reviews "
                           f"({ui.pct(r.rate_in_term)}) · q {_q(r.q_value)}"})
        rows.append({"label": "silver labels" + "\u200b" * (i + 1), "grp": "silver", "or": r.silver_or,
                     "lo": r.silver_ci_lo, "hi": r.silver_ci_hi,
                     "t1": f"{r.term_label}, silver labels: odds ratio {_or(r.silver_or, r.silver_ci_lo, r.silver_ci_hi)}",
                     "t2": f"{ui.n_int(r.silver_events)} {EVENTS[outcome]} of {ui.n_int(r.silver_n)} silver reviews "
                           "(not a population sample)"})
    df = pd.DataFrame(rows)
    x_min, x_max = charts.log2_extent(list(df.lo) + list(df.hi))
    spec = charts.dot_ci(
        df, cat="label", val="or", lo="lo", hi="hi", tips=["t1", "t2"], group="grp",
        groups=[("involuntary", "Involuntary-type class", GC["involuntary"]),
                ("voluntary", "Voluntary-type class", GC["voluntary"]),
                ("silver", "Same class, silver labels", T.INK_2)],
        hollow=("silver",), ref=1.0, ref_label="1 = unspecified complaint",
        x_name="odds ratio against an unspecified complaint (log scale)", x_fmt=None, include_zero=False,
        log=True, log_base=2, x_min=x_min, x_max=x_max)
    spec["yAxis"]["data"] = [{"value": c, "textStyle": {"color": T.INK_2, "fontSize": 10}} if c.startswith("silver labels")
                             else c for c in spec["yAxis"]["data"]]
    tab = d.copy()
    tab["cls"] = tab.term_label
    tab["grp"] = tab.term_group.map(GL)
    tab["rate"] = tab.rate_in_term.map(ui.pct)
    tab["est"] = [_or(v, a, b) for v, a, b in zip(tab.odds_ratio, tab.ci_lo, tab.ci_hi)]
    tab["q"] = tab.q_value.map(_q)
    tab["n_s"] = tab.n_in_term.map(ui.n_int)
    tab["ev_s"] = tab.events_in_term.map(ui.n_int)
    tab["silver"] = [_or(v, a, b) for v, a, b in zip(tab.silver_or, tab.silver_ci_lo, tab.silver_ci_hi)]
    tab["fits"] = [f"ok|Same side in all {int(n)}" if bool(c) else f"warn|Not consistent ({int(n)} fits)"
                   for c, n in zip(tab.direction_consistent_all_fits.fillna(False), tab.n_fits.fillna(0))]
    cr = d[d.term == "credit_decision_limit"].iloc[0]
    with ui.chart_card(
        "Which problems go with leaving?",
        key="why_drivers",
        sql=SQL_CLASS + ";\n\n-- the reference class (unspecified complaint)\n" + SQL_REF,
        marts=["mart_churn_driver_models", "mart_churn_driver_robustness"],
        n=f"n = {ui.n_int(ref.n_reviews)} problem reviews, {ui.n_int(ref.n_events)} {EVENTS[outcome]} · "
          f"{ui.n_int(ref.n_clusters_primary)} app-week clusters",
        help="Logistic regression on problem reviews with app fixed effects; CIs clustered by app-week; q = "
             "Benjamini-Hochberg over the 7 classes. Hollow rings: the same model on the 4,850 silver labels.",
    ):
        ui.echart(spec, height=46 + 25 * len(df), key=f"ec_why_drivers_{outcome}",
                  alt="Forest plot of exit odds ratios per problem class, model labels and silver labels, log scale.")
        ui.note(f"Reference: an unspecified complaint ({RATE[outcome]} {ui.pct(ref.rate_in_term)}, "
                f"n = {ui.n_int(ref.n_in_term)}). <b>Credit decision is a lead, not a finding:</b> the model labels give "
                f"{_or(cr.odds_ratio, cr.ci_lo, cr.ci_hi)}, the silver labels {_or(cr.silver_or, cr.silver_ci_lo, cr.silver_ci_hi)}. "
                "The model's quit rule finds fewer quits inside specific complaints, so read directions and ranks more "
                "than sizes.")
        same = ", ".join(CLASS_SHORT[t] for t in tab.loc[tab.direction_consistent_all_fits.fillna(False).astype(bool), "term"])
        mixed = ", ".join(CLASS_SHORT[t] for t in tab.loc[~tab.direction_consistent_all_fits.fillna(False).astype(bool), "term"])
        n_fits = int(tab.n_fits.max())
        ui.note(f"Same side of 1 in all {n_fits} fits (model, silver, subsets): {same or 'none'}. "
                f"Not consistent: {mixed or 'none'}.")
        with st.expander("Table: odds ratios, silver labels and fit consistency"):
            tab["cls_s"] = tab.term.map(CLASS_SHORT)
            tab["ev_n"] = [f"{e} of {n} ({r})" for e, n, r in zip(tab.ev_s, tab.n_s, tab.rate)]
            ui.html_table(tab, [("cls_s", "Problem class", ""), ("ev_n", EVENTS[outcome].capitalize() + " of reviews", "num"),
                                ("est", "Odds ratio [95% CI]", "num"), ("q", "q", "num"),
                                ("silver", "Silver labels [95% CI]", "num"), ("fits", "Every fit", "pill")])


def _fix_market(outcome: str) -> None:
    fx = data.q(SQL_FIX)
    m = fx[(fx.outcome == outcome) & (fx.scope == "market_pooled")].copy()
    m["order"] = m.rank_actionable.fillna(99)
    m = m.sort_values("order").reset_index(drop=True)
    m["label"] = m["item"].map(CLASS_SHORT)
    m["grp"] = m["group"]
    m["t1"] = "share of " + NOUN[outcome] + ": " + m.paf.map(ui.pct) + " " + [ui.pct_ci(a, b) for a, b in zip(m.paf_ci_lo, m.paf_ci_hi)]
    m["t2"] = [f"rank {int(r)} (95% range {int(a)}–{int(b)})" if ui.is_num(r) else "not ranked: no specific problem"
               for r, a, b in zip(m.rank_actionable, m.rank_ci_lo, m.rank_ci_hi)]
    groups = [("involuntary", "Involuntary-type", GC["involuntary"]), ("voluntary", "Voluntary-type", GC["voluntary"]),
              ("other_problem", "Unspecified (not fixable as such)", GC["other_problem"])]
    spec = charts.dot_ci(m, cat="label", val="paf", lo="paf_ci_lo", hi="paf_ci_hi", tips=["t1", "t2"], group="grp",
                         groups=groups, x_name=f"share of {NOUN[outcome]} (attributable fraction)")
    total = int(m.events_app_total.iloc[0])
    with ui.chart_card(
        "Where exit reviews come from",
        key="why_fix_market",
        sql=SQL_FIX,
        marts=["mart_churn_fix_first"],
        n=f"n = {ui.n_int(total)} {NOUN[outcome]} · 18 apps · week-cluster bootstrap CIs",
        help="Population attributable fraction: the share of exit reviews that would not be there if reviews about the "
             "class had the app's no-problem exit rate. Each app keeps its own baseline; the market adds the apps' excess. "
             f"CIs: {m.paf_ci_method.iloc[0]}.",
    ):
        ui.echart(spec, height=60 + 30 * len(m), key=f"ec_why_fix_market_{outcome}",
                  alt="Dot plot of the attributable share of exit reviews per problem class, market-wide, with 95% intervals.")
        ui.note("Read it as where exit reviews come from, not as customers saved: the fraction assumes the link is "
                "causal and that no other problem takes its place. It grows with how common a problem is and how "
                "exit-prone it is.")


def _fix_apps(outcome: str) -> None:
    fx = data.q(SQL_FIX)
    a = fx[(fx.outcome == outcome) & (fx.scope == "app") & _b(fx.ranked)]
    tops = a[_b(a.is_fix_first)].set_index("app_name")
    runner = a[a.rank_actionable == 2].set_index("app_name")
    unranked = sorted(set(fx.loc[(fx.outcome == outcome) & (fx.scope == "app"), "app_name"]) - set(tops.index))
    tops = tops.sort_values("paf", ascending=False)
    rows, tab = [], []
    for app, t in tops.iterrows():
        label = f"{app} · {CLASS_SHORT[t['item']]}"
        ru = runner.loc[app] if app in runner.index else None
        rows.append({"label": label, "grp": t["group"], "paf": t.paf, "lo": t.paf_ci_lo, "hi": t.paf_ci_hi,
                     "t1": f"Fix first: {t.item_label}, {ui.pct(t.paf)} {ui.pct_ci(t.paf_ci_lo, t.paf_ci_hi)} of "
                           f"{ui.n_int(t.events_app_total)} {NOUN[outcome]}",
                     "t2": f"ranked first in {ui.pct(t.boot_share_rank1)} of bootstrap draws"})
        if ru is not None:
            rows.append({"label": label, "grp": "runner", "paf": ru.paf, "lo": float("nan"), "hi": float("nan"),
                         "t1": f"Runner-up: {ru.item_label}, {ui.pct(ru.paf)} {ui.pct_ci(ru.paf_ci_lo, ru.paf_ci_hi)}",
                         "t2": ""})
        share = float(t.boot_share_rank1)
        if bool(t.fix_first_is_clear):
            verdict = "ok|Clear"
        elif share >= CLEAR_CUT - BORDER_BAND:
            verdict = "warn|Borderline"
        else:
            verdict = "no|Not clear"
        tab.append({"app": app, "fix": CLASS_SHORT[t["item"]], "paf": f"{ui.pct(t.paf)} {ui.pct_ci(t.paf_ci_lo, t.paf_ci_hi)}",
                    "runner": f"{CLASS_SHORT[ru['item']]} ({ui.pct(ru.paf)})" if ru is not None else "",
                    "share": ui.pct(share), "verdict": verdict, "n": int(t.events_app_total)})
    df = pd.DataFrame(rows)
    groups = [("involuntary", "Fix first: involuntary-type class", GC["involuntary"]),
              ("voluntary", "Fix first: voluntary-type class", GC["voluntary"]),
              ("runner", "Runner-up class", T.INK_2)]
    groups = [g for g in groups if g[0] in set(df.grp)]
    spec = charts.dot_ci(df, cat="label", val="paf", lo="lo", hi="hi", tips=["t1", "t2"], group="grp", groups=groups,
                         hollow=("runner",), x_name=f"share of the app's {NOUN[outcome]}")
    spec["yAxis"]["data"] = list(dict.fromkeys(spec["yAxis"]["data"]))
    tdf = pd.DataFrame(tab)
    border = tdf[tdf.verdict.str.startswith("warn")]
    with ui.chart_card(
        "Fix this first, app by app",
        key="why_fix_apps",
        sql=SQL_FIX,
        marts=["mart_churn_fix_first"],
        n=f"{len(tops)} apps with ≥ 20 {NOUN[outcome]} · 2,000 bootstrap draws each",
        help="The actionable class with the largest attributable fraction in each app (unspecified problems excluded). "
             "Stability = the share of bootstrap draws, weeks resampled within the app, in which it ranks first.",
    ):
        c1, c2 = st.columns([1, 1.3], gap="medium")
        with c1:
            ui.echart(spec, height=60 + 32 * len(tops), key=f"ec_why_fix_apps_{outcome}",
                      alt="Dot plot of each app's fix-first class with its attributable share and the runner-up class.")
        with c2:
            ui.html_table(tdf, [("app", "App", ""), ("fix", "Fix first", ""), ("paf", "Share [95% CI]", "num"),
                                ("runner", "Runner-up", ""), ("share", "First in", "num"), ("verdict", "Verdict", "pill")])
        b_txt = ""
        if len(border):
            b_txt = (" Borderline: " + ", ".join(ui.esc(x) for x in border.app) + " sits within 1 point below that cut, "
                     "so another bootstrap seed can flip the flag.")
        ui.note(f"Share = attributable fraction of the app's {NOUN[outcome]}. First in = share of bootstrap draws in "
                f"which the class ranks first; clear = at least {CLEAR_CUT:.0%}.{b_txt} "
                f"{len(unranked)} apps have fewer than 20 {NOUN[outcome]} and are not ranked. Associational: these are "
                "the problems exit reviews name, not a forecast of saved customers.")


# ---------------------------------------------------------------- CX proxies


def _cx(window: str) -> None:
    cx = data.q(SQL_CX)
    ch = data.q(SQL_CH).set_index("headline_id")
    apps = cx[cx.scope == "app"].copy()
    mk = cx[cx.scope == "market_pooled"].iloc[0]
    groups = [(k, T.APP_TYPE_LABELS[k], c) for k, c in T.APP_TYPE_COLORS.items() if k in set(apps.app_type)]
    e = apps.sort_values("ces_proxy_share_of_reviews", ascending=False).copy()
    e["t1"] = "effort proxy " + e.ces_proxy_share_of_reviews.map(lambda v: ui.pct(v, 2)) + " " + [
        ui.pct_ci(a, b, 2) for a, b in zip(e.ces_proxy_share_of_reviews_ci_lo, e.ces_proxy_share_of_reviews_ci_hi)]
    e["t2"] = "n = " + e.n_reviews.map(ui.n_int) + " reviews · " + e.app_type.map(T.APP_TYPE_LABELS)
    spec_e = charts.dot_ci(e, cat="app_name", val="ces_proxy_share_of_reviews", lo="ces_proxy_share_of_reviews_ci_lo",
                           hi="ces_proxy_share_of_reviews_ci_hi", tips=["t1", "t2"], group="app_type", groups=groups,
                           ref=float(mk.ces_proxy_share_of_reviews), ref_label=f"All apps {ui.pct(mk.ces_proxy_share_of_reviews)}",
                           x_name="PROXY: share of reviews about unresolved service")
    s = apps.sort_values("csat_proxy_avg_stars", ascending=False).copy()
    s["t1"] = "satisfaction proxy " + s.csat_proxy_avg_stars.map(lambda v: f"{v:.2f}") + " stars " + [
        ui.ci(a, b, 2) for a, b in zip(s.csat_proxy_avg_stars_ci_lo, s.csat_proxy_avg_stars_ci_hi)]
    s["t2"] = "4–5 stars: " + s.csat_proxy_top2_share.map(ui.pct) + " · n = " + s.n_reviews.map(ui.n_int)
    spec_s = charts.dot_ci(s, cat="app_name", val="csat_proxy_avg_stars", lo="csat_proxy_avg_stars_ci_lo",
                           hi="csat_proxy_avg_stars_ci_hi", tips=["t1", "t2"], group="app_type", groups=groups,
                           ref=float(mk.csat_proxy_avg_stars), ref_label=f"All apps {mk.csat_proxy_avg_stars:.2f}",
                           x_name="PROXY: average Google Play stars (1 to 5)", x_fmt="{value}", include_zero=False,
                           x_min=1.0, x_max=5.0)
    with ui.chart_card(
        "Effort and satisfaction: review-based PROXIES",
        key="why_cx",
        sql=SQL_CX,
        marts=["mart_churn_cx_proxies", "mart_churn_headlines"],
        n=f"n = {ui.n_int(mk.n_reviews)} reviews · {window} · PROXIES, not CES or CSAT surveys",
        help="No survey was run. The effort proxy counts reviews whose main problem is unresolved customer service; "
             "the satisfaction proxy is the average store rating.",
    ):
        c1, c2 = st.columns(2, gap="medium")
        with c1:
            ui.echart(spec_e, height=520, key="ec_why_cx_effort",
                      alt="Dot plot of the customer-effort proxy per app with 95% intervals and the all-app line.")
        with c2:
            ui.echart(spec_s, height=520, key="ec_why_cx_stars",
                      alt="Dot plot of the satisfaction proxy, average store stars, per app with 95% intervals.")
        ui.note(f"<b>Proxies, labelled as such.</b> {ui.esc(mk.ces_proxy_label)}. {ui.esc(mk.csat_proxy_label)}. "
                "Reviews are self-selected and public, and store prompts move star ratings.")
        ui.note(f"<b>As written in the mart (CH7):</b> {ui.esc(ch.loc['CH7_cx_proxies', 'statement'])}")


# ---------------------------------------------------------------- C2: early-warning alerts


def _context(r, names: dict) -> str:
    """Short release / calendar / co-alert context for one alert (the full sentence is in the CSV: coincides_with)."""
    parts = []
    vers = [v.strip() for v in r.release_versions.split(";") if v.strip()] if isinstance(r.release_versions, str) else []
    if vers:
        more = f" +{len(vers) - 3}" if len(vers) > 3 else ""
        parts.append(("release " if len(vers) == 1 else "releases ") + ", ".join(vers[:3]) + more)
    parts += [label for flag, label in ((r.is_salary_week, "payday week"), (r.is_post_salary_week, "week after payday"),
                                        (r.is_ramadan_week, "Ramadan"), (r.is_eid_week, "Eid")) if ui.is_num(flag) and bool(flag)]
    others = [names.get(k.strip(), k.strip()) for k in (r.other_apps_alert_same_week or "").split(",") if k.strip()]
    if others:
        parts.append("also flagged: " + ", ".join(others))
    return " · ".join(parts)


def _alert_table(ev: pd.DataFrame, names: dict) -> pd.DataFrame:
    t = ev.copy()
    t["rank"] = t.rank_effect_fdr.astype(int)
    t["metric_l"] = t.metric.map(METRICS)
    t["week"] = pd.to_datetime(t.week_start).dt.strftime("%Y-%m-%d")
    t["obs"] = [f"{ui.pct(o)} vs {ui.pct(b)}" for o, b in zip(t.observed_rate, t.baseline_rate)]
    t["excess"] = [f"{ui.num(x, 1, signed=True)} {ui.ci(a, b, 1)}" for x, a, b in zip(t.excess_pts, t.excess_pts_ci_lo, t.excess_pts_ci_hi)]
    t["q"] = t.q_value.map(_q)
    t["n_s"] = t.n_reviews.map(ui.n_int)
    t["placebo"] = t.placebo_fdr_share.map(lambda v: ui.pct(v, 0))
    t["volume"] = t.volume_ratio_vs_baseline.map(lambda v: f"{v:.2f}×" if ui.is_num(v) else "")
    t["context"] = [_context(r, names) for r in t.itertuples()]
    return t


ALERT_COLS = [("rank", "#", "num"), ("app_name", "App", ""), ("metric_l", "Metric", ""), ("week", "Week of", "date"),
              ("n_s", "n", "num"), ("obs", "Observed vs baseline", "num"), ("excess", "Excess, pts [95% CI]", "num"),
              ("q", "q", "num"), ("placebo", "Placebo", "num"), ("volume", "Volume vs baseline", "num"),
              ("context", "Context (co-occurrence, not cause)", "")]


def _alerts() -> None:
    counts = data.q(SQL_ALERT_COUNTS)
    names = dict(zip(counts.app_key, counts.app_name))
    per_app = counts.groupby(["app_key", "app_name"], as_index=False)[["tested_weeks", "raw_alerts", "fdr_alerts"]].sum()
    per_app = per_app[per_app.tested_weeks > 0].sort_values(["fdr_alerts", "raw_alerts", "app_name"],
                                                            ascending=[False, False, True])
    apps = per_app.app_key.tolist()
    label = {r.app_key: f"{r.app_name} · {int(r.raw_alerts)} raw alerts, {int(r.fdr_alerts)} pass FDR" for r in per_app.itertuples()}
    best = counts[counts.app_key == apps[0]].sort_values(["fdr_alerts", "raw_alerts"], ascending=False).iloc[0]
    app = st.session_state.get("why_alert_app") or apps[0]
    app = app if app in apps else apps[0]
    metric = st.session_state.get("why_alert_metric") or best.metric
    metric = metric if metric in METRICS else best.metric
    sql = SQL_ALERT_WEEKS.format(app=data.lit(app, apps), metric=data.lit(metric, list(METRICS)))
    w = data.q(sql).copy()
    ev = data.q(SQL_ALERT_EVENTS)
    stt = data.q(SQL_ALERT_STATS)
    pay = data.q(SQL_PAYDAY_SHARE).iloc[0]
    tested = _b(w.is_tested)
    w["obs_plot"] = w.observed_rate.where(_b(w.meets_min_cell))
    w["fdr_pt"] = w.observed_rate.where(_b(w.is_alert_fdr))
    w["raw_pt"] = w.observed_rate.where(_b(w.is_alert_raw) & ~_b(w.is_alert_fdr))
    xs = pd.to_datetime(w.week_start).dt.strftime("%Y-%m-%d").tolist()
    ends = (pd.to_datetime(w.week_start) + pd.Timedelta(days=7)).dt.strftime("%Y-%m-%d").tolist()
    areas = []
    for a, b in charts.runs((~tested).tolist(), xs, ends):
        wide = (pd.Timestamp(b) - pd.Timestamp(a)).days >= 28
        areas.append([{"xAxis": a, "itemStyle": {"color": T.INK_2, "opacity": 0.07},
                       "label": {"show": wide, "position": "insideTop", "formatter": "not tested", "color": T.INK_2,
                                 "fontSize": 10}}, {"xAxis": b}])
    spec = charts.alert_weeks(w, x="week_start", y="obs_plot", base="baseline_rate", lo="band_lo", hi="band_hi",
                              raw="raw_pt", fdr="fdr_pt", mark_areas=areas, y_name=METRICS[metric].lower())
    spec["_legend"] = [charts.legend("Observed rate (weeks with n ≥ 20)", T.INK, "line"),
                       charts.legend("Baseline: the app's 12 earlier weeks, 1-week gap", T.INK_2, "dash"),
                       charts.legend("Expected range if nothing changed (central 90%)", charts.rgba(T.INK_2, 0.22), "band"),
                       charts.legend("Raw alert (p < 0.05)", T.STATUS_AMBER, "dot"),
                       charts.legend("FDR alert (q < 0.05)", T.STATUS_RED, "tri"),
                       charts.legend("Not tested (no baseline yet, or n < 20)", charts.rgba(T.INK_2, 0.12), "band")]
    fdr_all = ev[ev.alert_level == "fdr"].sort_values("rank_effect_fdr")
    tab = _alert_table(fdr_all, names)
    real = stt[(stt.section == "alerts") & (stt.metric == "all") & (stt.statistic == "fdr_alerts")].iloc[0]
    raw_rate = stt[(stt.section == "alerts") & (stt.metric == "all") & (stt.statistic == "raw_alert_rate")].iloc[0]
    placebo = float(stt[(stt.section == "placebo") & (stt.statistic == "fdr_alerts_per_shuffle")]["value"].sum())
    n_fdr, n_raw = int(_b(w.is_alert_fdr).sum()), int(_b(w.is_alert_raw).sum())
    with ui.chart_card(
        "Early-warning alerts: weeks that stood out",
        key="why_alerts",
        sql=sql + ";\n\n-- all alerts, ranked by effect size\n" + SQL_ALERT_EVENTS + ";\n\n-- validation and placebo\n" + SQL_ALERT_STATS,
        marts=["mart_churn_alert_weekly", "mart_churn_alert_events", "mart_churn_alert_validation"],
        n=f"{names[app]} · {METRICS[metric]}: n = {ui.n_int(w.n_reviews.sum())} reviews · {int(tested.sum())} tested "
          f"weeks · {n_raw} raw alerts, {n_fdr} pass FDR",
        help="Each week is tested against the app's own 12 earlier weeks (skipping the week just before) with a "
             "predictive beta-binomial test; FDR = Benjamini-Hochberg q < 0.05 within the metric, at least 3 events.",
    ):
        c1, c2 = st.columns([1.3, 1], gap="medium")
        with c1:
            st.selectbox("App", apps, index=apps.index(app), format_func=label.get, key="why_alert_app")
        with c2:
            st.segmented_control("Metric", list(METRICS), format_func=METRICS.get, default=best.metric,
                                 key="why_alert_metric")
        ui.echart(spec, height=380, key=f"ec_why_alerts_{app}_{metric}",
                  alt="Weekly rate for one app and metric with its baseline, the expected range, and alert markers.")
        ui.note(f"<b>q-values are screening scores, not proof.</b> Shuffling each app's weeks 200 times still leaves an average of "
                f"{placebo:.2f} FDR alerts per shuffle, against {ui.n_int(real['value'])} in the real order, and raw alerts "
                f"fire in {ui.pct(raw_rate['value'])} of app-week tests, close to the 5% that chance gives. The baseline uses "
                "only past weeks, but the false-discovery cut pools every week of the window: read this as a look back, "
                "not live monitoring.")
        st.markdown(f"**Top 10 of the {len(fdr_all)} FDR alerts, by effect size** (Cohen's h)")
        ui.html_table(tab.head(10), ALERT_COLS)
        ui.note(f"Context is co-occurrence, not cause: payday and the week after cover {ui.pct(pay.payday_share, 0)} of the "
                f"{ui.n_int(pay.n_weeks)} weeks, and several apps ship a release every week or two. Placebo = how often the "
                "week stays flagged when moved to a random week of the same app (high: extreme for the app at any time; "
                "low: it stands out only against the weeks just before it). A volume far from 1× can mean a change in who "
                "reviews.")
        with st.expander(f"All {len(fdr_all)} FDR alerts"):
            ui.html_table(tab, ALERT_COLS, scroll=True)


# ---------------------------------------------------------------- limits


def _limits() -> None:
    lm = data.q(SQL_LIMITS).copy()
    pill = {"proxy": "warn|Proxy only", "partial": "warn|Partial", "none": "no|Not possible here"}
    lm["here"] = lm.available_here.map(pill).fillna("")
    k = lm.available_here.value_counts()
    with ui.chart_card(
        "What we can't measure",
        key="why_limits",
        sql=SQL_LIMITS,
        marts=["mart_churn_limits"],
        n=f"{len(lm)} standard churn analyses · {int(k.get('none', 0))} not possible, {int(k.get('proxy', 0))} proxy only, "
          f"{int(k.get('partial', 0))} partial",
        help="App reviews hold no customer accounts, revenue, usage or survey answers.",
    ):
        ui.html_table(lm, [("analysis", "Analysis", ""), ("here", "Here", "pill"), ("what_we_have_instead", "What we have instead", ""),
                           ("why_not_equivalent", "Why it is not the same", "")], scroll=True)
