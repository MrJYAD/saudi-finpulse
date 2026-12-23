# Calendar-adjusted POS forecasting: methods and results (FinPulse R2)

*Revision A7v2, 2026-12-23. This replaces A7's first version, which is archived in `work-logs/A7v2-backup/forecast-methods.v1.md`; its outputs are in `data/processed/forecast/_v1/`. What changed and why is in `work-logs/A7v2-forecast.md`. In short:*
- *A corrected significance test.*
- *The audited inputs (`series_v2`, a seam-year sector splice, harmonised Restaurants, a guard against the "Total" pseudo-city, the Hotels Feb-2019 outlier masked).*
- *The corrected payday calendar.*
- *K-12 school-break and official-Eid-window features.*
- *The holdout no longer sees the embargo period.*

*Audited by AUDIT-E (Opus, 2026-12-23; `work-logs/AUDIT-E.md`). Every number here was checked against the output files, and the headline numbers were rebuilt independently. Text corrections: a misplaced ablation test, the school-holiday panel count, the April-2027 note, the direction of the per-day caveat for drops, definitions for every percentage, and disclosures of holdout use and of the splice-ratio look-ahead. The original wording is kept in `work-logs/AUDIT-E-backup/`.*

*Addendum A12b, 2026-12-23: MAPE, RMSE and 95% interval coverage are added (§3 Metrics, §5 "Accuracy and interval coverage", §6). No model, fold, selection or earlier number changed. The 95% bands were derived afterwards for the 22 selected models only (§3). Work log: `work-logs/A12b.md`.*

**Question.** How much of the month-to-month and week-to-week swing in Saudi card spending comes from the Hijri calendar, the government payday and school holidays? How much forecast error do those terms remove?

**Short answer.** On weekly data the calendar matters a lot.
- Hijri terms cut Ramadan/Eid-week error by about **two-thirds** (−68%, 95% CI 53–76%, p=0.009, on 22 distinct weeks).
- Payday terms cut normal-week error by about **30%** (p<0.001).
- School-holiday terms add at most a small further gain: −7% (p≈0.08) in the supplementary 4-weekly-origin design, and −3.5% (p=0.29) in the primary quarterly design.

On monthly data the evidence is borderline and **not confirmed on the holdout**. Hijri terms cut Ramadan/Eid-month error by 32% in the backtest (CI 2–47%, p=0.051, all 4 seasons improved). On the 2026 holdout the no-calendar SARIMA scored MASE **0.320**, better than the **0.365** of the selected calendar model (SARIMAX + payday, whose error was 14% higher, p=0.49). So the monthly calendar gain is NOT confirmed out of sample. School-holiday terms do not help monthly models.

*How to read the percentages.* Unless a line says otherwise, "error −x%" or "x% worse" is the change in mean absolute error (MAE) of the calendar model against the named comparison model. Each target period is counted once (forecasts of the same period are averaged first), so it equals sum of MAE(calendar) ÷ sum of MAE(comparison) − 1. "MASE" is the forecast error divided by the in-sample seasonal-naive error of the training window (1 = as bad as repeating last year). Uplifts, forecast errors, shares and level changes are defined where they appear.

## 1. Data and targets
| target | series (exact ids in `data/processed/forecast/targets.csv`) | span used |
|---|---|---|
| **Primary**: national POS value, monthly | `sama_bull_30c__total_points_of_sale_transactions_sales__value_sar_mn__m`, plus 2026-11 from the portal's national node `sama_pos_m__city_x_sector__total__total__val` (equal to the bulletin to <0.0005 SAR mn on the overlap) | 2016-01 → 2026-11 (131 months) |
| National POS value, weekly (Sun–Sat) | `sama_pos_w__W1/W2/W3__total__val`, canonical rows of `series_v2` only (`is_canonical`: the latest scheme wins on the 6 overlap weeks). Asserted: ≥345 contiguous Sunday weeks, no duplicates. The last 3 weeks are preliminary (`may_be_revised`) | 2020-05-10 → 2026-12-13 (training from 2020-08-02) |
| 10 sectors, monthly | 2016–23 history grid × **seam-year ratio** (§1a), then the 2024+ portal grid summed on the national node. Food, Restaurants-Cafes-&-Bakeries, Apparel, Transportation, Health, Furniture, Construction, Jewelry, Recreation, Hotels | 2016-01 → 2026-11 |
| 10 cities, monthly | 2016–23 history grid + 2024+ portal grid (ratio 1, validated in §1a). Riyadh, Jeddah, Dammam, Makkah, Madinah, Buraidah, Tabuk, Hail, Abha, Jazan | 2016-01 → 2026-11 |

**Guards.**
- The portal's "Total" pseudo-city is the national aggregate, never a city. Code asserts that city lookups never touch it, and that Total = Σ 61 cities (max relative difference 3·10⁻⁵).
- That check found that Saihat labels Food as `beverage_food`; an alias handles it.
- Flagged outliers are masked exactly like the COVID months (Mar–Jun 2020): Kalman skipping for SARIMAX, row exclusion for direct models, excluded from the MASE scale, and a dummy in the elasticity regressions. Only one is flagged: Hotels Feb-2019, a source spike with value YoY +122% against count YoY +33% (AUDIT-B D13).

