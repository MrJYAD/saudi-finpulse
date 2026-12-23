# Gate 1 review: Phase-1 data layer (Opus, read-only audit, 2026-12-22)

Scope: reviews (A1), macro (A2), calendar (A3), laws (A4), and hygiene. No data or scripts were changed. All checks were run with `.venv\Scripts\python.exe -I` from scratch scripts outside R.

## Verdict

| Area | Verdict | Blockers | Majors | Minors |
|---|---|---|---|---|
| 1. Reviews | **PASS-WITH-FIXES** | 0 | 2 | 7 |
| 2. Macro | **PASS-WITH-FIXES** | 0 | 1 | 3 |
| 3. Calendar | **PASS** | 0 | 0 | 2 |
| 4. Laws | **PASS** | 0 | 0 | 1 |
| 5. Hygiene | **PASS-WITH-FIXES** | 0 | 1 | 1 |
| **Gate 1 overall** | **PASS-WITH-FIXES**: Phase 2 can continue; fix the majors before any aggregate is published or the GitHub repo is created | 0 | 4 | 14 |

---

## 1. Reviews (`reviews.parquet` 302,426 rows; `apps.csv` 18 apps; `releases.parquet` 2,261 rows)

### What holds up
- **Columns:** review_uid, app_key, store, review_date, rating, text, text_len_words, app_version, thumbs_up, has_dev_reply, dev_reply_date, lang_flag, is_low_content.
  - There is no user name, reviewer ID, avatar or dev-reply text in any processed file.
  - `review_uid` = sha256(store|reviewId|salt). The raw reviewId is not stored in processed data.
  - Raw Play JSONL keeps only the fields it needs. Raw Apple JSON has `author` popped (verified by grep: no `userName`/`author` keys in `data/raw/reviews`).
- **Independent PII scan** over all 302,426 texts after normalising Arabic-Indic digits:

  | pattern | hits |
  |---|---|
  | email | 0 |
  | obfuscated email | 0 |
  | 05x mobile (spaced/dashed variants) | 0 |
  | +966 / 00966 / 9665 | 0 |
  | 9-digit 5xxxxxxxx | 0 |
  | IBAN SA.. (incl. spaced) | 0 |
  | National ID 1/2 + 9 digits | 0 |
  | 16-digit card | 0 |
  | URL | 0 |

  Other matches:
  - Spaced national-ID pattern: 1 hit, a false positive (a date/time).
  - @handle: 1 hit, a corporate support handle (`@urpay_care`), not personal.
  - Mask tokens present: PHONE 11, CARD 9, NATID 9.
  - Raw runs of 10+ digits: 10. These are junk keyboard strings and two 800-numbers (bank hotlines).
- **App-ID mapping:** I read 2 Play + 2 Apple substantive reviews per app (72 in total). The content fits the app in every case.
  - BNPL apps discuss instalments, Tabby vs Tamara and limits.
  - urpay/tiqmo discuss international transfers, remittances and wallet top-up.
  - D360 mentions "D360". Vision Bank mentions "فيجن".
  - Banks discuss logins, transfers and loans.
  - Apple reviews on bank apps compare against Al Rajhi. Each is still about the reviewed app.
  - No cross-wiring found.
- **Flood/spam:** no bot floods found.
  - Among 83,158 substantive (≥6 normalised words), non-low Arabic rows, only 186 exact-duplicate keys exist (495 rows). They are generic praise ("افضل بنك في المملكه…", tasbih) spread over many days and apps.
  - Only one same-app, same-day identical pair.
  - One cross-app copy-paste: the same suggestion posted to 5 apps on 2026-03-11 (5 rows).
  - The largest daily volume spikes look like real incidents or releases, not bots. Each has diverse text, is dominated by 1★ and carries a new version string:

    | app | date | reviews | 28-day median | stars | distinct texts | dominant version |
    |---|---|---|---|---|---|---|
    | tiqmo | 2024-06-01 | 106 | 1 | 76% 1★ | 104 | v2.6.1 |
    | al_rajhi | 2025-10-05 | 444 | 47 | 87% 1★ | — | v7.3.5/7.3.6 |
    | bsf | 2024-12-29 | 56 | — | 54 of 56 are 1★ | 56 | v1.2.8 |

  - Keep these spikes: they are the rage-quit signal.
