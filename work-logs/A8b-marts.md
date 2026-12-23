# A8b: review-label marts (rage-quit, post-update, verified migration, unmet needs, verified escalation + law refs, Tab 3 payment-failure bridge, scorecard), 2026-12-23

Agent: A8b (Claude, Opus). I followed `docs/AUDIT-BRIEF.md`:
- venv `python -I`, with `sys.stdout.reconfigure(encoding="utf-8")`;
- scratch work in `%TEMP%\claude\…\scratchpad\A8b`;
- no external or non-Claude model;
- nothing published or uploaded.

**AUDIT-F (PASS-WITH-FIXES) rules are applied.** The coordinator's instruction is in §3 and §4. Rare classes are never summed as probabilities. Escalation and migration are **verified candidate lists**, not model counts. Some items are never shown: considering_switch alone, prefers_this_over_competitor, hidden fees.

**Input.** The A6 corpus predictions `models/a6/20261223-071506/out/predictions/a6_corpus_predictions.parquet` (142,603 rows, MARBERTv2 `marbertv2_s2026`), joined to `data/processed/reviews/reviews.parquet` on `review_uid`.

**Writes:**
- `data/processed/marts/mart_review_*.parquet` (12 files) and `_manifest_a8b.json`;
- 12 DuckDB views;
- `docs/SCHEMA.md`;
- the MCP log `data/reference/law_attribution/mcp_verification_a8b.csv`;
- the two local-only verification files the coordinator asked for, in `data/processed/labeling/verified_candidates/` (§4).

Nothing else under `labeling/` or `models/` was written. Hashes taken before and after (§5) prove this.

## 1. Reproduce
```
.venv\Scripts\python.exe -I scripts\build_marts_a8b.py                         # marts + DuckDB views (~25 s)
.venv\Scripts\python.exe -I scripts\build_marts_a8b.py --out DIR --no-duckdb   # dry run elsewhere
```
Environment: Python 3.11.9, pandas 3.1.2, numpy 2.4.6, pyarrow 26.0.1, statsmodels 0.15.0, scikit-learn 1.9.1, scipy 1.17.1, duckdb 2.0.1; BLAS threads = 1. The versions are also stored in `_manifest_a8b.json`, together with the CONFIG, rows / columns / SHA-256 of each mart, SHA-256 of the 17 inputs (both verified lists included) and every check below.

**Determinism.** The final script ran three times: twice into scratch dirs, then into `data/processed/marts/`. All 13 files (12 Parquet files and the manifest) were byte-identical across the three runs. The bootstrap is seeded (20261223, 2000 draws). Rows are sorted and the files carry no build time.

**DuckDB.** The 12 `mart_review_*` views were added, taking the database from 50 to 62 views. None of the 50 earlier views changed. Re-running `build_duckdb.py` on a copy gives the same 62 views with identical SQL and identical `mart_review_*` contents, 0 skipped and no stem collisions. The verified lists are CSV files, so they are never registered as views.

Backups are in `work-logs/A8b-backup/`:
- `finpulse.duckdb.pre-A8b`: the original, never overwritten;
- `finpulse.duckdb.before-last-A8b-run`;
- `SCHEMA.md.pre-A8b`;
- `SHA256SUMS.pre-A8b.txt`.

