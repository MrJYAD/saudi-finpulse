# A7: R2 forecast module (calendar-adjusted POS) work log, 2026-12-22/23

Write-up: `reports/forecast-methods.md`. Code: `scripts/forecast/`. Outputs: `data/processed/forecast/`. Figures: `reports/figures/forecast/` (9 PNG + 6 HTML).

## Reproduce
```
.venv\Scripts\python.exe -I -m pip install statsmodels lightgbm scikit-learn ruptures matplotlib plotly   # once
.venv\Scripts\python.exe -I scripts\forecast\run_all.py                   # everything, ~1 h (backtests dominate)
.venv\Scripts\python.exe -I scripts\forecast\run_all.py --skip-backtests  # reuse _bt_*.parquet, ~2 min
```
Versions: statsmodels 0.15.0, lightgbm 4.7.0, scikit-learn 1.9.1, ruptures 1.1.10, plotly 7.2.0, Python 3.11.9. Seed 7 (LightGBM).
The three backtests can run in parallel: `backtest_monthly.py national`, `backtest_monthly.py secondary` and `backtest_weekly.py`.

| script | does |
|---|---|
| `common.py` | paths, series ids, target builders (splices, weekly stitching with `is_canonical` + assertions), calendar features, metrics |
| `models.py` | SNaive, ETS, SarimaxCal (mask/dummy COVID), Direct (Ridge/LightGBM, one model per lead), SARIMA order search |
| `engine.py` | rolling-origin protocol, holdout with frozen parameters, scoring |
| `backtest_monthly.py` / `backtest_weekly.py` | backtests → `_bt_*.parquet` |
| `elasticity.py` | task 4 → `elasticity.parquet` |
| `peaks.py` | task 5 → `peak_weeks.parquet` |
| `cashless.py` | task 7 → `cashless_scenarios.parquet` |
| `final.py` | targets.csv, backtest_results/predictions/summary, ablation.csv, best_models.json, holdout_scores.csv, forecast_next.parquet |
| `changepoints.py` | task 6 → `changepoints.parquet` (+ best_model_residuals.parquet) |
| `figures.py` | figures 01–09 |

## Output contract (for downstream agents)
- `backtest_results.parquet`: long table. Columns: target_id, freq, model, learner, ablation, covid, fold_design (`quarterly` = protocol; `dense_4w` = supplementary weekly), fold (origin), h, k (= h + embargo), target_date, is_ramadan_eid, metric ∈ {mase, smape, pinball10/50/90 (MASE-scaled), cover80, abs_err, width80_pct}, value.
- `ablation.csv`: target × fold_design × learner × covid × ablation × subset (all/ramadan_eid/normal). Holds MASE, % MAE reduction vs A0 and vs A1, and DM / Wilcoxon p-values.
- `holdout_scores.csv`: mode `rolling_frozen` is the primary score; mode `static_path` is the 12-step path. Includes `mase_ratio_vs_snaive`.
- `forecast_next.parquet`: target_id, model, lead, period_start, p10/p50/p90 (SAR mn), is_ramadan_eid. Covers 6 months for monthly targets and 8 weeks for weekly.
- `elasticity.parquet`: freq (M/W) × dimension_type (national/sector/city) × effect. Holds uplift_pct with a 95% CI, coef/se, p, BH q, a certainty label, n_obs, series_ids and the method.
- `peak_weeks.parquet` (for R3): week_start (Sunday, `week_def='sun'`), week_end, peak_type, expected_uplift (+CI), is_peak, is_trough, components, observed_uplift, pos_value_sar_mn, is_future. It covers every week 2015-01-04..2027-12-19; peak_type='none' marks control weeks.
- `changepoints.parquet`: series_id, kind ∈ {mean_shift, variance_shift, impulse}, tier ∈ {confirmed, candidate}, period_start, magnitude_pct, score, segments. There is **no attribution**: that belongs to the later agent.

## Results in one paragraph
- **Best models:** national monthly is SARIMAX(1,1,1)(0,1,0)₁₂ + Hijri terms (COVID pulse dummies). National weekly is direct Ridge + Hijri + payday.
- **Holdout MASE:** monthly 0.359 vs seasonal naive 0.665; weekly 0.383 vs 0.856.
- **Ablation:**
  - Weekly: Hijri terms cut Ramadan/Eid-week MAE by 67% (n=44, p<0.001). Adding payday cuts normal-week MAE by a further ~30%.
  - Monthly: −32% in Ramadan/Eid months (n=13, p≈0.1), and the gain was not confirmed on the 3 holdout Ramadan/Eid months.
- **Elasticity:** weekly last-10-nights +33% per day, salary week +23%. Apparel +242% and Jewelry +188% in the last 10 nights; Makkah +112%.
- Full numbers are in the methods report.