### 1a. The 2024-01 scheme seam (AUDIT-B D2)
The 2024+ portal (W3 sector scheme) and the 2016–23 history (W1 scheme) differ by sector-specific ratios that drift over time (Furniture about +0.06/yr). A7 used the mean ratio over 2024-01..2025-05. That window reaches 17 months past the seam and so absorbs the drift.

This revision uses a **seam-year ratio** = geometric mean over 2024 of (W3 portal ÷ day-weighted weekly W1/W2) × geometric mean over 2023 of (day-weighted weekly W1/W2 ÷ history grid). The weekly W1/W2 series spans both sides and bridges the two schemes.
- One full year on each side cancels seasonal composition.
- Shorter windows (2024-Q1, Jan–Feb) sit closer to the seam, but they are seasonally unbalanced (Ramadan 2024 began 11 March) and noisier.
- The second factor is 0.996–1.002, so history and weekly agree.

| sector | seam-year ratio (s.e.) | A7 ratio | pre-2024 level, v2 vs A7 |
|---|---|---|---|
| Furniture | 1.481 (0.6%) | 1.502 | **−1.4%** (A7 outside ±2 s.e.) |
| Health | 1.170 (0.7%) | 1.176 | −0.6% |
| Jewelry | 1.061 (0.3%) | 1.067 | −0.6% |
| Transportation | 1.340 (0.6%) | 1.346 | −0.4% |
| Food & Beverages | 0.997 (0.2%) | 1.001 | −0.4% |
| Construction | 1.233 (0.5%) | 1.236 | −0.3% |
| Apparel | 1.060 (0.3%) | 1.060 | −0.1% |
| Hotels | 1.003 (0.3%) | 1.002 | +0.1% |
| Recreation & Culture | 1.284 (1.0%) | 1.271 | +1.1% |
| Restaurants, Cafes & Bakeries | 0.998 (0.3%) | 0.862 (restaurants only) | +15.8% (definition change) |

W3 splits Bakeries out of the W1 "Restaurants & Cafes" category. This revision rebuilds the W1 category (W3 Restaurants & Cafes + Bakeries & Pastries), so no composition ratio is needed. Cities need no ratio: the seam factor is 0.998–0.999, within 2 s.e. of 1 for every city with a weekly series (`city_splice_check.csv`).

**Impact**: the mean backtest MASE of the panel SARIMAX models (no calendar and + school) changes by ≤1.6% between A7's ratio and the seam-year ratio (Apparel + school: −2.4%; Restaurants excluded, since its change is the definition). Monthly elasticities are unchanged to 4 decimals, because the 2024 step dummy absorbs any constant ratio. Files: `splice_impact_*.csv`, figure 10. Furniture's ratio still drifts, so cross-seam *level* comparisons for Furniture remain approximate.

**Look-ahead in the ratio (AUDIT-E).** The seam-year ratio uses 2023–2024 data, so backtest folds with origins before 2025 are scored on a series spliced with information they could not have had. Before 2024 the W3 scheme did not exist at all, so a real-time splice is not defined; this is standard final-vintage evaluation. The holdout is not affected (the ratio uses only pre-holdout months). SARIMAX with the 2024 step dummy is invariant to a constant ratio. Seasonal naive and Ridge are not, because their 2024 forecasts and the MASE scale carry the ratio directly. This matters for model choice. Seasonal naive was picked for Construction (backtest MASE 0.581 vs 0.588 for SARIMAX + school) and Recreation (0.728 vs 0.721 for SARIMAX, inside the 1% simplicity rule). With the Q1-2024 ratio (−1.3% and −2.7%) SARIMAX would be picked for both. Treat those two selections as a toss-up.

## 2. Calendar features
Calendar features come from the A3/FIX-C calendar tables and are deterministic. Hijri day categories are mutually exclusive: Ramadan days 1–19, last 10 nights, Eid al-Fitr window, post-Eid (Shawwal 5–14, from the announced 1 Shawwal), pre-Adha (Dhu al-Hijjah 1–8, from the announced 1 DhH), Eid al-Adha window.

Paydays follow `payday_rule`:
- Hijri-25th approximation to 2016-09.
- Solar (Burj) dates 2016-10..2017-12.
- The 27th with Ministry of Finance weekend shifts from 2018. The weekend-shift flag is set only under this rule (AUDIT-C D-C7).

| nested level | monthly (share of days in the month) | weekly (day counts) |
|---|---|---|
| A0 none | nothing; models keep their own seasonality | |
| A1 +Gregorian | weekend share, days in month, Founding-Day month | annual Fourier K=4, observed National/Founding Day days |
| A2 +Hijri | the six Hijri categories | the six Hijri categories |
| A3 +payday | paydays, post-payday share, weekend shift, back-to-school | payday week, week after payday, salary-window days, school days |
| **A4 +school holidays** | K-12 non-summer break share, summer break share | non-summer and summer break days |
| A5 +official Eid windows | government-only and bank Eid days beyond the generic window | same, as day counts |