## 2. Marts (DuckDB views of the same name; columns, rules and reading rules in `docs/SCHEMA.md` → Review-label marts)
| mart | rows × cols | grain | SHA-256 (first 16) |
|---|---|---|---|
| `mart_review_ragequit_weekly` | 1,820 × 39 | (18 apps + market_pooled + market_fixed_weight) × 91 Sun–Sat weeks | 299d4a0670f76841 |
| `mart_review_post_update_events` | 8,682 × 43 | 1,447 version events × 6 metrics | 9f0afe507546f2de |
| `mart_review_post_update_summary` | 342 × 27 | 3 bases × (18 apps + ALL_APPS) × 6 metrics | 9b4f068522e48f41 |
| `mart_review_migration_matrix` | 362 × 35 | from_app (18 + ALL_APPS) × destination (other apps, other, unnamed) | fba3345e83f7d874 |
| `mart_review_migration_sankey` | 73 × 18 | links: 60 app-level + 13 app-type-level | 4995c94743d56b2a |
| `mart_review_unmet_needs` | 114 × 34 | (18 apps + ALL_APPS) × (5 needs + any_need) | 67e3e30a3e0a058a |
| `mart_review_escalation_monthly` | 378 × 63 | 18 apps × 21 months (2025-03..2026-11) | ddd31c47b4a65d30 |
| `mart_review_escalation_law_refs` | 27 × 33 | complaint type × MCP-checked law article (9 cited) | 21b3a3ed2028c4c4 |
| `mart_review_bridge_weekly` | 1,820 × 59 | (18 apps + 2 market rows) × 91 weeks, with the calendar columns joined | 86d9fdd6b5d3d008 |
| `mart_review_bridge_peak_test` | 114 × 31 | 19 pooled-model rows + 5 pooled + 90 per-app descriptive rows | ffcccefcf0df6235 |
| `mart_review_app_scorecard` | 342 × 33 | (18 apps + ALL_APPS) × 18 measures (friction mix 9, churn mix 3, summary 6) | 9b411053e15219ce |
| `mart_review_headlines` | 8 × 14 | R1–R8, rebuilt from the marts on every run | 166b72f84bc775a2 |

Every row has n columns next to its numbers, and these meta columns:
- `aggregation`: the rule used;
- `definition` and `caveat`;
- `config_id`;
- `review_window`, where a window applies;
- `meets_min_cell` (n ≥ 20, SCHEMA rule 1).

The model caveat quotes the test_silver headline macro-F1 **0.767 [0.720, 0.879]** together with the **4-head mean 0.834 [0.775, 0.874]** (n = 250, Claude-silver references). It also says the human VERIFY round is still pending.

## 3. CONFIG (one dict at the top of the script; AUDIT-F §5 applied)
| item | rule | why (AUDIT-F) |
|---|---|---|
| complaint (any of the 8 problem classes), crash / bug, transfer / payment / card failure | mean calibrated probability per cell, t interval; differences by Welch | common classes: Σp / silver count 0.96–1.07 |
| rage-quit index | share with P(active_quit) > 0.75 (Wilson; differences by Newcombe + z) | population precision 0.93; Σp overstates 1.34× |
| quit or considering | share with P(active_quit) + P(considering_switch) > 0.75 | considering alone is never shown (Σp 3.5×) |
| transfer failure, high-precision list | share with P > 0.75, shown beside the mean | precision 1.00, recall ≈ 0.57 |
| fees, unmet needs, all mixes | argmax share (Wilson) | rare classes: no Σp |
| SAMA / outside-body escalation, migration | **verified counts only** (§4) | model precision 0.65 / 0.64 |
| minimum cells | n ≥ 20 per cell; rage-quit trailing 4 weeks n ≥ 200; post-update ≥ 50 reviews per window; unmet needs n ≥ 300 per app | AUDIT-F §5 |
| tests | BH at q = 0.05 within each family; bootstrap seed 20261223, 2000 draws | |
| window | COMMON_WINDOW 2025-03-01..2026-11-30, Google Play, Arabic, usable (`common_window.filter_common`): 62,559 reviews | cross-app comparisons only here |

Never shown: considering_switch alone, prefers_this_over_competitor, and sharia / hidden fees. Argmax SAMA and argmax praise only pick candidates; they are never counts. Rare friction classes (credit, fees) appear only as argmax shares, never as Σp. A scan of every mart's columns and string values finds these class names only in caveat or definition text, where it says they are merged or not shown.

## 4. Verification pass (coordinator instruction; Claude Opus judgment, no other model)
**Candidates in COMMON_WINDOW.**
- **Escalation:** the escalation head's argmax is `mentions_sama_or_formal_complaint`, or P(SAMA) ≥ 0.4 together with a named outside body (the AUDIT-F gate), or a named body together with a complaint verb. The last route is a recall probe using the AUDIT-F `f7` / `f9` regexes on `ar_text.normalize()` text. Total: 127 candidates.
- **Migration:** the competitor head's argmax is `praises_or_moving_to_competitor`, and the text has at least one alias hit of another app (FIX-C `ar_text.load_alias_patterns` / `competitor_hits`). Total: 493 candidates, out of the 1,876 argmax-praise reviews (26%).

