# AUDIT-A: app-review collection and cleaning (Opus, max effort, 2026-12-23)

**Scope**
- **Scripts:** `find_app_ids.py`, `scrape_reviews.py`, `clean_reviews.py`, `test_pii.py`, `common_window.py`.
- **Data:** `data/raw/reviews/` (read-only) and `data/processed/reviews/*`.
- **Logs and context:** the A1 / A1-fix log, Gate-1 (`GATE1-review.md`), `SCHEMA.md` and `18-FINAL-PLAN.md`.
- **`data/processed/labeling/`:** only *read* (the split schema and `review_uid`s, to measure overlap). Nothing there was written.

**Method**
- **Recomputation:** every number below was re-derived with `.venv\Scripts\python.exe -I` from scratch scripts in `<scratch>\AUDIT-A\` (`a01`–`a17`).
- **Real functions, not copies:** the audit tests the actual `mask()` / `lang()` / `low()` functions.
  - The pre-audit version was extracted from the backup file by AST.
  - The new version was imported with importlib.
- **External access:** exactly one request, an iTunes `lookup?id=6463204586` (Barq Apple, the only ID with no raw metadata). No reviews were re-scraped.
- **Privacy note:** one local context print during the audit showed a personal name from an advert row (see D1). It is not reproduced here or in any file.

## Verdict: **PASS-WITH-FIXES**

| | Blockers | Majors | Minors | Nits |
|---|---|---|---|---|
| Found | 0 | 1 | 12 | 2 |
| Fixed by AUDIT-A | – | 1 | 5 (D2, D3, D4, D5 partly, D11 doc) | 1 |

**The review layer is numerically sound:**
- Every processed column recomputes exactly from raw.
- Row accounting closes.
- `review_uid`s are salted, unique and leak no raw IDs.
- All 36 store IDs are the official apps.

**Fixed:**
- direct identifiers (social-media handles) that survived masking, and the masking blind spots behind them;
- Apple dates in UTC;
- wrong, unreproducible truncation reasons in `app_coverage.csv`;
- a silent-salt hazard that could orphan all labels.

**Labeling impact of the fixes:** batch membership is unchanged (verified by simulation), and no batch file text is affected.

---

## Verified claims

| # | Claim | How verified | Result |
|---|---|---|---|
| 1 | The 18 apps / 36 IDs are the official apps | (a) Raw candidates in `data/raw/app_candidates.csv`: each ID must be rank 0 under the right key, with the official developer. (b) All 7,580 raw Apple review `link` hrefs must contain `id=<apple_id>`. (c) Brand-mention matrix over usable reviews. (d) iTunes lookup for Barq Apple. | **PASS.** (a) 35 of 36 IDs are rank 0 with the official developer. (b) 0 link mismatches. (c) The app's own brand is the most-mentioned brand in 35 of 36 app×store cells. The exception is urpay Play, where Al Rajhi (its parent, via neoleap) gets 4.1% vs urpay's 3.5%. (d) Barq Apple: seller *Barraq Finance Company*, bundle `sa.com.barraq` (same as the Play package), released 2024-07-21, 242,391 ratings, genre Finance. Its reviews carry 45% fintech terms (Barq Play 44%). Look-alikes were correctly excluded: Arab Bank Plc "Arabi-Mobile" (vs ANB), SAIB Egypt (Play `com.mbanking.saib`, Apple 1512278660), Tabby clones (ImpiusV, JTR Apps), stc pay BH, Muun / Wallet of Satoshi. *Process note:* auto-picking rank 0 in the raw search would have mapped Barq Apple to **urpay**. A1's manual check prevented that. |
| 2 | Raw → processed accounting | Raw line and entry counts, ID duplicates, pre-2020 rows, then compared with the parquet | **PASS.** 302,490 raw (Play 294,910 + Apple 7,580). 0 duplicate IDs. 64 rows before 2020-01-01, all SAB, dropped by `CUTOFF`. Expected 302,426 = processed 302,426. |
| 3 | `reviews.parquet` = f(raw) under the current code | Independent re-implementation joined on uid; all 13 columns compared | **PASS.** 0 mismatches in every column, both before and after the AUDIT-A re-clean. |
| 4 | Dedup | `drop_duplicates('review_uid')` on `store\|reviewId` | **PASS.** 0 in-file duplicates and 0 IDs shared across apps. All Play IDs are UUIDs (294,910); all Apple IDs are numeric (7,580). 3 same-app, same-day identical-text pairs remain (6 rows); content dedup is `make_splits`' job (`dup_group`). |
| 5 | `review_uid` is a salted hash and leaks no raw ID | Recomputed sha256(`store\|id\|salt`). Searched every string cell, the text column (UUID regex), the CSVs and the parquet key-value metadata for any raw ID. | **PASS.** 64-hex, unique, 128-bit salt (never printed). 0 raw IDs anywhere. Parquet metadata holds only `pandas` / `ARROW:schema`. The salt is git-ignored (`**/.salt`, `data/raw/`). |
| 6 | No usernames or reviewer names as fields | Key sets of every raw record, plus processed columns | **PASS.** Play raw records have the same 9 keys everywhere (no `userName` / `userImage`). Apple raw records have 10 keys, with `author` popped. No user column exists in any processed file. Names *inside free text*: see residual risk 1. |
| 7 | Scrape stop behaviour vs documented caps (Play `--play-max 60000`, 2020 floor; Apple 10×50) | Read `google_play_scraper` 1.4.0 `reviews.py`. Last batch sizes, state files, the log, and Apple page sizes in raw. | **PASS on mechanics, FAIL on labels (→ D2).** **Library:** 1.4.0 returns `[]` only on Google's end-of-feed signal or an empty page, and otherwise raises. The scraper retries with the same token, so the single logged Al Rajhi error lost nothing and duplicated nothing (0 duplicate IDs). **Play:** Al Rajhi stopped at the 60,000 cap. SAB stopped at the 2020 floor. The other 16 ended on Google's end-of-feed, each on a partial last page. **Apple:** 12 apps reached 10×50. saib (last page 47) and vision_bank (33) exhausted the feed. barq (1 page), alinma (6), tiqmo (7) and bsf (9) stopped when the RSS returned an *empty* page. |
| 8 | A1 / A1-fix numeric claims | Reconstructed the pre-R1 masker; re-ran `test_pii`; recomputed `app_stats`, `app_coverage` and the common-window counts | **PASS.** The R1 re-clean changed 296 texts and flipped 4 `is_low_content` values (exact; also 9 lang flips and 17 word-count changes). Common window (Play, `ar`, usable, 2025-03-01 → 2026-11-30, inclusive): all 18 per-app counts match the log, total 62,710, minimum 320 (tiqmo). Robust window minimum 154 (saib). All numeric fields of `app_coverage.csv` match. Exceptions: see D2 and D5. |
| 9 | `lang_flag` / `is_low_content` (sample of 60, stratified over 8 strata, judged by hand; masked snippets only) | Rule reading plus judgment | **PASS for analysis.** **`ar` / `en` labels:** 46 of 46 correct (`ar` usable 14, `ar` low 8, `ar` 3-word 6, `ar` with some Latin 4, `en` usable 10, `en` with some Arabic 4). **`mixed` labels:** 5 of 14 are correct. 6 are wrong in kind: 4 emoji-only rows that should be `none`, 1 Ethiopic-script row that should be `other`, and 1 Latin "ok" pushed into `mixed` because an Arabic `٪` sign counts as an Arabic letter. 3 are arguable: Arabic sentences with a Latin brand (`stc`, `samsung pay`) that sit just under the 0.5 Arabic share. **`is_low_content`:** follows the rule in 60 of 60, but 13 of the 30 sampled "usable" rows are generic praise. 1★ rows are 13.5% low-content vs 62.6% of 5★ rows, so the filter mostly removes short praise. See D7. |
| 10 | Release-date logic: `first_seen_date` = min(review_date) per app × store × version | Recomputed; looked at the lag to the 3rd review, cross-store agreement and semver order | **PASS for in-coverage versions.** The recompute matches exactly (2,261 rows). Lag from first-seen to 3rd review: median 1 day, p90 5 days. The same version string on both stores: Apple − Play first-seen median 0 days (IQR −2 … +1). **Not reliable for pre-coverage builds** (→ D6). |
| 11 | `common_window.filter_common()` | Code reading plus counts | **PASS.** Play ∧ `lang_flag=='ar'` ∧ ¬low ∧ inclusive bounds; the data's min/max dates in the window are exactly 2025-03-01 and 2026-11-30. |
| 12 | PII masking | Re-ran `test_pii.py`. 78 synthetic adversarial forms (fake values) against the real `mask()`. Separator-tolerant scans of the data. | **PASS after fix.** `test_pii` passed before the fix, but 32 of 78 adversarial forms survived and 4 real rows held direct identifiers (D1). After the fix: 0 of 78 survive, 14 negative controls are unchanged, and the extended `test_pii` passes. |

---

## Defects

| # | Sev | Defect | Evidence | Status |
|---|---|---|---|---|
| **D1** | **major** | **Direct identifiers survive masking, and the PII test was blind to them** | **Realized:** 4 rows / 5 tokens. They are listed below the table. **Latent:** 32 of 78 adversarial forms survived the masker. These are listed below the table too. `test_pii.py` and the copy of its checks in `build_batches.py` could not see most of them. | **FIXED.** The changes are listed below the table. |
| D2 | minor | **`app_coverage.csv`: `truncation_reason` is wrong for 19 of 36 rows, and the file was produced ad hoc** (no script generates it, so a re-clean would leave it stale) | **Play feeds labelled `feed_end`:** 11 of them (alinma, aljazira, barq, bsf, d360, riyad, saib, snb, stc_bank, tamara, urpay) **start at the app's launch**. Their first 14 days carry launch-era builds (0.x / 1.0.x: e.g. riyad 0.0.160, d360 0.1.38975, bsf 1.0.0, snb 1.0.3), and volume ramps from single digits a month. Barq is confirmed independently by its Apple release date (2024-07-21, vs Play start 2024-07-26). **SAB:** stopped by the scraper's 2020 floor (64 raw pre-2020 rows), not by feed end. **vision_bank** (labelled `app_launch`): Play's earliest builds are v1.49+, while iOS had v1.0.0 in Aug 2024. **Apple:** 6 rows labelled `rss_500` never reached the cap. saib and vision_bank are complete feeds. barq, alinma, tiqmo and bsf stopped at an empty page; Barq got 50 reviews in 9 days from an app with 242k ratings. **Narrative consequence:** the A1 claim that "Google appears to expose only a recent window" is mostly wrong. Most brands launched *new* apps in 2021–2025; their legacy apps were not collected. | **FIXED.** `clean_reviews.py::write_coverage()` now regenerates the file on every run, using a documented rule (in its docstring). Two columns were added: `earliest_version` and `reason_evidence`. All count and full-month fields are unchanged. **Ambiguous cases, for the orchestrator to override if wanted:** *tabby*: the rule gives `feed_end` (earliest build 1.2), but its 1→4→19 per-month ramp looks near-launch; *vision_bank*: the rule gives `feed_end`, but it could be a soft launch. |
| D3 | minor | Apple dates converted to **UTC**, not Asia/Riyadh (Gate-1 R3, left open by A1-fix) | Apple `updated` carries a −07:00 offset. 636 of 7,580 Apple rows (8.4%) were one day early. | **FIXED.** `tz_convert("Asia/Riyadh")`. Effects: 636 `review_date` values +1 day (Apple only); 35 Apple `first_seen_date` values +1 day; 3 date edges in `app_stats` / `app_coverage`. Play is unaffected: its `at` is machine-local, and the machine runs Arab Standard Time. |
| D4 | minor (latent, high impact) | `clean_reviews.py` silently creates a **new salt** if `.salt` is missing | That would change every `review_uid` and orphan splits, silver labels and the human gold set. A plausible trigger: copying raw data without dotfiles. | **FIXED.** The script now refuses to run when `.salt` is missing but `reviews.parquet` already exists. |
| D5 | minor | Factual errors in the docs | (i) A1 log: "Play pagination overlap deduped (SAB 5,600 → 5,536)". There were 0 duplicates; the 64 dropped were the pre-2020 cutoff. (ii) A1 log: "Google exposes only a recent window" (see D2). (iii) A1 log: "Apple RSS exposes no thumbs-up". `im:voteSum` / `im:voteCount` exist, and 233 rows have votes; the pipeline drops them. (iv) `apps.csv` SAB note "merged into SNB". SAB = SABB + Alawwal; SNB = NCB + Samba. The SAB app is actively maintained (Play v8.9.0 seen Dec 2026) and is the only SAB retail app in the raw search results. So Gate-1 R7's "legacy app?" concern is answered as far as local data allows; its low volume (about 45 reviews a month) looks real. (v) The `common_window.py` and Gate-1 statement "Apple windows 9 days to ~22 months": SAB Apple spans about 37 months. (vi) Gate-1 "version-order inversions 5 of 1,169" understates the problem (see D6). | **FIXED:** (iv) and the Barq note in `apps.csv` (notes column only); (v) the docstring. **Recorded here:** (i)–(iii), (vi). |
| D6 | minor | **`releases.parquet` has no flags for builds whose `first_seen_date` is not a release date** | 152 versions are "stale": a semantically higher version of the same app × store was first seen earlier. 92 of them have ≥5 reviews, and 117 are Al Rajhi Play 4.x builds "first seen" in 2024–25. Among versions with ≥5 reviews, 48 of 1,837 adjacent semver pairs are out of order. 37 versions are left-censored (first seen on the coverage start day). 113 have a single review. | **RECOMMENDED** (a judgment call, so not changed). Add `is_left_censored` (`first_seen == coverage start`) and `is_stale` (as defined in the Evidence cell). Post-update event studies should use only versions with n ≥ 5, not stale and not censored. |
| D7 | minor | `lang` / `low` semantics (Gate-1 R4 and R5 still open) | (a) 6,361 no-letter rows are labelled `mixed` and should be `none`. (b) Non-Arabic, non-Latin scripts get `mixed`; there is no `other`. (c) The AR regex counts Arabic punctuation (، ؟ ٪) as letters. (d) `en` really means Latin script: 573 usable `en` rows contain no common English word. (e) 5,198 usable rows have fewer than 3 distinct tokens (filler). (f) Two-word complaints are excluded: 1,774 Arabic two-word low-content rows contain a friction keyword, 1,559 of them rated 1–2★. | **RECOMMENDED, NOT changed.** Changing them would alter the ar-usable set, and therefore batch membership. (a)–(c) are safe to apply to non-`ar` rows later. |
| D8 | minor | Apple `has_dev_reply=False` actually means "unknown"; Apple votes are dropped | `share_dev_reply` = 0.0 for every Apple row in `app_stats` reads as "banks never reply on Apple". `im:voteCount > 0` in 233 rows. | RECOMMENDED: use `NA` for Apple; optionally add `vote_sum` / `vote_count`. |
| D9 | minor | Raw data keeps more personal data than needed | Raw Play rows keep the full `replyContent`: in about 4.5% of 114,758 replies (5,149), a greeting is followed by a non-generic token, i.e. a possible customer name. Apple titles and Play `appVersion` are kept but unused. | RECOMMENDED for future scrapes: keep only `has_reply` + `repliedAt`. Raw files were not modified (local, git-ignored). |
| D10 | minor | Scraper robustness | (a) An empty Apple page stops the feed without a retry; this caused D2's four early stops. (b) Play `done` conflates cap, cutoff and feed end. (c) The `token is None` check never fires (harmless). (d) The backoff sleep is never reset after an error (only slower). | RECOMMENDED: retry an empty page at least twice with a pause; write `stop_reason` into the state file; re-fetch Apple for barq, alinma, tiqmo and bsf if Apple snapshots are used. |
| D11 | minor | Cell size inside the common window | Months with fewer than 20 usable reviews: sab 16 of 21, vision_bank 18, tiqmo 16, saib 15, albilad 9, anb 5, bsf 4. | Documented in the `common_window.py` docstring. **RECOMMENDED** for A8/A9: aggregate these apps quarterly or pooled before publishing. |
| D12 | minor | `build_batches.py` carries its own, older copy of the PII checks | It lacks the handle and separator checks. | RECOMMENDED to the labeling auditor: import the checks from `test_pii.py` / `clean_reviews.py`. |
| D13 | minor | Play `at` is the time of the last edit | 1,905 rows have `dev_reply_date < review_date`. | RECOMMENDED: response-time metrics must drop or clip negative lags. |
| n1 | nit | `app_version.replace("", None)` forward-fills on pandas < 3 | The project runs pandas 3.1.2, and there are 0 empty strings | **FIXED** (dict form). A re-run produces identical outputs. |
| n2 | nit | `NUM` also masks 9-digit `920xxxxxx` corporate unified numbers | Over-masking that predates this audit | Noted, unchanged. |

**D1, realized leaks (4 rows, 5 tokens).** All 4 rows are in `splits.parquet` as `train_pool`; none is in a batch file or test_human.
- **SNB (Play):** a loan-broker advert carrying a person's name, a masked phone, and a Snapchat and an Instagram handle (shapes `a******###`, `a******##`).
- **alinma:** "للتواصل سناب" ("to contact: Snap") + a handle (`Z**.**`).
- **d360:** an `@🇸🇦` + name signature.
- **urpay:** the corporate handle `@u****_****`.

