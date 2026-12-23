"""Assertions for calendar tables. Run: .venv\Scripts\python.exe scripts\test_calendar.py"""
import datetime as dt
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
C = ROOT / "data" / "processed" / "calendar"
d = pd.read_parquet(C / "cal_daily.parquet")
w = pd.read_parquet(C / "cal_weekly.parquet")
m = pd.read_parquet(C / "cal_monthly.parquet")
ev = pd.read_parquet(C / "cal_events.parquet")
D = lambda s: pd.Timestamp(s)
row = lambda s: d[d.date == D(s)].iloc[0]

# structure
assert len(d) == (dt.date(2027, 12, 31) - dt.date(2015, 1, 1)).days + 1
assert d.date.is_unique and d.date.is_monotonic_increasing
assert d.hijri_umm_al_qura_note.str.contains("1 day").all()

# Ramadan first day (Saudi Supreme Court / Royal Court announcements; SPA)
RAMADAN_START = {2018: "2018-05-17", 2019: "2019-05-06", 2020: "2020-04-24", 2021: "2021-04-13",
                 2022: "2022-04-02", 2023: "2023-03-23", 2024: "2024-03-11", 2025: "2025-03-01",
                 2026: "2026-02-18"}
for y, s in RAMADAN_START.items():
    r = d[(d.year == y) & d.is_ramadan]
    assert r.date.min() == D(s), (y, r.date.min(), s)
    assert row(s).ramadan_day_num == 1
assert row("2025-03-29").ramadan_day_num == 29 and not row("2025-03-30").is_ramadan
# Eid al-Fitr day 1 (1 Shawwal): 2018 Jun15, 2025 Mar30, 2026 Mar20 verified online
for s in ["2018-06-15", "2025-03-30", "2026-03-20"]:
    r = row(s); assert r.hijri_month == 10 and r.hijri_day == 1 and r.is_eid_fitr_holiday and not r.is_ramadan
# Fitr window rule: 29 Ramadan -> 4 Shawwal  (2025: Mar 29 .. Apr 2)
f = d[(d.year == 2025) & d.is_eid_fitr_holiday].date
assert f.min() == D("2025-03-29") and f.max() == D("2025-04-02")
# Eid al-Adha 10 Dhu al-Hijjah: 2025-06-06, 2026-05-27 (MoF notes 27 May 2026 = 10 DhH)
for s in ["2025-06-06", "2026-05-27"]:
    r = row(s); assert r.hijri_month == 12 and r.hijri_day == 10 and r.is_eid_adha_holiday and r.is_hajj_days
a = d[(d.year == 2025) & d.is_eid_adha_holiday].date
assert a.min() == D("2025-06-05") and a.max() == D("2025-06-09")
assert (d[(d.year == 2025) & d.is_hajj_days].date.min() == D("2025-06-04"))
assert d[d.is_hajj_days].groupby("year").size().le(6).all()
# AUDIT-C: announced Dhu al-Hijjah 1436/1437 (Supreme Court) override Umm al-Qura (+1 day)
for s in ["2015-09-24", "2016-09-12"]:
    r = row(s); assert r.is_eid_adha_holiday and r.is_hajj_days and r.is_dhul_hijjah_first10
for y, a0, a1, h0 in [(2015, "2015-09-23", "2015-09-27", "2015-09-22"), (2016, "2016-09-11", "2016-09-15", "2016-09-10")]:
    a = d[(d.year == y) & d.is_eid_adha_holiday].date
    assert a.min() == D(a0) and a.max() == D(a1), (y, a.min(), a.max())
    assert d[(d.year == y) & d.is_hajj_days].date.min() == D(h0)
    assert d[(d.year == y) & d.is_dhul_hijjah_first10].date.max() == D(a0) + pd.Timedelta(days=1)

# weekend: Fri+Sat
assert row("2025-06-06").is_weekend_ksa and row("2025-06-07").is_weekend_ksa
assert not row("2025-06-05").is_weekend_ksa and not row("2025-06-08").is_weekend_ksa