**Reading.** I read each candidate once, as masked text: a window of about 12–15 words on each side of the matched term, or the whole review when it is shorter. I judged it against RUBRIC v1.3:
- §6 escalation: only the reviewer's own complaint to SAMA or another *named* outside authority counts, whether done, under way or announced.
- §4 competitor: transfer destinations, merchants, payment rails and the app's own brands are not competitors; parity requests count; "worse than X" counts; a review naming several apps counts the first one presented as better. A10 brand rules apply.

The reading printed snippets to my console only. No review text was written to any file. One masked snippet still showed a personal name; it is not repeated anywhere.

**Files** (local only; `.gitignore` already covers `data/processed/labeling/verified_candidates/`; CSV, so not DuckDB views; **never load into an app**):
- `data/processed/labeling/verified_candidates/escalation_sama_verified.csv`: 127 rows, SHA-256 `c9d8af9e…`. Columns: review_uid, app_key, candidate_source, p_sama, verdict, reason_code, short_reason, rubric_version, verifier, verified_on.
- `data/processed/labeling/verified_candidates/migration_competitor_verified.csv`: 493 rows, SHA-256 `e14b0a95…`. Columns: review_uid, app_key, alias_hits, p_praise, churn_argmax, verdict, verified_key, reason_code, short_reason, rubric_version, verifier, verified_on.
- `short_reason` is a short English paraphrase, never a quote.

The build asserts that today's candidate uids match the lists exactly; otherwise it stops with "re-run the verification pass". It also asserts that each verified_key is valid and that the app keys agree.

**Escalation results.** 87 confirmed, 30 rejected, 10 ambiguous. Strict precision **68.5% [60.0%, 75.9%]**; lenient (ambiguous counted) 76.4%.

| candidate route | n | confirmed | rejected | ambiguous |
|---|---|---|---|---|
| model argmax, no outside-body term matched | 31 | 10 | 19 | 2 |
| argmax + gate (P ≥ 0.4 with an outside-body term), no complaint verb | 13 | 9 | 2 | 2 |
| argmax + gate + body-and-verb pattern | 70 | 64 | 1 | 5 |
| gate + pattern, not argmax | 2 | 2 | 0 | 0 |
| pattern only (recall probe) | 11 | 2 | 8 | 1 |

- Model argmax overall: 83/114 = 72.8% [64.0%, 80.1%]. This is consistent with AUDIT-F's population precision of 0.65 [0.47, 0.80]. An argmax SAMA review that names no outside body is usually not an escalation.
- Confirmed reasons: filed with SAMA 41, announced to SAMA 27, another named body 19.
- Rejected reasons: no body named 10, bank contact only 6, urging others 3, not the reviewer's own complaint 3, bank referred 2, SIMAH 2, rhetorical 1, wish only 1, SAMA in another context 1, not an authority 1.
- Confirmed by app: barq 29, d360 11, al_rajhi 9, stc_bank 8, snb 7, tabby 7, urpay 6, tamara 5, alinma 2, bsf 1, riyad 1, sab 1.

**Migration results.** 442 confirmed, 43 rejected, 8 ambiguous. Strict precision **89.7% [86.7%, 92.0%]**; lenient 91.3%.
- Confirmed reasons: praises the other app 276, **states a move or switch 77**, asks for parity 69, calls this app worse 20.
- The matrix and Sankey carry `verified_move_count` beside the total, and the caveat says to read a flow as "compared with or moving to", not as a switch.
- For 34 confirmed rows the reader's destination is not one of the alias hits (corrected by reading).
- Rejected reasons: prefers this app 12, parity with no competitor 11, transfer mention 8, mere mention 7, own brand 4, no comparison 1.
- Confirmed destinations: al_rajhi 146, tamara 70, tabby 69, snb 36, barq 30, alinma 28, stc_bank 21, urpay 10, d360 9, unnamed 7, albilad 4, other 4, riyad 4, tiqmo 2, aljazira 1, anb 1. That gives 431 named flows.

**Caveats of the pass.**
- **Same-family judging:** the silver labels, the rubric adjudication and this check are all Claude, so errors can be correlated. This is not the human VERIFY round.
- Single reader, single pass; the snippet window can miss context.
- **Recall is not measured.** Reviews the model scored low that have no keyword or alias hit are not candidates, so both counts are lower bounds. Examples: barq as a bare word, unnamed "other banks".