**D1, latent gaps (32 of 78 adversarial forms survived).**
- **Phones:**
  - separators `. / _ ، ( )`, double spaces, or fully spaced digits;
  - LRM, RLM, zero-width or bidi-isolate marks between digits;
  - keycap emoji digits;
  - `+966 (0)`;
  - spaced 9-digit mobiles.
- **National ID / iqama:** spaced or grouped forms.
- **Cards:** dotted or double-spaced.
- **Emails:** obfuscated forms (`at` / `(at)` / `%40` / no TLD / spaces).
- **Social handles:** social-media URLs and `@`-handles.

**D1, fix applied.**
- **Masking:** `mask()` was hardened (separator / bidi / keycap tolerance, grouped IDs, obfuscated emails), and a new `[HANDLE]` token covers `@`-handles, social-media URLs, and a social-media cue followed by a non-brand Latin token.
- **Dry run:** over all 302,490 raw texts, the new masker changed **exactly those 4 rows**. There were no numeric false positives and no `lang` / `low` flips.
- **Tests:** after the fix, 0 of 78 adversarial forms survive and all 14 negative controls are untouched (dates, versions, 800 hotlines, `سناب tabby`). `test_pii.py` now runs 67 unit cases on the real `mask()` plus 12 data checks: **PASS**.

