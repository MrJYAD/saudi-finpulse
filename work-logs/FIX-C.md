# FIX-C — fixes for the AUDIT-C defects (laws, aliases, school holidays, holiday windows)

Agent FIX-C (Opus, max effort), 2026-12-23. Brief: the FIX-C task + `docs/AUDIT-BRIEF.md`; defects from `work-logs/AUDIT-C.md`.
No law text, review text or secrets appear in this log. Law text stays in git-ignored files (`data/raw/`, `articles.parquet`).
`splits.parquet`, batch membership and `review_uid` values were not touched; `make_splits.py` was not run.

## Verdict

| Item | AUDIT-C | Status |
|---|---|---|
| Amended articles dropped (D-L1, major) | 632 corpus / 25 subset dropped | **Fixed.** Parser rewritten; current (amended) text applied. All 25 subset articles present: 23 with the amendment applied; L489:5 only partly, because the source omits the wording of one amendment; L265:38 has only an interpretation note. |
| Headings merged / lost (D-L2) | 209 lines merged, 3 laws lost | **Fixed.** Per-law counts match the source in 37/38 subset laws (the 38th is explained); 491/514 corpus laws (was 421). |
| Chapter titles appended (D-L3) | 211 subset / 1,206 corpus | **Fixed:** 1 subset / 43 corpus remain, mostly ordinary text that starts with «الجزء/الفرع/الفصل». The subset case, L410:1, is a definition, not a title. |
| Silent truncation (D-L4) | 50 / 1,408 cut | **Fixed (policy).** Full text in `articles.parquet`; truncation happens only at model input and is logged: 52 / 1,436 cut. |
| SAB generic aliases (D-A1, major) | ~78 of 86 SAB other-app hits false | **Fixed.** SAB other-app hits 84 → 3. |
| Boundary bug, wrong and unflagged aliases (D-A2–A4) | | **Fixed.** Added a `match_policy` column; updated the matcher. |
| No school-holiday flags (D-C6, major) | | **Fixed.** K-12 calendar 2014/15–2027/28 from MoE calendars, with sources; 2027/28 is `projected`. |
| ND/FD compensation days (D-C5), generic Eid windows (D-C4) | | **Fixed:** observed ND/FD days, plus official per-sector Eid windows (gov / private / banks / Tadawul) with sources. The generic A3 flags are kept unchanged. |

## Backups and hashes

- Backup folder (git-ignored): `data/raw/_backups/FIX-C_20261223/`.
  - It holds the original scripts: parse_laws, build_subset, run_law_decisions, jeb_infer, build_aliases, ar_text, build_calendar, test_calendar, build_duckdb, make_splits.
  - It also holds `SCHEMA.md`, `laws/*` (articles, subset, all law_decisions files), `aliases.csv` and all 7 calendar parquets.
- Hashes are in `SHA256SUMS.before.txt` and `SHA256SUMS.after.txt`.
- Unchanged: `jeb_infer.py`, `build_subset.py` and `build_duckdb.py` (same hashes).
- `make_splits.py` differs from my backup because AUDIT-D edited it at the same time (its run guard). I did not edit or run it.
- `splits.parquet` was last modified on 2026-12-22 23:48, before FIX-C started.

---

## 1. Laws

### 1.1 Parser (`scripts/parse_laws.py`, rewritten)

**How the BOE export is laid out (checked against the raw files)**
- The main text is always the **original** wording.
- The panel «تعديلات المادة» lists the amendments, oldest first. It quotes the new wording when the source gives it.
- 1,434 panels in 224 laws use two layouts:
  - **Layout A (662):** heading / panel / heading / notes / original. The old parser dropped these articles.
  - **Layout B (772):** heading / original / panel / notes. The old parser kept the stale original text.

**What the new parser does**
- A line-level state machine reads both layouts and tracks quotes. It handles:
  - quotes that are unbalanced or written «((…))»;
  - repeated headings used as separators between notes;
  - bulleted sub-notes and bare «1» separators;
  - «وبهذا يصبح نص المادة» consolidated text;
  - quoted-heading-only lines;
  - text swallowed after a stray quote (recovered).