## 5. Checks (all pass; asserted by the build and stored in the manifest)
| check | result |
|---|---|
| corpus integrity | 142,603 rows, 18 apps; probabilities sum to 1 per head (max error 4.8e-8); stored label = argmax for all 6 heads |
| test_human gap | 308 test_human (+sibling) rows have no corpus prediction, 151 of them inside COMMON_WINDOW; excluded (`include_test_human_local_predictions = False`); the window n is 62,559 |
| calibration in the large: labels / Σp / argmax / > 0.75 on test_silver (n = 250) and val (n = 600) | complaint 193 / 186.4 / 184 / 182 and 462 / 454.7 / 453 / 450 (mean_prob fine); crash 71 / 66.5 / 64 / 54 and 148 / 143.7 / 141 / 111; transfer 18 / 15.8 / 16 / 7 and 28 / 32.4 / 35 / 13; fees 9 / 12.0 / 7 / 5 and 32 / 46.5 / 45 / 28; quit 8 / 10.3 / 8 / 6 and 20 / 27.3 / 22 / 12 (the > 0.75 index under-counts, as documented); quit or considering 9 / 14.4 / 9 / 8 and 23 / 37.2 / 25 / 20; any need 30 / 39.2 / 30 / 27 and 100 / 121.3 / 102 / 86 (Σp overstates, so argmax is used) |
| label order in `preds.npz` vs the prediction columns | argmax agreement 0.996–1.0 |
| market share under each rule (sensitivity) | complaint 48.7 / 48.0 / 47.5%; crash 16.3 / 16.1 / 12.8%; transfer 5.93 / 6.41 / 3.29%; fees 3.44 / 2.89 / 1.37%; quit 2.33 / 1.79 / 1.23%; any need 10.8 / 8.3 / 7.2% (mean prob / argmax / > 0.75) |
| version events recomputed vs `releases.parquet` | 1,801 versions, 0 mismatches. Drop flags: 130 stale, 18 left-censored, 227 with < 5 reviews (the flags overlap). That leaves 1,485 qualifying versions; 1,479 after same-day dedup; 1,447 with coverage |
| week key | DuckDB `review_date - dayofweek(review_date)` = pandas key: 0 mismatches |
| bookkeeping asserts | need classes add up to any_need; matrix named flows = Sankey app flows = 431; move counts add up (77) |
| verification coverage | the candidate uids match the two lists exactly (127 + 493) |
| privacy: every string cell of every mart (1,674) | 0 cells share a 6-word run with any review text; 0 long hex runs; none of the 618 verified uids appears; no text, user, uid, verdict or short_reason columns |
| law text: 7-word runs vs all article texts (law titles removed) | 0 hits |
| reproducibility | 3 runs byte-identical (§1); DuckDB copy identical (§1) |
| read-only inputs | `data/processed/labeling/`: the 210 existing files have identical SHA-256 before and after; only the 2 verification CSVs were added. `models/a6/20261223-071506/`: all 79 files identical. The other folders under `models/` (failed A6 attempts, jeb) are dated 07:06 or earlier and were not touched |

## 6. Headline findings (COMMON_WINDOW unless stated; 95% CIs)
- **R1 rage-quit index:** 1.23% [1.15%, 1.32%] of reviews (n = 62,559; 771 reviews with P(active_quit) > 0.75). Quit or considering: 1.89% [1.78%, 2.00%]. This is an index, not prevalence: recall is about 0.66, so it under-counts by about 20–35%.
- **R2 rage-quit by app.**
  - Highest: tiqmo 5.4% [3.4%, 8.4%] (n = 316), d360 3.1% [2.4%, 4.0%] (n = 1,970), urpay 2.5% [1.9%, 3.3%] (n = 2,125).
  - Lowest: ANB 0.2% [0.1%, 0.9%] (n = 814), Aljazira 0.4% [0.15%, 1.0%] (n = 1,011), Al Rajhi 0.7% [0.6%, 0.9%] (n = 13,929).
  - Weekly app cells meeting n ≥ 20: 785 of 1,638. On the trailing 4 weeks, cells meeting n ≥ 200: 423.
- **R8 complaint (mean probability).**
  - Highest: SAB 90.6% [87.7%, 93.5%] (n = 361, 1.70★), tiqmo 79.8%, urpay 73.3%.
  - Lowest: Tamara 23.9% [22.8%, 24.9%] (n = 5,758, 4.39★).
  - Market: 48.7% [48.3%, 49.1%].
