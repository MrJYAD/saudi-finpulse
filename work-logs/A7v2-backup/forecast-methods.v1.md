# Calendar-adjusted POS forecasting: methods and results (FinPulse R2)

**Question.** How much of the month-to-month and week-to-week swing in Saudi card spending comes from the Hijri calendar and the government payday? How much forecast error do those terms remove?

**Short answer.** On weekly data, a lot. Hijri terms cut Ramadan/Eid-week error by about two-thirds. Payday terms cut normal-week error by about a third more. On monthly data the gain is smaller and less certain: Ramadan/Eid-month error falls about 32% in the backtest, that result is not significant, and it did not hold up on the 2026 holdout.

## 1. Data and targets
| target | series (exact ids in `data/processed/forecast/targets.csv`) | span used |
|---|---|---|
| **Primary**: national POS value, monthly | `sama_bull_30c__total_points_of_sale_transactions_sales__value_sar_mn__m`, plus one month (2026-11) from `sama_pos_m__city_x_sector__total__total__val` (equal to the bulletin to <0.0005 SAR mn on the overlap) | 2016-01 → 2026-11 (131 months) |
| National POS value, weekly (Sun–Sat) | `sama_pos_w__W1/W2/W3__total__val` stitched: 6 overlap weeks deduplicated, latest-vintage scheme canonical (`weekly_national_stitched.parquet`, `is_canonical`). Assertion: 345 contiguous weeks, no duplicates | 2020-05-10 → 2026-12-13 (training from 2020-08-02) |
| 10 sectors, monthly | 2016–2023 history grid × W3/W1 bridge ratio from `sector_map.csv`, then the 2024+ portal grid (city = Total). Food, Restaurants, Apparel, Transportation, Health, Furniture, Construction, Jewelry, Recreation, Hotels | 2016-01 → 2026-11 |
| 10 cities, monthly | 2016–2023 history grid + 2024+ portal grid. Riyadh, Jeddah, Dammam, Makkah, Madinah, Buraidah, Tabuk, Hail, Abha, Jazan | 2016-01 → 2026-11 |

Calendar features come only from the A3 calendar (Umm al-Qura plus the announced Ramadan starts). They are deterministic, so they are known in advance. Hijri day categories are mutually exclusive: Ramadan days 1–19, the last 10 nights, the Eid al-Fitr holiday window, post-Eid (Shawwal 5–14), pre-Adha (Dhu al-Hijjah 1–8) and the Eid al-Adha window.