---

## Changes made

All backups are in `data/raw/_backups/AUDIT-A_20261223/` (git-ignored via `data/raw/`, and deliberately not under `data/processed/`, where `build_duckdb.py` would union a second `reviews` view). The folder holds:
- `processed_reviews/`: all 5 files as they were before;
- `scripts/`: `clean_reviews.py`, `test_pii.py`, `common_window.py`, `scrape_reviews.py` as they were before;
- `text_changed_uids.csv`, `apple_date_changed_uids.csv` and `barq_lookup.json`.

| File | Before → after |
|---|---|
| `scripts/clean_reviews.py` | (1) Import-safe: the pipeline runs in `main()` under `__main__`. (2) Apple dates use `Asia/Riyadh`. (3) Hardened `mask()` + `[HANDLE]` (D1). (4) Salt guard (D4). (5) `write_coverage()` writes `app_coverage.csv` (D2). (6) Dict-form `replace` (n1). The uid formula, row order, CUTOFF, `lang` and `low` are unchanged. |
| `scripts/test_pii.py` | Before: 6 regex scans of the data. After: 67 unit cases on the real `mask()` (53 must-mask, 14 must-keep) + 12 data checks (old checks kept, plus any-separator 05x, spaced/grouped national ID, `@handle`, social URL, social cue + handle, obfuscated email). |
| `scripts/common_window.py` | Docstring only (Apple span, early-stopped feeds, cell-size advice). The code is unchanged. |
| `reviews.parquet` | Regenerated. **Row order, `review_uid`s and dtypes are identical.** `text` changed in 4 rows (D1). `review_date` changed in 636 Apple rows, all +1 day (D3). **0 changes** in the other 11 columns, including `lang_flag`, `is_low_content` and `text_len_words`. |
| `releases.parquet` | 35 Apple `first_seen_date` values +1 day. Play: 0 changes. Still 2,261 rows. |
| `app_stats.csv` | riyad Apple `min_date` 2026-08-21 → 08-22. tiqmo Apple `min_date` 2024-06-02 → 06-03. urpay Apple `max_date` 2026-12-20 → 12-21. Nothing else. |
| `app_coverage.csv` | The same 3 Apple date edges. 2 new trailing columns (`earliest_version`, `reason_evidence`). `truncation_reason` changes are in the table below. |
| `apps.csv` | Notes column only: `sab` (corrected) and `barq` (lookup provenance). All other columns are byte-identical. |