- **lang_flag:** ar 287,459 / en 8,405 / mixed 6,562.
  - Random samples of `ar` and `en` were all correct.
  - Urdu-specific letters appear in only 10 rows (8 usable "ar"), which is negligible.
- **is_low_content:** 51.9%, consistent with the rule. Every 1–2-word row is low content; 29 rows with ≥3 words are low content because they contain no letters.

### Defects

| # | Sev | Defect | Evidence | Exact fix |
|---|---|---|---|---|
| R1 | **major** | **PII masking misses non-ASCII digit forms.** `DIG` only maps Arabic-Indic and Persian digits, so stylised Unicode digits pass through unmasked. | 11 rows contain non-ASCII digit characters. After NFKC + `unicodedata.digit` normalisation, **5 rows (4 distinct strings) contain an unmasked Saudi mobile `055#######`**: tabby 3, snb 1, tamara 1. They are written in subscript digits (`₀₅₅…`) inside decorated signatures that also carry a stylised personal name. All 5 are low-content/mixed rows, and none is in `labeling/splits.parquet` or the batches, so labeling is not contaminated. | In `clean_reviews.py::mask`, before the regexes: `t = unicodedata.normalize("NFKC", t)`, then map every char with `unicodedata.digit(ch, None) is not None` to `str(digit)`. Re-run `clean_reviews.py`, then `make_splits.py` (review_uid is stable, so the splits should not change). Add an assertion to a test: zero `\d{9,}` matches after normalisation except the `800\d{7}` allow-list. |
| R2 | **major** | **Coverage windows differ per app, so cross-app comparisons over full history are badly biased.** The Play feed is truncated per app, Al Rajhi hit the 60k scrape cap at 2023-12-16, and Apple RSS keeps only the latest 500 reviews. | See the bias table below. Full-history vs common window shifts mean rating by up to **−1.13★ (SNB: 2.94 → 4.08; 1★ share 46.7% → 19.9%, −26.8 pp)** and **+0.91★ (SAB)**. The Spearman rank correlation of per-app mean rating, full vs common window, is **0.75**, with a max rank shift of **11 places (SNB)**. The pooled Play mean by year swings 4.25 (2021) → 2.88 (2022) → 3.91 (2024) purely from changing app mix (2022 is dominated by SNB). | A8 marts and A9 cross-app charts must filter to the common window below, **Play only**. Add `app_coverage.csv` (app_key, store, first_full_month, last_full_month, truncation_reason ∈ {feed_end, scrape_cap, app_launch, rss_500}) and make every cross-app mart join it. Apple: use only for per-app recent snapshots, never for trends or cross-app ranks (windows range from 9 days for Barq to 22 months). |
| R3 | minor | Apple dates are converted to **UTC**, while Play `at` is machine-local. The machine timezone is "Arab Standard Time" (Riyadh), so Play is already a Riyadh date. SCHEMA rule 2 says Asia/Riyadh. The A1 log wrongly says Play was "treated as UTC". | Raw Apple `updated` = `…-07:00`. Reviews written 00:00–03:00 Riyadh land on the previous day. | `tz_convert("Asia/Riyadh")` for Apple. Correct the A1 log note: Play `at` is local (Riyadh) because `google_play_scraper` uses local `fromtimestamp`. |
| R4 | minor | Emoji-only or no-letter text gets `lang_flag='mixed'`. | 6,366 of the 6,562 `mixed` rows have no letters at all. | Return `'none'` when a+l==0. The current `mixed` bucket then becomes meaningful (196 rows). |
| R5 | minor | `is_low_content` passes repetitive filler. | 5,251 non-low rows have <3 distinct normalised words (e.g. "ممتاز جدا جدا"). | Define low = `len(set(dedup_key(t).split())) < 3` or no letters. |
| R6 | minor | Quasi-identifiers survive in text: complaint/ticket/reference numbers, and personal names next to masked phones. | 10 rows with ticket/reference numbers of 7–10 digits ("برقم ##-######"), all 10 in splits. Example name residue: "…عبدالله الشريف [PHONE]". 14 of the 25 masked-token rows are in splits. | Mask `(?:برقم|رقم (?:الطلب|الشكوى|البلاغ|المرجع)|تذكره برقم)\s*[\d\-\s\u200e]{6,}` → `[REF]`. Keep text local (already the rule). Never quote review text in published artifacts. |
| R7 | minor | `apps.csv` note for SAB is factually wrong. SAB's volume is suspiciously low. | Note says "merged into SNB". SAB is the SABB + Alawwal merger (2019); SNB is NCB + Samba. SAB Play has 5,536 reviews in 7 years (median 45/month) vs Alinma 250/month and Riyad 234/month. | Fix the note. Check on the Play listing that `com.sabb.mobilebanking` is the current flagship retail app, not a legacy one (same risk as BSF). |
| R8 | minor | Al Rajhi Play history is cut by the scraper's `--play-max 60000`, not by the feed. | Window starts 2023-12-16. | Optional: resume with a higher cap (state file is resumable). Not needed for the common window. |
| R9 | minor | `releases.first_seen_date` is left-censored at each app's coverage start and noisy for 1-review versions. | 37 versions have first_seen == window start; 113 versions have n_reviews == 1. Version-order inversions: 5 of 1,169 (fine). | Add `is_left_censored` and `min_reviews` filter (≥5) before using releases for post-update deltas. |

