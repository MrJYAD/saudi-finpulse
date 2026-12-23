"""Build Saudi calendar tables (daily / weekly / monthly / events) 2015-01-01 .. 2027-12-31.

Run:  .venv\\Scripts\\python.exe scripts\\build_calendar.py
Outputs -> data/processed/calendar/{cal_daily,cal_weekly,cal_weekly_iso,cal_weekly_sat,cal_weekly_sun,
                                      cal_monthly,cal_events,cal_school_terms,cal_official_holidays}.parquet
Inputs  -> data/reference/calendar/school_calendar.csv   (MoE K-12 academic calendars 2014/15-2027/28, one row per
                                                          first day / term start / break / last day, with sources)
           data/reference/calendar/official_holidays.csv (Eid / National Day / Founding Day windows 2015-2027 per
                                                          sector: gov, private, banks (SAMA), tadawul, with sources)
Rules and sources: see work-logs/A3-calendar.md, work-logs/AUDIT-C.md, work-logs/FIX-C.md, docs/SCHEMA.md
"""
from __future__ import annotations

import calendar
import datetime as dt
from pathlib import Path

import pandas as pd
from hijridate import Gregorian, Hijri

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "processed" / "calendar"

START = dt.date(2015, 1, 1)
END = dt.date(2027, 12, 31)

UQ_NOTE = ("Hijri fields use the Umm al-Qura table (hijridate); the actual Saudi moon-sighting "
           "announcement can differ by +/-1 day (e.g. 1 Ramadan 1439 was announced as 2018-05-17; "
           "1 Dhu al-Hijjah 1436/1437 as 2015-09-15/2016-09-03). Event flags use the announced dates.")

# ---------------------------------------------------------------- overrides (verified announcements)
# Saudi Supreme Court / Royal Court announced dates that differ from Umm al-Qura.
RAMADAN_START_OVERRIDE = {
    dt.date(2018, 5, 16): dt.date(2018, 5, 17),  # UQ 2018-05-16, SPA announced Thu 2018-05-17
}
# AUDIT-C: 1 Dhu al-Hijjah overrides (UQ date -> announced date). Supreme Court: crescent not seen on
# Sun 2015-09-13 -> 1 DhH 1436 = Tue 2015-09-15, Arafat Wed 09-23, Eid Thu 09-24 (Mina crush day);
# not seen Thu 2016-09-01 (eclipse day) -> 1 DhH 1437 = Sat 2016-09-03, Arafat Sun 09-11, Eid Mon 09-12.
DHH1_OVERRIDE = {
    dt.date(2015, 9, 14): dt.date(2015, 9, 15),
    dt.date(2016, 9, 2): dt.date(2016, 9, 3),
}
# Ministry of Finance pay dates that differ from the standing rule (official MoF announcements).
PAYDAY_OVERRIDE = {
    (2017, 6): dt.date(2017, 6, 18),   # AUDIT-C: MoF 2017-06-04, royal directive: paid Sun 23 Ramadan 1438
    (2026, 5): dt.date(2026, 5, 24),   # MoF 2026 schedule: 27 May = Eid al-Adha day 1 -> paid Sun 24 May
}
# AUDIT-C: MoF clarification of 2016-10-16 (Cabinet decision 551): salaries are transferred on the 5th day
# of each solar-Hijri (Burj) month (5 Aqrab = 2016-10-27, 5 Qaws = 2016-11-26, a Saturday; Jawza 1438 pay
# was on 30 Sha'ban = 2017-05-26, a Friday -> no weekend shift). Royal order of 2018-01-06 unified pay on
# the 27th Gregorian (Fri -> Thu before, Sat -> Sun after; MoF payroll calendars 2020-2026).
BURJ_PAY_FROM, BURJ_PAY_TO = (2016, 10), (2017, 12)
BURJ_START_DAY = {1: 21, 2: 20, 3: 21, 4: 21, 5: 22, 6: 22, 7: 23, 8: 23, 9: 23, 10: 23, 11: 22, 12: 22}
# NOTE: there is no generic Eid shift. MoF kept the 27th inside Eid in 2020-05 and 2023-06 (official
# payroll calendars); Eid-related moves happen only by announcement and are listed in PAYDAY_OVERRIDE.