School-break days exclude Eid and observed National/Founding Day days. An observed National/Founding Day *share* was also tried in the monthly A1. It hurt the sector/city backtests, because National Day falls in every September and the seasonal terms absorb it. Monthly A1 therefore keeps A7's Founding-Day dummy (work log §4).

## 3. Protocol (fixed before looking at results; one later feature-set change is disclosed below)
- **Rolling origin, expanding window, 1-period embargo.** Origins are quarterly: every 3 months from 2021-12, or every 13 weeks from 2023-01. The embargo makes h=1 the period after the one following the origin. Monthly horizons are h=1..3 (15 folds); weekly horizons are h=1..8 (12 folds).
  - A supplementary weekly design with origins every 4 weeks (`dense_4w`) gives 22 distinct Ramadan/Eid weeks instead of 5. It is used only for the Ramadan split and the ablation figure.
  - Model selection uses the quarterly design: lowest backtest MASE, and within 1% the simpler learner wins.
- **Holdout = last 12 months (2025-12..2026-11) or last 52 weeks (2025-12-21..2026-12-13).** No automatic step (model selection, order search, tuning) uses it. Parameters are frozen at the *first holdout origin*; A7's version had also seen the embargo period. State and features are then rolled through the holdout with the same leads. A static path from the last pre-holdout period is also stored.
  - **Disclosure: the holdout is lightly used, not pristine.** It has been looked at three times: A7's v1 run, this revision before one specification change, and after it. That change was made after holdout results had been seen: an observed National/Founding Day *share* tried in the monthly Gregorian group was dropped, restoring A7's original Founding-Day dummy. The decision rested on backtest evidence only (secondary-panel SARIMAX + payday beat its no-calendar twin in 9 of 20 series with the share, against 12 of 20 without it). The change made the reported monthly holdout *worse*: the selected model's MASE went from 0.344 (SARIMAX + Hijri, the pre-revert selection) to 0.365, while the no-calendar twin stayed at 0.320. The weekly models were not changed. Read the holdout scores as a lightly used test, not a one-shot one.
- **No leakage.** Direct models for lead k use observations at t−k or earlier, plus t−12 / t−52. Scalers, the ridge penalty (GCV), LightGBM and the interval residuals are all fitted inside each window. The SARIMA order comes from AIC on the initial window only: (1,1,1)(0,1,0)₁₂ national (reconfirmed), airline model for the panel.
  - Residual look-ahead: announced Hijri dates can differ by one day from what is known in advance, and official Eid-holiday lengths are announced only weeks ahead (A5 only).
- **Metrics.** MASE (scaled by the in-sample seasonal-naive MAE of each training window, excluding COVID/outlier pairs), sMAPE, pinball 10/50/90 (MASE-scaled), 80% coverage, each split into Ramadan/Eid and normal periods.
  - *Added by A12b in `mart_pos_scorecard`:* MAPE (mean of 100·|actual − median| ÷ actual) and RMSE (SAR mn, of the median forecast) for every model, and 95% coverage and band width (as % of the actual) for the selected model of each series.
  - *How the 95% bands were obtained.* A7v2 stored only the 10/50/90% quantiles. The 2.5%/97.5% band of every backtest fold and holdout origin was therefore added afterwards, on CPU, for the 22 selected models only, with the fan chart's rules. **SARIMAX** (18 series): exactly from the stored 80% band, since the state-space interval is Gaussian on the log scale (σ = (ln p90 − ln p10)/(2·z0.90), band = p50·exp(∓z0.975·σ)). A statsmodels refit of every fold and origin of all 18 series agrees to a relative 2·10⁻¹⁵ (`work-logs/A12b-artifacts/verify_band95_sarimax_all.py`). **Ridge** (national weekly, Hotels) and **seasonal naive** (Construction, Recreation): re-fitted per origin with the project's code. The refit reproduces the stored p10/p50/p90 exactly, and the band is the 2.5%/97.5% quantiles of the same residual sample as the 80% band (inner-CV residuals for Ridge, de-medianed year-on-year log differences for seasonal naive). The other models have no 95% band.
- **Significance (corrected in this revision).**
  - The Diebold–Mariano statistic is computed on the per-target-date mean absolute-error differential, in time order. It uses a Newey–West (Bartlett) long-run variance with L = max(H−1, ⌊4(n/100)^{2/9}⌋) and the HLN correction, with t(n−1).
  - A moving-block bootstrap (block L+1, 2,000 draws) gives a 95% CI for the % change in MAE.
  - "Seasons improved" counts target years where the calendar model's MAE is lower.
  - Wilcoxon p-values are kept but are only indicative, because the pairs are dependent.
- **COVID.** Monthly models were run both masked and with pulse dummies; both are shown. Weekly data before 2020-08-02 are excluded.

