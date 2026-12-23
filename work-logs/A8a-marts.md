# A8a: marts that need no review labels (Tab 2 POS engine, changepoint → law attribution, Tab 3 calendar bridge), 2026-12-23

Agent: A8a (Claude, Opus). I followed `docs/AUDIT-BRIEF.md`: venv `python -I`, no external or non-Claude models, scratch work in `%TEMP%\claude\…\scratchpad\A8a`, nothing published or uploaded. The authoritative numbers are AUDIT-E's safe headlines (`work-logs/AUDIT-E.md`). **Scope:** only marts that need no review labels. Nothing under `data/processed/labeling/` was read or written. Its file listing (210 files, sizes and mtimes) is the same before and after.

## 1. Reproduce
```
.venv\Scripts\python.exe -I scripts\build_marts_a8a.py                # writes data/processed/marts/ and the DuckDB views (~15 s)
.venv\Scripts\python.exe -I scripts\build_marts_a8a.py --out DIR --no-duckdb   # dry run elsewhere
```
Python 3.11.9 · pandas 3.1.2 · numpy 2.4.6 · pyarrow 26.0.1 · statsmodels 0.15.0 · scikit-learn 1.9.1 · scipy 1.17.1 · hijridate 2.6.0 · duckdb 2.0.1. BLAS threads = 1. These versions are also stored in `_manifest_a8a.json`.

**Determinism.** I ran the final script twice in a row into `data/processed/marts/`. All 12 Parquet files and `_manifest_a8a.json` were byte-identical (SHA-256), and so were the console logs. The DuckDB view definitions and contents were identical too (row-level hash of every `mart_*` view). The `finpulse.duckdb` file's bytes differ between runs because DuckDB rewrites catalog blocks, so compare the views, not the file. A run of the same code into a scratch folder gave the same Parquet hashes, so the output location does not change the files.

**Backups (before any change).** `work-logs/A8a-backup/finpulse.duckdb.pre-A8a` (SHA-256 e707d977…3fd925, the post-AUDIT-E state, never overwritten) and `SCHEMA.md.pre-A8a` (763dc975…427f942). The script also writes `finpulse.duckdb.before-last-A8a-run` each time it registers views.

**Inputs unchanged.** I hashed the 47 forecast, calendar and law files before starting and checked them again after the final run: all 47 match. `_manifest_a8a.json` stores the SHA-256 of all 23 inputs, including an aggregate hash of the 514 raw law files whose headers are parsed.

## 2. Marts (DuckDB views of the same name; columns and definitions in `docs/SCHEMA.md` → Marts)
| mart | rows × cols | grain | SHA-256 (first 16) |
|---|---|---|---|
| `mart_pos_fan_chart` | 3,218 × 37 | target × period × actual/forecast (22 targets; 134 forecast rows) | a5f26c22ac510d13 |
| `mart_pos_scorecard` | 783 × 45 | target × evaluation (quarterly backtest / 2026 holdout) × subset × model | 9fc508d480d07b8e |
| `mart_pos_regime_errors` | 113 × 32 | target × evaluation × model role, Ramadan/Eid vs normal side by side | 3ef0415959686e16 |
| `mart_pos_calendar_ablation` | 216 × 40 | national target × fold design × A0…A5 × subset | a1563cf7ac5f1993 |
| `mart_pos_elasticity_city_monthly` | 99 × 41 | 10 cities + Total × 9 effects | 455d298ca70b9e4a |
| `mart_pos_elasticity_sector_weekly` | 144 × 41 | 11 sectors + Total × 12 effects | 19217714f51bd59a |
| `mart_pos_cashless_scenarios` | 758 × 22 | basis × scenario × month | c8839250cae8ad25 |
| `mart_pos_cashless_summary` | 9 × 25 | basis × scenario | 03bf801150b6b47f |
| `mart_pos_headlines` | 8 × 16 | AUDIT-E safe headlines H1, H2, H3a, H3b, H4, H5, H6, H7 | 1b61eacc00d018dd |
| `mart_law_calendar` | 1,395 × 30 | law × dated event (issue 511, estimated effective 313, amendment 571) | 1ff40b441da02b57 |
| `mart_changepoint_law_attribution` | 62 × 50 | changepoint × candidate (11 changepoints) | 52437c7ac31d879f |
| `mart_bridge_calendar_weeks` | 677 × 44 | Sun–Sat week 2015–2027 | 3173cfeafde451b0 |