# ---------------------------------------------------------------- events -> regimes
EVENTS = [
    # id, date, label, confidence, source
    ("E01_WEEKEND_FRI_SAT", dt.date(2013, 6, 29), "Saudi weekend moves to Fri+Sat", "high",
     "Royal decree June 2013; first Fri-Sat weekend 2013-06-29 (given in brief)"),
    ("E02_GOV_PAY_GREGORIAN", dt.date(2016, 10, 1), "Gov salaries switch from Hijri to Gregorian calendar",
     "medium", "Cabinet decision 2016-09-26/27 (res. 551), effective Oct 2016; Saudi Gazette 164573, aawsat 761621"),
    ("E03_VAT_5", dt.date(2018, 1, 1), "VAT introduced at 5%", "high", "ZATCA/GAZT; effective 2018-01-01"),
    ("E04_APPLE_PAY_KSA", dt.date(2019, 2, 19), "Apple Pay launches in KSA (mada, Visa, MC)", "medium",
     "Mastercard press release 2019-02-19; Arab News (Tue 19 Feb); 9to5mac dates it 18 Feb"),
    ("E05_VAT_15", dt.date(2020, 7, 1), "VAT raised to 15%", "high", "Announced 2020-05-11; effective 2020-07-01"),
    ("E06_SAMA_TO_SCB", dt.date(2020, 11, 24), "SAMA renamed Saudi Central Bank (new SCB Law approved)",
     "medium", "Cabinet session Tue 2020-11-24 (Saudi Gazette 600706, SAMA news-629)"),
    ("E07_SARIE_LAUNCH", dt.date(2021, 2, 20), "Sarie instant payment system inaugurated", "high",
     "SAMA news-649: inaugurated evening of 2021-02-20; full operation from 2021-02-21"),
    ("E08_FOUNDING_DAY", dt.date(2022, 2, 22), "Founding Day (Feb 22) becomes an official holiday", "high",
     "Royal order 2022-01-27; first observed 2022-02-22"),
]

# ---------------------------------------------------------------- reference tables (FIX-C)
REF = ROOT / "data" / "reference" / "calendar"
CONF_ORDER = {"low": 0, "medium": 1, "high": 2}


def _ref(name: str) -> pd.DataFrame:
    r = pd.read_csv(REF / name, dtype=str, keep_default_na=False)
    r["start"] = pd.to_datetime(r.start_date).dt.date
    r["end"] = pd.to_datetime(r.end_date).dt.date
    r["projected"] = r.projected.str.lower().eq("true")
    return r


def load_school_calendar() -> pd.DataFrame:
    """MoE general-education (K-12) academic calendars. scope 'general' rows drive the flags; 'kg_primary' rows
    (earlier mid-year break / last day for KG and primary in 2015/16-2016/17) are reference only."""
    return _ref("school_calendar.csv")


def load_official_holidays() -> pd.DataFrame:
    """Official holiday windows (calendar days off, weekends inside included) per year / holiday / sector."""
    return _ref("official_holidays.csv")


# ---------------------------------------------------------------- school-year starts (first student day)
# (date -> (confidence, source)); FIX-C: derived from school_calendar.csv (2015 and 2016 are now documented).
# A projected start (published plan, year not yet begun) is reported one confidence level lower.
def _school_starts():
    sc = load_school_calendar()
    out = {}
    for r in sc[(sc["item"] == "first_day") & (sc.scope == "general")].itertuples():
        conf = r.confidence
        if r.projected:
            conf = {"high": "medium", "medium": "low"}.get(conf, conf)
        out[r.start] = (conf, r.source_title)
    return out


SCHOOL_STARTS = _school_starts()


def _d(x) -> dt.date:
    return x.date() if isinstance(x, (pd.Timestamp, dt.datetime)) else x


def hijri_of(d: dt.date):
    h = Gregorian(d.year, d.month, d.day).to_hijri()
    return h.year, h.month, h.day


def hijri_to_greg(y, m, d) -> dt.date:
    g = Hijri(y, m, d).to_gregorian()
    return dt.date(g.year, g.month, g.day)