## 4. Models
- Seasonal naive.
- ETS: damped additive trend, additive seasonality on log.
- (S)ARIMA.
- SARIMAX with calendar regressors. The panel model includes a step at 2024-01.
- Direct Ridge and LightGBM, one model per lead:
  - Monthly: log YoY target, with momentum and this-year-minus-last-year *calendar deltas*.
  - Weekly: log change from the last-4-week mean, with momentum, last year's matching move and target-minus-anchor calendar terms.

Intervals come from the model (SARIMAX/ETS) or from inner-CV residual quantiles (Ridge/LightGBM). All 218 backtest tasks run in a deterministic process pool (`run_all.py --jobs N`). Two full A7v2 runs gave byte-identical weekly backtests, and AUDIT-E's independent full re-run reproduced every backtest file byte for byte.

## 5. Results
**Backtest leaderboard** (MASE, all horizons; `backtest_summary.csv`):

| | best | runners-up | no calendar | baselines |
|---|---|---|---|---|
| National monthly (n=45) | SARIMAX + payday **0.333** | SARIMAX + Hijri 0.339 | SARIMA 0.384 | ETS 0.435; best LightGBM 0.471; best Ridge 0.478; seasonal naive 1.050 |
| National weekly (n=96) | Ridge + school **0.321** | Ridge + payday 0.333; LightGBM + school 0.389 | Ridge 0.513 | seasonal naive 0.753; ETS 0.757 |

Direct models lose on monthly data, where each fold has only 37–97 training rows (mean 58 with COVID months masked, 76 with pulse dummies) and calendar terms make Ridge *worse*. They win on weekly data.

**Ablation** (`ablation.csv`, figure 02; the columns are the nested levels; cells are backtest MASE; in the last column, brackets are the 95% bootstrap CI of the % MAE reduction, and p is the corrected DM test):

| target / model | subset | none | +Greg. | +Hijri | +payday | +school | +official | key test |
|---|---|---|---|---|---|---|---|---|
| monthly / SARIMAX | Ramadan/Eid months (13) | 0.661 | 0.666 | **0.446** | 0.447 | 0.525 | 0.587 | Hijri vs none **−32% MAE** [2, 47], p=0.051, 4/4 seasons |
| | normal months (32) | 0.272 | 0.290 | 0.296 | 0.287 | 0.349 | 0.312 | +school vs +payday: 21% worse, p=0.24 |
| | all (45) | 0.384 | 0.399 | 0.339 | **0.333** | 0.400 | 0.392 | payday vs none −13% [−22, 34], p=0.42; +school vs +payday 19% worse, p=0.17 |
| weekly / Ridge, dense | Ramadan/Eid weeks (22) | 1.349 | 1.261 | **0.428** | 0.538 | 0.479 | 0.534 | Hijri vs none **−68%** [53, 76], p=0.009, 3/3 |
| | normal weeks (130) | 0.467 | 0.495 | 0.433 | 0.322 | **0.303** | 0.316 | payday vs none −30% [18, 44], p<0.001; school vs payday −6%, p=0.07 |
| | all (152) | 0.598 | 0.609 | 0.432 | 0.354 | **0.329** | 0.349 | school vs payday −7% [0, 15], p=0.08; official vs school +6% worse, p=0.046 |

Under the quarterly weekly design, +school vs +payday is −3.5% (p=0.29).
- Gregorian terms add nothing.
- The calendar gain is Hijri (both frequencies), payday (weekly), and a little from school holidays (weekly only).
- In the sector/city panel, SARIMAX + payday beats its no-calendar twin in 12 of 20 series (backtest MASE). The median change in MASE is −30% in Ramadan/Eid months and +17% in normal months. Adding school holidays (SARIMAX + school vs SARIMAX + payday) lowers backtest MASE in only 4 of 20 series; SARIMAX + school beats the no-calendar twin in 7 of 20.

**Holdout** (`holdout_scores.csv`, rolling with frozen parameters; tests in `holdout_tests.csv`):

| target | best model (by backtest) | holdout MASE | seasonal naive | ratio | 80% coverage | vs no-calendar twin |
|---|---|---|---|---|---|---|
| national monthly | SARIMAX + payday | **0.365** | 0.662 | 0.55 | 12/12 | twin 0.320 (calendar 14% worse, p=0.49) |
| national weekly | Ridge + school | **0.390** | 0.854 | 0.46 | 0.83 | twin 0.577 (calendar −32% MAE, p=0.024) |
| 20 sector/city series | best per series | beats seasonal naive in 12 of 20; seasonal naive was itself picked for Construction and Recreation (a toss-up, see §1a) | | | | |