| Store | Apps | Truncation reason: old → new |
|---|---|---|
| Play | alinma, aljazira, barq, bsf, d360, riyad, saib, snb, stc_bank, tamara, urpay | `feed_end` → `app_launch` |
| Play | sab | `feed_end` → `date_cutoff` |
| Play | vision_bank | `app_launch` → `feed_end` |
| Apple | alinma, barq, bsf, tiqmo | `rss_500` → `rss_empty_page` |
| Apple | saib, vision_bank | `rss_500` → `rss_complete` |

The resulting reasons are: Play 12 `app_launch`, 4 `feed_end` (anb, tabby, tiqmo, vision_bank), 1 `scrape_cap`, 1 `date_cutoff`; Apple 12 `rss_500`, 4 `rss_empty_page`, 2 `rss_complete`.

**Re-verification after the changes**
- **Independent recompute:** 0 mismatches in all 13 columns.
- **Batch membership:** simulated `build_batches` membership is identical for all 5,150 batch and test_human uids, including the test_human order.
- **Window counts:** the common-window and robust-window counts are unchanged.
- **PII:** `test_pii.py` → PASS.
- **Determinism:** a second pipeline run gives identical content.

**Not touched:** `data/processed/labeling/**` (splits, batches, silver, test_human), raw review files, `scrape_reviews.py`, `find_app_ids.py`, `make_splits.py`, `build_batches.py`.