## Decisions
1. **Training start 2016-01 for monthly targets.** The plan said 2015-01; GATE1 recommended 2016-01. This aligns with the sector/city panel, which starts in 2016, and avoids GATE1-C1 (Eid al-Adha 2015/16 one day early). The first backtest origin is 2021-12, as in the plan.
2. **Primary target extended by one month (2026-11)** with the portal city-'Total' node. The assertion that it equals the bulletin on the overlap passes (<0.01 SAR mn). That makes the holdout 2025-12..2026-11.
3. **Weekly series** (GATE1 M1). One stitched national total. The 6 overlap weeks are deduplicated and the latest scheme wins (= latest vintage). The code asserts 345 contiguous Sunday-start weeks with no duplicates. The full table with `is_canonical` is in `weekly_national_stitched.parquet`.
4. **Embargo.** h=1 is the period after the one following the origin (lead k = h+1). This mimics the publication lag. The next-6-months forecast uses leads 1..6 from the last observation, because data up to that point exist.
5. **Event features as shares of days**, mutually exclusive (Eid > last 10 > rest of Ramadan). This lets one coefficient read as a per-day uplift. Post-Eid is Shawwal 5–14; pre-Adha is Dhu al-Hijjah 1–8.
6. **Direct-model design.** Monthly models work in log-YoY space with calendar *deltas*, so seasonal naive is the zero model and the Hijri drift is explicit. Weekly models measure change from the 4-week mean.
7. **SARIMA order.** AIC grid on the initial window only, giving (1,1,1)(0,1,0)₁₂, then fixed for every fold and ablation level so the comparison is fair. The secondary panel uses the airline model with no per-series search.
8. **COVID.** For monthly targets both variants were run (mask and dummies) and the results are close. In the direct models the dummy variant is much worse, because ridge shrinks one-observation dummies. That finding is reported, not hidden. Weekly data before 2020-08-02 are excluded.
9. **Weekly SARIMAX** is ARIMA(1,1,1) + Fourier(K=4) + calendar. A 52-lag SARIMA is too slow and unstable on about 5 years of data.
10. **Weekly dense run.** The plan's quarterly folds give only 5 Ramadan/Eid weeks, so a 4-week-origin run was added for the Ramadan split. Quarterly remains the primary design and the one used for model selection.
11. **Best-model rule.** Lowest backtest MASE; within 1%, the simpler learner wins. The holdout was never used for selection. The "best" monthly model lost to its own no-calendar twin on the holdout, and that is reported as is.
12. **Holdout scoring.** Each model is fitted once on pre-holdout data with frozen parameters, and its state/features are updated as data arrive (statsmodels `apply(refit=False)`, `ETSModel.smooth(params)`). Holdout origins start 2 periods before the holdout so every holdout period is scored. Side effect: for the first block, the parameter fit has seen the one embargo month after the origin (never a target month).
13. **Ridge penalty** by efficient LOO/GCV inside each training window. An earlier TimeSeriesSplit-CV version was about 10× slower, with similar results in a first run.
14. **Changepoints.** PELT on robust-standardized one-step residuals. The l2 cost finds mean shifts. The `normal` cost finds volatility shifts and needs ≥12 months / 26 weeks per segment; a 6-month minimum produced spurious short regimes. Two tiers: pen 3·log n (confirmed) and 2·log n (candidate). Impulses at |z|>3 are confirmed and 2.5–3 are candidates.
15. **Prophet skipped.** It adds nothing over SARIMAX with the same regressors and is a heavy install.
16. **Sector source for 2024+.** I used the portal city=Total × sector grid rather than bulletin 30d. A2 shows the two equal, and the portal runs one month longer (2026-11). The Misc/Others/Professional groups are excluded because they cannot be bridged.

## Assumptions
- Calendar features come from A3's calendar and are treated as exact. Rule-based Eid windows and the pre-2016-10 Hijri-25 payday approximation are inherited caveats.
- Sector splice: hist W1 × `ratio_bulletin30e_W3_to_weekly_W1W2_2024_01_to_2025_05` is constant over 2016–2023. City history and the portal are joined without a ratio. The Dec-23/Jan-24 seams look continuous, e.g. Riyadh 18.5→18.1 bn and Jeddah 7.5→7.7 bn.
- A step dummy at 2024-01 (monthly sector/city) and at 2025-06-29 (weekly sector/city) absorbs residual scheme level shifts in the elasticity regressions. In SARIMAX it is dropped automatically while it has no variance inside the training window.
- MASE scale is the in-sample seasonal-naive MAE of each training window, excluding pairs that touch Mar–Jun 2020. Pinball losses are divided by the same scale.
- Seasonal-naive intervals are centred on the naive point, with widths from training-window quantiles of seasonal log changes.
- Ramadan/Eid-affected period means any Ramadan, Eid al-Fitr or Eid al-Adha day in the month/week. Post-Eid and pre-Adha alone do not count.
- Elasticity trend: cubic spline (8 knots monthly; 1 knot per ~26 weeks weekly), with Gregorian month FE for monthly and annual Fourier K=6 for weekly. HAC lags are 3 (monthly) and 4 (weekly). These were not tuned.
- Peak rule: expected uplift ≥10% with a CI lower bound >0. Troughs use the mirror rule. peak_type is the largest positive calendar component. The weekly payday effect is assumed constant 2020–2026 and is extrapolated back to 2015 (Hijri pay regime) for R3's joins; treat pre-2020 expected uplifts as model extrapolation.
- Cashless: ATM withdrawals (value, and bank+mada withdrawal counts from 2018) proxy cash. 12-month rolling shares, logit trend fitted on 2022-01..2026-10, HAC(12). Scenario slopes are ×1 (trend), ×0.5 (slowdown) and ×1.5 (acceleration), anchored at the last observation.

## Open / for the orchestrator
- `docs/SCHEMA.md` still lists indicative `forecasts`/`backtest_metrics`/`changepoints` tables. The actual schemas are in the output contract above. I did not edit SCHEMA (not my file).
- If R3 needs sector-level peak weeks, `peaks.py` can be pointed at any weekly series in `elasticity.W_SECTORS` (a few lines).
- The monthly calendar gain is not significant. If the portfolio headline needs one number, use the **weekly** ablation (−67% Ramadan/Eid-week error, p<0.001) and mention the monthly result as weaker.