### Coverage bias (Play, Arabic, usable) and the recommended common window

| app | full-history mean★ | mean★ 2025-11..2026-11 | Δ | n in recommended window |
|---|---|---|---|---|
| snb | 2.94 | 4.08 | −1.13 | 3,361 |
| urpay | 2.35 | 2.69 | −0.35 | 2,128 |
| tamara | 4.46 | 4.04 | +0.42 | 5,767 |
| al_rajhi | 3.60 | 3.08 | +0.52 | 13,945 |
| sab | 2.54 | 1.63 | +0.91 | 363 |
| tiqmo (smallest) | 2.10 | 2.21 | −0.11 | 320 |

**Recommended common review window: Play store only, `lang_flag='ar'` and not low-content, 2025-03-01 → 2026-11-30.**
- That is 21 complete months, covers 17 of 18 apps, and avoids the partial December 2026.
- Every app except Vision Bank has its first full month at or before 2025-03. Albilad starts 2025-02-13 (app launch); AlJazira and SAIB start in Nov 2024.
- Minimum n per app is 320 (tiqmo).
- Vision Bank (Play from 2025-10-25, 374 usable in window) is included only in a robustness view, 2025-11-01 → 2026-11-30 (13 months, all 18 apps).
- Small apps (tiqmo, saib, sab, vision_bank: <20 reviews/month) should be reported quarterly, not monthly, to keep cells ≥20.

---

## 2. Macro (`series.parquet` 201,571 rows / 4,655 series; `catalog.csv`)

### Independent recomputation from raw (all match)

| # | Raw source (read directly) | Raw value | Processed series_id | Processed | Result |
|---|---|---|---|---|---|
| 1 | Bulletin xlsx sheet 30c, all 382 months 1995-01..2026-10 (sales SAR k, count units) | e.g. 2024-03 = 59,678,851.047 | `sama_bull_30c__total_points_of_sale_transactions_sales__value_sar_mn__m` | 59,678.851 | max abs diff 1.5e-11 (value), 1e-10 (count), 0 missing months |
| 2 | Weekly PDF 19th-Dec-2026, Table 1 Total, week 13–19 Dec 2026 | 12,878,586 | `sama_pos_w__W3__total__val` @2026-12-13 | 12,878.586 | exact |
| 3 | Weekly PDF 23rd-Mar-2024, Total, weeks 10–16 and 17–23 Mar 2024 (Ramadan) | 11,688,154 / 11,460,980 | `sama_pos_w__W1__total__val` | 11,688.154 / 11,460.980 | exact (stored value from later vintage, identical) |
| 4 | Weekly PDF 13Mar2021, Total 28 Feb–06 Mar 2021; RIYADH 07–13 Mar 2021 | 9,879,423 / 2,678,439 | `…W1__total__val`, `…W1__city_riyadh__val` | 9,879.423 / 2,678.439 | exact |
| 5 | Portal grid `city_Total` & `city_Riyadh`, "Total (1)" value, 2024-Mar and 2026-Nov | 59,678,851; 62,720,498; Riyadh 19,696,466; 22,161,944 | `sama_pos_m__city_x_sector__{total,riyadh}__total__val` | 59,678.851; 62,720.498; 19,696.466; 22,161.944 | exact |