## Changed `review_uid`s (for the labeling auditor)

**Text changed (4).** All are `split = train_pool`. None is in any batch file or `test_human.parquet`, so **no batch text refresh is needed**. If `build_batches.py` is re-run anyway, the file assignment is identical (simulated). **Do not re-run `make_splits.py`.**

| review_uid | app | change |
|---|---|---|
| `9b04e34d4a…` | snb / play | 2 social handles → `[HANDLE]`. This row is a loan-broker **advert, not a review**: consider marking it spam/irrelevant in the pool. |
| `45a955bb68…` | alinma / play | 1 Snapchat contact handle → `[HANDLE]` |
| `b946a15c7a…` | urpay / play | corporate `@handle` → `[HANDLE]` |
| `a5813cee5c…` | d360 / play | `@`+flag+name signature → `[HANDLE]` (a surname token remains) |

**`review_date` only (636 Apple rows, 333 of them in splits).** Splits and batches carry no dates, so no action is needed. The list is in `data/raw/_backups/AUDIT-A_20261223/apple_date_changed_uids.csv`.

---

## Residual risks
1. **Quasi-identifiers in free text.** Regexes cannot mask these:
   - personal names (the full name inside the SNB advert; about 42 "my name is" + token occurrences; the surname after the masked d360 signature);
   - complaint and ticket numbers (Gate-1 R6, about 10 rows, still open).
   The mitigation remains: text stays local, only aggregates with cells ≥20 are published, and no text is ever quoted (SCHEMA rule 1, Gate-1 L1).