- **Top problem class (argmax mix).**
  - Crash / bug for most banks: Al Rajhi 34.6% [33.8%, 35.4%], SAB 36.6%.
  - Transfer / payment failure for barq (20.6% [19.8%, 21.5%], n = 8,608) and urpay (21.0% [19.3%, 22.8%], n = 2,125).
  - Login / OTP / Nafath for stc_bank (10.5% [9.8%, 11.2%]).
  - Missing feature for d360, Tamara, tiqmo and vision_bank.
- **High-precision transfer failures (P > 0.75).** barq 13.0% [12.3%, 13.8%] (1,121 reviews), urpay 12.3% [11.0%, 13.8%], vs a market of 3.3% [3.2%, 3.4%].
- **R3 post-update** (383 releases of 14 apps, ≥ 50 reviews per window).
  - Complaint −0.53 pts [−2.48, +0.82]; crash −0.02 pts [−0.71, +0.61]; quit −0.04 pts [−0.13, +0.05]. These are cluster-bootstrap CIs over apps.
  - 45 releases show a significant complaint rise and 35 a significant fall (BH q < 0.05).
  - **No general post-update spike.** Per app: Tamara +4.2 pts [0.4, 8.4] (37 releases), the only app whose mean CI is above 0 (14 apps tested, not multiplicity-adjusted); d360 −11.3 pts [−20.0, −2.9] (14 releases).
  - Isolated releases are too few to read: 11 releases of 5 apps.