Totals recomputed:
- Σ months = annual for 2019, 2023 and 2025: exact.
- Hist-sector total 2016–2023 vs bulletin: max diff 0.0005 SAR mn.
- Portal city Total 2024-01..2026-10 vs bulletin: max diff 0.0005 SAR mn.

### Units and conventions
- All money is in `value_sar_mn`. Published SAR thousand values are ÷1000, and this is recorded in the unit string.
- All transaction counts are in `count_k`. Weekly counts are published in thousands (kept). Bulletin counts are published in units and ÷1000.
- Terminals are left unscaled. Consistent.
- **Week definition:**
  - All 30,060 weekly rows start on Sunday and span 6 days (Sun–Sat), matching `cal_weekly.week_def='sun'`.
  - The one source typo week (2020-06-20..27) was correctly reset to start Sunday 2020-06-21.
- **Scheme breaks:**
  - Sector W1→W2 is a rename (ratio 1.0000). W2→W3 is a re-cut, with per-sector bridge ratios in `sector_map.csv` (Furniture ×1.50 … Restaurants ×0.86). Misc and Others are flagged as having no equivalent.
  - The hist grid's "Others" includes Gas Stations (documented, and verified in checks.csv).
  - The city "OTHER" redefinition is flagged in `city_map.csv` as not comparable.
  - Handling is adequate and honest.

### Defects

| # | Sev | Defect | Evidence | Exact fix |
|---|---|---|---|---|
| M1 | **major** | **Weekly schemes overlap and there is no canonical stitched series.** A naive union of W1/W2/W3 double-counts 6 weeks. | W1∩W2 = 3 weeks (2024-11-03/10/17, identical values). W2∩W3 = 3 weeks (2025-06-29/07-06/07-13, differ ≤0.002). Union = 351 rows for 345 unique weeks. No gaps after dedup (345 of 345 expected Sundays). | Add stitched series `sama_pos_w__all__total__val` / `__cnt` (and per-city for the 10 stable cities) with precedence W1 ≤ 2024-10-27, W2 2024-11-03..2025-06-22, W3 ≥ 2025-06-29, **or** add an `is_canonical` bool column. A7 must not `concat` the schemes. |
| M2 | minor | SCHEMA.md is stale. | It names the table `macro_series`, but the file is `series.parquet`, which becomes view `series`. It says the SAMA week definition "is being determined", but it is `sun`. | Update SCHEMA: view name, and "SAMA weekly POS ⇒ `week_def='sun'`, `period_start = week_start`". |
| M3 | minor | Unit strings vary for the same measure. | `SAR million` (126) vs `SAR million (published: SAR thousand)` (2,208). `thousand transactions` vs `thousand transactions (published: units)`. | Split into `unit` (canonical) + `unit_published`. Harmless otherwise. |
| M4 | minor | Weekly→monthly day-weighting differs from the bulletin. | Mean abs 0.71%, max 5.5% (A2 checks). | Never mix weekly-derived monthly values with bulletin monthly values in one model. Use the bulletin for monthly targets. |

### Forecast target series (recommended IDs)
- **Primary monthly target:** `sama_bull_30c__total_points_of_sale_transactions_sales__value_sar_mn__m`
  - Continuous 1995-01 → 2026-10 with 0 gaps and 0 nulls. **130 obs from 2016-01.**
  - Exactly equal to the portal hist total (2016–2023) and the portal city Total (2024+).
  - Watch for 2020-04 COVID and the 2021-04 base effect (YoY +142%).
  - It is nominal: deflate with the bulletin 8-1 CPI headline series if real growth is claimed.