# Fixed holidays
assert row("2024-09-23").is_national_day
assert row("2022-02-22").is_founding_day and not row("2021-02-22").is_founding_day

# payday rule: MoF 2026 schedule (ajel.sa/guide/salaries/payment-date quoting MoF)
MOF_2026 = ["2026-01-27", "2026-02-26", "2026-03-26", "2026-04-27", "2026-05-24", "2026-06-28",
            "2026-07-27", "2026-08-27", "2026-09-27", "2026-10-27", "2026-11-26", "2026-12-27"]
got = d[d.is_gov_payday & (d.year == 2026)].date.dt.strftime("%Y-%m-%d").tolist()
assert got == MOF_2026, got
# exactly one payday per month from Oct 2016, none before
pp = d[d.is_gov_payday]
assert pp.date.min() >= D("2016-10-01") and (pp.groupby(["year", "month"]).size() == 1).all()
assert pp.groupby(["year", "month"]).ngroups == len(d[d.date >= "2016-10-01"].groupby(["year", "month"]))
# shifted months: Fri 27th -> Thu ; Sat 27th -> Sun 28th
assert row("2025-09-28").is_gov_payday and row("2025-09-27").payday_weekend_shift
assert row("2025-06-26").is_gov_payday and row("2025-06-27").payday_weekend_shift
assert row("2025-08-27").is_gov_payday and not row("2025-08-27").payday_weekend_shift
assert (d[d.is_gov_payday].is_salary_window | True).all()
assert row("2025-03-25").is_salary_window and not row("2025-03-24").is_salary_window
# AUDIT-C: official MoF pay dates. 2016-10..2017-12 = 5th of the solar Burj month (MoF 2016-10-16; no weekend
# shift); 2017-06 royal directive (23 Ramadan); from 2018 the 27th rule; no generic Eid shift (MoF 2020/2023 tables).
MOF_DATES = {"2016-10": "2016-10-27", "2016-11": "2016-11-26", "2017-05": "2017-05-26", "2017-06": "2017-06-18",
             "2018-12": "2018-12-27", "2020-03": "2020-03-26", "2020-05": "2020-05-27", "2023-06": "2023-06-27"}
for ym, s in MOF_DATES.items():
    y, mo = map(int, ym.split("-"))
    got = d[d.is_gov_payday & (d.year == y) & (d.month == mo)].date
    assert len(got) == 1 and got.iloc[0] == D(s), (ym, got.tolist(), s)
    assert d[(d.year == y) & (d.month == mo)].month_payday_date.iloc[0] == D(s)
assert set(d.payday_rule) == {"hijri_25th_approx", "solar_burj_5th", "gregorian_27th"}
burj = d[d.payday_rule == "solar_burj_5th"].date
assert burj.min() == D("2016-10-01") and burj.max() == D("2017-12-31")
assert (d[d.payday_rule == "hijri_25th_approx"].payday_regime == "hijri_approx").all()

# school
assert d[d.is_back_to_school_week & (d.year == 2025)].date.min() == D("2025-08-24")
assert d[d.is_back_to_school_week & (d.year == 2024)].date.min() == D("2024-08-18")
# FIX-C: 2015/2016 starts documented (MoE / Arab News); 2027 start is the MoE plan (projected -> one level lower)
assert d[d.is_back_to_school_week & (d.year == 2015)].date.min() == D("2015-08-23")
assert d[d.is_back_to_school_week & (d.year == 2016)].date.min() == D("2016-09-18")
assert set(d.school_date_confidence) <= {"high", "medium", "low", "none"} and "unknown" not in set(d.school_date_confidence)
assert row("2027-08-22").school_date_confidence == "medium" and row("2015-08-23").school_date_confidence == "high"

# FIX-C: K-12 school calendar (data/reference/calendar/school_calendar.csv, MoE academic calendars)
st = pd.read_parquet(C / "cal_school_terms.parquet")
assert {"academic_year", "structure", "item", "name", "scope", "start_date", "end_date", "projected", "confidence",
        "source_url"} <= set(st.columns) and st.source_url.str.startswith("http").all()