def build_daily() -> pd.DataFrame:
    dates = pd.date_range(START, END, freq="D")
    df = pd.DataFrame({"date": dates})
    df["year"] = df.date.dt.year
    df["month"] = df.date.dt.month
    df["day"] = df.date.dt.day
    df["iso_week"] = df.date.dt.isocalendar().week.astype(int)
    df["weekday"] = df.date.dt.day_name()
    dow = df.date.dt.day_of_week  # Mon=0 .. Sun=6
    # Fri=4, Sat=5 ; Thu=3
    df["is_weekend_ksa"] = ((dow.isin([4, 5])) & (df.date >= "2013-06-29")) | (
        (dow.isin([3, 4])) & (df.date < "2013-06-29"))

    hij = [hijri_of(d.date()) for d in dates]
    df["hijri_year"] = [h[0] for h in hij]
    df["hijri_month"] = [h[1] for h in hij]
    df["hijri_day"] = [h[2] for h in hij]

    # ---- Ramadan / Eid anchors per Hijri year
    ram_start, shawwal1, dhh1 = {}, {}, {}
    for hy in range(df.hijri_year.min() - 1, df.hijri_year.max() + 2):
        rs = hijri_to_greg(hy, 9, 1)
        ram_start[hy] = RAMADAN_START_OVERRIDE.get(rs, rs)
        shawwal1[hy] = hijri_to_greg(hy, 10, 1)
        d1 = hijri_to_greg(hy, 12, 1)
        dhh1[hy] = DHH1_OVERRIDE.get(d1, d1)

    d_arr = df.date.dt.date
    is_ram = pd.Series(False, index=df.index)
    ram_num = pd.Series(pd.NA, index=df.index, dtype="Int64")
    last10 = pd.Series(False, index=df.index)
    fitr = pd.Series(False, index=df.index)
    adha = pd.Series(False, index=df.index)
    hajj = pd.Series(False, index=df.index)
    dhh10 = pd.Series(False, index=df.index)
    adha_start = {}
    fitr_start = {}
    for hy in ram_start:
        rs, s1 = ram_start[hy], shawwal1[hy]
        length = (s1 - rs).days
        m = (d_arr >= rs) & (d_arr < s1)
        is_ram |= m
        ram_num[m] = [(d - rs).days + 1 for d in d_arr[m]]
        last10 |= (d_arr >= rs + dt.timedelta(days=length - 10)) & (d_arr < s1)
        # Eid al-Fitr holiday rule: 29 Ramadan -> 4 Shawwal
        f0 = rs + dt.timedelta(days=28)
        f1 = s1 + dt.timedelta(days=3)
        fitr |= (d_arr >= f0) & (d_arr <= f1)
        fitr_start[hy] = f0
        # Eid al-Adha holiday rule: 9 -> 13 Dhu al-Hijjah ; hajj 8 -> 13
        d10 = dhh1[hy] + dt.timedelta(days=9)
        adha |= (d_arr >= d10 - dt.timedelta(days=1)) & (d_arr <= d10 + dt.timedelta(days=3))
        hajj |= (d_arr >= d10 - dt.timedelta(days=2)) & (d_arr <= d10 + dt.timedelta(days=3))
        dhh10 |= (d_arr >= dhh1[hy]) & (d_arr <= d10)
        adha_start[hy] = d10 - dt.timedelta(days=1)
    df["is_ramadan"] = is_ram.values
    df["ramadan_day_num"] = ram_num.values
    df["last_10_nights_ramadan"] = last10.values
    df["is_eid_fitr_holiday"] = fitr.values
    df["is_eid_adha_holiday"] = adha.values
    df["is_hajj_days"] = hajj.values
    df["is_dhul_hijjah_first10"] = dhh10.values
    df["is_national_day"] = (df.month == 9) & (df.day == 23)
    df["is_founding_day"] = (df.month == 2) & (df.day == 22) & (df.year >= 2022)
    df["is_public_holiday"] = (df.is_eid_fitr_holiday | df.is_eid_adha_holiday | df.is_national_day
                               | df.is_founding_day)

    # ---- salary flags
    GREG_PAY_FROM = dt.date(2016, 10, 1)
    # payday_regime is the coarse 2-level flag (kept for backward compatibility with consumers);
    # payday_rule is the rule actually in force (AUDIT-C).
    df["payday_regime"] = ["gregorian_27th" if d >= GREG_PAY_FROM else "hijri_approx" for d in d_arr]
    df["payday_rule"] = ["hijri_25th_approx" if (y, m) < BURJ_PAY_FROM else
                         "solar_burj_5th" if (y, m) <= BURJ_PAY_TO else "gregorian_27th"
                         for y, m in zip(df.year, df.month)]

    paydays, shift_flags = {}, {}
    for (y, m), _ in df.groupby(["year", "month"]):
        d27 = dt.date(y, m, 27)
        wd = d27.weekday()
        shifted = wd in (4, 5)  # 27th on Fri/Sat
        if (y, m) in PAYDAY_OVERRIDE:
            pay = PAYDAY_OVERRIDE[(y, m)]
        elif BURJ_PAY_FROM <= (y, m) <= BURJ_PAY_TO:
            pay = dt.date(y, m, BURJ_START_DAY[m]) + dt.timedelta(days=4)  # 5th of the Burj month, no shift
        elif wd == 4:
            pay = d27 - dt.timedelta(days=1)          # Friday -> Thursday before
        elif wd == 5:
            pay = d27 + dt.timedelta(days=1)          # Saturday -> Sunday after (MoF rule)
        else:
            pay = d27
        paydays[(y, m)] = pay
        shift_flags[(y, m)] = shifted
    pay_set = set(paydays[k] for k in paydays if k[0] * 100 + k[1] >= 2016 * 100 + 10)
    df["is_gov_payday"] = [d in pay_set for d in d_arr]
    # pre-switch (Hijri) payday: approximate, 25th Hijri day (unverified)
    df["is_gov_payday_hijri_approx"] = (df.payday_regime == "hijri_approx") & (df.hijri_day == 25)
    df["is_salary_window"] = (df.day >= 25) & (df.day <= 30)
    df["payday_weekend_shift"] = [shift_flags[(y, m)] if d == 27 else False
                                  for y, m, d in zip(df.year, df.month, df.day)]
    df["month_payday_date"] = [pd.Timestamp(paydays[(y, m)]) for y, m in zip(df.year, df.month)]
    df.loc[df.payday_regime == "hijri_approx", "month_payday_date"] = pd.NaT

    # ---- school
    sch = pd.Series(False, index=df.index)
    conf = pd.Series("none", index=df.index, dtype=object)
    for s, (c, _note) in SCHOOL_STARTS.items():
        m = (d_arr >= s) & (d_arr <= s + dt.timedelta(days=6))
        sch |= m
        conf[m] = c
    df["is_back_to_school_week"] = sch.values
    df["school_date_confidence"] = conf.values
    add_school_calendar(df)
    add_official_holidays(df)

    # ---- covid
    cp = pd.Series("none", index=df.index, dtype=object)
    cp[(df.date >= "2020-03-15") & (df.date <= "2020-05-27")] = "lockdown"
    cp[(df.date >= "2020-05-28") & (df.date <= "2020-06-20")] = "reopening"
    df["covid_phase"] = cp.values

    # ---- events / regimes
    df["event_id"] = None
    df["event_label"] = None
    df["regulatory_regime_id"] = 0
    df["regime_label"] = "Baseline: Fri-Sat weekend since 2013-06-29, Hijri-era gov pay"
    for i, (eid, edate, label, _c, _s) in enumerate(EVENTS):
        if i == 0:
            continue  # pre-window; defines baseline regime 0
        m = df.date >= pd.Timestamp(edate)
        df.loc[m, "regulatory_regime_id"] = i
        df.loc[m, "regime_label"] = label
        df.loc[df.date == pd.Timestamp(edate), ["event_id", "event_label"]] = [eid, label]
    df["hijri_umm_al_qura_note"] = UQ_NOTE
    cols = ["date", "year", "month", "day", "iso_week", "weekday", "hijri_year", "hijri_month", "hijri_day",
            "is_weekend_ksa", "is_ramadan", "ramadan_day_num", "last_10_nights_ramadan",
            "is_eid_fitr_holiday", "is_eid_adha_holiday", "is_hajj_days", "is_dhul_hijjah_first10",
            "is_national_day", "is_founding_day", "is_public_holiday",
            "payday_regime", "payday_rule", "is_gov_payday", "is_gov_payday_hijri_approx", "is_salary_window",
            "payday_weekend_shift", "month_payday_date",
            "is_back_to_school_week", "school_date_confidence", "covid_phase",
            "event_id", "event_label", "regulatory_regime_id", "regime_label", "hijri_umm_al_qura_note",
            # FIX-C: K-12 school calendar
            "academic_year", "school_structure", "is_school_day", "is_school_break", "school_break_name",
            "is_school_remote", "school_calendar_projected", "school_calendar_confidence",
            # FIX-C: official holiday windows per sector (+ National/Founding Day compensation days)
            "is_national_day_observed", "is_founding_day_observed",
            "is_eid_fitr_holiday_private", "is_eid_adha_holiday_private",
            "is_eid_fitr_holiday_gov", "is_eid_adha_holiday_gov",
            "is_public_holiday_private", "is_public_holiday_gov", "is_bank_holiday", "is_tadawul_holiday",
            "official_holiday_projected"]
    return df[cols]


