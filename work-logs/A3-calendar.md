# A3 — Calendar work log (2026-12-22)

Built: `scripts/build_calendar.py` → `data/processed/calendar/` (`cal_daily`, `cal_weekly` [stacked iso/sat/sun] + `cal_weekly_{iso,sat,sun}`, `cal_monthly`, `cal_events`); `scripts/test_calendar.py` (passes); `scripts/build_duckdb.py`; `docs/SCHEMA.md`. `hijridate` installed in `.venv`.

## Rules & sources
**Hijri**: hijridate (Umm al-Qura). One verified deviation: 1 Ramadan 1439 announced as Thu 2018-05-17 (SPA French release; UQ = 05-16) → override. 1 Shawwal 2018 = Fri 15 Jun (Gulf News) matches UQ.

**Ramadan start (Saudi announcements)** — 2018 05-17 (SPA); 2019 05-06; 2020 04-24; 2021 04-13; 2022 04-02; 2023 03-23 (SPA search results); 2024 03-11 (spa.gov.sa N2062566); 2025 03-01 (N2272538); 2026 02-18 (N2516805). All match test. Eid al-Fitr day 1 verified: 2018-06-15, 2025-03-30 (Khaleej Times), 2026-03-20 (Supreme Court). Eid al-Adha day 1: 2026-05-27 (MoF page: "27 May = 10 Dhu al-Hijjah"); 2025-06-06 consistent with Tadawul holiday Jun 5–10. Other years' Eid dates equal Umm al-Qura, not independently confirmed.

**Eid windows** (`is_eid_fitr_holiday` 29 Ramadan→4 Shawwal; `is_eid_adha_holiday` 9→13 Dhu al-Hijjah; Hajj 8→13): *generic rule windows*. Official windows differ by year and sector: 2025 private/non-profit 4 days from end of 29 Ramadan (Argaam/Saudi Gazette) — matches rule; 2024 four days beginning end of Sun 7 Apr; 2020 public sector Ramadan 25 → Shawwal 5 (COVID-era, longer); 2018 public sector ~Jun 15–24 (Gulf News, year unstated). Public-sector holidays were often longer than the rule; per-year official windows not encoded.

**Salary** (MoF via ajel.sa/guide/salaries/payment-date; Saudi Gazette 164573/165551/525545; Okaz; Dawn 1287747): Cabinet switched gov pay from Hijri to Gregorian late Sep 2016 (first via solar-Hijri 5th, ≈27th of Oct/Nov 2016), then paid on the 27th of the Gregorian month. **Rule found:** 27th on Friday → Thursday before; on **Saturday → Sunday AFTER** (not earlier — this differs from the brief's "shifted earlier"; I followed the MoF rule). Holiday exceptions occur (May 2026 paid Sun 24 May because 27 May was Eid al-Adha day 1). My output reproduces all 12 months of the MoF 2026 schedule exactly (test). Regime start 2016-10-01 assumed.

**School** (first student day; flag = 7 days from start): 2017-09-17 (Arab News), 2018-09-02 (Saudi Gazette), 2019-09-01 (Arab News/Zawya), 2020-08-30 (Arab News; MoE lists 29th), 2021-08-29, 2022-08-28 (MoE/Saudi Gazette), 2023-08-20 (Gulf News excerpt), 2024-08-18 (Gulf News), 2025-08-24 (11 regions; Makkah/Madinah/Jeddah/Taif 08-31), 2026-08-23 (most regions; 4 regions 08-30; one Ajel item says 08-16, likely teachers), 2027-08-22 (unofficial site only, `low`). **2015 & 2016 unverifiable → not flagged, confidence `unknown`.** Term-start/break weeks not included.

**COVID**: lockdown 2020-03-15..05-27, reopening 05-28..06-20 (phase easing began 28 May; curfew fully lifted 06:00 21 Jun — Al Jazeera, Argaam, Dawn). Mar 15 start is from the brief/recollection (flights/gatherings suspended); curfew itself began Mar 23 — not confirmed by search.

**Events** (`cal_events`): E01 weekend Fri–Sat 2013-06-29 (pre-window → regime 0 baseline); E02 gov pay Gregorian 2016-10-01 (medium); E03 VAT 5% 2018-01-01; E04 Apple Pay KSA 2019-02-19 (Mastercard release; 9to5mac says 02-18); E05 VAT 15% 2020-07-01; E06 SAMA→Saudi Central Bank 2020-11-24 (Cabinet Tue; Saudi Gazette 600706); E07 Sarie 2021-02-20 inauguration (SAMA news-649; full ops 02-21); E08 Founding Day 2022-02-22 (royal order 2022-01-27, Balady/Saudi Gazette 616390). VAT dates are from my own knowledge (not re-fetched).

## Assumptions
- Saturday 27th → Sunday 28th (MoF), not earlier. Pay date falling inside a rule Eid window (other than the verified May 2026) → last working day before the window; **unverified for 2017–2025 and 2027** (e.g., check Eid months).
- Pre-Oct-2016 pay: `is_gov_payday` false; `is_gov_payday_hijri_approx` = Hijri day 25 (unverified).
- `is_salary_window` (25–30) is purely calendar-based for all dates.
- `is_public_holiday` = Eid rule windows + Sep 23 + Feb 22 (2022+); National Day observed-day shifts ignored. `n_business_days` uses it.
- Last-10-nights flag = last 10 calendar days of Ramadan (nights begin the evening before).
- Weekly partial boundary weeks flagged `is_partial_week`; `covid_phase` weekly/monthly = majority value (ties → later).
- Regime ids: 0 baseline, 1 gov-pay switch, 2 VAT5, 3 Apple Pay, 4 VAT15, 5 SCB, 6 Sarie, 7 Founding Day.
- 2027 Ramadan/Eid and 2027 school start are projections (UQ / unofficial).

## Tests
`scripts/test_calendar.py` — ALL CALENDAR TESTS PASSED (Ramadan 2018–2026, Eid days, Hajj, weekend, 2026 payday schedule, shifts, events/regimes, weekly/monthly invariants).