assert set(st.confidence) <= {"high", "medium", "low"}
assert st[st.projected].academic_year.isin(["2020/21", "2027/28"]).all()   # 2020 ND row (inferred) + 2027/28 plan
assert not (d.is_school_day & d.is_weekend_ksa).any() and not (d.is_school_day & d.is_school_break).any()
assert not (d.is_school_remote & ~d.is_school_day).any()
assert d.academic_year.notna().all() and d.school_structure.notna().all()
assert (d.school_break_name.notna() == d.is_school_break).all()
# structure: 2 semesters until 2020/21, 3 terms 2021/22-2024/25, 2 semesters again from 2025/26
STRUCT = {"2015/16": "two_semester", "2020/21": "two_semester", "2021/22": "three_term", "2024/25": "three_term",
          "2025/26": "two_semester", "2027/28": "two_semester"}
for ay, s_ in STRUCT.items():
    assert set(d[d.academic_year == ay].school_structure) == {s_}, ay
# first student days are school days; the day before is not
for s_ in ["2015-08-23", "2016-09-18", "2019-09-01", "2021-08-29", "2023-08-20", "2025-08-24", "2026-08-23"]:
    assert row(s_).is_school_day and not row(s_).is_school_break, s_
    assert not (row(s_) is None) and not d[d.date == D(s_) - pd.Timedelta(days=1)].is_school_day.iloc[0], s_
# known breaks / days off (MoE calendars, press): mid-year 2016, 3-term breaks, World Cup day, Eid breaks
for s_, name in [("2016-01-10", "mid_year_break"), ("2021-11-28", "term1_break"), ("2022-11-23", "other_break"),
                 ("2024-01-07", "mid_term_break"), ("2024-04-01", "eid_al_fitr_break"), ("2025-06-04", "eid_al_adha_break"),
                 ("2019-07-15", "summer_break"), ("2023-09-24", "national_day"), ("2026-01-13", "mid_year_break"),
                 ("2015-09-21", "eid_al_adha_break")]:
    r = row(s_); assert r.is_school_break and r.school_break_name == name and not r.is_school_day, (s_, r.school_break_name)
# ordinary teaching days
for s_ in ["2015-01-04", "2018-10-15", "2022-10-11", "2024-10-08", "2025-10-15"]:
    assert row(s_).is_school_day, s_
# COVID: remote learning, not a holiday
assert row("2020-04-05").is_school_remote and row("2020-04-05").is_school_day
assert row("2020-10-11").is_school_remote and not row("2021-10-11").is_school_remote
# projected: 2027/28 (MoE has not issued it); 2026/27 is published
assert row("2027-10-10").school_calendar_projected and row("2027-10-10").academic_year == "2027/28"
assert not row("2027-03-01").school_calendar_projected and row("2027-07-10").academic_year == "2026/27"
# summer belongs to the year that ended; academic years are contiguous
assert row("2016-07-01").academic_year == "2015/16" and row("2016-09-18").academic_year == "2016/17"
n_sd = d[d.academic_year.isin(["2023/24"])].is_school_day.sum()
assert 170 <= n_sd <= 185, n_sd   # MoE: 180 study days in 2023/24

# FIX-C: official holiday windows (data/reference/calendar/official_holidays.csv) and ND/FD compensation (D-C5)
oh = pd.read_parquet(C / "cal_official_holidays.parquet")
assert set(oh.sector) == {"gov", "private", "banks", "tadawul"} and oh.source_url.str.startswith("http").all()
assert set(oh.holiday) == {"eid_al_fitr", "eid_al_adha", "national_day", "founding_day"}
assert (oh.groupby(["year", "holiday", "sector"]).size() == 1).all()
assert oh[oh.year == 2027].projected.all() or oh[oh.year == 2027].projected.mean() > 0.5
for s_ in ["2022-09-22", "2023-09-24", "2025-02-23", "2016-09-22", "2017-09-24", "2024-09-23"]:
    assert row(s_).is_national_day_observed or row(s_).is_founding_day_observed, s_