- Unquoted layout-A wording has no end marker. Line counts for the 5 subset cases (L265:118–120, L289:14) were read off the source; the table is `UNQUOTED_A_LINES`.
- **Applying amendments.** Current text = the latest full restatement, then the later partial amendments that can be applied mechanically:
  - phrase replace, delete or insert (spelling-tolerant; unique-occurrence rule, or every occurrence when the note says so);
  - replacing a paragraph, a sub-paragraph inside its parent, the preamble or a paragraph's opening;
  - term-targeted replacement of a definition;
  - additions, appended at the **end** of the article (not inserted at their exact position);
  - paragraph and sub-paragraph deletion;
  - article or chapter repeal (text '');
  - articles re-drafted into fewer articles are marked repealed (`superseded_merge`);
  - law-wide substitutions «أينما وردت في النظام», applied to all articles except the listed exceptions;
  - one note restating several articles: each article takes its own segment.
- If an operation cannot be applied, it is counted (`n_ops_unapplied`) and the article gets `amended_partial_unapplied`. Nothing is guessed.
- **Headings.** The parser recognises:
  - «المادة X: title»;
  - a title with no colon («المادة الأولى تعريفات»);
  - «مادة (n):»;
  - مكرر / مكرراً / (مكرر 2);
  - «(المادة …)»;
  - an inline title «title ( المادة X )»;
  - a colon glued to the title;
  - the misspelling «الثالثون».
  Weak forms are accepted only when the article sequence supports them.
- **Text cleaning.**
  - Trailing chapter lines «الباب/الفصل/الفرع …» (up to 24 words) are stripped.
  - Trailing **section titles** are stripped: a short unpunctuated line after a sentence-final line, such as a two-word subsection heading. This touches 240 articles, 44 of them in the subset, flagged `trailing_title_removed`.
- **Line numbers.** `src_line` is now the raw-file line number; the export header is blanked, not removed.

**New columns**
- The requested "amended" flag is **`is_amended`**, following the `is_*` schema convention.
- `amendment_ref` holds the amendment references, e.g. `RD م/223 (1447/10/27H)`; `amendment_last_hijri` holds the latest Hijri date.
- `text_status` is one of: original / amended_full_text / amended_partial_applied / amended_partial_unapplied / amended_text_missing / amended_no_text_change / repealed.
- Other new columns: `is_repealed`, `is_added`, `article_key` (unique per law: `4`, `4bis`), `article_bis`, `n_amend_ops`, `n_ops_applied`, `n_ops_unapplied`, `amendment_notes`, `original_text`, `op_kinds`, `parse_warnings`, `heading_kind` and `layout`.
- The full text is kept; there is no truncation.

**Before → after**

| | old | new |
|---|---|---|
| articles (corpus) | 15,109 in 480 laws (34 laws empty) | **16,259** in 492 laws (22 empty) |
| articles (38-law subset) | 1,408 | **1,437** (membership unchanged: same 38 IDs) |
| amended articles (corpus / subset) | 0 flagged (current text never applied) | 1,410 / 111 |
| (law, article) keys that are new | – | 1,150 corpus (671 amended), 29 subset |
| subset status | – | original 1,325; full_text 48; partial_applied 35; text_missing 23; partial_unapplied 4; no_text_change 1; repealed 1 |
| corpus status | – | original 14,848; full_text 430; partial_applied 337; repealed 319; partial_unapplied 171; text_missing 153; no_text_change 1 |
| last line looks like a chapter title | 1,206 corpus / 211 subset | 43 / 1 |

- **Subset articles that remain imperfect (IDs only):**
  - `amended_text_missing`: 20 Capital Market Law articles, L157:21 and L489:5. The source gives no new wording, e.g. "amended by M/16 1441"; the original text is kept and flagged.
  - Unapplied: L288:4/8/10. The source's original text is itself truncated (only the first item), so the amendments cannot be applied.
  - Unapplied: one operation in L155:6.
- **Duplicate keys.** 111 duplicate article keys were skipped, keeping the first occurrence. 65 are in L185 (two instruments in one file with restarting numbering) and 18 in L394; only 1 is in the subset, a verbatim duplicate in L495.

