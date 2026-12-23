# A10: final QA of the Saudi FinPulse Space (2026-12-23)

Auditor: A10/A11, Opus 5.5 at max effort, following `docs/AUDIT-BRIEF.md`.
- Python ran as `.venv\Scripts\python.exe -I`. Scratch work is in `<scratch>\A10\`.
- No other model or external LLM was used. Nothing was uploaded or published, and no git repository was created inside `finpulse/`. The git-ignore check used a throw-away git directory in scratch.
- No review text, user names, review IDs, law text, secrets or tokens appear in this report.
- Browser: Playwright on a separate browser tab against `127.0.0.1:8765`. The server is stopped and the tab is back on `about:blank`.

## Verdict

**PASS-WITH-FIXES.**

The numbers on screen are right: 42 of 42 traced values match their marts, an independent recompute and the source audit. One hard-coded `n` was wrong; it is now computed from the data.

Fixed in this pass:
- the raw MCP call strings in the law-citation column;
- the English words and malformed pieces in the Arabic changepoint citations (43 of 62 rows);
- the missing review-window outline on the "Two clocks" chart;
- a git-ignore gap that would have pushed 6 DuckDB backups holding absolute local paths;
- a dozen copy-editing defects.

Every fix is deterministic: fresh rebuilds of all 26 marts and of the 27 Space files are byte-identical to the live files. Space tests: 11/11 pass (9 before, plus 2 new).

Two things are not done:
- The human VERIFY round is still pending. The Space says so.
- Some repo contents need Jyad's call before anything becomes public. See "Residual risks".

## Verified claims

| check | result |
|---|---|
| App walk, before and after the fixes (4 tabs) | 0 exceptions, 0 error alerts, 0 page errors. Console errors only appeared while the server was being restarted. Charts per tab: 9 / 6 / 4 / 3, and every chart has a painted canvas. |
| SQL / CSV drawers | all **27** opened (10 + 8 + 5 + 4). Each shows `SELECT` and `CREATE VIEW` and 2–6 download buttons. No exception, no raw MCP call and no local path in any drawer. |
| Law citations on screen (after the fix) | Churn tab: 9 cited articles, each with law title + article number, a link to the law's page on laws.boe.gov.sa and a plain-words check label. Methodology tab: 62 rows with links. All links go to `https://laws.boe.gov.sa/…` and open in a new tab (`noopener noreferrer`). No Latin letters in any Arabic cell. |
| "Two clocks" outline | rows 2025 (weeks 10–53) and 2026 (weeks 1–47) are outlined, aligned to the cell edges (screenshot checked). The legend item is "Review window (churn and bridge tabs)". |
| Mobile (420 px) spot check | no page-level horizontal scroll; the masthead and first card render (`A10-screens/5-mobile-420-top.png`). This was a spot check, not a full mobile pass. |
| Number trace | **42/42** on-screen numbers. All headline tiles are included, each traced to its Space table, its mart, an independent recompute or source file, and AUDIT-E / AUDIT-F / A8a / A8b / A6 §11, with its n and definition (Appendix A). Before the fix, 41/42 matched; the miss was the per-app n range. |
| Determinism | A8a and A8b rebuilt into scratch: 26/26 marts byte-identical to the live marts. Export run twice: byte-identical to each other and to `space/data` (27 files, manifest sha256 `b56bc3854a4c76d5…`). The privacy checks inside the export are all 0 (302,426 reviews and 16,259 articles scanned). |
| Independent privacy sweep of `space/` | See the next table. |
| Tests | `space/tests/test_app.py`: **11 passed, 0 failed**. New tests: `test_law_citations_are_readable` and `test_weave_outlines_review_window`. |