def add_school_calendar(df: pd.DataFrame) -> None:
    """K-12 public-school status per day from school_calendar.csv (scope 'general').

    academic_year      year the date belongs to (summer = the year that just ended; dates before the first listed
                       first day belong to 2014/15)
    is_school_break    inside a break / holiday period of the MoE calendar (summer, mid-year, term breaks, Eid,
                       National/Founding Day, long weekends, ad-hoc days off); weekends inside a break count too
    is_school_day      teaching day: Sun-Thu inside [first day, last day] of the academic year and not in a break
                       (remote-learning days included, see is_school_remote)
    is_school_remote   school day during the COVID suspension of in-person classes (2020-03-09 .. 2021-04-29)
    school_calendar_projected / _confidence   from the governing reference row (break row, else the year's
                       first-day row); the whole of 2027/28 is projected (MoE calendar not yet issued)."""
    sc = load_school_calendar()
    gen = sc[sc.scope == "general"]
    d_arr = list(df.date.dt.date)
    weekend = df.is_weekend_ksa.tolist()
    years = sorted(gen.academic_year.unique())
    first = {r.academic_year: r for r in gen[gen["item"] == "first_day"].itertuples()}
    last = {r.academic_year: r for r in gen[gen["item"] == "last_day"].itertuples()}
    struct = gen.groupby("academic_year").structure.first().to_dict()
    breaks = list(gen[gen["item"] == "break"].sort_values("start").itertuples())
    susp = list(gen[gen["item"] == "suspension"].itertuples())
    starts = sorted((first[y].start, y) for y in first)
    ay_col, st_col, day_col, brk_col, name_col, rem_col, proj_col, conf_col = ([] for _ in range(8))
    for d, wk in zip(d_arr, weekend):
        ay = years[0]
        for s0, y in starts:
            if s0 <= d:
                ay = y
        b = next((r for r in breaks if r.start <= d <= r.end), None)
        t0 = first[ay].start if ay in first else START
        t1 = last[ay].start if ay in last else END
        in_term = t0 <= d <= t1
        school_day = in_term and not wk and b is None
        remote = school_day and any(r.start <= d <= r.end for r in susp)
        gov_row = b if b is not None else (first.get(ay) or last.get(ay))
        year_projected = bool(ay in first and first[ay].projected)
        ay_col.append(ay)
        st_col.append(struct.get(ay))
        day_col.append(school_day)
        brk_col.append(b is not None)
        name_col.append(b.name if b is not None else None)
        rem_col.append(remote)
        proj_col.append(bool(gov_row.projected) or year_projected)
        conf_col.append(gov_row.confidence)
    df["academic_year"] = ay_col
    df["school_structure"] = st_col
    df["is_school_day"] = day_col
    df["is_school_break"] = brk_col
    df["school_break_name"] = name_col
    df["is_school_remote"] = rem_col
    df["school_calendar_projected"] = proj_col
    df["school_calendar_confidence"] = conf_col