- **Companion:** `sama_bull_30c__total_points_of_sale_transactions_number_of_transactions__count_k__m` (same span).
- **One-month nowcast extension (2026-11):** `sama_pos_m__city_x_sector__total__total__val` / `__cnt` (equal to the bulletin to within 0.0005 where they overlap).
- **Weekly target:** stitched total from `sama_pos_w__W1__total__val` + `sama_pos_w__W2__total__val` + `sama_pos_w__W3__total__val` (see M1). That gives 345 contiguous Sun–Sat weeks, 2020-05-10 → 2026-12-19.
- **Sector panel (monthly):** `sama_pos_m__hist_sector__*__val` (2016–2023, W1 scheme) + bulletin `sama_bull_30d__*__m` (2024-01+, activity scheme). Bridge them with `sector_map.csv` ratios, and do not bridge Misc or Others.

---

## 3. Calendar (`cal_daily` 4,748 rows 2015–2027; `cal_weekly` iso/sat/sun 679 each; `cal_monthly`; `cal_events`)

### Checks
- Uniqueness: no duplicate dates, and no duplicate (week_def, week_start).
- `sun` weeks all start on Sunday. Weekend Fri+Sat is correct.
- 2024 paydays follow the stated rule: Sat 27th → Sun 28th, and Fri → Thu 26th.
- Ramadan starts for 2015–2026 match the Saudi announcements I know of.
- Eid al-Fitr day 1 matches for 2015–2026.
- Eid al-Adha day 1 matches for 2017–2026.

**Join test: weekly POS ↔ `cal_weekly(week_def='sun')` on `period_start = week_start`.**
- 351 of 351 rows matched, and `week_end == period_end` for all 351. No off-by-one.
- `sat` and `iso` match 0 rows, as expected. Always filter `week_def`.
- Monthly: 0 unmatched on `period_start = month_start`.

Ramadan 2024 (1 Ramadan = Mon 2024-03-11) and Eid al-Fitr (1 Shawwal = Wed 2024-04-10):

| week_start | POS SAR mn | ramadan_days | eid_fitr_days | has_gov_payday | salary_window_days |
|---|---|---|---|---|---|
| 2024-02-25 | 16,209.2 | 0 | 0 | True | 5 |
| 2024-03-03 | 14,768.8 | 0 | 0 | False | 0 |
| 2024-03-10 | 11,688.2 | 6 | 0 | False | 0 |
| 2024-03-17 | 11,461.0 | 7 | 0 | False | 0 |
| 2024-03-24 | 14,028.5 | 7 | 0 | True | 6 |
| 2024-03-31 | 16,537.9 | 7 | 0 | False | 0 |
| 2024-04-07 | 11,351.3 | 3 | 6 | False | 0 |
| 2024-04-14 | 10,138.8 | 0 | 0 | False | 0 |
| 2024-04-28 | 14,473.5 | 0 | 0 | True (Sun 28 Apr, shifted from Sat 27th) | 3 |
| 2024-06-16 (Eid al-Adha) | 8,343.0 | eid_adha 4 | hajj 4 | | |

How to read the table:
- Ramadan weeks start Sunday 2024-03-10 with 6 Ramadan days, as expected.
- The Eid week 2024-04-07 has 3 Ramadan days and 6 Eid-window days (29 Ramadan → 4 Shawwal = Apr 8–13).
- Monthly: March 2024 has 21 Ramadan days and April has 9 (a 30-day Ramadan). April has `eid_fitr_in_month = True`.
- The pre-Eid shopping peak (03-31 week) and the Eid trough show up exactly where the flags are.

### Defects