Both national models beat seasonal naive with confidence: −45% MAE (p=0.029) monthly and −54% (p=0.002) weekly.
- **Monthly calendar terms did not pay off on the 2026 holdout**, which has only 3 Ramadan/Eid months: the no-calendar SARIMA scored MASE 0.320 against 0.365 for the selected calendar model, so the backtest gain is not confirmed. In March–April 2026 the calendar model's forecast errors (forecast ÷ actual − 1) were −4.8% and +4.6%. The no-calendar model's were +5.6% and −5.0%. The calendar shift was over-corrected.
- **Weekly confirms the backtest.** Ramadan/Eid-week MASE (n=7) is 1.23 with no calendar and 0.68 with the best model. Ridge + payday scored 0.376 on the holdout, a little better than the selected + school model.

**Accuracy and interval coverage of the selected models** (A12b; `mart_pos_scorecard`, `model_role = best`; generated from the mart by script). MAPE and RMSE are as defined in §3. "In band" counts actual values inside the band. Width is the mean band width as % of the actual value. The 95% bands were derived afterwards (§3).

| target | evaluation | selected model | n | MASE | sMAPE % | MAPE % | RMSE (SAR mn) | in 80% band | in 95% band | width 80% / 95% |
|---|---|---|---|---|---|---|---|---|---|---|
| national monthly | backtest | SARIMAX + payday | 45 | 0.333 | 2.99 | 3.03 | 1,971 | 38/45 (84%) | 45/45 (100%) | 11.6 / 17.8 |
| national monthly | holdout | SARIMAX + payday | 12 | 0.365 | 2.76 | 2.77 | 1,903 | 12/12 (100%) | 12/12 (100%) | 10.8 / 16.6 |
| national weekly | backtest | Ridge + school | 96 | 0.321 | 4.05 | 4.10 | 700 | 79/96 (82%) | 96/96 (100%) | 17.9 / 36.5 |
| national weekly | holdout | Ridge + school | 52 | 0.390 | 4.10 | 4.10 | 740 | 43/52 (83%) | 52/52 (100%) | 14.7 / 26.9 |

Pooled over all 22 selected models (national + 20 sector/city series):

| evaluation | periods | forecasts | in 80% band | in 95% band |
|---|---|---|---|---|
| backtest | all | 1,041 | 873 (83.9%) | 986 (94.7%) |
| backtest | Ramadan/Eid | 278 | 231 (83.1%) | 261 (93.9%) |
| backtest | normal | 763 | 642 (84.1%) | 725 (95.0%) |
| holdout | all | 304 | 255 (83.9%) | 294 (96.7%) |
| holdout | Ramadan/Eid | 70 | 57 (81.4%) | 68 (97.1%) |
| holdout | normal | 234 | 198 (84.6%) | 226 (96.6%) |

Per series (all periods; 45 backtest and 12 holdout forecasts per monthly series; bold = 95% coverage below 90%):

| series | selected model | backtest MAPE % | backtest in 80% / 95% band | holdout MAPE % | holdout in 80% / 95% band |
|---|---|---|---|---|---|
| National POS value, monthly | SARIMAX + payday | 3.03 | 84% / 100% | 2.77 | 100% / 100% |
| National POS value, weekly (Sun-Sat) | Ridge + school | 4.10 | 82% / 100% | 4.10 | 83% / 100% |
| Sector: Apparel | SARIMAX + school | 8.96 | 64% / **82%** | 11.67 | 50% / **67%** |
| Sector: Construction | seasonal naive | 5.92 | 93% / 100% | 6.54 | 92% / 100% |
| Sector: Food & Beverages | SARIMAX, no calendar | 4.22 | 98% / 100% | 3.17 | 92% / 100% |
| Sector: Furniture | SARIMAX, no calendar | 6.93 | 84% / 98% | 12.67 | 50% / 92% |
| Sector: Health | SARIMAX, no calendar | 3.97 | 93% / 98% | 7.77 | 58% / 92% |
| Sector: Hotels | Ridge, no calendar | 11.92 | 82% / 91% | 14.47 | 75% / **83%** |
| Sector: Jewelry | SARIMAX + payday | 13.78 | 67% / **84%** | 15.21 | 75% / 92% |
| Sector: Recreation & Culture | seasonal naive | 7.34 | 93% / 96% | 4.96 | 100% / 100% |
| Sector: Restaurants, Cafes & Bakeries | SARIMAX + payday | 5.16 | 78% / 96% | 3.14 | 100% / 100% |
| Sector: Transportation | SARIMAX, no calendar | 4.34 | 98% / 100% | 5.79 | 83% / 100% |
| City: Abha | SARIMAX + school | 6.31 | 73% / **87%** | 3.80 | 83% / 100% |
| City: Al-Madinah | SARIMAX + payday | 3.85 | 87% / 98% | 3.22 | 92% / 100% |
| City: Buraidah | SARIMAX + payday | 3.38 | 82% / 93% | 3.48 | 83% / 92% |
| City: Dammam | SARIMAX + payday | 4.56 | 69% / **84%** | 2.41 | 100% / 100% |
| City: Hail | SARIMAX + payday | 3.87 | 84% / **89%** | 3.21 | 92% / 100% |
| City: Jazan | SARIMAX + payday | 4.78 | 82% / 93% | 4.24 | 92% / 100% |
| City: Jeddah | SARIMAX + payday | 4.51 | 84% / 98% | 4.20 | 92% / 100% |
| City: Makkah | SARIMAX + payday | 6.82 | 87% / 98% | 5.21 | 92% / 100% |
| City: Riyadh | SARIMAX, no calendar | 2.92 | 93% / 98% | 4.15 | 75% / 100% |
| City: Tabuk | SARIMAX, no calendar | 4.40 | 87% / 96% | 4.40 | 92% / 100% |