def add_official_holidays(df: pd.DataFrame) -> None:
    """Official holiday windows from official_holidays.csv (calendar days off; weekends inside a window count).

    Sectors: gov (civil service), private (Labour Law / MHRSD), banks (SAMA bank holidays), tadawul (exchange).
    is_national_day_observed / is_founding_day_observed: the private-sector days off, i.e. 23 Sep / 22 Feb moved
    Fri -> Thu before and Sat -> Sun after (AUDIT-C D-C5); government bridge days are in is_public_holiday_gov only.
    official_holiday_projected: some flag on that date comes from a rule-inferred / projected row (e.g. all 2027).
    The generic A3 flags (is_eid_*_holiday, is_national_day, is_founding_day, is_public_holiday) are unchanged."""
    h = load_official_holidays()
    d_arr = df.date.dt.date

    def flag(rows):
        m = pd.Series(False, index=df.index)
        for r in rows.itertuples():
            m |= (d_arr >= r.start) & (d_arr <= r.end)
        return m.values

    def rows(holiday=None, sector=None):
        x = h
        if holiday is not None:
            x = x[x.holiday.isin([holiday] if isinstance(holiday, str) else holiday)]
        if sector is not None:
            x = x[x.sector == sector]
        return x

    df["is_national_day_observed"] = flag(rows("national_day", "private"))
    df["is_founding_day_observed"] = flag(rows("founding_day", "private"))
    df["is_eid_fitr_holiday_private"] = flag(rows("eid_al_fitr", "private"))
    df["is_eid_adha_holiday_private"] = flag(rows("eid_al_adha", "private"))
    df["is_eid_fitr_holiday_gov"] = flag(rows("eid_al_fitr", "gov"))
    df["is_eid_adha_holiday_gov"] = flag(rows("eid_al_adha", "gov"))
    df["is_public_holiday_private"] = flag(rows(sector="private"))
    df["is_public_holiday_gov"] = flag(rows(sector="gov"))
    df["is_bank_holiday"] = flag(rows(sector="banks"))
    df["is_tadawul_holiday"] = flag(rows(sector="tadawul"))
    df["official_holiday_projected"] = flag(h[h.projected])