Every number column has its n next to it (`n`, `n_targets`, `n_obs`, `n_event_periods`, `n_band`, `n_fit_months`, …) and the row has a `definition`. The AUDIT-E caveats are in a `caveat` column:
- the monthly calendar gain is not confirmed on the holdout (no-calendar 0.320 vs 0.365);
- the holdout is lightly used, not pristine (viewed three times; one monthly change came after a look, E-2);
- splice sensitivity (E-10: the Construction / Recreation model choice is a toss-up);
- Hotels May-2018 (E-12);
- the per-day convention (E-1);
- direct-model intervals that can exclude the median (E-13);
- preliminary last 3 weeks and the projected 2027 calendar;
- cashless = ATM proxy and scenarios, not forecasts.

## 3. Checks run (all pass; the build asserts them and stores them in the manifest)
| check | result |
|---|---|
| Fan chart: the refit Ridge / seasonal-naive models reproduce `forecast_next` p10/p50/p90 before their 2.5/97.5% quantiles are used | rtol 1e-10, all 22 targets |
| SARIMAX 95% band derived from the stored 80% band vs a statsmodels `conf_int(alpha=0.05)` refit (national monthly) | max rel. diff 1.9e-15 |
| Band ordering p025 < p10 < p50 < p90 < p975 on all 134 forecast rows | ok |
| Scorecard recomputed from predictions vs `backtest_summary.csv` / `holdout_scores.csv` | max abs diff 0.0 / 0.0 |
| Regime errors vs `ablation.csv` (national monthly quarterly; national weekly dense_4w and quarterly) | diff 0.0 |
| Elasticity readings vs AUDIT-E E-1 examples (Apparel last-10, Construction Eid al-Fitr, Furniture ND, national last-10) | match within ±1 pt: Apparel 211.2 / 162.2 / 113.5 % (d = 4.17); Construction −72.6 / −98.6 / −129.5 %; national last-10 26.9 vs 25.6 % |
| National weekly: largest gap between the convention and typical readings | 2.0 pts (AUDIT-E: national rows are safe) |
| Headlines H1–H7 rebuilt from the marts vs AUDIT-E's safe-headline numbers | equal (rounded as AUDIT-E prints them) |
| MCP log covers every candidate in the cut, and every log row matches a candidate | 15/15 covered, 19/19 used |
| No law text in any mart: 7-word shingles of the 511 laws' article text vs every string cell (law titles removed) | 0 hits, apart from law titles and filenames |
| `build_duckdb.py` re-run on a copy of the database | the same 50 views, identical definitions and content; no stem collisions |
| The 38 pre-existing views | definitions unchanged; only the 12 `mart_*` views were added |

## 4. Changepoint → law attribution (temporal co-occurrence only, not causation)
Method:
- **Window:** [T − 1 period, T]. For monthly changepoints that is the previous month plus month T. For weekly changepoints it is the previous Sun–Sat week plus week T.
- **Law events:** issue dates of the instrument in each law's header (Hijri → Gregorian with Umm al-Qura). Effective dates are estimated from the law's own entry-into-force clause, assuming publication 0–30 days after the instrument. Amendment dates come from the amendment panels.
- **Relevance:** 0.6 × title lexicon + 0.2 × in the banking subset + 0.2 × classifier signal. A score of 0.4 or more counts as relevant.
- **Ranking:** by relevance, then match strength, then distance to T.
- An empty window is a valid result. None occurred: every window contains some dated legal event, but most are unrelated laws.