- **R4 verified migration.**
  - 431 verified named flows, 76 of them stated moves.
  - Most named destinations: Al Rajhi 33.9% [29.6%, 38.5%], Tamara 16.2% [13.1%, 20.0%], Tabby 16.0% [12.9%, 19.8%], SNB 8.4%.
  - Top cells: Tamara→Tabby 69 (98.6% of Tamara's flows), Tabby→Tamara 68 (100%), SNB→Al Rajhi 37 (86.0% [72.7%, 93.4%]), Al Rajhi→Alinma 22, barq→Al Rajhi 22.
  - By app type: bank→bank 165 of 172 bank-source flows (95.9%); BNPL→BNPL 137 of 138.
  - Per-source precision ranges from 63% (urpay, 24/38) to 100% in several small apps; the large sources are Tamara 97% (70/72) and Tabby 96% (68/71).
- **R5 unmet needs** (argmax; every app has n ≥ 300). Any need: 8.3% [8.1%, 8.6%] (n = 62,559). Clear top named needs (CI above the runner-up), 10 of 18 apps:
  - cheaper FX / international transfer: d360 10.7% [9.4%, 12.1%], barq 7.7% [7.2%, 8.3%];
  - BNPL / instant finance: Tamara 7.3% [6.6%, 8.0%], Tabby 4.9% [4.5%, 5.3%];
  - limits / bills / autopay / controls: stc_bank 6.5% [5.9%, 7.1%], urpay 5.4% [4.5%, 6.5%], Al Rajhi 2.2% [2.0%, 2.5%], Albilad, Riyad, SNB.
  - In the other 8 apps the top two overlap. tiqmo's cards / rewards 9.5% [6.7%, 13.2%] is notable but not clear of its runner-up.
- **R6 escalation.**
  - 87 verified outside-body complaints (precision 68.5% [60.0%, 75.9%]).
  - Of 294 tested app-months, 65 are severe-complaint clusters above the rest of the market and **0 are spikes above the app's own baseline** (min q_spike 0.41).
  - Flags: 26 red (at least 1 verified complaint that month; 15 of them have exactly 1) and 39 amber.
  - Flagged months by app: barq 21, urpay 21, Tamara 8, d360 6, stc_bank 4, tiqmo 4, Al Rajhi 1. The leading driver of the flagged months is transfer failure for barq (21 of 21), urpay (14 of 21) and d360 (4 of 6), and fees for Tamara (7 of 8), stc_bank (4 of 4) and tiqmo (3 of 4).
  - These flags are persistent level differences, not sudden escalations.
- **Law references** (MCP-checked, no law text; 9 cited):
  - fees: L475 Art 33, L296 Art 8, L157 Art 5;
  - SAMA escalation: L367 Art 13, L367 Art 14, L475 Art 31;
  - transfer failure: L367 Art 8, 13, 2.
  - The law_decisions classifier had only 1 relevant article in each group's top 8, so the citations come from reading, not from the classifier ranking.
- **R7 Tab 3 bridge** (transfer-failure mean probability; binomial quasi-likelihood GLM; app + month FE; cluster-robust SEs by week; 1,562 app-weeks, 62,242 reviews).
  - Payday week: OR 1.11 [0.99, 1.26], p = 0.074.
  - Week after payday: **OR 1.17 [1.04, 1.31], p = 0.009**.
  - POS-peak weeks: OR 1.12 [1.02, 1.23], p = 0.017.
  - Ramadan (spline model): OR 0.99 [0.86, 1.14], p = 0.90. Eid: OR 1.06 [0.90, 1.25], p = 0.50. Non-significance is a valid result.
  - Robustness (argmax counts): week after payday 1.20 [1.05, 1.38], p = 0.008.
  - Sensitivity, without the 2 highest-failure weeks (2025-08-03 and 2025-08-31, barq / urpay bursts): payday 1.12 [1.00, 1.25], p = 0.049; week after 1.08 [0.97, 1.21], p = 0.15; POS peak 1.09, p = 0.067.
  - Leave one app out: the week-after effect keeps p < 0.05 in 17 of 18 fits, but **without barq p = 0.66**. The payday-week effect without Al Rajhi has p = 0.43.
  - Per-app descriptive rows (Welch at review level, optimistic): 13 of 90 are significant after BH. Examples: barq week after payday +4.8 pts [3.3, 6.3]; Al Rajhi payday week +1.6 pts [1.0, 2.1]; barq POS peak +3.2 pts. Ramadan shows mixed signs by app.
  - Reading: the payday / POS association is real in this sample but carried by one or two apps.

## 7. Limitations and open issues
1. **Labels are model predictions.** The human VERIFY round is pending, and the verification pass is a same-family Claude check (§4). Quote the verified precision with every escalation or migration number.
2. **Escalation and migration counts are lower bounds** (recall unknown). Only 26% of argmax-praise reviews have an alias hit; bare "barq" and unnamed "other banks" are missed. Per-month escalation counts are small: red often rests on a single verified complaint.
3. **Fees.** Argmax overstates fees on val (45 vs 32 labels) but not on test (7 vs 9). The fees component of `severe` is a relative signal, so read app-months vs the market, not absolute fee rates.
4. **Bridge effects depend on barq (week after payday) and Al Rajhi (payday week).** Per-app Welch rows ignore within-week clustering.
5. **Post-update.** Releases overlap (only 11 isolated in the window). The per-app mean CIs are not adjusted across apps.
6. **Law references are context, not compliance findings.** Applicability depends on the app's licence. SAMA's own rules and circulars are not in the corpus. Not legal advice. MCP log: 24 verified, 8 not checked (read locally, out of scope), 1 mis-resolved (the MCP served another unit for L296 Art 20) and 1 heading only (L307 Art 13). None of the last two is cited.
7. Coverage:
   - Apple feeds are snapshots and are excluded;
   - vision_bank has Play coverage only from 2025-10-25;
   - the 151 test_human rows in the window are excluded. A rebuild with `include_test_human_local_predictions = True` would add them. I kept the brief's input, the corpus predictions file; those rows come from a separate local scoring run.
8. **Verified lists must be redone if the window or the model changes.** The build fails until the new candidates are read.

## 8. Files
- `scripts/build_marts_a8b.py`: the build. CONFIG sits at the top; the verified lists are read-only inputs.
- `data/processed/marts/mart_review_*.parquet` (12) and `data/processed/marts/_manifest_a8b.json`.
- `finpulse.duckdb`: the 12 `mart_review_*` views (62 views in total).
- `docs/SCHEMA.md`:
  - the header view count;
  - the Tab 3 join note;
  - the new "Review-label marts (owner: A8b)" section with reading rules;
  - the Joins section;
  - the `review_labels` / `review_agg` notes.
- `data/reference/law_attribution/mcp_verification_a8b.csv`: 34 MCP checks (verdicts, no law text).
- `data/processed/labeling/verified_candidates/escalation_sama_verified.csv` and `migration_competitor_verified.csv`: **local only, git-ignored, never for the app**.
- `work-logs/A8b-backup/`: the DuckDB and SCHEMA backups and `SHA256SUMS.pre-A8b.txt`.