WEEK_START_DOW = {"iso": 0, "sun": 6, "sat": 5}  # Python weekday of the first day of week


def _mode_last(s: pd.Series):
    vc = s.value_counts()
    top = vc[vc == vc.max()].index
    return [v for v in s[::-1] if v in top][0]


def build_weekly(daily: pd.DataFrame, week_def: str = "iso") -> pd.DataFrame:
    """week_def in {'iso' (Mon-Sun), 'sat' (Sat-Fri), 'sun' (Sun-Sat)}."""
    sdow = WEEK_START_DOW[week_def]
    d = daily.copy()
    off = (d.date.dt.day_of_week - sdow) % 7
    d["week_start"] = d.date - pd.to_timedelta(off, unit="D")
    school_start_dates = {pd.Timestamp(s) for s in SCHOOL_STARTS}
    d["_school_start"] = d.date.isin(school_start_dates)
    g = d.groupby("week_start")
    w = pd.DataFrame({
        "week_end": g.date.max(),  # replaced below by full-week end
        "n_days_in_calendar": g.size(),
        "ramadan_days_in_week": g.is_ramadan.sum(),
        "eid_fitr_days_in_week": g.is_eid_fitr_holiday.sum(),
        "eid_adha_days_in_week": g.is_eid_adha_holiday.sum(),
        "hajj_days_in_week": g.is_hajj_days.sum(),
        "has_gov_payday": g.is_gov_payday.any(),
        "salary_window_days": g.is_salary_window.sum(),
        "school_start_in_week": g._school_start.any(),
        "regulatory_regime_id": g.regulatory_regime_id.last(),
        "covid_phase": g.covid_phase.agg(_mode_last),
        # FIX-C
        "school_days_in_week": g.is_school_day.sum(),
        "school_break_days_in_week": g.is_school_break.sum(),
        "private_holiday_days_in_week": g.is_public_holiday_private.sum(),
        "gov_holiday_days_in_week": g.is_public_holiday_gov.sum(),
        "school_calendar_projected": g.school_calendar_projected.any(),
    }).reset_index()
    w["week_end"] = w.week_start + pd.Timedelta(days=6)
    w["is_partial_week"] = w.n_days_in_calendar < 7
    w.insert(0, "week_def", week_def)
    for c in ["ramadan_days_in_week", "eid_fitr_days_in_week", "eid_adha_days_in_week",
              "hajj_days_in_week", "salary_window_days", "school_days_in_week", "school_break_days_in_week",
              "private_holiday_days_in_week", "gov_holiday_days_in_week"]:
        w[c] = w[c].astype(int)
    return w


