"""Masthead: bilingual title and the signature "two clocks" calendar weave."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import charts, data, ui
from . import tokens as T

SQL_WEAVE = """SELECT week_start,
       year(week_start + INTERVAL 3 DAY) AS year_mid,
       CAST(floor((dayofyear(week_start + INTERVAL 3 DAY) - 1) / 7) + 1 AS INTEGER) AS week_of_year,
       bridge_event, is_future, calendar_projected, in_review_common_window, pos_value_sar_mn
FROM mart_bridge_calendar_weeks
ORDER BY week_start"""

EVENT = {
    "salary_week": (4, "Payday week"),
    "post_salary_week": (3, "Week after payday"),
    "ramadan": (2, "Ramadan"),
    "ramadan_last10": (2, "Ramadan"),
    "eid_fitr_holiday": (1, "Eid and Hajj season"),
    "eid_adha_holiday": (1, "Eid and Hajj season"),
    "pre_eid_adha": (1, "Eid and Hajj season"),
    "post_eid_fitr": (1, "Eid and Hajj season"),
    "normal": (0, "Other week"),
}


def render() -> None:
    st.html(
        '<header class="fp-mast">'
        '<div>'
        '<div class="fp-eyebrow"><b>Saudi FinPulse</b> · portfolio analysis · aggregates only</div>'
        '<h1 class="fp-title">Why customers leave Saudi banking apps, and how <em>two calendars</em> move card spending</h1>'
        '<p class="fp-lede">18 bank, digital-bank, wallet and BNPL apps; 62,559 Google Play reviews in one common window; SAMA '
        'point-of-sale data since 2016. Every number carries its n and an interval, and every chart opens its SQL.</p>'
        '<div class="fp-meta"><span>Reviews: Mar 2025 – Nov 2026</span> · <span>POS: 2016 – 2026</span> · <span>Calendars: 2015 – 2027</span> · '
        '<span>Labels: MARBERTv2 trained on Claude labels</span> · <span>Data as of 23 Dec 2026</span></div>'
        '</div>'
        '<div class="fp-ar" dir="rtl" lang="ar">'
        '<div class="fp-eyebrow" style="letter-spacing:0">النبض المالي السعودي · أرقام مجمّعة فقط</div>'
        '<h2 class="fp-title">لماذا يترك العملاء تطبيقات البنوك السعودية، وكيف يحرّك التقويمان الهجري والميلادي إنفاق البطاقات</h2>'
        '<p class="fp-lede">18 تطبيقًا لبنوك ومحافظ رقمية وخدمات تقسيط، و62,559 مراجعة على Google Play في نافذة زمنية موحّدة، '
        'وبيانات نقاط البيع من البنك المركزي السعودي منذ 2016.</p>'
        '</div>'
        '</header>'
    )
    _weave()


def _weave() -> None:
    w = data.q(SQL_WEAVE).copy()
    w["code"] = w["bridge_event"].map(lambda e: EVENT.get(e, (0, "Other week"))[0])
    w["event"] = w["bridge_event"].map(lambda e: EVENT.get(e, (0, "Other week"))[1])
    w["year"] = w["year_mid"].astype(str)
    w["week"] = w["week_of_year"].astype(str)
    w["lbl"] = ""
    w["t1"] = "week of " + pd.to_datetime(w["week_start"]).dt.strftime("%d %b %Y") + " · " + w["event"]
    w["t2"] = [("projected calendar" if p else (f"POS value {v:,.0f} SAR mn" if ui.is_num(v) else "no POS value yet"))
               for p, v in zip(w.calendar_projected.fillna(False), w.pos_value_sar_mn)]
    years = sorted(w["year"].unique())
    weeks = [str(i) for i in range(1, 54)]
    spec = charts.heatmap(
        w, x="week", y="year", value="code", label="lbl", tips=["t1", "t2"], x_order=weeks, y_order=years, title_cat="year",
        pieces=[{"value": 4, "label": "Payday week", "color": T.CAL_COLORS["salary_week"]},
                {"value": 3, "label": "Week after payday", "color": T.CAL_COLORS["post_salary_week"]},
                {"value": 2, "label": "Ramadan", "color": T.CAL_COLORS["ramadan"]},
                {"value": 1, "label": "Eid and Hajj season", "color": T.CAL_COLORS["eid"]},
                {"value": 0, "label": "Other week", "color": T.CAL_COLORS["normal"]}],
    )
    spec["xAxis"]["position"] = "bottom"
    spec["xAxis"]["name"] = "week of the Gregorian year"
    spec["xAxis"]["nameLocation"] = "middle"
    spec["xAxis"]["nameGap"] = 24
    spec["xAxis"]["axisLabel"] = {"interval": 3, "color": T.INK_2, "fontSize": 10}
    spec["grid"] = {"left": charts.cat_left(years, 11), "right": 12, "top": 8, "bottom": 44, "outerBoundsMode": "none"}
    spec["series"][0]["label"]["show"] = False
    spec["series"][0]["itemStyle"] = {"borderColor": T.PAPER, "borderWidth": 1}
    # A10: outline the review window, one rectangle per year row it covers. On category axes a markArea joins band
    # centres (a one-row rectangle has no height) and on the heatmap series it is recoloured by the visualMap, so the
    # rectangles sit on an empty helper series bound to a hidden value-axis pair laid over the same grid: with
    # min 0.5 and max n + 0.5, cell k spans k - 0.5 .. k + 0.5 on both axes.
    win = w[w.in_review_common_window.fillna(False).astype(bool)]
    areas = [[{"xAxis": int(g.week_of_year.min()) - 0.5, "yAxis": years.index(y) + 0.5},
              {"xAxis": int(g.week_of_year.max()) + 0.5, "yAxis": years.index(y) + 1.5}]
             for y, g in win.groupby("year", sort=True)]
    if areas:
        hidden = {"show": False, "axisLine": {"show": False}, "axisTick": {"show": False}, "axisLabel": {"show": False},
                  "splitLine": {"show": False}}
        spec["xAxis"] = [spec["xAxis"], {"type": "value", "min": 0.5, "max": len(weeks) + 0.5, **hidden}]
        spec["yAxis"] = [spec["yAxis"], {"type": "value", "min": 0.5, "max": len(years) + 0.5, "inverse": True, **hidden}]
        spec["series"].append({
            "type": "scatter", "data": [], "xAxisIndex": 1, "yAxisIndex": 1, "silent": True, "tooltip": {"show": False},
            "z": 5,
            # markArea z defaults to 1, under the heatmap cells (z 2)
            "markArea": {"z": 10, "silent": True,
                         "itemStyle": {"color": "rgba(0,0,0,0)", "borderColor": T.INK, "borderWidth": 2},
                         "label": {"show": False}, "data": areas},
        })
        spec["_legend"] = spec.get("_legend", []) + [charts.legend("Review window (churn and bridge tabs)", T.INK, "outline")]
    with ui.chart_card(
        "Two clocks · ساعتان",
        key="weave",
        sql=SQL_WEAVE,
        marts=["mart_bridge_calendar_weeks"],
        n=f"n = {len(w)} Sun–Sat weeks, {years[0]}–{years[-1]} · 2027 uses projected calendars",
        help="Each cell is one week; rows are years. Hijri events take priority when a week has both.",
    ):
        ui.echart(spec, height=charts.heatmap_height(spec, len(years), 24), key="ec_weave",
                  alt="Year by week grid: payday weeks form fixed columns since 2018 while the Ramadan band drifts about 11 days earlier each year.")
        ui.note("Paydays followed the Hijri month until late 2016, a solar calendar in 2016–17 and the Gregorian 27th since 2018, so "
                "their columns lock in place; Ramadan's band drifts about 11 days earlier every year. The churn and bridge tabs use "
                "the review window from March 2025 to November 2026 (outlined in rows 2025 and 2026).")