### 1.2 Validation

**Article counts per law** (independent check: distinct heading lines in the raw file against parsed keys)
- Exact match: subset **37/38** (was 27/38); corpus **491/514** (was 421).
- The one subset mismatch, L289 (+2), comes from 2 inline-title headings the loose counter cannot see; parsed keys run 1–27 with no gaps.
- **Every** (law, article_no) of the old parse is present in the new one.

**Spot-check of 15 articles** (seed 20261223; 6 amended and 5 original from the subset, 2 amended and 2 original from outside it). Each was read against the raw source.
- The first pass found 3 defects, all fixed:
  - L493:6 "add text to its end" was not applied;
  - L158:5 «تكون بالنص الآتي» note was lost;
  - L042:4 had a section title appended.
- The final pass: **15/15 correct**: L334:33, L303:24, L493:6, L474:21, L334:55, L430:18, L042:4, L409:2, L367:15, L328:11, L480:38, L158:5, L369:222, L297:31 and L428:28.
- More regressions were found and fixed during iteration, comparing each parser version with the previous one row by row:
  - nested sub-paragraph deletion wiped a whole paragraph;
  - multi-article notes gave one article's text to the others;
  - wording that only revised one paragraph was treated as a full restatement because «صدر المرسوم» (a decree was issued) matched the cue for «صدر الفقرة» (the opening of a paragraph);
  - normalised spelling leaked into inserted phrases;
  - «كان آخرها» was misread as "at the end".
- **New test:** `scripts/test_parse_laws.py`, 10 synthetic cases with no law text. It passes.

### 1.3 Truncation and law decisions (`scripts/run_law_decisions.py`, GPU, jeb unchanged)

- **Policy.** `articles.parquet` keeps the full text. `jeb_infer` truncates only the article (state) to the budget left after the 13-option question. Each article's token count, budget and tokens cut go to the new **`law_decisions_inputs.parquet`**.
- **Run at max_len 512 (state budget 324 tokens).**
  - 1,436 subset articles scored; 1 repealed article skipped.
  - **52 truncated** (was 50 of 1,408): 7,206 tokens cut in total, median 71 per truncated article.
  - Median article length is 63 tokens.
- **Outputs.** `law_decisions.parquet` now has `article_key` (41,644 rows) and the top-10 file is regenerated. The top-10 generator is now inside the script; it was missing before.