assert not row("2022-09-23").is_national_day_observed      # Friday: observed on Thu 22
assert row("2023-02-23").is_public_holiday_gov and not row("2023-02-23").is_public_holiday_private  # gov bridge day
assert not (d.is_national_day_observed & d.is_weekend_ksa).any() and not (d.is_founding_day_observed & d.is_weekend_ksa).any()
pf = d[(d.year == 2023) & d.is_eid_fitr_holiday_private].date
assert pf.min() == D("2023-04-21") and pf.max() == D("2023-04-24")
for col in ["is_public_holiday_private", "is_public_holiday_gov", "is_bank_holiday", "is_tadawul_holiday"]:
    assert d.groupby("year")[col].sum().between(5, 40).all(), col
assert (d.is_eid_fitr_holiday_gov | d.is_eid_adha_holiday_gov).sum() >= (d.is_eid_fitr_holiday_private | d.is_eid_adha_holiday_private).sum()
assert d[d.year == 2027].official_holiday_projected.any() and not row("2024-04-10").official_holiday_projected

# covid
assert row("2020-04-10").covid_phase == "lockdown" and row("2020-06-01").covid_phase == "reopening"
assert row("2019-12-01").covid_phase == "none" and row("2020-06-21").covid_phase == "none"

# events / regimes
EXPECT = {"2018-01-01": "E03_VAT_5", "2020-07-01": "E05_VAT_15", "2020-11-24": "E06_SAMA_TO_SCB",
          "2021-02-20": "E07_SARIE_LAUNCH", "2022-02-22": "E08_FOUNDING_DAY", "2019-02-19": "E04_APPLE_PAY_KSA"}
for s, e in EXPECT.items():
    assert row(s).event_id == e, (s, row(s).event_id)
assert d.event_id.notna().sum() == 7  # 8 events, E01 (2013) is before the window
assert d.regulatory_regime_id.is_monotonic_increasing and d.regulatory_regime_id.max() == 7
assert row("2017-12-31").regulatory_regime_id == 1 and row("2018-01-01").regulatory_regime_id == 2
assert row("2027-12-31").regulatory_regime_id == 7

# weekly
for wd in ["iso", "sat", "sun"]:
    x = w[w.week_def == wd]
    assert x.week_start.is_unique
    first_dow = {"iso": 0, "sat": 5, "sun": 6}[wd]
    assert (x.week_start.dt.day_of_week == first_dow).all()
    assert ((x.week_end - x.week_start).dt.days == 6).all()
    # day totals preserved
    assert x.ramadan_days_in_week.sum() == d.is_ramadan.sum()
    assert x.eid_fitr_days_in_week.sum() == d.is_eid_fitr_holiday.sum()
    assert x.has_gov_payday.sum() == d.is_gov_payday.sum()
    assert x.is_partial_week.sum() <= 2
    assert x.school_days_in_week.sum() == d.is_school_day.sum() and x.school_break_days_in_week.sum() == d.is_school_break.sum()
    assert x.private_holiday_days_in_week.sum() == d.is_public_holiday_private.sum()
# monthly
assert len(m) == 13 * 12
assert m.ramadan_days_in_month.sum() == d.is_ramadan.sum()
assert m.set_index("month_start").loc["2025-03-01", "ramadan_days_in_month"] == 29
assert m.set_index("month_start").loc["2025-06-01", "eid_adha_in_month"]
assert m[m.is_q4].month_start.dt.month.isin([10, 11, 12]).all()
assert m.n_business_days.le(23).all() and m.n_weekend_days.between(8, 10).all()
for c in ["n_business_days_gov", "n_business_days_private", "n_business_days_banks"]:
    assert m[c].le(23).all() and m[c].ge(5).all(), c
assert m.n_school_days.sum() == d.is_school_day.sum() and m.school_break_days.sum() == d.is_school_break.sum()
mm = m.set_index("month_start")
assert mm.loc["2023-07-01", "n_school_days"] == 0 and mm.loc["2023-10-01", "n_school_days"] >= 18
assert mm.loc["2027-12-01", "school_calendar_projected"] and not mm.loc["2024-12-01", "school_calendar_projected"]
assert ev.shape[0] == 8
print("ALL CALENDAR TESTS PASSED")
