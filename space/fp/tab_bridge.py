"""Tab 3: Peak-load bridge (payment-failure complaints vs payday, POS-peak and Ramadan weeks)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import charts, data, ui
from . import tokens as T

SQL_WEEKLY = """SELECT week_start, failure_mean_prob, failure_mean_prob_ci_lo, failure_mean_prob_ci_hi,
       failure_mean_prob_trailing, n_reviews, n_apps, pos_value_sar_mn, bridge_event,
       is_salary_week, is_post_salary_week, is_ramadan_week, is_eid_week, is_pos_peak_week
FROM mart_review_bridge_weekly
WHERE scope = 'market_fixed_weight'
ORDER BY week_start"""

SQL_TESTS = """SELECT scope, contrast, model_spec, estimate, ci_lo, ci_hi, p_value, significant,
       n_weeks_in, n_app_weeks, n_reviews_in, n_reviews_out
FROM mart_review_bridge_peak_test
WHERE method = 'binomial_glm_logit'
ORDER BY contrast, scope, model_spec"""

SQL_APPS = """SELECT app_name, app_type, estimate, ci_lo, ci_hi, p_value, q_value, n_reviews_in, n_weeks_in
FROM mart_review_bridge_peak_test
WHERE scope = 'app_descriptive' AND contrast = 'post_salary_week'
ORDER BY estimate DESC"""

SQL_LOO = """SELECT contrast_label, model_spec, n_fits, n_fits_p_below_0_05, odds_ratio_min, odds_ratio_max,
       p_max, app_dropped_at_p_max_name