How well calibrated are the 95% bands?
- **Pooled, close to nominal.** They held 94.7% of backtest actuals and 96.7% of holdout actuals (nominal 95%). Ramadan/Eid and normal periods differ little (backtest 93.9% vs 95.0%). The 80% bands run slightly wide (83.9% in both evaluations).
- **Per series, uneven.** Backtest 95% coverage runs from 82% (Apparel, 37 of 45) to 100%. If the 45 forecasts were independent, a true 95% band would hold 39 or fewer of them with probability 2.4%. Four series are at or below that: Apparel 82%, Dammam 84%, Jewelry 84% and Abha 87% (Hail 89% is just above it). Their bands are too narrow in normal months as well as in Ramadan/Eid months, and their 80% bands under-cover too (64–73%). Forecasts from one origin are correlated, so the real sampling range is wider than the binomial one; read these as indications, not tests.
- **The national bands are wide.** Every national actual fell inside the 95% band: 45 + 12 monthly and 96 + 52 weekly. For the monthly SARIMAX the 95% band is the Gaussian 1.53× the 80% width, and the 80% band itself held 84% (backtest) and 12 of 12 (holdout), so it is somewhat wide. For the weekly Ridge, the band comes from the 2.5%/97.5% quantiles of 30–175 inner-CV residuals per lead (median 112; 180–185 in the holdout). It is 2.0× the 80% width in the backtest and 1.8× in the holdout, against 1.53× for a Gaussian. The residual tails are heavy, so the 95% band is conservative while the 80% band is close to nominal (82–83%).
- **Holdout, per series.** With 12 forecasts per series, one miss moves coverage by 8 points, so read the holdout pooled. The lowest are Apparel (8 of 12) and Hotels (10 of 12). The Hotels Ridge band rests on only 10–48 inner-CV residuals per lead in the backtest (median 27) and 48–52 in the holdout, so its 2.5%/97.5% quantiles sit near the extremes of a small sample.

**Elasticity** (`elasticity.parquet`; figure 05; 453 tests with BH q-values; HAC with Newey–West lags, small-sample correction, t-based CIs). Effects are per event day against an ordinary day of the same season and trend; the salary-week rows are whole-week effects. Definition: uplift = exp(c) − 1, with c the log coefficient per event day. Weekly: c = 7b, where b is the coefficient on the number of event days in the week. That is the *full-week-equivalent* reading, exact only when the event fills the whole week (see "Reading the per-day numbers" below). Monthly: c is the coefficient on the event's share of the month's days. Brackets are 95% CIs of the uplift.

National weekly:
- Ramadan last 10 nights: **+27%** [16, 38]
- Salary week: **+23%** [21, 25]
- Pre-Adha days: **+23%** [15, 32]
- Week after payday: **+12%** [10, 13]
- Summer-break days: **+8%** [2, 14]
- Non-summer school-break days: **+4%** [1, 7]
- Ramadan days 1–19: −4% [−8, 0]
- Post-Eid: −13%
- Eid holidays: Fitr **−18%**, Adha **−25%**
- Observed National Day / Founding Day: not significant