| changepoint | window events / relevant | rank 1 (relevance, match, MCP) | context |
|---|---|---|---|
| monthly impulse 2017-12 (+15.1%, confirmed) | 11 / 3 | L495 Anti-Money Laundering Law: estimated effective date (Art 51; 0.60 medium; estimated window; **verified**). Rank 2: L491 Counter-Terrorism (Financing) Law issued 1439/02/12 = 2017-11-01 (exact; partial) | VAT 5% (E03, 2018-01-01) falls just after the window. Context only, not a match |
| monthly impulse 2019-01 (+10.1%, candidate) | 15 / 2 | L046 CFT implementing regulation, CoM 228 of 1440/05/02 = 2019-01-08 (0.60 medium; exact; partial). Art 26 effective date: verified | Apple Pay KSA (E04, 2019-02-19) falls after the window |
| monthly variance shift 2020-02 (−42.5%, confirmed) | 12 / 2 | L155 Saudi EXIM Bank organization, CoM 423 of 1441/06/24 = 2020-02-18 (0.60 medium; exact; partial). Art 14 effective date: verified | — |
| weekly impulse 2022-03-27 (+9.7%, candidate) | 2 / 0 | L304 Military Retirement Law Art 28, amended by RD m/80 1443/08/20 (low; exact; verified) | Ramadan days 1–19 + payday week |
| weekly impulse 2023-01-22 (−11.8%, confirmed) | 4 / 0 | L512 public-funds posts law Art 2, RD m/106 1444/07/03 (none; verified) | payday week |
| weekly impulse 2023-12-31 (+8.8%, candidate) | 4 / 0 | L274 Premium Residency Law, RD m/84 1445/06/11 (none; verified) | school break, week after payday |
| weekly impulse 2024-06-16 (−13.5%, confirmed) | 1 / 0 | L089 coral-reef organization, estimated effective Art 16, 180 days after publication (none; verified) | pre-Adha, Eid al-Adha, summer break |
| weekly impulse 2024-06-30 (+8.4%, candidate) | 3 / 0 | L294 new Social Insurance Law, RD m/273 1445/12/26 = 2024-07-02 (low; exact; partial). Art 63 (in force the day after issue): verified | summer break, week after payday |
| weekly impulse 2024-11-24 (−8.6%, confirmed) | 2 / 0 | L194 Transport General Authority Art 5, CoM 382 1446/05/17 (none; verified) | payday week |
| weekly impulse 2026-02-22 (−7.6%, candidate) | 4 / 0 | L101 Saudi Center for Competitiveness and Business organization, CoM 662 1447/09/07 (none; exact; partial). Art 16: verified | Ramadan days 1–19, Founding Day, payday week |
| weekly impulse 2026-03-08 (−9.5%, confirmed) | 4 / 0 | L411 benefit-exchange law Art 6, RD m/208 1447/09/20 (low; verified) | Ramadan days 1–19 and last-10 nights, school break |

Results:
- **Relevance.** Only the three monthly changepoints have relevant co-occurrences, and all are medium tier: finance-adjacent AML/CFT/EXIM-bank laws. None of the 13 high-tier payments/banking/consumer-finance laws has any dated event in any window: L157, L265, L283, L289, L296, L303, L307, L367, L380, L395, L473, L475, L484.
- **Weekly changepoints.** All eight fall on weeks that already carry calendar regressors (Ramadan start, Eid al-Adha, payday). The laws in their windows are unrelated to payments.

**MCP verification.** The log is `data/reference/law_attribution/mcp_verification_a8a.csv` (19 rows, checked 2026-12-23). The cut is rank 1, or relevance ≥ 0.4, which gives 15 candidates: 10 are verified and 5 are partial.
- **verified (14 events; 10 of them in the cut):** the MCP-served text confirms the dated element.
  - Amendment notes, as exact-phrase hits on the instrument number and Hijri date in the named article: L304 Art 28, L305 Art 38, L512 Art 2, L274 Art 1, L194 Art 5, L411 Art 6, and L172 Art 5 (found incidentally).
  - Entry-into-force clauses that match the parsed offset: L495 Art 51, L491 Art 96, L046 Art 26, L155 Art 14, L089 Art 16 (180 days), L294 Art 63, L101 Art 16.
- **partial (5 events, all in the cut):** the issue instruments of L491, L046, L155, L294 and L101. The law title and the approving decree or resolution text are served, but not the header line with the instrument number and date. The MCP search does not appear to index the first lines of a file.
  - For L155 the served resolution cites the General Committee recommendation dated 24/6/1441, the same date as CoM 423.
  - For L294 it shows CoM 1022 of 1445/12/26, the same date as RD m/273.
  - The dates themselves come from the local BOE header lines.
- **not_checked (41 rows):** the lower-ranked, low-relevance candidates.

## 5. Tab 3 bridge (calendar side only; the join with review spikes waits for labels)
`mart_bridge_calendar_weeks` has one row per Sun–Sat week, 2015-01-04 … 2027-12-19.
- **Uplift columns:** the `peak_weeks` expected uplift in % with its 95% CI, the observed uplift, and the peak or trough type.
- **Calendar columns:** payday date and weekday, Hijri month at mid-week, and the model-calendar day counts.
- **Event labels:** `bridge_event` gives the week's main label by priority (Eid al-Fitr > Eid al-Adha > last-10 nights > Ramadan > pre-Adha > post-Eid > salary week > week after salary). `event_window_id` names the event the week belongs to, e.g. `ramadan_1447H`, `eid_fitr_holiday_1447H`, `salary_2026-12`.
- **Forecast columns:** the national weekly 80% forecast for the 8 forecast weeks.
- **Review-window flags:** COMMON 2025-03-01..2026-11-30 (91 full weeks) and ROBUST 2025-11-01..2026-11-30 (56 weeks).