def build_monthly(daily: pd.DataFrame) -> pd.DataFrame:
    d = daily.copy()
    d["month_start"] = d.date.values.astype("datetime64[M]")
    d["_bus"] = (~d.is_weekend_ksa) & (~d.is_public_holiday)
    d["_bus_gov"] = (~d.is_weekend_ksa) & (~d.is_public_holiday_gov)
    d["_bus_private"] = (~d.is_weekend_ksa) & (~d.is_public_holiday_private)
    d["_bus_banks"] = (~d.is_weekend_ksa) & (~d.is_bank_holiday)
    g = d.groupby("month_start")
    m = pd.DataFrame({
        "ramadan_days_in_month": g.is_ramadan.sum(),
        "eid_fitr_in_month": g.is_eid_fitr_holiday.any(),
        "eid_adha_in_month": g.is_eid_adha_holiday.any(),
        "hajj_days_in_month": g.is_hajj_days.sum(),
        "payday_weekend_shift": g.payday_weekend_shift.any(),
        "n_weekend_days": g.is_weekend_ksa.sum(),
        "n_business_days": g._bus.sum(),
        "gov_payday_date": g.month_payday_date.first(),
        "regulatory_regime_id": g.regulatory_regime_id.last(),
        "covid_phase": g.covid_phase.agg(_mode_last),
        # FIX-C
        "n_business_days_gov": g._bus_gov.sum(),
        "n_business_days_private": g._bus_private.sum(),
        "n_business_days_banks": g._bus_banks.sum(),
        "n_school_days": g.is_school_day.sum(),
        "school_break_days": g.is_school_break.sum(),
        "school_calendar_projected": g.school_calendar_projected.any(),
        "official_holiday_projected": g.official_holiday_projected.any(),
    }).reset_index()
    m["is_q4"] = m.month_start.dt.month >= 10
    for c in ["ramadan_days_in_month", "hajj_days_in_month", "n_weekend_days", "n_business_days",
              "n_business_days_gov", "n_business_days_private", "n_business_days_banks", "n_school_days",
              "school_break_days"]:
        m[c] = m[c].astype(int)
    return m


def build_events() -> pd.DataFrame:
    rows = []
    for i, (eid, edate, label, conf, src) in enumerate(EVENTS):
        rows.append(dict(event_id=eid, event_date=pd.Timestamp(edate), label=label,
                         regime_id_after=i, confidence=conf, source=src,
                         in_daily_window=edate >= START))
    return pd.DataFrame(rows)


def build_school_terms() -> pd.DataFrame:
    """The school-calendar reference rows (first days, term starts, breaks, last days, COVID suspensions)."""
    sc = load_school_calendar()
    sc["start_date"] = pd.to_datetime(sc.start_date)
    sc["end_date"] = pd.to_datetime(sc.end_date)
    sc["n_days"] = (sc.end_date - sc.start_date).dt.days + 1
    cols = ["academic_year", "hijri_year", "structure", "item", "name", "scope", "start_date", "end_date", "n_days",
            "projected", "confidence", "source_url", "source_title", "notes"]
    return sc[cols]


def build_official_holidays() -> pd.DataFrame:
    h = load_official_holidays()
    h["year"] = h.year.astype(int)
    h["start_date"] = pd.to_datetime(h.start_date)
    h["end_date"] = pd.to_datetime(h.end_date)
    h["n_days"] = (h.end_date - h.start_date).dt.days + 1
    cols = ["year", "holiday", "sector", "start_date", "end_date", "n_days", "announcement", "projected",
            "confidence", "source_url", "source_title", "notes"]
    return h[cols]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    daily = build_daily()
    daily.to_parquet(OUT / "cal_daily.parquet", index=False)
    weeks = []
    for wd in WEEK_START_DOW:
        w = build_weekly(daily, wd)
        w.to_parquet(OUT / f"cal_weekly_{wd}.parquet", index=False)
        weeks.append(w)
    pd.concat(weeks).to_parquet(OUT / "cal_weekly.parquet", index=False)
    build_monthly(daily).to_parquet(OUT / "cal_monthly.parquet", index=False)
    build_events().to_parquet(OUT / "cal_events.parquet", index=False)
    build_school_terms().to_parquet(OUT / "cal_school_terms.parquet", index=False)
    build_official_holidays().to_parquet(OUT / "cal_official_holidays.parquet", index=False)
    print("daily rows", len(daily), "| files:", sorted(p.name for p in OUT.glob("*.parquet")))


if __name__ == "__main__":
    main()