**Precision@10, old vs new top-10**
- **Method.** The old and new top-10 lists were merged and shuffled, then judged blind; I did not know which list an item came from. Each item was judged on the *current* text of the article it points to. Judgments (IDs and 0/1 only) are in `work-logs/FIX-C-artifacts/precision10_judgments.csv` and the totals in `precision10_summary.csv`.
- **Criteria.** An article counts if its main provision does the following:
  - **penalty:** imposes a penalty or fine;
  - **licensing:** is about a licence or permit to carry on an activity ("strict" = a financial activity);
  - **dispute:** sets a procedure, forum or deadline for complaints or disputes;
  - **privacy:** customer or banking secrecy, personal data or privacy (a regulator's own confidential information does not count);
  - **consumer:** confers protection or rights on customers or consumers, or imposes duties for their benefit;
  - **compensation:** customer compensation, refund or liability for loss;
  - **fee:** disclosure of fees, costs or contract terms to the customer;
  - **service:** availability or continuity of a service or system for customers.

| topic | old | new | overlap of the two top-10s |
|---|---|---|---|
| penalty | 10 | 10 | 10 |
| licensing (strict financial) | 10 (7) | 10 (7) | 10 |
| dispute_timeline | 7 | **9** | 8 |
| privacy_secrecy | 4 | 4 | 9 |
| consumer_protection | 4 | **3** | 8 |
| compensation | 2 | 2 | 9 |
| fee_transparency | 1 | 1 | 9 |
| service_availability | 1 | 1 | 10 |

- The A4 log reported privacy ~6, dispute ~5, consumer ~5 and fee ~2; AUDIT-C reported privacy 5. The differences come from the stricter criteria above: counting regulator-confidentiality articles as privacy would give 5.
- The rankings hardly moved, because amendments change few subset articles.
- The weak topics are still weak: service, fee and compensation are 1–2 out of 10. This is the subset-coverage gap AUDIT-C noted (D-L6), not a parsing problem.

---

## 2. Aliases (`scripts/build_aliases.py`, `scripts/ar_text.py`, `data/processed/aliases/aliases.csv`)

**New column `match_policy`**
- `safe` (423 rows): the alias itself is matched.
- `needs_context` (45): only its `safer_pattern` pieces are matched.
- `never_auto` (15): kept for human reference only.
- `ambiguous == true` exactly when the policy is not `safe`. `ar_text.load_alias_patterns` follows the policy; files without the column fall back to the old rule. A term that equals any non-safe alias of any app is dropped. Effective automatic terms: 404 → 385.

**D-A1 (SAB)**
- These are now `never_auto`: «البنك الأول/الاول», «بنك الأول/الاول», «الأول/الاول بنك», «تطبيق الأول/الاول», «الاوّل».
- Bare «الأول/الاول» is `needs_context`. Its context is now only «البنك السعودي الأول», «السعودي الأول», «ساب الأول» or «الأول ساب»; the old safer patterns were themselves the generic phrases.
- Added "Saudi Awwal Bank" and "saudi awwal".

**D-A2 (boundary)**
- The right boundary is now `(?![\w])`; it was `(?![a-z])`.
- The last letter may repeat («تماراا») because `normalize` collapses only runs of 3 or more.

**D-A3 (wrong aliases)**
- Removed "BSF Albilad", «بنك ساب فرانسي», «ساب استثمار» and «بنك الرؤية».

**D-A4 (unflagged words)**
- `needs_context` (each with a specific safer pattern): «سايب», «بارق», «تحويل برق», «تطبيق stc», «تطبيق اس تي سي», «ستي سي», «تطبيق العربي», "al arabi" and "vision app".
- `never_auto`: «برق.», «برق ي», «تبي» and «الإنمى/الانمى/انمى» (= anime).
- **Not changed, by judgment:** «الإنماء/الانماء/انماء». In 30 of 30 sampled other-app matches (short masked snippets) it meant Alinma Bank, so the low risk AUDIT-C described is confirmed. Making it `needs_context` would drop most true mentions.
- **Residual ambiguity:** «السعودي الأول» is SAB's name but can also mean "the first Saudi …". 1 of the 3 remaining SAB other-app hits is generic.

**Matches on `reviews.parquet` (302,426 reviews; rows = reviews matching that app's aliases)**

| app_key | all before → after | own app | other apps (competitor mentions) |
|---|---|---|---|
| sab | 287 → 137 | 203 → 134 | **84 → 3** |
| barq | 370 → 303 | 295 → 241 | 75 → 62 |
| anb | 91 → 71 | 84 → 65 | 7 → 6 |
| stc_bank | 677 → 659 | 477 → 466 | 200 → 193 |
| tamara | 3,090 → 3,068 | 2,738 → 2,717 | 352 → 351 |
| tabby | 4,198 → 4,188 | 3,801 → 3,793 | 397 → 395 |
| urpay | 352 → 347 | 306 → 301 | 46 → 46 |
| alinma | 1,167 → 1,162 | 1,046 → 1,045 | 121 → 117 |
| d360 | 135 → 130 | 107 → 102 | 28 → 28 |
| snb | 824 → 821 | 745 → 742 | 79 → 79 |
| tiqmo | 88 → 87 | 78 → 77 | 10 → 10 |
| bsf | 83 → 82 | 80 → 79 | 3 → 3 |
| saib | 23 → 22 | 22 → 21 | 1 → 1 |
| al_rajhi | 4,757 → 4,757 | 3,626 → 3,626 | 1,131 → 1,131 |
| albilad / aljazira / riyad / vision_bank | unchanged (203 / 132 / 479 / 47) | | |
| **total** | **17,003 → 16,695** (−310 lost, +2 gained) | 14,416 → 14,217 | **2,587 → 2,478** |

**Frozen splits (informational; nothing changed)**
- `train_label_set` has **343** rows with `sel_reason = heur_competitor`. The old patterns reproduce their stored `competitor_keys` exactly (100%).
- **8 rows (2.3%)** were selected **only** because of the bad aliases: 6 via SAB, 2 via Barq. With the new patterns they have no competitor hit and no generic competitor phrase.
- 10 rows have changed competitor keys; 126 also contain a generic competitor phrase.
- `splits.parquet`'s `competitor_keys` and `split_stats.json`'s competitor counts reflect the old patterns. `make_splits.py`'s own alias-frequency check still has the old inline boundary; it was not run.
- **New test:** `scripts/test_aliases.py` (synthetic strings) passes.

---

## 3. School holidays (D-C6) and 4. holiday windows (D-C4, D-C5)

### Research and reference inputs
- Four research subagents (Opus, max effort) built the reference rows. Every row carries source URL, title, confidence and notes.
- I checked them for plausibility:
  - weekdays: first days and term starts fall on Sunday, breaks end before a Sunday;
  - no overlaps;
  - summer end + 1 = next first day;
  - last day + 1 = summer start;
  - 2023/24 has 180 school days, matching the MoE's own count.
- The files are tracked:
  - `data/reference/calendar/school_calendar.csv`: 141 rows, 2014/15–2027/28, plus 4 KG/primary rows kept for reference only.
  - `data/reference/calendar/official_holidays.csv`: 180 rows, 2015–2027 × {Eid al-Fitr, Eid al-Adha, National Day, Founding Day} × {gov, private, banks, tadawul}.
- **Sources:**
  - official pages: the MoE academic-calendar pages for every year (moe.gov.sa), sama.gov.sa, hrsd.gov.sa, uqn.gov.sa and Saudi Exchange notices;
  - dated press: Okaz, Ajel, Sabq, Al-Madina, Arab News, Saudi Gazette, Argaam, Al-Eqtisadiah, Sayidaty and SPA;
  - university calendars, where the MoE page is wrong.
- **Known issues with the sources, explained in each row's `notes`:**
  - The MoE page still shows some dates from the 2007 ten-year plan (built for the old Thu–Fri weekend) and some one-day offsets; press reports were used instead.
  - Regional exceptions are documented, not flagged: Makkah, Madinah, Jeddah and Taif started a week later in 2025 and 2026.
  - Not researched: KG/primary differences in 2014/15 and 2017/18–2018/19, and the stage-by-stage return to classrooms in 2021/22.

**School-year structure (flags in `school_structure`)**
- 2 semesters up to 2020/21.
- 3 terms with long weekends in 2021/22–2024/25.
- 2 semesters again from 2025/26.

**Projected rows**
- School: **all of 2027/28** (`school_calendar_projected = True`; MoE plan for the first day; ND and autumn break inferred). The 2020 National Day school break is also projected.
- Holidays: 46 of the 180 rows are rule-inferred (`projected = True`): every 2027 row, and 2015–2018 private-sector Eid rows where no announcement was found.

### `build_calendar.py` / `test_calendar.py` / `SCHEMA.md` / DuckDB
- `cal_daily` grew from 35 to **54** columns. All new columns are added; existing semantics are kept for A7.
  - School: `academic_year`, `school_structure`, `is_school_day`, `is_school_break`, `school_break_name`, `is_school_remote` (COVID), `school_calendar_projected` and `school_calendar_confidence`.
  - Holidays: `is_national_day_observed` and `is_founding_day_observed` (Fri → Thu before, Sat → Sun after; e.g. 2022-09-22, 2023-09-24 and 2025-02-23).
  - Holidays: per-sector `is_eid_{fitr,adha}_holiday_{private,gov}`, `is_public_holiday_{private,gov}`, `is_bank_holiday` and `is_tadawul_holiday`.
  - Holidays: `official_holiday_projected`.
- `cal_weekly` gains school and holiday day counts. `cal_monthly` gains `n_business_days_{gov,private,banks}`, `n_school_days` and `school_break_days`.
- New tables: `cal_school_terms` and `cal_official_holidays`.
- **Existing columns that changed:**
  - `is_back_to_school_week`: +14 days, for the 2015-08-23 and 2016-09-18 starts, which were unknown before.
  - `school_date_confidence`: 759 rows. `unknown` is now `none` for 2015–16, and some start-date confidences moved: 2017, 2023 and 2026 up; 2027 from low to medium.
  - Every other existing column is identical to the backup.
- **School days per academic year:**
  - 2015/16: 183; 2016/17: 162; 2017/18: 167; 2018/19: 165 (the last three were shortened before Ramadan);
  - 2019/20: 173 (49 remote); 2020/21: 163 (all remote);
  - 2021/22: 180; 2022/23: 184; 2023/24: 180; 2024/25: 182; 2025/26: 183; 2026/27: 182;
  - 2027/28: 89 to 31 Dec, projected.
- `test_calendar.py` has new assertions: the school structure, known breaks, school days, remote days, projection, observed ND/FD days, a gov bridge day, private Eid 2023, weekly and monthly totals, and the sources present. **ALL CALENDAR TESTS PASSED.**
- `docs/SCHEMA.md` is updated: columns, tables, sources and rules. `build_duckdb.py` was re-run: 35 views, including the new tables and `law_decisions_inputs`.

---

## 5. Tests (final run)

| Test | Result |
|---|---|
| `test_calendar.py` | ALL CALENDAR TESTS PASSED |
| `test_parse_laws.py` (new) | ALL PARSE_LAWS TESTS PASSED |
| `test_aliases.py` (new) | ALL ALIAS TESTS PASSED |
| `test_label_app.py` | OK |
| `test_pii.py` | PASS |
| `test_validate_labels.py` | OK |
| `jeb_infer.py --selftest` | matches `model.predict` (max abs diff ≤ 0.0002) |

## 6. Stale downstream artifacts

- **A7 forecasting** (`data/processed/forecast/*`, `reports/forecast-methods.md`, `reports/figures`): `is_back_to_school_week` changed for 2015–16, and the new school and official-holiday features are not used yet. Re-run the backtests, forecasts, elasticity, peak_weeks and cashless scenarios.
- **Law outputs:**
  - Regenerated: `law_decisions.parquet`, `law_decisions_top10.csv` and the new `law_decisions_inputs.parquet`.
  - **Stale:** `law_decisions_binary_raw.parquet` and `law_topic_multiway.parquet` (old diagnostics keyed to the old article numbering), and any report or Space page built from the old top-10 or old article counts.
  - `scripts/law_variants_eval.py` results were not re-run.
- **Labeling (informational only; frozen by rule):** the competitor keys and counts in `splits.parquet` and `split_stats.json`; 8 `heur_competitor` rows came only from bad aliases.
- **AUDIT-C numbers** for D-L1–D-L4 and D-A1–D-A4 now describe the old state.

## Result files (IDs and counts only, no text): `work-logs/FIX-C-artifacts/`
- `law_article_count_validation.csv`: per-law source heading count vs old and new parse.
- `law_spotcheck_15.csv`: the 15 spot-checked articles.
- `precision10_judgments.csv` and `precision10_summary.csv`.
- `alias_counts_before_after.csv`.
- `label_set_competitor_check.json`.

## Files changed

- **Scripts:** `scripts/parse_laws.py` (rewritten), `scripts/run_law_decisions.py`, `scripts/build_aliases.py`, `scripts/ar_text.py`, `scripts/build_calendar.py` and `scripts/test_calendar.py`.
- **New scripts:** `scripts/test_parse_laws.py` and `scripts/test_aliases.py`.
- **Docs:** `docs/SCHEMA.md`.
- **New reference data:** `data/reference/calendar/school_calendar.csv` and `official_holidays.csv`.
- **Regenerated data:**
  - `data/processed/laws/{articles.parquet, banking_subset.csv (counts only), law_decisions.parquet, law_decisions_top10.csv, law_decisions_inputs.parquet}`;
  - `data/processed/aliases/aliases.csv`;
  - `data/processed/calendar/*.parquet` (9 files);
  - `finpulse.duckdb` (views).