Join keys, also in the `join_keys` column and in SCHEMA:
- **Weekly:** `week_start = review_date - dayofweek(review_date)` in DuckDB, where Sunday = 0.
- **Event level:** `event_window_id`.
- **Daily:** `cal_daily.date`.

## 6. Findings and open issues
1. **The per-day convention issue (AUDIT-E E-1) applies to monthly rows too.**
   - Monthly city and national effects are coefficients on the share of event days in a month. The stored reading exp(c)−1 is a full-month equivalent, so like the weekly full-week equivalent it overstates gains and understates drops.
   - National Eid al-Adha per event day: −37.7% (convention) vs −45.9% (typical exposure) vs −47.3% (linear).
   - Makkah last-10 nights: +112% vs +82% vs +75%. This is the largest gap, 30.5 pts.
   - The city mart carries all three readings and the caveat. Anyone who quotes `elasticity` monthly rows directly should add the same caveat. `reports/forecast-methods.md` §5 only covers weekly rows: owner A7v2 / AUDIT-E.
2. **AUDIT-E safe headline 3 rounding.**
   - AUDIT-E prints the monthly holdout as "MASE 0.37 vs 0.66". The exact value is 0.3647, which is 0.36 at two decimals; 0.37 comes from rounding 0.365 a second time.
   - `mart_pos_headlines` H3b prints 0.365 vs 0.662, which is consistent with H4 (0.320 vs 0.365). The −45% and p = 0.029 are unchanged.
   - Suggest that AUDIT-E's line be corrected to 0.36 or to 0.365.
3. **MCP limits found while verifying.**
   - The issue-instrument header lines are not searchable, which is why 5 checks are only partial.
   - `read_law_tool` cannot resolve articles beyond the first 20 units of long laws: CFT Art 96, AML Art 51 and Social Insurance Art 63 all came back "not found".
   - The MCP's internal `article_number` differs from the legal numbering (Art 96 → 6, Art 51 → 50, Art 63 → 3), so verify by heading text, not by the MCP number.
   - `read_law_tool` returns amended articles without their amendment note. Only `search_laws_tool` shows the instrument and date.
4. **Law dating limits.**
   - Effective dates are estimates because publication dates are not in the corpus; a 0–30 day lag is assumed.
   - 18 laws are dated to a Hijri year only and are never matched. They are counted in `n_undatable_laws_overlapping`.
   - 5 exact-day issue events have no parsed instrument number: L313, L390, L405, L434, L501.
   - L379, the Civil Transactions Law, scores 0 on relevance. Its title is not in the lexicon, although it is arguably finance-adjacent (contracts and loans). It appears only as rank 2 for 2023-12-31, and only through the estimated window: its actual entry into force, 2023-12-16, is outside that window. Worth a reviewer's look if the lexicon is revised.
5. **Changepoints are descriptive.** As AUDIT-E notes, they come from a residual scan refit on all data, holdout included. The attribution is co-occurrence only and the `interpretation` column says so on every row.
6. **Deferred, out of scope here:** the review-label marts wait for the fine-tuned model's labels (payment-failure spike delta and the Tab 3 join, rage-quit, migration, NBO, escalation flag). `data/processed/labeling/` was not touched.

## 7. Files
- **New:** `scripts/build_marts_a8a.py`, `data/processed/marts/` (12 Parquet + `_manifest_a8a.json`), `data/reference/law_attribution/mcp_verification_a8a.csv`, this log.
- **Changed:**
  - `finpulse.duckdb`: 12 `mart_*` views added, for 50 views in total; the 38 existing views are untouched.
  - `docs/SCHEMA.md`: the header line, a new "Marts (owner: A8a)" section with Tab 3 join keys, and one Joins bullet.
- **Backups:** `work-logs/A8a-backup/` (`finpulse.duckdb.pre-A8a`, `finpulse.duckdb.before-last-A8a-run`, `SCHEMA.md.pre-A8a`, `SHA256SUMS.pre-A8a.txt`).
- **Not changed:** forecast outputs, calendar, laws, labeling, reviews. Nothing was published.