| ablation level | adds (monthly: share of days in the month; weekly: day counts) |
|---|---|
| A0 none | nothing (models keep their own seasonality: seasonal differencing, last year's move) |
| A1 Gregorian | weekend share, days in month, Founding Day (weekly: annual Fourier K=4, National/Founding Day) |
| A2 + Hijri | the six Hijri day categories above |
| A3 + payday | paydays in the period (27th rule with the MoF weekend shifts; Hijri-25th approximation before 2016-10), post-payday share, weekend-shift flag, back-to-school (weekly: payday week, week after payday, salary-window days, school days) |

## 2. Protocol (fixed before looking at results)
- **Rolling origin, expanding window.** Folds are quarterly: origins every 3 months from 2021-12, or every 13 weeks from 2023-01. There is a **1-period embargo**, so h=1 is the period *after* the one following the origin. This mimics SAMA's publication lag. Monthly horizons are h=1..3 (15 folds); weekly horizons are h=1..8 (12 folds).
- **The holdout is the last 12 months (2025-12..2026-11) or the last 52 weeks (2025-12-21..2026-12-13).** No backtest, order search or model choice touched it. For holdout scoring, each model was fitted once on all pre-holdout data with its parameters frozen. Its state was then rolled forward through the holdout in blocks with the same leads. A static 12-month path from the last pre-holdout month is also reported.
- **No leakage.** Direct models for lead k use only observations at t−k or earlier (and t−12 / t−52). Scalers, the ridge penalty (GCV), LightGBM and the interval residuals (inner time-series CV) are all fitted inside each training window. The SARIMA order was chosen by AIC on the *initial* window only: (1,1,1)(0,1,0)₁₂ for the national monthly series, and the airline model for the sector/city panel.
- **Metrics.** MASE (scaled by the in-sample seasonal-naive MAE of each training window, excluding COVID pairs), sMAPE, pinball loss at 10/50/90 (also MASE-scaled), and 80% interval coverage. Every metric is split into Ramadan/Eid-affected periods (any Ramadan or Eid day) and normal periods. Differences are tested with Diebold–Mariano (HLN-corrected) and Wilcoxon tests.
- **COVID.** Monthly models were run two ways: masked (Mar–Jun 2020 set to missing, with Kalman skipping for SARIMAX and row exclusion for direct models) and with pulse dummies. Both are shown. Weekly data start inside the reopening window, so weeks before 2020-08-02 are excluded.
- **Weekly Ramadan coverage.** Quarterly origins with h=1..8 hit only 5 Ramadan/Eid weeks. A supplementary run with 4-week origins gives 44 such weeks. It is labelled `dense_4w` and used only for the Ramadan split.

## 3. Models
These are seasonal naive; ETS (additive damped trend, additive seasonality on log); (S)ARIMA; SARIMAX with calendar regressors; and direct Ridge and LightGBM, one model per lead. For the monthly series the target is log year-on-year growth. The features are anchor YoY momentum plus *calendar deltas*: this year's calendar minus last year's, for both the target month and the anchor months. For the weekly series the target is the log change from the mean of the last 4 weeks. The features are momentum, last year's matching move, and target-minus-anchor calendar terms. All models work on log value; intervals come from the model (SARIMAX/ETS) or from inner-CV residual quantiles (Ridge/LightGBM). Prophet was skipped: it would add little over SARIMAX with the same regressors.

## 4. Results
**Backtest leaderboard, national monthly** (MASE, all h; full table in `backtest_summary.csv`): SARIMAX+Hijri **0.339** · SARIMAX+Hijri+payday 0.340 · SARIMA 0.384 · ETS 0.435 · Ridge 0.478 · LightGBM 0.471 · seasonal naive 1.050. The direct ML models lose to SARIMAX: there are only ~70 training rows per fold, and ridge shrinks the single-observation COVID dummies, so COVID-era errors leak into its coefficients. The dummy variant of the direct models is clearly worse than the masked one.

**Ablation: the headline** (`ablation.csv`, Figure 02):

| target / model | subset | none | +Gregorian | +Hijri | +payday | MAE change from Hijri vs none |
|---|---|---|---|---|---|---|
| monthly national / SARIMAX | Ramadan/Eid months (n=13) | 0.661 | 0.666 | **0.446** | 0.484 | **−32%** (DM p=0.11, Wilcoxon p=0.09) |
| | normal months (n=32) | 0.272 | 0.290 | 0.296 | 0.281 | +8% (n.s.) |
| | all (n=45) | 0.384 | 0.399 | 0.339 | 0.340 | −12% (p=0.31) |
| weekly national / Ridge (dense) | Ramadan/Eid weeks (n=44) | 1.349 | 1.250 | **0.436** | 0.552 | **−67%** (DM p<0.001) |
| | normal weeks (n=252) | 0.467 | 0.493 | 0.432 | **0.324** | −8%; +payday −31% (p<0.001) |
| | all (n=296) | 0.598 | 0.605 | 0.433 | **0.358** | −27%; +payday −40% (p<0.001) |

The Gregorian terms add nothing. All of the calendar gain is Hijri, plus payday at weekly resolution. On the monthly series the payday terms barely matter, which is expected: the pay date moves only within the last week of the month. In the secondary panel, SARIMAX with calendar terms beats the no-calendar SARIMAX in 13 of 20 series on backtest MASE. The median change is −29% error in Ramadan/Eid months and +17% in normal months. The monthly calendar terms trade a little normal-month accuracy for large gains in Ramadan/Eid months.

**Holdout** (`holdout_scores.csv`, rolling with frozen parameters):

| target | best model (by backtest) | holdout MASE | seasonal naive | ratio | 80% coverage |
|---|---|---|---|---|---|
| national monthly | SARIMAX + Hijri | **0.359** | 0.665 | 0.54 | 12/12 |
| national weekly | Ridge + Hijri + payday | **0.383** | 0.856 | 0.45 | 0.83 |
| 20 sector/city series | best per series | the best model beats seasonal naive in 13 of 20 series; 2 of the 20 picked seasonal naive itself | | | |

On the monthly holdout the no-calendar SARIMA scored 0.321, *better* than the calendar model. That holdout has only 3 Ramadan/Eid months. In March–April 2026 the calendar model expected a sharper Eid/post-Eid swing than happened (−4.9% in March, +4.2% in April, against +5.6% / −5.0% for the no-calendar model). The weekly holdout confirms the backtest: Ramadan/Eid-week MASE falls from 1.23 (none) to 0.71 (Hijri + payday), n=7.

**Elasticity** (`elasticity.parquet`, Figure 05; per event day vs an ordinary day of the same season and trend, HAC CIs, BH q-values over 323 tests). National weekly figures:
- Ramadan's last 10 nights: **+33%** [24, 42]
- Pre-Adha days: **+23%** [14, 32]
- Salary week: **+23%** [21, 25]
- Week after payday: **+11%** [10, 13]
- Eid holidays: Fitr **−17%**, Adha **−28%**
- First 19 days of Ramadan: −4% (n.s.)

The largest spikes are in Apparel (+242% per last-10 day) and Jewelry (+188%). Makkah shows +112% in the last 10 and Madinah +61%. Restaurants fall 32% on ordinary Ramadan days, because of daytime closures, and rise 26% over Eid al-Fitr. Construction, Transportation, Health and Furniture lose 40–73% on Eid holiday days. The monthly estimates point the same way but are much less precise; the Eid al-Fitr CIs especially are wide, because Eid sits right next to the last 10 nights.

**Peak load** (`peak_weeks.parquet`, all 677 weeks 2015–2027, Figure 06). Of these, 300 are peaks and 19 are troughs. The peaks split into 146 salary weeks (expected uplift +23%), 127 post-salary weeks (+11%), 15 Ramadan last-10 weeks (+38% mean, up to +64%) and 12 pre-Adha weeks (+20%). The troughs are Eid holiday and post-Eid weeks. Expected uplift comes from the calendar, so it also exists for future weeks. Observed uplift is filled in where data exist.

**Changepoints** (`changepoints.parquet`, Figure 07). PELT finds no confirmed *mean* shift in the residuals of either best model: both absorb level changes quickly. What it finds:
- One confirmed **volatility** break in Feb 2020: the monthly residual s.d. falls 48% afterwards.
- One candidate mean shift in Nov 2020 (−2.2%).
- Confirmed impulses: Dec 2017 (+15.6%), Jan 2019 (+11.9%), and the weeks of 2023-01-22 (−12.7%), 2024-06-16 (−13.3%) and 2024-11-24 (−9.9%).

These dates are not attributed here; a later agent does that.

**Forecast (next 6 months, SARIMAX+Hijri, 80% intervals, SAR bn).**

| month | median | 80% range | note |
|---|---|---|---|
| Dec-2026 | 63.6 | 60.6–66.8 | |
| Jan-2027 | 66.5 | | |
| Feb-2027 | 64.0 | | Ramadan starts |
| Mar-2027 | 67.8 | 64.1–71.8 | last 10 nights and Eid al-Fitr |
| Apr-2027 | 61.7 | | post-Eid slump |
| May-2027 | 66.0 | | |

Weekly forecasts to 2027-02-07 include the payday week of 27 Dec 2026, at 17.2 bn.

**Cashless scenarios** (`cashless_scenarios.parquet`, Figure 08). These are scenarios, not forecasts. They use 12-month rolling shares and a logit trend fitted on 2022+.

| basis | share now | 2030: slowdown | 2030: trend | 2030: acceleration |
|---|---|---|---|---|
| Value: POS vs ATM cash withdrawals | ~59% | 64% | 69% | 73% |
| Value: POS + mada e-commerce vs ATM | ~69% | 76% | 81% | 86% |
| Count basis | ~96% | ~97–99% | ~97–99% | ~97–99% |

Counts are close to saturation. Value is where cash still matters.

## 5. Limitations (read before quoting numbers)
- **Small samples.** There are 13 Ramadan/Eid months in the monthly backtest and 3 in the holdout. The monthly calendar gain is suggestive (p≈0.1), not proven, and the 2026 holdout did not confirm it. The weekly evidence is much stronger.
- **Ramadan moves ~11 days a year.** Over 2016–2026 it has only crossed Jun→Feb, so the calendar coefficients are identified from that arc. Effects specific to summer Ramadans may not carry over.
- **Splices.** Sector history is bridged with constant W3/W1 ratios. The Restaurant ratio of 0.86 exists because bakeries were split out, so composition shifts remain. City history (2016–23) and the portal grid (2024+) are joined without a ratio. Elasticity regressions include a scheme-break step, but sector errors near 2024-01 partly reflect the seam.
- **Calendar inputs.** Eid windows are rule-based (official public-sector holidays were often longer), and pre-2016-10 paydays are a Hijri-day-25 approximation. Eid al-Adha 2015/2016 are one day early (GATE1 C1). That affects nothing here, since training starts in 2016-01 and the regressors are monthly or weekly shares.
- **Interpretation.** Elasticities are associations conditional on a smooth trend and Gregorian seasonality, not causal effects. Weekly payday effects are well identified. Monthly payday effects are not.
- **Cash proxy.** ATM withdrawals are a proxy for cash. The shares are not SAMA's official e-payment indicator, and the 2030 numbers are mechanical scenarios.
- **Out of scope.** No macro covariates (SAIBOR, M3, CPI) were used. They would need their own forecasts for h>1 and were left out to keep the calendar ablation clean.

Reproduce: `.venv\Scripts\python.exe -I scripts\forecast\run_all.py` (about 1 h; add `--skip-backtests` to reuse the cached `_bt_*.parquet`, about 2 min).