FROM space_bridge_leave_one_out
ORDER BY contrast, model_spec"""

CONTRAST = {"salary_week": "Payday week", "post_salary_week": "Week after payday", "pos_peak_week": "POS peak week",
            "ramadan_week": "Ramadan week", "eid_week": "Eid week"}
SCOPE = {"pooled_model": "main", "pooled_model_sensitivity": "without the 2 highest weeks",
         "pooled_model_robustness": "argmax counts"}


def render() -> None:
    ui.section(
        "Peak-load bridge",
        "جسر أوقات الذروة",
        "Do payment-failure complaints rise in the weeks when card spending peaks? The review side is the mean calibrated "
        "probability that a review reports a failed transfer, payment or card, per app-week inside the common window; the "
        "spending side is SAMA's weekly POS value. Results are associations, not causes.",
    )
    loo = data.q(SQL_LOO)
    post = loo[(loo.contrast_label == "Week after payday") & (loo.model_spec == "month_fe")].iloc[0]
    tests = data.q(SQL_TESTS)

    def t(contrast, spec, scope="pooled_model"):
        r = tests[(tests.contrast == contrast) & (tests.scope == scope) & tests.model_spec.str.startswith(spec)]
        return r.iloc[0] if len(r) else None

    pw, pay, peak, ram = t("post_salary_week", "month_fe"), t("salary_week", "month_fe"), t("pos_peak_week", "month_fe"), t("ramadan_week", "spline")
    st.warning(
        f"**The week-after-payday effect is driven by Barq.** Pooled over 18 apps, failure complaints are higher in the week after "
        f"payday (OR {pw.estimate:.2f} [{pw.ci_lo:.2f}, {pw.ci_hi:.2f}], p = {pw.p_value:.3f}), but with Barq left out, "
        f"p = {post.p_max:.2f}. It keeps p < 0.05 in {int(post.n_fits_p_below_0_05)} of {int(post.n_fits)} leave-one-app-out fits, "
        f"all except the one without Barq. The payday week itself is not significant (OR {pay.estimate:.2f}, p = {pay.p_value:.3f}) "
        f"and leans on Al Rajhi. Ramadan weeks show no detectable effect (OR {ram.estimate:.2f} [{ram.ci_lo:.2f}, {ram.ci_hi:.2f}]).",
        icon=":material/info:",
    )
    _weekly()
    c1, c2 = st.columns([1.15, 1], gap="medium")
    with c1:
        _forest(tests)
    with c2:
        _apps()
    _loo(loo)


def _weekly() -> None:
    w = data.q(SQL_WEEKLY).copy()
    xs = w.week_start.dt.strftime("%Y-%m-%d").tolist()
    ends = (w.week_start + pd.Timedelta(days=7)).dt.strftime("%Y-%m-%d").tolist()
    after = charts.runs(w.is_post_salary_week.fillna(False).astype(bool).tolist(), xs, ends)
    ram = charts.runs((w.is_ramadan_week.fillna(False) | w.is_eid_week.fillna(False)).astype(bool).tolist(), xs, ends)
    c_after, c_ram = T.CAL_COLORS["post_salary_week"], T.CAL_COLORS["ramadan"]
    areas = charts.band_areas(after, c_after, 0.16) + charts.band_areas(ram, c_ram, 0.10)
    w["ci_width"] = w["failure_mean_prob_ci_hi"] - w["failure_mean_prob_ci_lo"]
    band = {"type": "line", "stack": "ci", "stackStrategy": "all", "showSymbol": False, "symbol": "none", "lineStyle": {"width": 0},
            "tooltip": {"show": False}, "silent": True, "xAxisIndex": 0, "yAxisIndex": 0}
    spec = {
        "dataset": {"source": w},
        "tooltip": {"trigger": "axis"},
        "axisPointer": {"link": [{"xAxisIndex": "all"}]},
        "grid": [{"left": 58, "right": 24, "top": 28, "height": "47%", "outerBoundsMode": "none"},
                 {"left": 58, "right": 24, "top": "67%", "bottom": 28, "outerBoundsMode": "none"}],
        "xAxis": [{"type": "time", "gridIndex": 0, "axisLabel": {"show": False}},
                  {"type": "time", "gridIndex": 1, "axisLabel": {"hideOverlap": True}}],
        "yAxis": [{"type": "value", "gridIndex": 0, "scale": True, "axisLabel": {"formatter": "percent"},
                   "splitLine": {"lineStyle": {"color": T.GRID}}, "name": "mean P(transfer fail)", "nameTextStyle": {"align": "left"}},
                  {"type": "value", "gridIndex": 1, "scale": True, "axisLabel": {"formatter": "compact"},
                   "splitLine": {"lineStyle": {"color": T.GRID}}, "name": "POS value, SAR mn", "nameTextStyle": {"align": "left"}}],
        "series": [
            {**band, "encode": {"x": "week_start", "y": "failure_mean_prob_ci_lo"}},
            {**band, "encode": {"x": "week_start", "y": "ci_width"}, "areaStyle": {"color": T.INK, "opacity": 0.10}},
            {"type": "line", "name": "Payment-failure index", "xAxisIndex": 0, "yAxisIndex": 0,
             "encode": {"x": "week_start", "y": "failure_mean_prob", "tooltip": ["failure_mean_prob", "failure_mean_prob_ci_lo", "failure_mean_prob_ci_hi"]},
             "showSymbol": False, "lineStyle": {"width": 2, "color": T.INK}, "itemStyle": {"color": T.INK}, "z": 3,
             "tooltip": {"valueFormatter": "percent"}, "markArea": {"silent": True, "data": areas}},
            {"type": "line", "name": "POS value, SAR mn", "xAxisIndex": 1, "yAxisIndex": 1, "encode": {"x": "week_start", "y": "pos_value_sar_mn"},
             "showSymbol": False, "lineStyle": {"width": 2, "color": T.TEAL}, "itemStyle": {"color": T.TEAL},
             "tooltip": {"valueFormatter": "%,.0f"}, "markArea": {"silent": True, "data": areas}},
        ],
        "_legend": [charts.legend("Payment-failure index (all apps, fixed weights)", T.INK, "line"),
                    charts.legend("its 95% CI", charts.rgba(T.INK, 0.12), "band"),
                    charts.legend("POS value, SAR mn", T.TEAL, "line"),
                    charts.legend("Week after payday", charts.rgba(c_after, 0.30), "band"),
                    charts.legend("Ramadan or Eid week", charts.rgba(c_ram, 0.22), "band")],
    }
    with ui.chart_card(
        "Failure complaints and card spending, week by week",
        key="bridge_weekly",
        sql=SQL_WEEKLY,
        marts=["mart_review_bridge_weekly"],
        n=f"n = {ui.n_int(w.n_reviews.sum())} reviews · {len(w)} Sun–Sat weeks · 18 apps",
        help="Top: market payment-failure index with fixed app weights (so app mix cannot move it) and its 95% CI. Bottom: SAMA weekly POS value. Same weeks, separate scales.",
    ):
        ui.echart(spec, height=480, key="ec_bridge_weekly",
                  alt="Two aligned panels: weekly payment-failure complaint index with a 95% band, and weekly POS spending, with shaded event weeks.")
        ui.note("Wallets dominate this complaint class and Barq's share of reviews grew sharply, which is why the market line uses fixed app weights.")


def _forest(tests: pd.DataFrame) -> None:
    d = tests.copy()
    d["spec"] = d["model_spec"].str.split(":").str[0]
    d["label"] = d["contrast"].map(CONTRAST) + " · " + d["spec"].map({"month_fe": "month FE", "spline": "spline"}) + \
        d["scope"].map(lambda s: "" if s == "pooled_model" else f" · {SCOPE[s]}")
    order = {"post_salary_week": 0, "salary_week": 1, "pos_peak_week": 2, "ramadan_week": 3, "eid_week": 4}
    d["o1"] = d["contrast"].map(order)
    d["o2"] = d["scope"].map({"pooled_model": 0, "pooled_model_sensitivity": 1, "pooled_model_robustness": 2})
    d = d.sort_values(["o1", "o2", "spec"]).reset_index(drop=True)
    d["sig"] = d["significant"].fillna(False).astype(bool).map({True: "sig", False: "ns"})
    d["t1"] = [f"OR {e:.3f} [{a:.3f}, {b:.3f}] · p = {p:.3f}" for e, a, b, p in zip(d.estimate, d.ci_lo, d.ci_hi, d.p_value)]
    d["t2"] = "event weeks: " + d["n_weeks_in"].map(ui.n_int) + " · app-weeks: " + d["n_app_weeks"].map(ui.n_int)
    spec = charts.dot_ci(d, cat="label", val="estimate", lo="ci_lo", hi="ci_hi", tips=["t1", "t2"], group="sig",
                         groups=[("sig", "p < 0.05", T.TEAL), ("ns", "not significant", T.CONTEXT)], ref=1.0, ref_label="OR 1",
                         x_name="odds ratio vs the other weeks (log scale)", x_fmt=None, include_zero=False, log=True,
                         x_min=0.8, x_max=1.45)
    with ui.chart_card(
        "Odds ratios by week type",
        key="forest",
        sql=SQL_TESTS,
        marts=["mart_review_bridge_peak_test"],
        n=f"n = {ui.n_int(d[d.scope == 'pooled_model'].n_app_weeks.max())} app-weeks, 18 apps · binomial GLM, cluster-robust by week",
        help="App fixed effects plus month fixed effects or a time spline. Sensitivity drops the 2 highest-failure weeks (2025-08-03, 2025-08-31); robustness uses argmax counts.",
    ):
        ui.echart(spec, height=70 + 26 * len(d), key="ec_forest",
                  alt="Forest plot of odds ratios with 95% intervals for payday, post-payday, POS-peak, Ramadan and Eid weeks.")
        ui.note("Non-significance is a valid result. Without the two highest-failure weeks the week-after-payday OR falls to 1.08 (p = 0.15).")


def _apps() -> None:
    a = data.q(SQL_APPS).copy()
    a["sig"] = ["up" if lo > 0 else "down" if hi < 0 else "ns" for lo, hi in zip(a.ci_lo, a.ci_hi)]
    a["t1"] = [f"{e:+.2f} pts [{lo:+.2f}, {hi:+.2f}] · q = {q:.2f}" for e, lo, hi, q in zip(a.estimate, a.ci_lo, a.ci_hi, a.q_value)]
    a["t2"] = "n = " + a["n_reviews_in"].map(ui.n_int) + " reviews in " + a["n_weeks_in"].map(ui.n_int) + " weeks after payday"
    spec = charts.dot_ci(a, cat="app_name", val="estimate", lo="ci_lo", hi="ci_hi", tips=["t1", "t2"], group="sig",
                         groups=[("up", "Higher after payday", T.DIV_NEG), ("down", "Lower", T.DIV_POS), ("ns", "No clear difference", T.CONTEXT)],
                         ref=0.0, ref_label="0", x_name="difference in mean P(transfer fail), pts", x_fmt="{value}")
    with ui.chart_card(
        "Week after payday, app by app",
        key="bridge_apps",
        sql=SQL_APPS,
        marts=["mart_review_bridge_peak_test"],
        n=f"n = {ui.n_int(a.n_reviews_in.sum())} reviews in post-payday weeks · 18 apps",
        help="Welch tests at review level (optimistic intervals), BH across apps. Descriptive only.",
    ):
        ui.echart(spec, height=70 + 26 * len(a), key="ec_bridge_apps",
                  alt="Dot plot per app of the change in failure complaints in the week after payday; Barq stands out.")


def _loo(loo: pd.DataFrame) -> None:
    d = loo.copy()
    d["spec"] = d["model_spec"].map({"month_fe": "month FE", "spline": "spline"})
    d["or_range"] = [f"{a:.2f} – {b:.2f}" for a, b in zip(d.odds_ratio_min, d.odds_ratio_max)]
    d["sig"] = [f"{int(k)} of {int(n)}" for k, n in zip(d.n_fits_p_below_0_05, d.n_fits)]
    d["pmax"] = d["p_max"].map(lambda v: f"{v:.3f}")
    with ui.chart_card(
        "Leave one app out",
        key="loo",
        sql=SQL_LOO,
        marts=["space_bridge_leave_one_out"],
        n="18 refits per row, each without one app",
        help="From the review-mart build checks: the same model refitted 18 times, each time without one app. "
             "Largest p is the highest p-value across the 18 fits.",
    ):
        ui.html_table(d, [("contrast_label", "Week type", ""), ("spec", "Model", ""), ("or_range", "OR range", "num"),
                          ("sig", "Fits with p < 0.05", "num"), ("pmax", "Largest p", "num"),
                          ("app_dropped_at_p_max_name", "App left out at the largest p", "")])