Independent privacy sweep of `space/`: everything that would be uploaded, scanned with my own script (`A10-artifacts/privacy_scan.py`, different window sizes from the export's own check).

| item | result |
|---|---|
| review IDs (302,426 uids + 302,490 raw store IDs) | 0 hits |
| review text: 5-word runs | 1 review shares a run of digits ("1 2 …") |
| review text: 24-character windows | 2 windows, both our own label "Cheaper FX / international transfer" |
| law text: 6-word runs, titles removed | 2: a digit run, and an institution name that is part of a cited law title |
| local paths | 0; only `/home/` inside the Dockerfile, which is the container's user home |
| emails, tokens, keys | 0 |
| dotted quads | 4, all app version strings (e.g. `1.22.3.0`), not IP addresses |
| hex runs | only the sha256 file hashes in `manifest.json` |
| schema metadata | none in any parquet file |
| user names | none possible: the raw Play and Apple files hold no author field |

Git-ignore coverage, checked against what a private GitHub push would include (`git ls-files --others --exclude-standard`):
- Before: **477** files, including 6 DuckDB backups (`finpulse.duckdb.pre-*`, `*.before-last-*-run`) and 5 audit CSVs that pair `review_uid` with labels.
- After the fix: 466 files.
- Raw data, `data/processed/labeling/`, `data/processed/reviews/`, `models/`, `articles.parquet` and every `*.duckdb*` file are ignored (checked with `git check-ignore`).

`adjudication_stats.json` (AUDIT-L D9) was recomputed from the final labels:
- My code, run on the final labels with the 2 AUDIT-L edits reverted in memory, reproduces the A5d file **exactly** (all six label-derived sections).
- Run on the current labels, it changes 6 values. No label was written.

## Defects (severity, evidence, fix)

| # | severity | defect | evidence | fix |
|---|---|---|---|---|
| D1 | major | The law-citation column on the Churn tab showed raw MCP calls (`read_law_tool(filename="….txt", article="31")`) | A9 orchestrator note; my pre-fix screenshot | **Fixed at source.** `build_marts_a8b.py` adds `citation_source` (Bureau of Experts at the Council of Ministers, laws.boe.gov.sa) and `mcp_check_label` ("verified: article read in the Saudi Laws MCP" ×20, "verified: found by search in the Saudi Laws MCP" ×7). The export drops `mcp_call` (kept in the local mart for drill-down). The table now reads: Complaint type · Article cited (law and article) · Source (link) · How it was checked |
| D2 | major | Changepoint citations mixed English into Arabic and had malformed pieces | Before: 27 rows with Latin letters (`سريان بعد 1 days من النشر`, `0 days`, `3 months`); 2 rows with an empty `المادة ()`; 15 rows with `المادة/المواد (1,14)`; 1 `تاريخ الإصدار بتاريخ`; titles with double spaces, a trailing full stop or `( … )` padding | **Fixed at source** (`build_marts_a8a.py`): Arabic counted nouns (`يوم واحد`, `يومين`, `3 أشهر`, `120 يومًا`, `سريان من تاريخ النشر`); `صدر بتاريخ`; the instrument is cited when a clause has no article number; `المادة (30)` / `المواد (1، 14)`; tidy titles. The build asserts that no Latin letter is left. **43 of 62 rows** changed; no other column changed |
| D3 | minor | "Two clocks" did not outline the review window | first attempt: the outline was invisible (a markArea on category axes joins band centres, so a one-row box has no height, and markArea z = 1 sits under heatmap cells, z = 2) | **Fixed**: a hidden value-axis pair over the same grid carries the rectangles, with markArea z = 10 (`masthead.py`); legend item and note added; test added |
| D4 | minor | Per-app n was hard-coded as "316 to 13,950"; the true maximum is 13,929 (Al Rajhi) | trace item 5 | **Fixed**: `_per_app_n()` in `tab_churn.py` (3 cards) |
| D5 | major (repo privacy) | `*.duckdb` did not match DuckDB backups. 6 files would have been pushed, and their view SQL holds absolute local paths | throw-away git listing | **Fixed**: `.gitignore` adds `*.duckdb*` |
| D6 | minor (repo privacy) | 5 audit CSVs pair `review_uid` with labels (302 + 302 + 176 + 15 + 2 rows); they are labeling data outside the labeling folder | push scan | **Fixed**: listed in `.gitignore` (files kept locally) |
| D7 | minor (copy) | Internal audit IDs on screen: "AUDIT-F" (rubric notes, label schema, quality tile), "AUDIT-E E-10", "the AUDIT-E safe headlines", "From the A8b build checks (_manifest_a8b.json)" | page text and source grep | **Fixed**: plain-English wording |
| D8 | minor (copy) | R6 statement used app keys (`stc_bank 4, al_rajhi 1`); escalation tooltip showed `transfer_fail; sama`; hyphen-minus in numbers; "CV F1" said twice in rubric notes; "514 statutes, read through the MCP" (the citations come from the Bureau of Experts texts); "(ramadan / eid periods)"; H1/H2 tiles printed "−68% error [53, 76]" (a negative value next to a positive CI); "Card-spending peak week" vs "POS peak week"; the "Range across apps" tile had no Arabic label; changepoint check showed `not_checked` and tool names; its warning said "Citation strings come from the Saudi Laws MCP"; "62 law events" are 62 matches of 59 distinct events | walk text, source | **Fixed**: app names at source; plain labels; true minus sign; "68% lower error [53, 76]"; Arabic label `التفاوت بين التطبيقات`; accurate warning and note; "62 law-event matches (59 distinct events; a few fall in two windows)"; the regime note now explains why a block-bootstrap CI and a DM p can disagree. Several on-screen n's (Sankey, needs, escalation months, post-update) now come from data instead of literals |
| D9 | minor (docs) | `silver/adjudication_stats.json` was stale by AUDIT-L's 2 friction fixes | AUDIT-L D9 | **Fixed**: 6 values (train crash 672→670, other 319→321; all-splits 891→889, 430→432; `match_final` friction A 0.9765→0.9761, B 0.9734→0.9730) plus a `recomputed_after_adjudication` provenance key. Labels untouched. A one-line note added under A5d §6 |
| D10 | minor (docs) | `reports/forecast-methods.md` §5 covered only the weekly per-day convention; monthly rows overstate gains and understate drops more (A8a issue 1) | mart `mart_pos_elasticity_city_monthly` | **Fixed**: a monthly note. National Eid al-Adha −37.7% full-month vs −45.9% typical vs −47.3% linear; Makkah last-10 +112 / +82 / +75%, the largest gap (30.5 pts); national last-10 +21 / +20 / +19%. §6 limitation sentence extended. Values re-derived from the mart |
| D11 | minor (docs) | `docs/SCHEMA.md` did not describe the new citation columns or format | — | **Updated** (law_refs: `citation_source`, `mcp_check_label`, `mcp_call` local only; changepoint `citation` format) |

## Changes made (before → after)

Backups were taken before any edit:
- `work-logs/A10-backup/` holds the original three scripts, all original marts, `SCHEMA.md`, `forecast-methods.md`, the root `.gitignore` (`gitignore.root`), `space.pre-A10.tar` (the whole Space), `SHA256SUMS.pre-A10.txt` (80 files) and `finpulse.duckdb.pre-A10`.
- `data/processed/labeling/_backup_A10_2026-12-23/adjudication_stats.json` (sha `efecacaa…`).

`review_uid` values, `splits.parquet`, batch membership and all labels are unchanged.

| file | before → after |
|---|---|
| `scripts/build_marts_a8b.py` | adds `citation_source`, `mcp_check_label` (law_refs mart 27×33 → 27×35); R6 headline uses app names. Only `law_refs`, `headlines` and the manifest changed (other 10 marts byte-identical) |
| `scripts/build_marts_a8a.py` | `offset_ar`, `title_ar`, `articles_ar` helpers; Arabic-only citation with an assert. Only `mart_changepoint_law_attribution.citation` changed (43/62 rows) |
| `scripts/export_space_data.py` | drops `mcp_call` (reason recorded); plain-English class display notes; LOO label "POS peak week". Space tables changed: law refs (+2 cols, −1), changepoints, headlines, label schema (4 notes), bridge LOO (2 labels), manifest |
| `space/fp/ui.py` | true minus sign; `link()` helper, allowed only for `https://laws.boe.gov.sa/`; link cells in tables; outline legend swatch |
| `space/fp/masthead.py` | review-window outline (hidden value axes, markArea z 10); legend and note |
| `space/fp/tab_churn.py` | readable law table (citation, source link, check label); n's from data; driver labels; Arabic tile label |
| `space/fp/tab_method.py` | changepoint table: plain check labels, Source link column, accurate warning and note, match / distinct counts; lanes and rubric wording; "bootstrap 95% CI" |
| `space/fp/tab_pos.py` | H1/H2 tile wording; toss-up and regime notes; help text without audit IDs |
| `space/fp/tab_bridge.py` | LOO help text without agent IDs |
| `space/fp/charts.py` | legend docstring |
| `space/tests/test_app.py` | +2 tests (9 → 11) |
| `space/data/*` | re-exported (deterministic; see above) |
| `data/processed/marts/*` | rebuilt with `--no-duckdb` (DuckDB views re-bind; law_refs view returns 35 columns) |
| `.gitignore` | + `*.duckdb*`, + 5 uid-bearing audit CSVs |
| `data/processed/labeling/silver/adjudication_stats.json` | 6 values + provenance key (sha `efecacaa…` → `9a38bf80…`) |
| `reports/forecast-methods.md` | §5 monthly convention note; §6 sentence |
| `docs/SCHEMA.md` | law_refs and changepoint citation rows |
| `work-logs/A5d-adjudication.md` | one A10 note under §6 |

New files:
- `work-logs/A10-screens/` (4 full-page tabs + mobile)
- `work-logs/A10-artifacts/`:
  - `trace_numbers.py`, `trace_pre.csv`, `trace_post.csv`;
  - `privacy_scan.py`, `push_scan.py`, `recompute_adj_stats.py`;
  - `git_push_list_after_A10.txt`.

## Residual risks

These need Jyad, or a decision before anything becomes public.

1. **The human VERIFY round is pending.** Every reference label is a Claude label. The headline macro-F1 is 0.767 [0.720, 0.879], below the plan's 0.78 target on the point estimate; the 4-question mean is 0.834. Both are shown with that caveat.
2. **Repo contents to review before any public push.** None of these is a problem for a private repo.
   - Absolute local paths with the Windows user name appear in about 70 work-logs, docs and log files.
   - `data/processed/macro/interim/*.pkl` is 102 MB + 21 MB. GitHub warns above 50 MB, and 102 MB is close to the 100 MiB hard limit. These look like regenerable caches; consider ignoring them.
   - The `mcp_verification_a8a/b.csv` logs hold short MCP search queries (≤159 characters) that quote law phrases, plus English paraphrases (`topic_en`, `scope_en`, `note`).
   - `docs/RUBRIC.md` has example utterances that equal 3 very short real reviews word for word (generic 6-word phrases, no identifiers).
   - `work-logs/AUDIT-A.md` names 4 review uids.
   - `scripts/test_pii.py` uses a gmail-style fixture address; `example.com` would be safer.
3. **The outline relies on a hidden axis pair.** If someone changes the heatmap grid (for example `boundaryGap`), the boxes could drift. The new test checks the geometry, not the pixels.
4. **App names are English only.** No Arabic app names are shown anywhere, so they are consistent by absence. Arabic labels exist for tiles and questions.
5. **Dates on the Methodology tab.** Law-event dates marked "in force (est.)" are estimates (publication assumed 0–30 days after the instrument), and the changepoint dates themselves come from a full-sample scan. Both are stated on screen.

## Appendix A: number trace (42 items, after the fixes)

The full table with independent values, definitions and sources is in `work-logs/A10-artifacts/trace_post.csv`. To re-run it: `.venv\Scripts\python.exe -I work-logs\A10-artifacts\trace_numbers.py`.

| # | Tab | Item | On screen | n | Audit source | Match |
|---|---|---|---|---|---|---|
| 1 | Churn | Common-window reviews | 62,559 (masthead, tiles, limits) | 62,559 | A8b CONFIG: 62,559 | ✅ |
| 2 | Churn | Rage-quit index (tile R1) | 1.23% [1.15, 1.32] | 62,559 | A8b R1: 1.23% [1.15%, 1.32%], 771 reviews | ✅ |
| 3 | Churn | Rage-quit range, lowest app | Arab National Bank 0.2% [0.1, 0.9], n = 814 | 814 | A8b R2: ANB 0.2% [0.1%, 0.9%] (n = 814) | ✅ |
| 4 | Churn | Rage-quit range, highest app | tiqmo 5.4% [3.4, 8.4], n = 316 | 316 | A8b R2: tiqmo 5.4% [3.4%, 8.4%] (n = 316) | ✅ |
| 5 | Churn | Per-app n range (scorecard, friction, needs car… | n = 316 to 13,929 reviews per app (post-fix; was 13,950 hard-… |  | A8b R2: Al Rajhi n = 13,929 | ✅ |
| 6 | Churn | Compared with or moving to: verified named flows | 431 reviews | 431 | A8b R4: 431 named flows | ✅ |
| 7 | Churn | Stated moves among named flows | 76 state a move | 431 | A8b R4: 76 of them stated moves | ✅ |
| 8 | Churn | Migration verified precision | 89.7% [86.7, 92.0] | 493 | A8b §4: 442/493 = 89.7% [86.7%, 92.0%] | ✅ |
| 9 | Churn | Verified complaints to SAMA / an authority | 87 verified reviews | 127 | A8b R6: 87 (127 candidates) | ✅ |
| 10 | Churn | Escalation verified precision | 68.5% [60.0, 75.9] | 127 | A8b §4: 68.5% [60.0%, 75.9%] | ✅ |
| 11 | Churn | Red app-months of tested | 26 red app-months of 294 tested | 294 | A8b R6: 26 red, 39 amber, 294 tested | ✅ |
| 12 | Churn | Escalation grid months / n | 21 months; n = 62,559 | 62,559 | A8b: 18 apps x 21 months | ✅ |
| 13 | Churn | After an app update (tile) | −0.53 pts [−2.48, 0.82]; 383 releases of 14 apps | 383 | A8b R3: −0.53 pts [−2.48, +0.82], 383 releases of 1… | ✅ |
| 14 | Churn | Isolated releases (post-update note) | only 11 releases are isolated | 11 | A8b R3: 11 releases of 5 apps | ✅ |
| 15 | Churn | Weekly rage-quit chart n | n = 62,242 reviews · 91 Sun–Sat weeks | 62,242 | A8b R7: 62,242 reviews | ✅ |
| 16 | Churn | Clear top named need | 10 of 18 apps | 18 | A8b R5: 10 of 18; any need 8.3% | ✅ |
| 17 | Churn | Market complaint (scorecard 'All 18 apps' row) | 48.7% | 62,559 | A8b R8: market 48.7% | ✅ |
| 18 | POS | Weekly holdout MASE (tile) | MASE 0.39 vs 0.85; 54% lower MAE (p = 0.002); 32% vs twin (p … | 52 | AUDIT-E #3: 0.39 vs 0.85, 54% lower (p=0.002), 32% … | ✅ |
| 19 | POS | Monthly holdout MASE (tile) | MASE 0.365 vs 0.662; 45% lower (p = 0.029); no-calendar 0.320… | 12 | AUDIT-E #3/#4 + V9: 0.3647 / 0.3196 / 0.6624; −44.9… | ✅ |
| 20 | POS | Ramadan & Eid weeks (tile H1) | 68% lower error [53, 76], p = 0.009, n = 22 weeks | 22 | AUDIT-E #1/V7: −67.78% [52.7, 75.8], p=0.0086, 22 w… | ✅ |
| 21 | POS | Normal weeks, payday terms (tile H2) | 30% lower error [18, 44], p = 0.0004, n = 130 weeks | 130 | AUDIT-E #2/V7: −29.9% [18, 44], p=0.0004 | ✅ |
| 22 | POS | Next month national forecast (tile H6) | 64.6 bn SAR (61.7–67.7); May 2027 65.9 bn (62.0–69.9); n = 127 | 127 | AUDIT-E #6: Dec 64.6 (61.7–67.7) … May 65.9 (62.0–6… | ✅ |
| 23 | POS | Cashless scenarios (tile H7) | 59% → 64% / 69% / 73% by 2030; n = 58 | 58 | AUDIT-E #7: 59% → 64/69/73% by Dec-2030 | ✅ |
| 24 | POS | Fan chart, national weekly | 333 observed weeks + 8 forecast · backtest n = 96 · backtest … | 333 | AUDIT-E V4 (weekly 2020-08..; holdout n=52) | ✅ |
| 25 | POS | Monthly span (POS tiles card) | monthly 2016-01 to 2026-11 (131 months) | 131 | A2/AUDIT-B: monthly 2016..2026-11 | ✅ |
| 26 | POS | +school-holidays step (ablation note) | −3.5% MAE (p = 0.29) quarterly; −7% (p ≈ 0.08) dense |  | AUDIT-E V7: quarterly −3.49% p=0.286; dense −7.22% … | ✅ |
| 27 | POS | National weekly calendar effects (H5) | salary week +23% [21, 25]; after payday +12%; last-10 +27% [1… | 333 | AUDIT-E #5: +23 [21,25], +12 [10,13], +27 [16,38], … | ✅ |
| 28 | Bridge | Week after payday OR (warning) | OR 1.17 [1.04, 1.31], p = 0.009 | 1,562 | A8b R7: OR 1.17 [1.04, 1.31], p = 0.009 | ✅ |
| 29 | Bridge | Leave Barq out | with Barq left out, p = 0.66; 17 of 18 fits | 18 | A8b R7: 17 of 18, without barq p = 0.66 | ✅ |
| 30 | Bridge | Payday week OR | OR 1.11, p = 0.074 | 1,562 | A8b R7: 1.11 [0.99, 1.26], p = 0.074 | ✅ |
| 31 | Bridge | Ramadan weeks OR | OR 0.99 [0.86, 1.14] | 1,562 | A8b R7: 0.99 [0.86, 1.14], p = 0.90 | ✅ |
| 32 | Bridge | Without the two highest weeks | OR 1.08 (p = 0.15) | 1,528 | A8b R7: 1.08 [0.97, 1.21], p = 0.15 | ✅ |
| 33 | Bridge | App-weeks in the GLM | n = 1,562 app-weeks | 1,562 | A8b R7: 1,562 app-weeks | ✅ |
| 34 | Bridge | Reviews in post-payday weeks (app panel) | n = 15,783 reviews | 15,783 | A8b (per-app descriptive rows) | ✅ |
| 35 | Method | Headline macro-F1 (5 questions) | 0.767 [0.720, 0.879] | 250 | A6 §11.4 / AUDIT-F: 0.7666 [0.720, 0.879] | ✅ |
| 36 | Method | Mean of 4 questions | 0.834 [0.775, 0.874] | 250 | AUDIT-F §2: 0.834 [0.775, 0.874] | ✅ |
| 37 | Method | Gain over zero-shot | +0.609 [0.562, 0.724]; zero-shot 0.158 | 250 | A6 §11.5: +0.609 [0.562, 0.724]; zero-shot 0.158 | ✅ |
| 38 | Method | Per-question F1 (dumbbell) | friction 0.782 · churn 0.935 · competitor 0.905 · unmet 0.712… | 250 | A6 §11.4 table | ✅ |
| 39 | Method | ECE before → after (dumbbell) | friction 0.089→0.049, churn 0.048→0.032, unmet 0.040→0.034 | 250 | A6 §11.4 ECE column | ✅ |
| 40 | Method | Escalation CV F1 (note) | 5-fold CV F1 0.775 [0.680, 0.860] | 54 | A6 §11.6: 0.775 [0.680, 0.860] | ✅ |
| 41 | Method | Pipeline counts | 302,426 reviews · 4,850 silver labels · 142,603 predictions |  | A1 302,426; A5d 4,850; A6 142,603 | ✅ |
| 42 | Method | Changepoints and law events | 11 changepoints · 62 law-event matches (59 distinct events) | 62 | A8a: 62 × 50, 11 changepoints | ✅ |

## Appendix B: re-run

- Marts: `.venv\Scripts\python.exe -I scripts\build_marts_a8a.py --no-duckdb`, then `scripts\build_marts_a8b.py --no-duckdb` (add `--out DIR` for a scratch copy).
- Space data: `.venv\Scripts\python.exe -I scripts\export_space_data.py` (add `--out DIR`).
- Tests: from `space\`, `..\.venv\Scripts\python.exe -I tests\test_app.py`.
- Privacy sweeps: `work-logs\A10-artifacts\privacy_scan.py` (Space) and `push_scan.py <list>` (repo push list).
- Adjudication stats check: `recompute_adj_stats.py --stored data\processed\labeling\_backup_A10_2026-12-23\adjudication_stats.json`.