2. **Legacy apps were not collected.** 12 Play feeds begin at a *new* app's launch (2021–2025). The brands' legacy apps were not scraped (e.g. BSF `com.bsffm`, 500k+ installs, rated 2.99 vs 4.71 for the new app). If legacy apps still drew reviews inside the common window, brand-level metrics reflect only the new app's users, probably biased upward. This can't be checked offline. Before publishing cross-bank rankings, probe each brand's legacy app once (metadata or latest review date).
3. **Launch ramps inside the window.** albilad (launched 2025-02) and vision_bank have thin early months, so their early reviewers are self-selected early adopters.
4. **Ambiguous truncation labels.** For tabby and vision_bank the truncation reason is rule-based but ambiguous (see D2).
5. **Incomplete Apple snapshots.** barq (50 reviews in 9 days), alinma, tiqmo and bsf are incomplete. Re-fetch before using Apple snapshots for these apps.
6. **Possible over-masking.** The hardened phone pattern may over-mask some *future* date+time strings (e.g. `05/12/2024 10:30` → `[PHONE]`). There are 0 such cases in the current data. I accept this trade-off in favour of privacy.
7. **`en` means Latin script.** It includes Arabizi and other languages. This is irrelevant to the Arabic analysis.
8. **Cross-audit note.** `build_duckdb.py` unions every `data/processed/**/*.parquet` file by its stem, so a backup copy of any parquet file placed under `data/processed/` silently double-counts its view. AUDIT-D's `labeling/_backup_AUDIT-D_2026-12-23/` currently holds no parquet files (checked read-only), so it is safe. Keep parquet backups under `data/raw/_backups/`.

## Reproduce
```
.venv\Scripts\python.exe -I scripts\clean_reviews.py data\processed\reviews\apps.csv data\raw\reviews data\processed\reviews
.venv\Scripts\python.exe -I scripts\test_pii.py
```