Notes:
- The last-10 figure was +33% in A7. The difference is a **re-attribution**, not a change in the total: 39 of the 50 last-10 days in 2020–26 are also school-break days, and the combined effect (~+32%) is unchanged.
- The non-summer school-break effect is robust. The summer effect is positive in every check but weaker in some. Dropping any single year gives +3% to +5% (non-summer, all p<0.05) and +7% to +10% (summer, all p≤0.05). With a stiffer or more flexible trend (spline knots every 13, 52 or 104 weeks instead of 26), non-summer gives +4% to +5% (p<0.01), but summer falls to +6% to +6.4%, and with knots every 13 weeks it is not significant (p=0.06). Fitting from 2022 only gives non-summer +3.5% (p=0.06) and summer +11%. (Re-run by AUDIT-E with A7v2's sensitivity script.)
- A separate specification (`elasticity_official_windows.parquet`) finds the extra *bank* Eid-holiday days at −28% [−45, −6] and the government-only days at −11% [−19, −2] on national weekly spending. Most cities and sectors point the same way.

Sectors and cities (weekly, full-week-equivalent reading; the large ones depend on the reading, see below):
- Biggest spikes: Apparel (+211% per last-10 day) and Jewelry (+174%); Makkah +94% and Madinah +46%. At the typical 4.2 last-10 days per last-10 week, the same coefficients imply about +162%, +138%, +81% and +42% per day.
- Restaurants (now including bakeries) fall 30% on ordinary Ramadan days and rise 28% over Eid al-Fitr.
- Construction, Transportation, Health and Furniture lose 43–73% on Eid holiday days. At the typical 3.1–3.2 Eid days per Eid week, the implied per-day drop is larger: 50–99%. Spending in these sectors nearly stops on Eid days.
- Monthly estimates point the same way but are weaker. The monthly last-10 effect is +21% (q=0.12).

*Reading the per-day numbers*: the weekly uplift is reported as exp(7b) − 1. The model is linear in the number of event days d, so the per-day effect it implies for a week with d event days is u(d) = 7(exp(b·d) − 1)/d. That is exp(7b) − 1 at d = 7 and the linear 7b as d → 0. u(d) rises with d whatever the sign of b, so for short events:
- exp(7b) − 1 **overstates gains**: Apparel last-10 is +211% on the full-week reading, about +162% at the typical 4.2 days and +113% on the linear reading.
- It **understates drops**: Construction on Eid al-Fitr days is −73% on the full-week reading, about −99% at the typical 3.1 days. The linear reading (−130%) is impossible.
- For one-day events the gap is largest. Furniture's observed National Day is +412% on the full-week reading, which means about +184% for the single day and about +26% on the week.

At the national level the full-week and typical-days readings differ by at most 2 points (last-10: +27% vs +26%; Eid al-Adha: −25% vs −27%), and the linear reading by at most 4 points, so the national numbers can be quoted as they are. (Typical-days figures computed by AUDIT-E from `elasticity.coef` and the calendar's event-day counts.)

*Monthly rows use the same convention, and there the national rows are not safe.* Monthly city and national effects are coefficients c on the share s of the month's days that are event days. The stored reading exp(c) − 1 (the monthly rows of `elasticity`, and `uplift_convention_pct` in `mart_pos_elasticity_city_monthly`) is a full-month equivalent: it is exact only if every day of the month were an event day. A month with share s implies a per-day effect of (exp(c·s) − 1)/s, and the linear reading is c. Event months have small shares (mean s = 0.13 for Eid al-Adha and 0.22 for the last ten nights of Ramadan), so the reading again overstates gains and understates drops, by more than in the national weekly rows:
- National Eid al-Adha, per event day: −37.7% (full-month) vs −45.9% (typical share) vs −47.3% (linear).
- Makkah, last ten nights: +112% vs +82% vs +75%. The 30-point gap between the full-month and typical readings is the largest in the monthly city rows.
- National last ten nights (the +21% above): +21% vs +20% vs +19%.

`mart_pos_elasticity_city_monthly` carries all three readings with their CIs and this caveat. Quote monthly rows on the typical reading, or with the caveat. (A8a issue 1; values checked by A10 against the mart.)

**Peak load** (`peak_weeks.parquet`, all 677 weeks 2015–2027, figure 06): 306 peaks and 11 troughs.
- Peaks: 148 salary weeks (mean expected uplift +26%), 131 post-salary weeks (+14%), 14 Ramadan last-10 weeks (+34%, up to +69%) and 13 pre-Adha weeks (+27%).
- Troughs: Eid holiday and post-Eid weeks.
- Expected uplift = exp(Σ β·x) − 1 over the week's calendar terms: the whole week's calendar effect against a no-event week of the same season and trend. A peak needs ≥ +10% with the 95% CI above 0; a trough needs ≤ −10% with the CI below 0.
- Expected uplift comes from the calendar, so it also exists for future weeks. `calendar_projected` marks weeks whose school/official calendar is a projection, and `is_preliminary` marks the last 3 data weeks. The coefficients are estimated on 2020-08..2026-12, so rows before 2020-08 and after 2026-12 are extrapolations.
- Compared with A7: 28 weeks changed. The corrected 2016–17 and May-2020 paydays move salary weeks. The summer-break term removes 6 summer troughs and adds 4 summer peaks. The smaller last-10 coefficient relabels 3 weeks.

**Changepoints** (`changepoints.parquet`, figure 07). This is a descriptive scan of the best models' one-step residuals after a refit on all data, holdout included; no changepoint feeds back into any forecast model. Magnitudes: an impulse is exp(residual) − 1 (that period's surprise); a volatility break is the % change in residual standard deviation. PELT finds no confirmed *mean* shift in either best model's residuals.
- Monthly: one confirmed volatility break in Feb 2020 (residual s.d. −42% afterwards); a confirmed impulse in Dec 2017 (+15%, the month before VAT); a candidate impulse in Jan 2019 (+10%).
- Weekly confirmed impulses: 2023-01-22 (−12%), 2024-06-16 (−13.5%), 2024-11-24 (−9%), 2026-03-08 (−9.5%).
- A differenced model turns a level shift into an impulse; paired impulses are flagged (`paired_impulse_12m`).
- These dates are not attributed here.

**Forecast** (next 6 months, SARIMAX + payday, 80% interval, SAR bn):

| month | median | 80% range | note |
|---|---|---|---|
| Dec-2026 | 64.6 | 61.7–67.7 | |
| Jan-2027 | 66.6 | 63.4–70.0 | |
| Feb-2027 | 63.6 | 60.3–67.0 | Ramadan starts |
| Mar-2027 | 67.5 | 63.9–71.3 | last 10 nights, Eid al-Fitr and the post-Eid days (13–22 Mar) |
| Apr-2027 | 61.9 | 58.5–65.6 | no Ramadan/Eid days (the post-Eid days fall in March) |
| May-2027 | 65.9 | 62.0–69.9 | Eid al-Adha |

These medians are within −0.7% to +1.6% of A7's. Weekly forecasts run to 2027-02-07; the payday week of 27 Dec 2026 is 17.1 bn (15.9–18.2).

**Cashless scenarios** (`cashless_scenarios.parquet`, figure 08). These are scenarios, not forecasts. Share = card ÷ (card + ATM cash withdrawals), on 12-month rolling sums ("now" = the 12 months to Oct-2026). The projection is a logit-linear trend fitted on 2022-01..2026-10 and started from the last observed share. Slowdown halves the fitted slope and acceleration multiplies it by 1.5; the band is a HAC t-band on the slope only.

| basis | share now (Oct-2026) | 2030: slowdown | 2030: trend (band) | 2030: acceleration |
|---|---|---|---|---|
| Value: POS vs ATM cash withdrawals | 59% | 64% | 69% (67.5–69.5) | 73% |
| Value: POS + mada e-commerce vs ATM | 69% | 76% | 81% (80.4–81.9) | 86% |
| Count basis | 96% | 97% | 98% | 99% |

## 6. Limitations (read before quoting numbers)
- **Small samples.** There are 13 Ramadan/Eid months in the monthly backtest and 3 in the holdout. The monthly calendar gain is borderline (p=0.051) and is **NOT confirmed on the holdout**: the no-calendar model scored MASE 0.320 against 0.365 for the selected calendar model. The weekly evidence is strong.
- **Holdout use.** The holdout has been looked at three times, and one specification change (§3) came after a look. That change made the reported score worse, but the holdout is no longer a pristine one-shot test.
- **95% bands.** They exist only for the 22 selected models and were derived after the A7v2 run (§3). Pooled coverage is near nominal (backtest 94.7%, holdout 96.7%), but per series it is uneven. The bands are too narrow for Apparel, Dammam, Jewelry and Abha (backtest 82–87%) and wide for the national series (100% in both evaluations). The weekly band is set by a few heavy-tailed residuals. Quote a series' 95% range together with its coverage.
- **Panel model choice.** Seasonal naive for Construction and Recreation sits within the splice-ratio uncertainty (§1a). Hotels May-2018 (value 1,713.6 SAR mn on a normal transaction count) looks like a second source spike but is left untreated.
- **Ramadan moves ~11 days a year.** Over 2016–26 it has only crossed Jun→Feb, so the coefficients are identified on that arc.
- **Weekly sample.** Weekly effects come from 2020-08..2026-12, and the school-break effects partly overlap the Ramadan/Eid windows. Read effects of overlapping categories together, not one by one.
- **Splices.** The seam-year ratio assumes a constant W3/W1 ratio within 2023–24. Furniture's ratio drifts, so treat its level comparisons across 2024-01 with care.
- **Calendar inputs.** School and official calendars beyond their published range are projected. Hijri dates are the announced ones (±1 day versus what is known in advance). Pre-2016-10 paydays are a Hijri-25th approximation.
- **Interpretation.** Elasticities are associations conditional on a smooth trend and Gregorian seasonality, not causal effects. On the exp(7b)−1 reading (weekly) and the exp(c)−1 reading (monthly), per-day effects of short events are overstated for gains and understated for drops (§5, "Reading the per-day numbers" and the monthly note after it).
- **Cash proxy.** ATM withdrawals stand in for cash. The shares are not SAMA's official e-payment indicator, and the 2030 numbers are mechanical scenarios with an optimistic band (slope uncertainty only).
- **Out of scope.** No macro covariates (SAIBOR, M3, CPI); they would need their own forecasts for h>1.

Reproduce: `.venv\Scripts\python.exe -I scripts\forecast\run_all.py --jobs 12` (~12 min). `--skip-backtests` reuses the cached `_bt_*.parquet` (~2.5 min). AUDIT-E re-ran the full pipeline from an empty output folder. All 37 output files were byte-identical (SHA-256), and so were all PNG figures; the HTML figures differ only in plotly's random element id.

The A12b metrics (MAPE, RMSE, 95% coverage and width) are computed from those outputs by `.venv\Scripts\python.exe -I scripts\build_marts_a8a.py` (~45 s). Each build re-checks the 95% bands: it re-fits the Ridge and seasonal-naive models and all national-monthly SARIMAX folds and asserts that they match. `work-logs\A12b-artifacts\verify_band95_sarimax_all.py` re-checks all 18 SARIMAX series (~9 min). Two builds gave byte-identical marts.