| # | Sev | Defect | Evidence | Exact fix |
|---|---|---|---|---|
| C1 | minor | Eid al-Adha 2015 and 2016 are one day early: the calendar uses Umm al-Qura instead of the announced dates. Hajj and Arafat flags are shifted too. | Calendar: 2015-09-23, 2016-09-11. Saudi-announced 10 Dhu al-Hijjah: Thu 2015-09-24 (Mina crush day) and Mon 2016-09-12. | Add Dhu al-Hijjah overrides for 1436 and 1437 (+1 day), as was done for Ramadan 1439. This only affects daily and weekly data before 2017. Monthly aggregates and weekly POS (2020+) are unaffected. |
| C2 | minor | Weekly dtype is `datetime64[us]` while macro uses `[ms]`. | Joins work in pandas and DuckDB. | Cast to `[ms]` for consistency (cosmetic). |

---

## 4. Laws (`articles.parquet`, `law_decisions.parquet`)
- `articles.parquet` (15,109 rows) holds **full `article_text`**: max 21,068 chars, 480 laws. It is local only, which is correct.
- `law_decisions.parquet` (40,832 rows) holds only law_id, article_no, question_id, option_id, prob and method. There is no text.
  - The multiway probabilities sum to 1.0 for all 12,672 groups.
- `law_decisions_top10.csv` and `banking_subset.csv` hold IDs, titles, article numbers and probabilities only.
- **`R\space` is empty, and `R\reports` holds only empty `figures/forecast` folders. No law text is in, or staged for, any publish folder.**
- L1 (minor): there is no automated guard yet. **Fix:** add `scripts/check_publish.py`, run before every push. It fails if any file under `space/` or `reports/` contains:
  - a column named `article_text` or `text`; or
  - any string over 300 chars that matches an `articles.parquet` text or a review text; or
  - a `review_uid`.

## 5. Hygiene
- **Separation:** raw downloads are only in `data/raw/{reviews,sama,gastat,laws}`. Scripts are only in `scripts/`. There are no executable files under `data/`. The SAMA `_probe` folder is empty.
- **Secrets:** grep across all of R (outside `.venv`) for `hf_…`, `ghp_…`, `github_pat_`, `api_key`, `apikey`, `token=`, `Bearer`, `sk-…`, `AKIA…` and `password=` found **no secrets**. The only hit is the variable `continuation_token=token` in `scrape_reviews.py`. A pattern scan of `.venv` for real-looking HF and GitHub tokens: none. There are no `.env` or credential files. (The HF token lives in `~/.cache/huggingface/token`, outside R.)

| # | Sev | Defect | Evidence | Exact fix |
|---|---|---|---|---|
| H1 | **major** (preventive) | **No `.gitignore`.** R is not a git repo yet, but the plan creates GitHub repo `saudi-finpulse` (code only). | One `git add .` would push the following, contradicting SCHEMA rule 1 ("git-ignored storage") and the PDPL/gated-data rules: raw reviews (107 MB), `reviews.parquet` (text), `labeling/*.parquet`, `articles.parquet` (gated full law text), `data/raw/laws` (gated corpus), `data/raw/reviews/.salt`, `models/` (682 MB) and `.venv`. | Before `git init`, create `R\.gitignore` with: `.venv/`, `data/raw/`, `data/processed/reviews/`, `data/processed/labeling/`, `data/processed/laws/articles.parquet`, `models/`, `*.duckdb`, `**/.salt`, `**/.cache/`, `__pycache__/`. Then verify with `git status --ignored`. |
| H2 | minor | The review salt sits inside the raw folder. | `data/raw/reviews/.salt` | Keep it, but cover it with H1. If uids are ever shared, rotate it. |

---

## Fix list for the orchestrator (priority order)
1. **R1:** Unicode-digit PII normalisation → re-run `clean_reviews.py` (and `make_splits.py`; uids are stable).
2. **H1:** `.gitignore` before any repo creation. Add the publish guard (L1).
3. **M1:** Canonical stitched weekly series, or an `is_canonical` flag, before A7 uses weekly data.
4. **R2:** `app_coverage.csv` + common window 2025-03-01..2026-11-30 (Play, ar, usable) enforced in A8/A9. Apple is excluded from trends and ranks.
5. Minors: R3–R9, M2–M4, C1–C2, L1, H2.
