# AUDIT-E: independent audit of the A7v2 forecast module, 2026-12-23

Auditor: AUDIT-E (Opus, max effort), following `docs/AUDIT-BRIEF.md`. No non-Claude model was used. Python ran as `.venv\Scripts\python.exe -I`. Scratch work is in `%TEMP%\claude\…\scratchpad\AUDIT-E\`. The verification scripts and hash lists are copied to `work-logs/AUDIT-E-artifacts/` (27 files). Backups are in `work-logs/AUDIT-E-backup/`.

Scope: A7v2's forecast work: `work-logs/A7v2-forecast.md`, `reports/forecast-methods.md`, `scripts/forecast/*.py`, `data/processed/forecast/` (including `_v1/` and `compare_v1_v2/`), `series_v2.parquet`, and the calendar tables. I read every forecast script line by line before trusting any output.

## Verdict: **PASS-WITH-FIXES**

The numerical work is sound:
- There is no look-ahead in features, scaling, model selection or the holdout.
- The corrected Diebold–Mariano test is implemented as described.
- Every headline number I rebuilt independently matches to the printed digit.
- The whole pipeline reproduces byte for byte.

The defects were in the report's text: one interpretation error with a sign problem, several misquoted or under-defined numbers, and missing disclosures. One look-ahead (the splice ratio) is disclosed but not fixable. I fixed all clear-cut defects in the report and in SCHEMA.md, rebuilt the DuckDB, and changed no script and no model output.

## Verified claims
| # | claim | how verified | result |
|---|---|---|---|
| V1 | Live outputs = A7v2's final run | SHA-256 of all 37 live files vs `scratchpad/A7v2/SHA256SUMS.final.txt` | 37/37 identical |
| V2 | Reproducible (`run_all.py`) | Full run (`--jobs 12`, ~12 min) in a scratch copy of the project, starting from an empty output folder (only `_v1/` copied) | **37/37 output files byte-identical**, including every `_bt_*` backtest parquet (A7v2 had only shown this for the weekly file). 12/12 PNG identical. The 6 HTML figures are identical once plotly's random div id is masked. Exit 0 |
| V3 | No feature/target leakage | Perturbation test (`leak_perturb.py`). Every value after the origin was replaced by ×3 + noise, then fit and predict were repeated. 15 model/target pairs: seasonal naive, ETS, SARIMAX (mask and dummy), Ridge and LightGBM; national monthly, national weekly and sector:Hotels with the 2024 step | max abs change in q10/q50/q90 = **0 exactly** for all 15. Holdout rolling path: corrupting data after 2026-04 leaves every forecast from an earlier origin unchanged |
| V4 | Folds, embargo, holdout | Read `engine.protocol`; checked fold metadata | Monthly: 15 origins 2021-12..2025-06, leads 2–4, targets 2022-02..2025-10. Weekly: 12 quarterly origins from 2023-01-01, plus 37 dense origins. Lead 1 is never scored. Holdout parameters are frozen at 2025-10-01 / 2025-12-07 (= first holdout origin, asserted). No backtest target reaches the holdout |
| V5 | MASE scaling | Recomputed the in-sample seasonal-naive scale (COVID/outlier pairs excluded) for every fold and for the holdout | All 15 monthly, all 12 weekly and the holdout scales match exactly |
| V6 | Metrics (MASE, sMAPE, pinball, coverage) | Recomputed all 8 metrics for all 15,850 backtest forecasts from y/p10/p50/p90/scale; recomputed `backtest_summary.csv` | max abs diff = 0 for all metrics; 198/198 summary rows match |
| V7 | Corrected DM test (HAC lag, ordering, dedup) | Read `sigtests.py`. Then wrote my own DM test (Bartlett NW, HLN, t(n−1)), block bootstrap and season count without importing it. Recomputed the Ramadan/Eid flags directly from `cal_daily` | Implementation is correct: one loss differential per target date, sorted by date, L = max(H−1, NW rule) capped at n/3. For weekly, H−1 = 7 is the right lag because each origin yields 8 contiguous targets. Weekly Ramadan/Eid Hijri vs none: **−67.78% MAE [52.7, 75.8], p=0.0086, 3/3**. Monthly: **−32.07% [2.4, 46.6], p=0.0507, 4/4**. Payday, normal weeks −29.9% p=0.0004; +school −7.22% p=0.079; +official +5.91% p=0.046; quarterly-design +school −3.49% p=0.286. All equal to `ablation.csv`. Flags: 0 mismatches |
| V8 | A7's DM defect (F1) | Re-ran A7's normalisation on the v1 forecasts (Ridge-dummy +Hijri, Ramadan/Eid months) | Variance ratio 0.0122 (the "1.2%"). Published p = 1.3e-5, corrected p = **0.259**. Claim confirmed |
| V9 | Monthly holdout 0.365 / 0.320 / 0.662 | **Independent rebuild** (`indep_holdout_m.py`). I wrote my own calendar-feature code from `cal_daily` and called statsmodels SARIMAX directly; no project modules were used for modelling | A3 **0.3647**, A0 **0.3196**, seasonal naive **0.6624**. My features equal the project's exactly, and my p50s equal the file's (max diff 0) |
| V10 | Holdout tests | Read `holdout_tests.csv`; checked the logic in `final.holdout_tests` | vs seasonal naive: −44.9% MAE (p=0.029) monthly and −54.3% (p=0.002) weekly. vs A0 twin: monthly +14.1% (p=0.49), weekly −32.4% (p=0.024) |
| V11 | Elasticities: CIs and small-sample correction | Independent OLS with my own Bartlett HAC (L=5, × n/(n−k), t(294)). Also read statsmodels `cov_hac_simple` (`use_correction=True` multiplies by n/(n−k)) | All 12 national weekly effects and CIs identical to the file (e.g. last-10 +26.89% [16.5, 38.2]). Residual ACF lags 1–8 at most 0.13 (lag 4), inside the 5-lag window |
| V12 | Last-10 re-attribution | Counted the days | 50 last-10 days in the weekly sample; 39 are also non-summer K-12 break days. Combined effect +32.2% (A7: +32.7%) |
| V13 | School-break robustness | Re-ran A7v2's `s30_summer_sens.py` | Leave-one-year-out: non-summer +3.3% to +5.4% (all p<0.05); summer +6.6% to +10.1% (p≤0.050). Other trend flexibilities: summer only **+5.9% to +6.4%**, with **p=0.057** at 13-week knots. The report's "+6% to +8%" was wrong (fixed, E-6) |
| V14 | Cashless scenarios | Independent recompute of all three bases (own HAC) | Slope, s.e., every 2030 scenario and the band are identical. Units consistent (SAR mn; thousand transactions). Count basis uses cash-withdrawal counts only (banks + mada), as it should. The observed path (value share Dec-2022..2025: 50.2, 52.8, 54.7, 56.8%; 59.0% for the 12 months to Oct-2026) supports a 2-pt/yr trend. Assumptions are stated and plausible |
| V15 | Peaks, changepoints, forecast table, splice tables | Read every number in the report against the files | All match: 677 weeks; 306 peaks / 11 troughs; type means; 28 changed weeks (4 summer peaks added, 6 summer troughs removed, 3 relabelled); changepoints; forecast medians and intervals; v1 deltas −0.65% to +1.63% monthly and up to 3.59% weekly; splice ratios and s.e.; Total-guard max relative diff 3.25e-5 over 31 slugs; national weekly totals identical across schemes on all 6 overlap weeks |
| V16 | Revert evidence (ND/FD share) | Read A7v2's `s32_decomp.py` and `s33_oldcal.py`; compared `pre_revert_outputs/` with the final outputs | The decomposition used **backtest folds only**. Pre → final: panel A3-beats-A0 9 → 12 of 20; Restaurants A3 0.62 → 0.43; Hotels 1.385 → 1.277; monthly selection A2 (holdout 0.344) → A3 (holdout **0.365**); A0 twin 0.320 both times; 14/22 beat seasonal naive both times |
| V17 | Optimiser warnings | A7v2's log has 304 SARIMAX ConvergenceWarnings at maxiter=200. Re-ran the national SARIMAX A0/A2/A3 backtests and the holdout with maxiter=2000 | The holdout and full-refit fits converge. Backtest p50s change by 0.00%; headline p=0.0507 and holdout 0.3647 are unchanged |
| V18 | DuckDB builder patch | Rebuilt the live DB and tested the builder on a synthetic tree | 38 views, 0 skipped, exit 0. No view references `_v1/`. Every forecast view's row count equals its file's. Synthetic tree: a stem collision prints `[error]` and exits 1; a `_old/` folder is skipped; shards are unioned |

## Holdout snooping: judgement and disclosure
- **What happened.** A7v2 ran the full pipeline with an observed National/Founding Day *share* in the monthly Gregorian group and saw the holdout. While explaining v1→v2 holdout differences, it found (on backtests only) that the share hurt the panel. It then reverted to A7's original Founding-Day dummy and re-ran everything.
- **Is it snooping?** Yes, mildly: a specification choice was made after the holdout had been observed, and the investigation was prompted by holdout differences. The holdout has been looked at three times (A7 v1, A7v2 before the revert, A7v2 after).
- **Why it is not self-serving.**
  - The decision criterion was backtest evidence (verified in V16).
  - The revert restored the pre-registered A7 specification instead of inventing a new one.
  - It made the reported monthly holdout **worse** (0.344 → 0.365), with the no-calendar twin unchanged at 0.320.
  - Weekly models were untouched.
- **Disclosure** (now in the report §3 and §6): "lightly used, not pristine". It states the three looks, the change made after a look, its backtest basis and its adverse effect on the reported score. The report previously said the holdout "was never used for selection, order search or tuning". That is true of the automatic steps but omitted the revert (E-2).

## Defects
| id | severity | defect | evidence | status |
|---|---|---|---|---|
| E-1 | **major** (communication) | The per-day caveat had the wrong direction for drops, and one-day events were mislabelled. The report said exp(7b)−1 "overstates short or very large effects". The implied per-day effect u(d) = 7(e^{bd}−1)/d increases with d for *any* sign of b, so exp(7b)−1 overstates gains but **understates drops**. Construction on Eid al-Fitr days is −73% on the convention, about **−99%** at the typical 3.1 event days, and −130% on the linear reading, which is impossible. "Furniture ND +412% per day" is a one-day event: **+184% for the day**, +26% on the week | `perday.py`; formula check against the coefficients in `elasticity.parquet` | **Fixed** in the report (definition, sector bullets with typical-days readings, rewritten reading note) and in a SCHEMA.md reading rule. National effects differ by ≤2 pts between readings and are safe |
| E-2 | minor (disclosure) | The holdout's post-look specification change was not disclosed in the report | see above | **Fixed** (§3 bullet, protocol heading, §6) |
| E-3 | minor | Ablation table: "+school vs +payday 19% worse, p=0.17" sat in the *normal months* row but is the *all months* result. Normal months: 20.5% worse, p=0.245 | `ablation.csv` | **Fixed** |
| E-4 | minor | "Adding school holidays helps only 7 of 20": in the nested sense (SARIMAX A4 vs A3) it helps **4 of 20**; 7 of 20 is A4 vs A0. A7v2's work log repeats the same "7 of 20" | `backtest_summary.csv` | **Fixed** in the report (both counts, with their definitions) |
| E-5 | minor | Forecast table: "Apr-2027 post-Eid slump". In 2027, Shawwal 5–14 falls on 13–22 March; April 2027 has no Ramadan/Eid/post-Eid days | `cal_daily` / `cal_monthly_features` | **Fixed** (Mar and Apr notes) |
| E-6 | minor | Summer-break robustness overstated ("+6% to +8%" with other trends); actually +5.9% to +6.4%, with p=0.057 at 13-week knots | V13 | **Fixed** |
| E-7 | minor | "~70 rows per fold" for monthly direct models; the actual range is 37–97 (mean 58 masked, 76 with dummies) | counted per fold | **Fixed** |
| E-8 | minor | The short answer gave the +school gain from the supplementary dense design only (−7%, p≈0.08); the primary quarterly design gives −3.5% (p=0.29) | `ablation.csv` | **Fixed** (both shown) |
| E-9 | minor | Several percentages had no stated definition (MAE change, forecast error sign, level change, expected uplift, changepoint magnitudes, cashless share) | report text | **Fixed** (a global "how to read the percentages" rule plus local definitions) |
| E-10 | minor (leakage, disclosed) | **Splice-ratio look-ahead.** The seam-year ratio uses 2023–24 data, so backtest folds before 2025 see it. SARIMAX with the 2024 step is invariant to a constant ratio; seasonal naive and Ridge are not. The panel picks of seasonal naive for Construction (0.581 vs 0.588) and Recreation (0.728 vs 0.721) **flip to SARIMAX** under the Q1-2024 ratio. The holdout is unaffected | `splice_sens.py`, `splice_sel.py` | **Disclosed** in report §1a, §5 and §6. Not fixable meaningfully: no real-time splice exists before 2024, so this is standard final-vintage evaluation. Treat those two picks as a toss-up |
| E-11 | minor (housekeeping) | Three stale A7 v1 logs (`_log_bt_*.txt`, 00:11–00:27) sat in the live v2 output folder; v2 does not produce them | identical to the `_v1/` copies (cmp) | **Fixed**: moved to `work-logs/AUDIT-E-backup/forecast_stale_v1_logs/` |
| E-12 | minor (open) | Hotels May-2018 (value 1,713.6 SAR mn on a flat count of 853k; ticket ~2,009 vs ~650 SAR) has the same signature as the masked Feb-2019 spike, but is left untreated (A7v2 open item (b)) | `series_v2` hist grid | **Recommend** masking it like Feb-2019 in the next re-run (judgment for the data owner). It only affects Hotels, which is not a headline |
| E-13 | minor (open) | Direct-model intervals can exclude their own median. When the inner-CV residuals are one-signed, p10 > p50 or p50 > p90: 104 of 15,850 backtest rows, 1 in a selected model, **0** in the holdout and `forecast_next` | `backtest_predictions` | **Recommend** recentring the residual quantiles or documenting it. No headline uses these intervals |
| E-14 | minor (open) | `_`-prefixed cache *files* (`_bt_*.parquet`, `_splice_impact_bt.parquet`) become views with the underscore stripped (`bt_weekly`, …), so internal caches look like contract tables. Only `_` *folders* are skipped | rebuilt DB | **Documented** in SCHEMA.md as internal caches. **Recommend** skipping `_`-prefixed file stems in `build_duckdb.py`. No code uses these views |
| E-15 | minor (open) | Figure 05's title says "per event day" but not the exp(7b)−1 (full-week-equivalent) convention | `figures.py` l.191 | **Recommend** adding "(full-week-equivalent, exp(7b)−1)" at the next figure run. Left unchanged so the figures stay byte-identical to the verified run |
| E-16 | info | 304 SARIMAX ConvergenceWarnings at maxiter=200 | V17 | No effect on any number; no action |

The work log `A7v2-forecast.md` is A7v2's record and was not edited. Its "Secondary panel: helps 7 of 20" (E-4) is superseded by the report's corrected text.

## Changes made
| file | before (sha256) | after (sha256) | change |
|---|---|---|---|
| `finpulse.duckdb` | c525a706…1af4 | e707d977…d925 | Rebuilt with A7v2's patched `scripts/build_duckdb.py` (unchanged, sha 0951bc1c…). Went from 35 to 38 views; added `elasticity_official_windows`, `splice_impact_bt`, `adjudication_log`; none removed; none reads `_v1/`. Backup: `work-logs/AUDIT-E-backup/finpulse.duckdb.pre-AUDIT-E` |
| `docs/SCHEMA.md` | 25fdeb7f…dfdf902 | 763dc975…f942 | New section "Forecast outputs": conventions, 15 views with grain/columns/notes, the non-view CSV/JSON files, and 4 reading rules for the app. Builder rules documented (`_` folders skipped, collisions exit 1, underscores dropped from file stems). Planned `forecasts` / `backtest_metrics` / `changepoints` rows marked as built/superseded |
| `reports/forecast-methods.md` | b648481e…00e6 | a962a9ae…7ccb | E-1 … E-10 text fixes, as listed above. Added the explicit statement "the monthly calendar gain is NOT confirmed on the holdout: no-calendar 0.320 vs 0.365", in the short answer, the holdout bullet and §6. Added an audit note and the reproduction result. No number was changed except the corrected ones in E-3, E-4, E-6, E-7 and E-8 |
| `data/processed/forecast/_log_bt_{national,secondary,weekly}.txt` | present (A7 v1 logs) | moved | to `work-logs/AUDIT-E-backup/forecast_stale_v1_logs/`; identical copies remain in `_v1/` |

The pre-audit copies of SCHEMA.md and forecast-methods.md are in `work-logs/AUDIT-E-backup/`, with `SHA256SUMS.pre-AUDIT-E.txt` and `SHA256SUMS.post-AUDIT-E.txt`. No forecast script, model, calendar, series or forecast output was modified; script hashes before and after the audit are identical. **No labeling file was touched.** `adjudication_log` gained a DuckDB *view* only, which reads the file and does not write it.

## Headline numbers safe for the app (each with its definition)
1. **Weekly Ramadan/Eid:** calendar (Hijri) terms cut forecast error by **68%** (MAE, 95% CI 53–76%, p=0.009; 22 distinct weeks, 3/3 seasons; backtest 2023–25). The 2026 holdout agrees: Ramadan/Eid-week MASE was 1.23 without calendar and 0.68 with it (7 weeks).
2. **Weekly normal weeks:** payday terms cut forecast error by **30%** (MAE, CI 18–44%, p<0.001).
3. **Holdout accuracy (2026):**
   - Weekly model: MASE **0.39** vs 0.85 for seasonal naive, i.e. **54% lower MAE** (p=0.002). It is also 32% lower than the same model without calendar terms (p=0.024).
   - Monthly model: MASE **0.365** vs 0.662, **45% lower MAE** (p=0.029). Show it only together with the next line.
4. **Monthly calendar terms:** helpful in the backtest (−32% MAE in Ramadan/Eid months, p=0.051) but **NOT confirmed on the holdout** (no-calendar 0.320 vs 0.365). Do not present a monthly calendar gain without this sentence.
5. **National weekly calendar effects** (2020-08..2026-12, vs an ordinary day/week of the same season and trend):
   - salary week **+23%** [21, 25] (whole week);
   - week after payday **+12%** [10, 13];
   - Ramadan last-10 nights **+27% per day** [16, 38];
   - pre-Adha **+23% per day** [15, 32];
   - Eid holidays **−18%** (Fitr) and **−25%** (Adha) per day.
   Readings differ by ≤2 pts.
6. **Next-6-month national forecast** (median, 80% interval): Dec-2026 **64.6 bn** (61.7–67.7) … May-2027 **65.9 bn** (62.0–69.9).
7. **Cashless scenarios** (not forecasts; ATM withdrawals as the cash proxy): card share of card + cash value **59%** (12 months to Oct-2026) → **64% / 69% / 73%** by Dec-2030 (slowdown / trend / acceleration).

**Do not show without caveats:**
- sector/city per-day uplifts, e.g. Apparel last-10 +211% full-week reading vs ~+162% at typical days vs +113% linear: show a range;
- one-day-event uplifts (ND/FD);
- the +school-holidays gain (−3.5%, p=0.29 in the primary design);
- the Construction/Recreation model picks;
- changepoint dates (unattributed, full-sample residuals);
- anything described as a "pristine" holdout.

## Residual risks
- **Holdout re-use.** It was looked at three times. Future re-runs should freeze specifications before looking, or move the holdout forward when 2027 data arrive.
- **Small samples.** 13 Ramadan/Eid months in the monthly backtest; 3 months and 7 weeks of Ramadan/Eid in the holdout. Ramadan has only crossed the Jun→Feb arc in the sample.
- **Final-vintage evaluation.** The splice look-ahead (E-10) affects the panel, not the national headlines. The last 3 weeks of the holdout are preliminary (`may_be_revised`).
- **Independence of my checks.** My rebuilds share numerical libraries with the pipeline (statsmodels, scikit-learn). They are independent in code and logic, not in library numerics.
- **Concurrent A5d writes.** A5d was writing labeling files during the audit. `finpulse.duckdb` views are lazy, but if A5d renames or adds Parquet files, re-run `scripts/build_duckdb.py` at the end of the pipeline.
- **Calendar projections.** The 2027 calendars (Hijri announcements, official windows, school 2027/28) are projections. They feed `forecast_next` and the future rows of `peak_weeks`.
