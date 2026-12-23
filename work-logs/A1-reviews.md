# A1 — Public app-store reviews (2026-12-22)

## What ran
1. `scripts/find_app_ids.py data/raw/app_candidates.csv` (unchanged draft) -> 104 candidate rows. Verified developer names by hand; Barq's Apple id was missing from the finder and was found with a manual iTunes search (6463204586, Barraq Finance Company). Confirmed list: `data/processed/reviews/apps.csv` (18 apps, all with Play + Apple ids).
2. Smoke test (Al Rajhi, 400 Play + Apple RSS): Arabic text present (386/400 contain Arabic), `at` dates, scores, `reviewCreatedVersion` (87% filled), dev replies (99%); Apple RSS gave 10 pages x 50 = 500 reviews with `updated`, `im:rating`, `im:version`, `content`. Fields fine, so scaled up.
3. `scripts/scrape_reviews.py` (one app at a time, 200/page, 1.5 s sleep, backoff, resumable via `.state.json`; Apple 2 s sleep). Only one transient error (Al Rajhi "Missing review response", retried OK). No blocking. Raw is in `data/raw/reviews/` (local only; user names/avatars/author fields never written).
4. `scripts/clean_reviews.py` -> `reviews.parquet` (302,426 rows), `releases.parquet` (2,261 rows), `app_stats.csv` (36 rows).

Run end to end: `python -I scripts/scrape_reviews.py data/processed/reviews/apps.csv data/raw/reviews` then `python -I scripts/clean_reviews.py data/processed/reviews/apps.csv data/raw/reviews data/processed/reviews`.

## Per-app counts (n_ar_usable = Arabic and not low-content; Play / Apple)
| app | Play usable | Play date range | Apple usable | Apple date range |
|---|---|---|---|---|
| al_rajhi | 29,228 | 2023-12-16..2026-12-21 (hit 60k cap) | 257 | 2026-09-22..12-21 |
| snb | 19,090 | 2022-02-02..2026-12-21 | 255 | 2026-02-21..12-20 |
| tabby | 23,105 | 2020-10-31..2026-12-21 | 240 | 2026-07-28..12-21 |
| tamara | 15,964 | 2021-04-25..2026-12-21 | 317 | 2025-11-04..12-21 |
| alinma | 8,775 | 2023-02-25..2026-12-21 | 201 | 2026-01-22..12-21 |
| barq | 10,589 | 2024-07-26..2026-12-21 | 32 | 2026-12-13..12-21 |
| stc_bank | 7,459 | 2023-10-30..2026-12-21 | 263 | 2026-10-27..12-21 |
| urpay | 6,755 | 2022-01-22..2026-12-21 | 331 | 2025-11-08..12-20 |
| riyad | 4,316 | 2024-05-29..2026-12-21 | 200 | 2026-08-21..12-21 |
| sab | 2,992 | 2020-01-01..2026-12-19 | 218 | 2023-11-06..12-20 |
| d360 | 2,621 | 2023-10-31..2026-12-21 | 214 | 2026-11-11..12-21 |
| anb | 2,271 | 2023-06-12..2026-12-21 | 136 | 2026-11-06..12-21 |
| albilad | 1,699 | 2025-02-13..2026-12-21 | 331 | 2025-02-22..12-21 |
| bsf | 1,159 | 2024-05-30..2026-12-21 | 237 | 2025-05-20..12-21 |
| aljazira | 1,153 | 2024-11-26..2026-12-21 | 296 | 2025-03-09..12-20 |
| tiqmo | 900 | 2023-10-19..2026-12-20 | 184 | 2024-06-02..12-13 |
| saib | 442 | 2024-11-06..2026-12-21 | 187 | 2024-10-19..12-20 |
| vision_bank | 427 | 2025-10-25..2026-12-21 | 67 | 2024-08-29..12-21 |

recommend_drop (per app-store row, n_ar_usable < 300): all Apple rows except albilad, tamara, urpay (RSS caps at 500). Play rows: none. At app level (Play+Apple) no app is under 300; weakest are **vision_bank (494), saib (629)**; **tiqmo (1,084)** and **bsf/aljazira** are thin (1.1-1.4k) for churn modelling.

