# AUDIT-C: calendar (A3) + jeb / laws / aliases (A4)

Auditor: AUDIT-C (Opus, max effort), 2026-12-23. I followed `docs/AUDIT-BRIEF.md`.
All Python ran as `.venv\Scripts\python.exe -I`. Scratch scripts and outputs are in `…\scratchpad\AUDIT-C\` (c01–c26).
Only short masked snippets of review text were read. No law text is copied into this log. Nothing was uploaded.
I did not change `splits.parquet`, batches, `review_uid`s, `aliases.csv` or any law output.

## Verdict: **PASS-WITH-FIXES**

- **Calendar (A3).** The structure, aggregations and DuckDB views are correct. Every Ramadan and Eid al-Fitr date matches the Saudi announcements.
  - I found three factual errors: two Eid al-Adha dates, the 2016–17 pay rule, and an invented Eid pay shift. All three are **fixed and re-tested** (`ALL CALENDAR TESTS PASSED`).
  - Open gaps: there are no school-holiday flags, and the Eid windows are generic.
- **jeb wrapper (A4).** It is correct. The input format matches `model.py` token for token, truncation is safe, and option-order averaging is right.
- **Laws (A4).** One **major, open** defect: the parser silently drops every article that has an amendment history. That is 25 articles in the banking subset and 632 in the corpus. Without them, `law_decisions` is incomplete.
- **Aliases (A4).** One **major, open** defect: SAB's "safe" aliases are generic Arabic phrases ("the first/number-one bank", "the first/old app"). Most SAB competitor hits are false.
- Neither open defect is a blocker for work already built: splits are frozen, and law decisions are exploratory. **Both must be fixed before law decisions or alias-based competitor counts are published.**

---

## 1. Verified claims

### Scope 1: calendar

| # | Claim (A3 / SCHEMA) | How I verified | Result |
|---|---|---|---|
| 1 | Parquet files are the output of `build_calendar.py` | Rebuilt in memory and compared all 7 files cell by cell (ignoring datetime unit) | ✅ identical (pre-fix). Stored files are `[ms]`, the build is `[ns]`. |
| 2 | Tests pass | Ran `test_calendar.py` before and after my fix | ✅ both runs pass |
| 3 | Ramadan start 2015–2027 = Saudi announcements | Compared hijridate (Umm al-Qura) with the announced dates (knowledge plus web: SPA / Saudi Gazette / Okaz for 2026) | ✅ all 13 match (table A). 2018 is correct only through the existing override (UQ says 05-16, announced 05-17). 2027 is a UQ projection. |
| 4 | Eid al-Fitr dates | Same method. For 2016 I checked the Arab News "Eid will be on Wednesday" report. | ✅ all match (table A) |
| 5 | Eid al-Adha dates | Same method. Web: 2015 (Supreme Court: 1 DhH = Tue 09-15), 2016 (1 DhH = Sat 09-03; Arafat Sun 09-11), 2026 (crescent seen 05-17; Arafat 05-26) | ❌ **2015 and 2016 were one day early** (UQ instead of the announcement). Fixed (D-C1). 2017–2026 ✅. |
| 6 | Weekend is Fri+Sat for all of 2015–2027 | Code: Thu+Fri only before 2013-06-29. There was no Saudi weekend change after 2013. | ✅ every Fri and Sat in the window is flagged, and nothing else |
| 7 | National Day is Sep 23; Founding Day is Feb 22 from 2022 | Code and test; royal order of 2022-01-27 | ✅ The dates are right. The weekend compensation days are not encoded (D-C5). |
| 8 | Payday is the 27th; Fri→Thu, Sat→Sun | MoF payroll calendars (2020, 2022, 2023 and 2026 pages state the rule); MoF notices of 2016-10-16 and 2017-06-04; royal order of 2018-01-06 | ✅ from 2018 onward. ❌ **2016-10…2017-12** (MoF paid on the 5th of the solar Burj month). ❌ **The Eid-window shift is invented**: 2017-06, 2020-05 and 2023-06 were wrong. Fixed (D-C2, D-C3). |
| 9 | Paydays reproduce the MoF 2026 schedule 12/12 | Re-ran A3's test | ✅ |
| 10 | Weekly aggregates (iso/sat/sun) are correct | Recomputed every count independently from daily (n_days, Ramadan, Eid, Hajj, payday, salary window, regime) | ✅ identical. Week starts fall on the right weekday, every `week_end` is start+6, and partial weeks occur only at the range edges. Macro weekly `period_start` dates are all Sundays, so `sun` is the right join (Gate-1: 351/351 rows match). |
| 11 | Monthly counts sum correctly | Recomputed independently | ✅ Ramadan days per month total 383, the same as daily. Per-year lengths are 29 or 30. Business days, weekends, payday date and regime all match. |
| 12 | DuckDB views | Ran `build_duckdb.py --db <scratch>` | ✅ All 7 calendar views have the same row counts as the parquet files. The SCHEMA example join (`reviews` ⋈ `cal_daily` on date) returns all 302,426 rows, because every `review_date` is at midnight. Minor issues: D-C8. |
| 13 | School starts 2017–2027 | Checked against my knowledge and the web (2025: 11 regions on 08-24, the four western cities on 08-31) | ✅ plausible. 2026 is medium confidence and 2027 is low, both as labelled. **There are no school-holiday flags** (D-C6). |
| 14 | Calendar of the 3-term academic years | Web: three terms ran 2021/22–2024/25; the Cabinet approved a return to two semesters from 2025/26, with an MoE calendar to 1451H | Not encoded anywhere (D-C6) |

**Table A: announced vs Umm al-Qura vs calendar (after fix)**

| AH | Ramadan day 1 | Eid al-Fitr | Eid al-Adha (10 DhH) | Note |
|---|---|---|---|---|
| 1436 | Thu 2015-06-18 | Fri 2015-07-17 | **Thu 2015-09-24** (UQ 09-23) | DhH fixed by AUDIT-C |
| 1437 | Mon 2016-06-06 | Wed 2016-07-06 | **Mon 2016-09-12** (UQ 09-11) | DhH fixed by AUDIT-C |
| 1438 | Sat 2017-05-27 | Sun 2017-06-25 | Fri 2017-09-01 | ✅ |
| 1439 | **Thu 2018-05-17** (UQ 05-16) | Fri 2018-06-15 | Tue 2018-08-21 | Ramadan override (A3) |
| 1440 | Mon 2019-05-06 | Tue 2019-06-04 | Sun 2019-08-11 | ✅ |
| 1441 | Fri 2020-04-24 | Sun 2020-05-24 | Fri 2020-07-31 | ✅ |
| 1442 | Tue 2021-04-13 | Thu 2021-05-13 | Tue 2021-07-20 | ✅ |
| 1443 | Sat 2022-04-02 | Mon 2022-05-02 | Sat 2022-07-09 | ✅ |
| 1444 | Thu 2023-03-23 | Fri 2023-04-21 | Wed 2023-06-28 | ✅ |
| 1445 | Mon 2024-03-11 | Wed 2024-04-10 | Sun 2024-06-16 | ✅ |
| 1446 | Sat 2025-03-01 | Sun 2025-03-30 | Fri 2025-06-06 | ✅ |
| 1447 | Wed 2026-02-18 | Fri 2026-03-20 | Wed 2026-05-27 | ✅ (all three web-confirmed) |
| 1448 | Mon 2027-02-08 | Tue 2027-03-09 | Sun 2027-05-16 | **Projection (UQ).** Moon age is ≈6.5 h at the 8 Mar sunset, so Eid could be 03-10. |

**Official holiday lengths (checked; not encodable as one rule):**
- **Private and non-profit sector (HRSD, Labour Law regulations).**
  - Eid al-Fitr: 4 days, starting the day after 29 Ramadan (UQ).
  - Eid al-Adha: 4 days, starting on Arafat day.
  - National Day and Founding Day (from 2022): 1 day each. A Friday holiday moves to the Thursday before, a Saturday holiday to the Sunday after (e.g. 2022-09-22, 2023-09-24).
- **Government.** Historically about 10–12 days per Eid, for example from the end of work on 25 Ramadan to 5 Shawwal. The king extended the holiday in 2017 and 2018. Cabinet Decision 532 (2024-01-16) set **4–5 working days** per Eid; it was amended in 2025 for Labour-Law staff in government entities.
- **Banks and Tadawul** announce their own windows.
- The calendar's rule windows (29 Ramadan → 4 Shawwal = 5–6 days; 9 → 13 DhH = 5 days) match none of these (D-C4).

### Scope 2: jeb, laws, aliases

| # | Claim (A4) | How I verified | Result |
|---|---|---|---|
| 1 | The wrapper reproduces `[CLS][CLS] text [SEP] question [MASK] key: desc … [SEP]` | Compared token IDs from `_encode` with `tokenizer(model.build(...))` for 8 cases: README English-key and Arabic-key forms, diacritics, emoji, Latin text and Arabic-Indic digits | ✅ 8/8 token-identical, with mask positions equal |
| 2 | Probabilities equal `model.predict` | Ran both on the same inputs | ✅ max abs diff 4e-5 in fp32 (the reference is rounded to 4 dp) and 6e-4 in fp16. The batch and padding check passes (1.6e-7). `--selftest` reproduces README example 1: Finance 0.981, confidence 0.978. |
| 3 | Truncation | Tested with long text | ✅ Only the state text is truncated: all [MASK]s and the final [SEP] are kept, whereas `model.predict` returns an `error` on the same input. ⚠ The 13-option question takes **184 tokens**, which leaves a state budget of **324 at max_len 512 but only 68 at max_len 256**. **50 of 1,408** subset articles (3.6%) are truncated silently, losing 5.3% of their tokens (D-L4). |
| 4 | Option-order averaging is correct | Code review (pivot aligns by option id) and an independent manual recompute | ✅ The manual result equals `multiway()`. Recomputing 96 stored articles gives a max diff of 6e-4. Position bias is up to 0.12 mean absolute, so averaging matters. |
| 5 | `law_decisions.parquet` integrity | Checked structure and arithmetic | ✅ 40,832 rows = 1,408×13 + 1,408×8×2. Raw rows sum to 1. Derived `yes` = raw topic probability, and yes+none = 1. Keys equal the subset. |
| 6 | Silver AUC: binary ≈0.50, shipped 0.72 | Recomputed from the stored parquet files with A4's regexes | ✅ binary 0.502 (penalty 0.371, i.e. inverted); shipped 0.722. Per-question values are within ±0.03 of the log. ⚠ The log says "1,000–1,300 > 0.5" for the binary run, but penalty has only 635. |
| 7 | Precision@10, recomputed for 3 topics | Recomputed the top-10 from the parquet (identical to `law_decisions_top10.csv`) and read every article | **penalty 10/10** ✅ (all «يعاقب/غرامة»; 7 of 10 are terrorism-financing penalties). **licensing 10/10** ✅ by topic, **7/10** if it must be financial-activity licensing (three are real-estate developer or bankruptcy-trustee licensing). **privacy 5/10** ❌ against the claimed ~6/10; A4's own list names only 5. The Banking Control Law's confidentiality article (art. 19) ranks 145 of 1,408. 17 of 43 PDPL articles are in the top 50. |
| 8 | Article parsing | 10 random subset articles compared with the raw block between headings, plus a corpus-wide heading audit | ✅ 10/10 boundaries are exact. ❌ Amended articles are dropped, some articles are merged or lost, and chapter titles are appended (D-L1 to D-L3). |
| 9 | Banking subset covers the SAMA law, Banking Control, Finance Companies, Payments, PDPL, e-commerce and consumer-protection laws | Catalog scan of 514 titles | ✅ All are present (subset IDs below). ⚠ Some consumer-relevant laws are missing (D-L6). |
| 10 | `aliases.csv`: 483 rows, 18 apps, 33 ambiguous | Compared with `apps.csv`; ran a hit-frequency check of every effective pattern against 302,426 reviews | ✅ 483 rows and 18 apps, the same as `apps.csv`, with no alias shared across apps. ⚠ 37 rows are ambiguous, not 33. **211 of 404** effective terms have zero hits. See D-A1 to D-A4. |

The subset IDs for the claim-9 row:
- L289 SCB law
- L395 Currency law
- L473 Banking Control
- L475 Finance Companies
- L367 Payments
- L430 PDPL
- L296 e-commerce
- Consumer-related: L157, L489, L484, L380

---

## 2. Defects

| ID | Sev | Defect | Evidence | Status |
|---|---|---|---|---|
| **D-C1** | minor | Eid al-Adha 1436/1437 was one day early (UQ instead of the Supreme Court date). Hajj, Arafat and first-10 flags shifted with it. Gate-1 C1 found the same. | The Supreme Court did not see the crescent on 2015-09-13 → 1 DhH = Tue 09-15, Arafat 09-23, Eid Thu 09-24 (the day of the Mina crush). In 2016 it was not seen on 09-01 (an eclipse day) → 1 DhH = Sat 09-03, Eid Mon 09-12. | **FIXED**: `DHH1_OVERRIDE` |
| **D-C2** | minor | The pay date for 2016-10…2017-12 used the 27th rule. MoF actually paid on the **5th of each solar Burj month**, with no weekend shift, until the royal order of 2018-01-06. 11 months were wrong by 1–3 days. | MoF clarification of 2016-10-16 (Cabinet decision 551): 5 Aqrab = 2016-10-27 and 5 Qaws = **2016-11-26 (a Saturday)**. The MoF 2017 notice put the Jawza salary on 30 Sha'ban = **2017-05-26 (a Friday)**. Al-Mowaten Jan 2018: "farewell to the Burjs… 2018 dates after the King's order". | **FIXED**: Burj rule plus a `payday_rule` column |
| **D-C3** | minor | The generic rule "pay date inside an Eid window → last working day before" is invented. MoF contradicts it 3 times out of 3, and it also missed the one real Eid move. | **2017-06**: MoF on 2017-06-04 announced pay on Sun 23 Ramadan = **06-18** (royal directive); the calendar had 06-22. **2020-05**: the MoF 2020 calendar lists **Wed 05-27**; the calendar had 05-21. **2023-06**: the MoF 2023 table lists **Tue 06-27**; the calendar had 06-26. **2026-05**: the rule would give 05-25 against the actual 05-24, and was right only through the override. | **FIXED**: rule removed; 2017-06 override added |
| **D-C4** | minor | The Eid "holiday" windows are generic and match no sector. Compared with private-sector law they flag **22 extra weekdays** in 2015–2027: 29 Ramadan (a working day), 4 Shawwal in 30-day years, and 13 DhH. Compared with the government they are far too short before 2024 (about 10–12 days) and roughly right afterwards (4–5 working days, Decision 532). | `is_public_holiday` and `n_business_days` carry this error. | Open. **Recommend** adding `is_eid_*_private` (the law rule) and a per-year government table if business-day counts matter. SCHEMA wording clarified. |
| **D-C5** | minor | National Day and Founding Day compensation days are missing (Fri → Thu before, Sat → Sun after). | 2022-09-22, 2023-09-24, 2025-02-23 (by the rule; 2025 not individually confirmed); 2023 Founding Day was reportedly 02-22 and 02-23. | Open. Recommend `is_public_holiday_observed`. |
| **D-C6** | major (scope gap) | **There are no school-holiday flags.** The only school feature is the 7-day back-to-school window (2015–16 unknown). The 3-term years (2021/22–2024/25) had several mid-term breaks and long weekends, and there are summer and mid-year breaks every year. Two semesters returned in 2025/26. | `SCHOOL_STARTS` is the only school input; the A3 log says "breaks not included". | Open. It needs the MoE calendars per year, which is judgment-heavy. Recommend a `school_term_calendar.csv` with source and confidence per break. |
| D-C7 | minor | `payday_weekend_shift` literally means "the 27th fell on Fri/Sat". It is also set where no 27th rule applied: Hijri-era months 2016-02, 2016-05 and 2016-08 (inside A7's monthly training window) and Burj-era months 2017-01, 2017-05 and 2017-10. A7 uses it as `payday_shift`. | `common.py:189`, `:216` | SCHEMA clarified. **Recommend** that A7 gate it on `payday_rule == 'gregorian_27th'`. |
| D-C8 | minor | `build_duckdb.py` has three problems. Views embed **absolute paths**, so the DB cannot be moved. Parquet files with the same stem would be **silently unioned** (none today). Views for deleted files are never dropped. | `views.setdefault(name, []).append(f)` + `union_by_name=true` | Open (robustness). Use relative paths with `SET file_search_path`, fail on stem collisions, and drop stale views. |
| **D-L1** | **major** | **`parse_laws.py` drops every article whose heading is directly followed by «تعديلات المادة».** In that layout the heading is followed by «تعديلات المادة», then the heading again, then the amendment notes, then the article body. The first occurrence has an empty body and is skipped as having fewer than 3 words. The second is skipped as an amendment block. **632 articles in 50 laws** are lost corpus-wide (4.0% of headed articles). **25 are lost in 9 banking-subset laws**: AML 14, 15, 16, 18, 28, 33, 50; Commercial Fraud 5, 13, 23, 25, 27; SCB 8, 11, 14; Commercial Paper 38, 118, 119; Bankruptcy 46, 147; Terrorism-financing (CFT) 12, 83; Bankruptcy Regs 2; E-Transactions 24; Movable Security 1. The A4 log calls these "stubs/repealed", which is wrong. | The text after the notes is the original article: AML art. 14/15 still contain the phrase the 1447 amendment deleted. It can therefore be recovered. | **Open** (judgment: where the notes end and the body begins). In one case (SCB art. 14) the unquoted new wording comes before the original. **Fix:** keep the block after the repeated heading, drop note lines (`^[-*•]`, «عدلت/عُدلت/صدر/تعديل/تم تعديل/إضافة/حذف/وذلك بموجب/المرسوم», quoted `"…"` blocks), and add `is_amended` and `amendment_notes`. Then re-run `build_subset.py` and `run_law_decisions.py`. |
| D-L2 | minor | Headings the parser does not recognise. (a) A title after the ordinal with no colon («المادة (1) تعريفات», «المادة الأولى تعريفات»): **209 lines merged** into the previous article in 25 laws, and **3 whole laws lost** (Nationality law 42 headings, GCC mining law 52, International Dates Council 40). This contradicts "34 laws have no headings"; only 31 have none. (b) «مكرر» articles: CML art. 20 bis is dropped. (c) Inline «( المادة … )» subtitles in the SCB law: **art. 13 is lost and art. 16 is merged into art. 15.** | Heading audit (c18, c26) | Open. Accept `المادة <ordinal|(n)> [title]` and `مكرر`; split on inline «( المادة … )». (a) is outside the subset. |
| D-L3 | minor | Chapter and section titles are appended to the end of the previous article. | **210 of 1,408** subset articles (1,138 of 15,109 corpus-wide) end with a «الفصل/الباب/الفرع …» line. | Open. Strip trailing title lines. |
| D-L4 | minor | Truncation is silent. There is no `n_tokens` or `truncated` column. A4's "max_len 256 vs 512: no difference" test was effectively run on 68-token excerpts. | 50 of 1,408 truncated at 512 | Open. Store the token count and a truncation flag; consider chunking with a max over chunks. |
| D-L5 | minor | Overstated or inaccurate claims in the A4 log: privacy ~6/10 (actually 5/10); binary run "1,000–1,300 above 0.5" (penalty 635); 33 ambiguous aliases (actually 37); "34 laws have no headings" (31). | See above | Log only |
| D-L6 | minor | Gaps in subset completeness for consumer topics. The subset leaves out Competition (L387), Commercial Data (L291, which `EXCLUDE_TITLE` removes explicitly), Civil Transactions (L379, the main **compensation** law), Telecom & IT (L278, service continuity and user protection) and Commercial Courts / Enforcement (L364/L310, dispute timelines). The corpus also has no SAMA rules or circulars (consumer-protection principles, fees, complaints). | Catalog scan (c19) | Open (judgment). The weak precision on fee, compensation and service topics is partly structural. |
| **D-A1** | **major** | **SAB's "safe" aliases are generic phrases:** «البنك الأول» (52 hits in other apps' reviews, e.g. masked «[review fragment removed]» praising another bank), «تطبيق الأول» (21, e.g. «[review fragment removed]», meaning the old app), «بنك الأول» (3), «الأول بنك» (2). They are used both as aliases and as the `safer_pattern` for the ambiguous «الأول». About 78 of the roughly 86 SAB other-app hits come from them. | c20 (hit counts; masked snippets of 3–6 words) | Open. **Do not edit while splits are frozen.** Before any competitor analytics, require «ساب/SAB/السعودي الأول» next to «الأول». |
| D-A2 | minor | Matching bug in `ar_text.load_alias_patterns` (A5a code): the right boundary `(?![a-z])` does not block Arabic letters, so aliases match inside longer words. Alinma misspellings «الانمى/انمى» normalise to «الانمي» and match «الانميشن» (animation; 4 false positives). Barq «بارق» matches «بارقام». | c20 | Open. Use `(?![\w])`. (It affected only the stratification heuristics in `make_splits`; labels are unaffected.) |
| D-A3 | minor | Factually wrong aliases: "BSF Albilad" (albilad; BSF is Banque Saudi Fransi), «بنك ساب فرانسي» (bsf), «ساب استثمار» (saib), «بنك الرؤية» (vision_bank; not an official name). SAB's current English name **"Saudi Awwal Bank"** is missing. | `aliases.csv` | Open |
| D-A4 | minor | Ambiguous common words that are not flagged: «سايب» (SAIB; Gulf dialect for "loose/neglected", and the start of «سايبر»), «بارق», «برق.», «برق ي», «تحويل برق» (all ordinary "lightning" phrases), «تطبيق stc», «تطبيق اس تي سي», «ستي سي» (could be the STC telecom app), «تطبيق العربي» and "al arabi", "vision app", «الانماء/انماء» (generic "development"; low risk). | c20 | Open. Mark them `ambiguous=true` with safer patterns. |

---

## 3. Changes made

A backup of every original is in `work-logs/AUDIT-C-backup/`: `build_calendar.py.orig`, `test_calendar.py.orig`, `SCHEMA.md.orig`, `calendar/*.parquet`, and sha256 hashes before and after.

1. **`scripts/build_calendar.py`**
   - `DHH1_OVERRIDE`: UQ 2015-09-14 → 2015-09-15 and UQ 2016-09-02 → 2016-09-03. This applies to the Adha, Hajj and first-10 flags.
   - Burj pay regime for 2016-10…2017-12: pay on the 5th day of the Burj month, with Burj start days from a table and no weekend shift.
   - `PAYDAY_OVERRIDE[(2017, 6)] = 2017-06-18`. The (2026, 5) override is kept.
   - **Removed** the generic "Eid window → last working day" pay shift.
   - New column **`payday_rule`** ∈ {`hijri_25th_approx`, `solar_burj_5th`, `gregorian_27th`}.
   - `payday_regime` is unchanged, because A7's `common.py:182` depends on its labels.
   - The `UQ_NOTE` text now names the overrides and still contains "1 day".
2. **`scripts/test_calendar.py`** has new assertions:
   - Adha 2015 and 2016 windows, Hajj start and the end of the first 10 days.
   - Eight official MoF pay dates: 2016-10-27, 2016-11-26, 2017-05-26, 2017-06-18, 2018-12-27, 2020-03-26, 2020-05-27, 2023-06-27.
   - `payday_rule` coverage.
   - Result: **ALL CALENDAR TESTS PASSED**.
3. **`docs/SCHEMA.md`**: rows for the Eid windows (sector rules, announced DhH), `payday_regime`, the new `payday_rule`, `is_gov_payday`, and the meaning of `payday_weekend_shift`.
4. **`data/processed/calendar/*.parquet`** were regenerated (`cal_daily` now has 35 columns).

**What changed in the data, before → after:**
- **Daily flags (4 rows each):** `is_eid_adha_holiday`, `is_hajj_days`, `is_dhul_hijjah_first10` and `is_public_holiday`. For example, Adha 2015 moved from 09-22…26 to 09-23…27, and 2016 from 09-10…14 to 09-11…15.
- **`is_gov_payday`: 26 rows (13 months):**

| month | before | after |
|---|---|---|
| 2016-11 | Sun 27 | **Sat 26** |
| 2016-12 | Tue 27 | Mon 26 |
| 2017-01 | Thu 26 | Wed 25 |
| 2017-02 | Mon 27 | Fri 24 |
| 2017-03 | Mon 27 | Sat 25 |
| 2017-04 | Thu 27 | Tue 25 |
| 2017-05 | Sun 28 | **Fri 26** |
| 2017-06 | Thu 22 | **Sun 18** |
| 2017-10 | Thu 26 | Fri 27 |
| 2017-11 | Mon 27 | Sun 26 |
| 2017-12 | Wed 27 | Tue 26 |
| 2020-05 | Thu 21 | **Wed 27** |
| 2023-06 | Mon 26 | **Tue 27** |

- **Other tables:**
  - `month_payday_date` and `cal_monthly.gov_payday_date` changed for the same 13 months.
  - `cal_monthly.n_business_days` for 2016-09 went from 17 to 16.
  - The weekly Adha, Hajj and payday counts changed in the affected weeks.
  - `hijri_umm_al_qura_note` text changed on all rows.
  - `cal_events` is unchanged.

**Downstream impact, for AUDIT-E / A7 (not re-run by me):**
- **A7 monthly features:** `post_payday_share` changes in exactly 13 months: 2016-11…2017-12 (except 2017-07/08/09), 2020-05 and 2023-06. The monthly models train from 2016-01, so the backtests should be re-run.
- **Weekly features:** they change only in weeks before `WEEKLY_TRAIN_START` (2015-09, 2016-09, 2016-11…2017-06, 2020-05), so the weekly models are unaffected.
- **`peak_weeks.parquet`:** the backcast rows for those weeks are stale until `peaks.py` is re-run.

---

## 4. Residual risks

- **Projections.** All 2027 Hijri dates are UQ projections; Eid al-Fitr 2027 could be 03-10. 2026/27 school start is medium confidence and 2027 low.
- **Hijri fields.** `hijri_*` fields remain pure Umm al-Qura while the event flags use announced dates (Ramadan 1439, DhH 1436/1437). A7's `post_eid`/`pre_adha` come from `hijri_day`, so they are UQ-based on those days.
- **Burj era.**
  - Burj month starts come from the standard Saudi table. They are consistent with every MoF anchor: 5 Aqrab, 5 Qaws, and 30 Sha'ban 1438 = 5 Jawza.
  - "No weekend shift" rests on two official weekend paydays.
  - January 2018 is assumed to follow the 27th rule (order dated 2018-01-06).
- **Pay rule before 2020.** The weekend rule for 2018–2019 was not checked month by month; I saw MoF pages for 2020, 2022, 2023 and 2026 only.
- **Pay before Oct 2016.** The Hijri-25th approximation is unverified. 6 of its 22 dates fall on a weekend.
- **Eid and school.** Eid and holiday windows stay generic (D-C4), and school holidays are absent (D-C6). Any per-sector business-day analysis is therefore approximate.
- **Law decisions.** They are rank scores and exclude amended articles (D-L1). Zero-shot jeb is weak on 5 of 8 topics, and the argmax is unusable: `q_compensation` is the argmax for 490 of 1,408 articles.
- **Aliases.** Spelling variants are unvalidated (211 of 404 have zero hits). The SAB and boundary issues (D-A1, D-A2) would distort any competitor-mention metric.

## Sources (web checks)

- **Eid al-Adha 2015:**
  - [Peninsula Qatar: Eid al-Adha 2015 on Sep 24](https://thepeninsulaqatar.com/article/14/09/2015/Eid-Al-Adha-to-Start-on-September-24)
  - [Emirates 24|7: Eid al-Adha in Saudi Arabia on Sep 24](https://www.emirates247.com/news/emirates/eid-al-adha-in-saudi-arabia-on-sept-24-2015-09-13-1.603236)
- **Eid al-Adha 2016:**
  - [Arab News: Arafat Day is on Sept. 11](https://arabnews.com/node/978741/)
  - [Daily Tribune Bahrain: GCC to celebrate Eid al-Adha on Sep 12](https://newsofbahrain.com/bahrain/24680.html)
- **Eid al-Fitr 2016:** [Arab News: Eid will be on Wednesday](https://arabnews.com/node/949136/)
- **2026 dates:**
  - [Saudi Gazette: Ramadan 2026 crescent call](https://saudigazette.com.sa/article/658934)
  - [Saudi Gazette: Arafat Day on May 26, Eid al-Adha on May 27](https://saudigazette.com.sa/article/661414/saudi-arabia/arafat-day-on-tuesday-may-26-and-eid-al-adha-on-may-27)
  - [Bol News: Eid al-Fitr set for March 20](https://www.bolnews.com/world/no-moon-sighting-in-saudi-arabia-eid-al-fitr-set-for-march-20)
- **Pay rules:**
  - [MoF clarification of 2016-10-16 (Burj 5th)](https://www.mof.gov.sa/ar/w/%D8%AA%D9%88%D8%B6%D9%8A%D8%AD-%D9%85%D9%86-%D9%88%D8%B2%D8%A7%D8%B1%D8%A9-%D8%A7%D9%84%D9%85%D8%A7%D9%84%D9%8A%D8%A9-%D8%A8%D8%B4%D8%A3%D9%86-%D8%AA%D8%AD%D8%AF%D9%8A%D8%AF-%D9%85%D9%88%D8%B9%D8%AF-%D8%B5%D8%B1%D9%81-%D8%A7%D9%84%D8%B1%D9%88%D8%A7%D8%AA)
  - [MoF 2017-06-04 notice (pay on 23 Ramadan)](https://mof.gov.sa/w/%D8%AA%D9%86%D9%81%D9%8A%D8%B0%D8%A7%D9%8B-%D9%84%D8%AA%D9%88%D8%AC%D9%8A%D9%87%D8%A7%D8%AA-%D8%AE%D8%A7%D8%AF%D9%85-%D8%A7%D9%84%D8%AD%D8%B1%D9%85%D9%8A%D9%86-%D8%A7%D9%84%D8%B4%D8%B1%D9%8A%D9%81%D9%8A%D9%86-%D8%A7%D9%84%D9%85%D8%A7%D9%84%D9%8A%D8%A9-)
  - [MoF 2017 notice on restored allowances with the Jawza salaries (30 Sha'ban)](https://mof.gov.sa/en/w/%D8%A7%D9%84%D9%85%D8%A7%D9%84%D9%8A%D8%A9-%D8%AA%D8%B7%D8%A8%D9%8A%D9%82-%D8%A5%D8%B9%D8%A7%D8%AF%D8%A9-%D8%A7%D9%84%D8%A8%D8%AF%D9%84%D8%A7%D8%AA-%D8%B3%D9%8A%D9%83%D9%88%D9%86-%D9%85%D8%B9-%D8%B1%D9%88%D8%A7%D8%AA%D8%A8-%D8%A8%D8%B1%D8%AC-%D8%A7%D9%84)
  - [Al-Mowaten Jan 2018: farewell to the Burjs](https://www.almowaten.net/2018/01/%D9%88%D8%AF%D8%A7%D8%B9%D9%8B%D8%A7-%D9%84%D9%84%D8%A3%D8%A8%D8%B1%D8%A7%D8%AC-%D9%87%D9%86%D8%A7-%D9%85%D9%88%D8%B9%D8%AF-%D8%B5%D8%B1%D9%81-%D8%B1%D9%88%D8%A7%D8%AA%D8%A8-%D8%A7%D9%84%D9%85%D9%88/)
  - MoF payroll calendars: [2020](https://www.mof.gov.sa/mediacenter/Payroll/Pages/2020.aspx), [2022](https://www.mof.gov.sa/mediacenter/Payroll/Pages/2022.aspx), [2023](https://www.mof.gov.sa/mediacenter/Payroll/Pages/2023.aspx)
  - [Ajel: 2026 MoF schedule](https://ajel.sa/guide/salaries/payment-date)
- **Holidays:**
  - [HRSD: holidays and leaves](https://hrsd.gov.sa/en/knowledge-centre/articles/322)
  - [Argaam: Cabinet decision on Eid holidays (532)](https://www.argaam.com/en/article/articledetail/id/1700721)
  - [Argaam: 2025 amendment](https://www.argaam.com/en/article/articledetail/id/1827194)
  - [timeanddate: Saudi National Day](https://www.timeanddate.com/holidays/saudi-arabia/national-day)
- **School:** [Saudi Gazette: two-semester year returns in 2025–2026](https://saudigazette.com.sa/article/653944)