## Problems / observations
- **Play history is shallower than 2020 for most apps.** The NEWEST feed ends early (e.g. SNB stops at 39,939 rows / Feb 2022, Alinma Feb 2023, banks mostly 2023-2025) — Google appears to expose only a recent window. Al Rajhi hit the 60k cap at Dec 2023. Only tabby, tamara, sab, urpay reach back to 2020-2022. Long-horizon churn analysis must treat coverage windows per app as different.
- Apple RSS is max 500 and typically covers only the last 1-12 months; Barq returned only 50, vision 133, saib 297.
- **Dev replies:** Play dev-reply share varies from 0% (snb, stc_bank, aljazira) to ~99% (albilad, vision) — reflects bank policy / API exposure, not necessarily behaviour. Apple RSS exposes no replies (all false) and no thumbs-up (null).
- ~52% of rows are low content (<3 words / emoji-only), mostly one-word "ممتاز". lang_flag: ar 287,459 / en 8,405 / mixed 6,562.
- 64 pre-2020 rows dropped (SAB only). Play pagination overlap deduped (e.g. SAB 5,600 raw -> 5,536).
- PII masking: after masking the only remaining 10+ digit runs are junk strings and 800-prefixed bank hotlines (intentionally not masked). Counts masked: 11 phone, 7 card, 7 national-ID-like, 0 email/IBAN.

## Release table method
`releases.parquet`: per app+store+version string, first_seen_date = earliest review date carrying that version (Play `reviewCreatedVersion`; Apple `im:version`), n_reviews = reviews with it. This is a **lower bound / estimate** of release date (lag between release and first review; Play users on old versions may also review late). Play version coverage ~81-95% of rows; for rows with no version string nothing is imputed.

## Assumptions
- Play `at` timestamps are naive (library returns local time); treated as UTC. Apple `updated` converted properly to UTC. Possible ±1 day edge errors.
- Cleaning converts Arabic-Indic digits to ASCII inside review text (needed for PII regexes).
- Where an app has several consumer apps, took the main retail app only: BSF = new "BSF Mobile" (com.bsf.retail.production); older `com.bsffm` (500k+ installs) NOT collected, so BSF pre-2024 history is lost. Alinma wallet "alinmapay" excluded. SAB's app is Al Awwal (merged into SNB) so may go quiet.
- SAIB Play id is the Saudi Investment Bank app (com.saib.mobile.retail), not the Egyptian SAIB.
- Vision Bank typed as digital_bank; urpay/barq/tiqmo wallets; stc bank digital_bank.
- Apple title not included in text (only body `content`).
- lang_flag: 'ar' if Arabic share of letters >= 0.5; 'en' if <= 0.1 (mostly Latin); otherwise 'mixed'. The spec left the Latin threshold open. PII tokens are removed before computing.
- Salt for review_uid is in `data/raw/reviews/.salt` (local, never publish). Raw review ids are not stored in processed data.

## Gate-1 fixes (2026-12-23)
**R1 – Unicode digit PII masking.** `clean_reviews.py::mask` now runs `norm_digits()` first: NFKC, then every char with `unicodedata.digit` -> ASCII (plus the old Arabic-Indic/Persian map). Added a last catch-all rule `NUM` that masks any remaining 9+ digit run except `800\d{7}` hotlines (18 junk/amount runs such as `100000000`, keyboard strings, two 11-digit ids). Re-ran `clean_reviews.py`: row count 302,426 and the review_uid column are identical to the pre-fix backup (asserted; backup deleted after the asserts passed). 296 rows have changed text (most from NFKC: presentation forms, fullwidth and similar; the rest from NUM and the 5 subscript-digit phones); text_len_words changed in a few, lang_flag in a few, is_low_content in 4. `make_splits.py` was NOT run (labeling is owned by another agent; uids are unchanged, so splits stay valid, but labeling text for any of the 296 rows could differ from the labeling copy). `scripts/test_pii.py` added (NFKC-normalised: 0 email, SA\d{2}, +966/00966/9665, 05x incl. spaced, 5xxxxxxxx, and 0 `\d{9,}` runs apart from 800 numbers): PASS.
**R2 – coverage windows.** `data/processed/reviews/app_coverage.csv` (36 rows: app_key, store, first/last review date, first/last full month, n_reviews_total, n_usable_ar, truncation_reason). Reasons: Apple = rss_500; al_rajhi Play = scrape_cap; albilad and vision_bank Play = app_launch; all other Play = feed_end. Apple rows with no full month in range have blank full-month fields. `scripts/common_window.py` holds COMMON_WINDOW (2025-03-01..2026-11-30), ROBUST_WINDOW (2025-11-01..2026-11-30) and `filter_common(df)` (Play, ar, not low-content). Apple is for per-app snapshots only.
Common-window usable Play counts: tiqmo 320, saib 357, sab 363, vision_bank 376 (partial: Play only from 2025-10-25), bsf 792, anb 818, aljazira 1,021, albilad 1,501, d360 1,981, urpay 2,128, riyad 2,692, alinma 2,754, snb 3,361, tamara 5,767, stc_bank 6,914, barq 8,624, tabby 8,996, al_rajhi 13,945. All 18 >= 320; the 17 apps other than vision_bank cover the whole window. Robust window min is 154.
Correction (R3, not yet fixed in code): Play `at` is machine-local (Riyadh), not UTC as stated in Assumptions above.
