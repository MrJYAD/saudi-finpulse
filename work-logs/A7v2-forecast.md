# A7v2: review and re-run of the R2 forecast module, 2026-12-23

Reviewer/agent: A7v2 (rules from `docs/AUDIT-BRIEF.md`; venv `python -I`; no external models; scratch in `%TEMP%\claude\…\scratchpad\A7v2`).
Write-up: `reports/forecast-methods.md` (rewritten). Code: `scripts/forecast/`. Outputs: `data/processed/forecast/`. Figures: `reports/figures/forecast/` (11 PNG + 6 HTML).
**A7's outputs are kept unchanged** in `data/processed/forecast/_v1/` (with `_v1/figures/`). A7's scripts, work log and report are backed up in `work-logs/A7v2-backup/`, with SHA-256 lists (`SHA256SUMS.v1_scripts.txt`, `SHA256SUMS.v1_outputs.txt`).

## 1. Reproduce
```
.venv\Scripts\python.exe -I scripts\forecast\run_all.py --jobs 12          # everything, ~12 min on 16 cores (backtests 7 min)
.venv\Scripts\python.exe -I scripts\forecast\run_all.py --skip-backtests   # reuse _bt_*.parquet and the splice cache, ~2.5 min
```
Python 3.11.9 · statsmodels 0.15.0 · lightgbm 4.7.0 · scikit-learn 1.9.1 · ruptures 1.1.10 · pandas 3.1.2 · numpy 2.4.6 · scipy 1.17.1 · plotly 7.2.0 · matplotlib 3.11.2. Seed 7. BLAS/OpenMP threads = 1 per worker. LightGBM runs with `n_jobs=1, deterministic=True, force_row_wise=True`.

The backtests run as 218 independent (target, design, model) tasks in a process pool. Results come back in a fixed order. **Determinism check:** two complete runs produced a byte-identical `_bt_weekly.parquet` (SHA-256). That covers the weekly part, which is the one with LightGBM and the 4-week design. The no-calendar (A0) backtests are identical to A7's to the last digit (max relative difference 0.0). That shows the refactor did not change the models themselves.

| script | status | does |
|---|---|---|
| `common.py` | rewritten | series_v2 inputs, guards, splice, outliers, calendar features (6 ablation levels), metrics |
| `registry.py` | new | targets and model factories addressed by name (picklable tasks) |
| `engine.py` | rewritten | protocol, backtest/holdout, scoring; failures recorded, never swallowed |
| `sigtests.py` | new | corrected Diebold–Mariano, block bootstrap, season counts |
| `backtest_monthly.py`, `backtest_weekly.py` | rewritten (thin) | SARIMA order selection; task lists; writers |
| `final.py` | rewritten | ablation (vs A0 / A1 / previous level), best model, holdout + `holdout_tests.csv`, next-period forecast |
| `elasticity.py`, `peaks.py`, `changepoints.py` | rewritten | new effects, corrected HAC inference, `paired_impulse_12m` flag |
| `cashless.py`, `models.py`, `figures.py` | patched | HAC/t band · SNaive truncation + LightGBM determinism · 6-level ablation, figures 10–11 |
| `splice.py`, `compare_v1_v2.py` | new | AUDIT-B D2 splice tables and impact · v1-vs-v2 comparison tables |
| `run_all.py` | rewritten | one entry point, `--jobs`, `--skip-backtests` |
| `scripts/build_duckdb.py` (not mine) | patched | see §7 |

## 2. Defects found in A7 (fixed unless marked)
| # | severity | defect | evidence | fix → effect |
|---|---|---|---|---|
| F1 | **major** (inference) | **Diebold–Mariano test was mis-specified.** `final.dm_test` used a fixed h=3 truncated (rectangular) HAC on loss differentials ordered by (origin, lead). So "lags" were not time lags, and weekly leads up to 9 got 2 lags. The rectangular kernel is not guaranteed positive: negative variances fell back to the lag-0 variance, and near-zero ones gave spurious p≈0. In the dense weekly design the same target week is forecast twice (44 forecasts, 22 target weeks), and these were counted as independent. Wilcoxon was run on dependent pairs. | Re-tested A7's own forecasts (`compare_v1_v2/ablation_headline.csv`, column `v1_dm_p_corrected`). Monthly Ridge-dummy +Hijri, Ramadan/Eid (n=13): the variance collapsed to 1.2% of the lag-0 variance (γ0 + 2γ1 + 2γ2 ≈ 0), so published p=0.0000; corrected p=0.26. | `sigtests.py`: mean loss differential per target date, ordered in time. Newey–West (Bartlett) long-run variance with L = max(H−1, ⌊4(n/100)^{2/9}⌋), capped at n/3. HLN correction with h=L+1, t(n−1). Moving-block bootstrap CI (block L+1, B=2000) for the % MAE change. Seasons improved (clusters = target year). Wilcoxon kept but labelled indicative. Weekly Ramadan/Eid −67%: p<0.001 → **0.008** (22 weeks, CI 53–74%). Monthly Ramadan/Eid −32%: p=0.108 → **0.051** (CI 2–47%). |
| F2 | minor (leakage) | **Holdout parameters had seen the first embargo period.** Parameters were fitted on data to hold_start−1, while the first holdout origin is hold_start−2. A7 disclosed this (decision 12). | `engine.run_holdout` (v1) | Parameters are now frozen at the first holdout origin, with an assertion. The static path still starts from hold_start−1. |
| F3 | latent leak | **`SNaive.predict` read the full series**, so it would use post-origin values whenever lead > season length. Never triggered in A7's outputs (all leads ≤ m). It surfaced when I tried a longer static path. | `models.py` | Truncated at the origin. Backtests are unchanged (k ≤ m). |
| F4 | minor (calendar) | **`payday_shift` was not gated on the payday rule** (AUDIT-C D-C7). It was set in 6 Hijri-/Burj-era training months: 2016-02/05/08 and 2017-01/05/10. | `common.py` v1 l.189 | Gated to `payday_rule == 'gregorian_27th'`. Paydays are now chosen by `payday_rule`. On the corrected calendar this is equivalent to A7's `payday_regime` choice: the Burj-era dates for 2016-10..2017-12 come from FIX-C. |
| F5 | minor (inference) | **HAC inference without small-sample correction**, with z reference and fixed lags (elasticity: 3 monthly / 4 weekly; peaks and cashless the same pattern). | statsmodels defaults | NW-rule lags (4 monthly, 5 weekly), `use_correction=True`, `use_t=True`, t-quantile CIs/bands. Residual ACFs are small, so the lags are adequate. Monthly last-10 nights moves from q=0.028 to q=0.12 (with 453 BH tests instead of 323). |
| F6 | minor (robustness) | **Silent failure paths.** Per-fold exceptions were swallowed, NaN forecasts were dropped from scoring without trace, and weekly sector/city series were built under `try/except KeyError`. | v1 `engine.py`, `elasticity.py` | Failures go to a CSV and raise. NaN forecasts count as failures. Missing slugs raise. The v2 run had 0 failures in 15,850 scored forecasts. |
| F7 | minor (calendar) | **Post-Eid (Shawwal 5–14) and pre-Adha (DhH 1–8) were counted from Umm al-Qura `hijri_day`**, not from the announced 1 Shawwal / 1 DhH. These differ by one day in 2015, 2016 and 2018. | `cal_daily` | Counted from the announced dates. This changes 4 weekly values (2015–16) and nothing monthly. |
| F8 | **major** (inputs) | **Sector splice used the 17-month bridge** (2024-01..2025-05) at the 2024-01 seam (AUDIT-B D2). The W3/W1 ratio drifts (Furniture +0.056/yr on my seam-year fit; +0.108/yr in AUDIT-B's monthly series), so a window reaching mid-2025 misstates the 2024-01 level. | `sector_splice_v2.csv`, figure 10 | Seam-year ratio (§3). A7's pre-2024 levels were too high by 1.4% (Furniture), 0.6% (Health, Jewelry), 0.4% (Food, Transportation) and 0.3% (Construction), and too low by 1.1% (Recreation). |
| F9 | minor (inputs) | **Hotels Feb-2019 source spike untreated** (AUDIT-B D13): 1,144.9 SAR mn, YoY +122% in value against +33% in count, ticket SAR 1,247 against ~650. | raw grid | Masked like the COVID months (Kalman skip / row exclusion / excluded from the MASE scale); one-off dummy in the elasticity regressions. |
| F10 | robustness | **No guard against the portal pseudo-city "Total"** (AUDIT-B D4). A7 used it correctly on purpose, so there was no wrong number, but a naive sum over cities double-counts the nation (×2). | `portal_national` | `PORTAL_NATIONAL_NODE` with a city-node assertion. A new check asserts Total = Σ 61 cities (max rel. diff 3.2e-5). It found that Saihat labels Food as `beverage_food` (alias added; without it the check fails by 20–34 SAR mn). |

**Checked and found correct (no change):**
- No feature leakage: calendar features are deterministic; direct-model lags ≥ lead (and t−12 / t−52); scalers, the ridge GCV penalty, LightGBM and interval residuals are all fitted inside each window.
- Fold construction and the 1-period embargo.
- MASE scale (in-sample seasonal-naive MAE per window, COVID pairs excluded), pinball (MASE-scaled), 80% coverage.
- SARIMA order selection on the initial window only.
- Changepoint method (PELT tiers). Caveat: a differenced model turns a level shift into an impulse, now flagged as `paired_impulse_12m`.
- Cashless logic: e-commerce is a separate block in table 30c (I checked the raw header), and the units match.

**Reported, not changed (judgment):**
- (a) The weekly "per-day uplift" convention exp(7b)−1 (A7's) is exact only for an event that fills the whole week. For 1–2-day events and large effects it overstates. Apparel last-10 is +211% by the convention and +113% by the linear 7b. Furniture's observed National Day is +412% per day, which is about +26% on the week.
- (b) A Hotels May-2018 value (1,713.6 SAR mn, ticket SAR 2,009) in a Ramadan month is a second outlier candidate. I left it untreated.
- (c) The A5 official-window lengths and the announced Hijri dates are known only days or weeks ahead. That is a small look-ahead in A5 and a ≤1-day look-ahead in all Hijri terms, in both v1 and v2. A5 is never selected.
- (d) The cashless band is optimistic: it uses only slope uncertainty.

## 3. Input changes (task 2)
- **series_v2, canonical rows only.** Weekly stacks use `is_canonical` (latest scheme wins on the 6 overlap weeks). I cross-checked against a latest-scheme rule and asserted ≥345 contiguous Sunday weeks. The three newest weeks (2026-11-29, 12-06, 12-13) carry `may_be_revised` and are listed in `targets.csv`. National monthly, national weekly and the 10 city targets are identical to A7's (max diff 0).
- **Sector splice (D2) is now the seam-year ratio** = gmean_{2024}(W3 portal ÷ day-weighted weekly W1/W2) × gmean_{2023}(day-weighted weekly W1/W2 ÷ hist grid). Why this window:
  - The 2024-01 seam needs the ratio at the seam. The drift makes any window that reaches into 2025 wrong for 2024-01.
  - A full year on each side cancels the seasonal composition. 2024-Q1 and Jan–Feb are closer to the seam, but they are seasonally unbalanced (Ramadan 2024 began 11 March) and noisier.
  - The second factor (≈0.996–1.002) checks that the 2023 hist grid and the weekly W1/W2 agree.
  - SE 0.24–0.99%. A7's ratio lies outside ±2 SE for Furniture (+1.38% vs 2 SE = 1.26%) and, barely, Jewelry (+0.57% vs 0.55%) (figure 10).
  - Impact: pre-2024 levels −1.36% (Furniture) to +1.08% (Recreation).
  - Backtest MASE changes by ≤1.6% (A0/A4 SARIMAX, 2.4% for Apparel A4), except Restaurants, whose change is a definition fix (`splice_impact_backtest.csv`).
  - Monthly elasticities are unchanged to 4 decimals, because the 2024 step dummy absorbs any constant ratio (`splice_impact_elasticity.csv`).
- **Restaurants harmonised** to "Restaurants, Cafes & Bakeries" (W3 Restaurants & Cafes + Bakeries & Pastries = the W1 category). The seam-year ratio is 0.998; the monthly (W3 Restaurants + Bakeries) ÷ W1 ratios average 1.001 with sd 1.2%, against sd 2.5% for A7's restaurants-only bridge (0.862). Pre-2024 level is +15.8%; this is a definition change, not an error correction.
- **Cities**: ratio 1.0 validated. The seam factor is 0.998–0.999 and within 2 SE of 1 for every city with a weekly series; Jazan has none (`city_splice_check.csv`).
- **"Total" guard and Hotels Feb-2019 outlier**: see F9 and F10. The outlier list lives in `common.OUTLIERS` and is written to `targets.csv`.

## 4. Calendar features (task 3)
| level | monthly (share of days) | weekly (day counts) |
|---|---|---|
| A0 none | – | – |
| A1 +Gregorian | weekend share, days in month, Founding-Day month (A7's set) | Fourier K=4, **observed National Day / Founding Day days** |
| A2 +Hijri | Ramadan 1–19, last 10, Eid Fitr, post-Eid, pre-Adha, Eid Adha | same as day counts |
| A3 +payday | paydays by `payday_rule`, post-payday share, weekend-shift (27th rule only), back-to-school | payday week, week after, salary-window days, school days |
| **A4 +school** (new) | K-12 non-summer break share, summer break share | non-summer / summer break days |
| **A5 +official** (new, optional) | gov-only Eid days and bank Eid days beyond the generic window | same as day counts |

Categories are mutually exclusive. School-break days exclude Eid and observed ND/FD days. Bank-extra days exclude ND/FD.

**One reversal (decision D9).** I first put the observed ND/FD *share* into the monthly Gregorian group. A decomposition of the secondary-panel SARIMAX-A3 backtests showed it hurt:
- Series beating their no-calendar twin fell from 12 to 9 of 20.
- Restaurants went from MASE 0.43 to 0.62.
- Hotels went from 1.28 to 1.39.

The reason is that ND falls in every September, so the seasonal terms absorb it, and the coefficient rests on a handful of points. I reverted the monthly group to A7's Founding-Day dummy and re-ran everything. Observed ND/FD days stay in the weekly models (they move between weeks) and as a control in the monthly elasticity. **Disclosure:** I found this while explaining v1→v2 *holdout* differences, but I decided it on backtest evidence only. The pre-revert outputs are kept in scratch, and their headline numbers are in §6.

## 5. Decisions
1. Protocol unchanged: rolling origin, expanding window, quarterly origins, 1-period embargo, untouched holdout (12 months / 52 weeks), selection on the quarterly backtest with A7's 1% simplicity rule. The dense 4-week weekly design is used only for the Ramadan split and the ablation figure.
2. Secondary panel model set is {snaive, SARIMAX and Ridge at A0, A3, A4}. A3 is kept for a like-for-like comparison with A7.
3. The national ablation runs all 6 nested levels for SARIMAX, Ridge and LightGBM (monthly: mask and dummy COVID variants). Each level is tested against A0, A1 and the previous level.
4. Holdout: rolling with frozen parameters is primary. `holdout_tests.csv` tests the best model against snaive and against its A0 twin with the corrected DM and bootstrap.
5. Elasticity: the main specification keeps A7's contract (`elasticity.parquet`, 453 tests). The official Eid windows go into a separate specification and file (`elasticity_official_windows.parquet`) so the main table's columns and meaning stay stable.
6. Peaks: same rule as A7. New components: observed ND/FD, school break, summer break. New flags: `is_preliminary` and `calendar_projected` (school/official calendars after their published range).
7. Changepoints: method unchanged; `paired_impulse_12m` added.
8. Cashless: method unchanged; t-based band.
9. Monthly Gregorian group = A7's (see §4).

## 6. Old vs new (task 5). Files: `data/processed/forecast/compare_v1_v2/*.csv`, figure 11
**Holdout MASE of the best model** (rolling, frozen parameters):

| target | A7 v1 | A7v2 | snaive | note |
|---|---|---|---|---|
| national monthly | 0.359 (SARIMAX+Hijri, dummy) | **0.365** (SARIMAX+payday, mask) | 0.662 | A0 twin 0.320 is still best on the holdout |
| national weekly | 0.383 (Ridge A3) | **0.390** (Ridge A4) | 0.854 | Ridge A3 scores 0.376 on the v2 holdout |
| sector/city beating snaive | 13/20 | 12/20 | – | |

Selection changes:
- **Health** A3→A0 (0.654→1.058).
- **Construction** A3→snaive (0.501→0.724).
- **Apparel** A3→A4 (1.220→1.497).
- **Abha** snaive→A4 (0.408→0.478).
- **Restaurants** stays A3 (0.301→0.340, new definition).
- **Hotels** stays Ridge A0 (1.064→1.159, a scale effect, see point 4).
- Others within ±0.03.

Why:
1. I re-ran A3 with A7's calendar code *and* the pre-AUDIT-C calendar on the v2 series. That reproduces A7's A3 backtests almost exactly: cities identical, sectors within ±1.3%, except Hotels (+21%, scale effect) and Transportation (−4%). So the splice and the new series are not the cause.
2. Most of the difference comes from the **corrected calendar data** (FIX-C: Burj-era paydays 2016-10..2017-12, May-2020 and Jun-2023 paydays, back-to-school 2016). With A7's code on the corrected calendar, A3 backtest MASE rises for Health (0.465→0.546), Construction (0.553→0.579), Furniture (0.727→0.832) and Transportation (0.641→0.714). My code fixes (D-C7 gating, announced dates) then move these by ≤0.03 either way: final 0.533, 0.593, 0.819, 0.740. Health and Construction then lose to A0/snaive.
3. A7's A3 edge in those sectors partly rested on mis-dated 2016–17 payday regressors. The differences are within backtest noise (45 forecasts per series), so I did not override the rule.
4. Hotels' MASE rise is mostly a scale effect. Excluding the outlier pairs shrinks the seasonal-naive scale by 6%, while the best model's MAE *fell* from 140.8 to 137.7.

**Ablation headline** (corrected tests for both):
- Weekly Ridge, Ramadan/Eid weeks, +Hijri vs none: v1 −67.2% (published p<0.001; corrected p=0.008) → v2 −67.8%, CI 53–76%, p=0.009, 3/3 seasons.
- Weekly normal weeks, +payday: −30.8% → −29.9%, p<0.001.
- Monthly SARIMAX Ramadan/Eid months, +Hijri: −32.1% (published p=0.108; corrected 0.051) → identical in v2 (same features), CI 2–47%, 4/4 seasons.
- New step, +school holidays:
  - Weekly, dense design: −7.2% MAE vs A3, CI 0–15%, p=0.079.
  - Weekly, quarterly design: −3.5%, p=0.29.
  - Monthly: +19% worse, p=0.17.
  - Secondary panel: helps 7 of 20.
- +official Eid windows: no gain anywhere (weekly dense +5.9% worse, p=0.046).

*Pre-revert run, superseded:* monthly best was A2 (holdout 0.344), and 14 of 22 targets beat snaive.

**Top elasticities** (`elasticity_top.csv`), national weekly, per day:
- Last 10 nights +26.9% [16, 38] (v1 +32.7%). This is a **re-attribution**: 39 of the 50 last-10 days in 2020–26 are also K-12 break days (+4.2%/day), and the combined effect, about +32%, is unchanged.
- Salary week +23.1%, pre-Adha +22.8%, week after payday +11.5%: unchanged.
- New, non-summer school break +4.2% [1, 7]. Robust: every leave-one-year-out fit stays positive, +3.3% to +5.4%.
- New, summer break +8.2% [2, 14]. Robust: +6.6% to +10.1% leaving out any year; +5.9% to +6.4% with other spline flexibility.
- New, bank Eid days beyond the generic window −28% [−45, −6] and gov-only days −11% [−19, −2] (separate specification).
- Monthly last 10 nights +21% (q=0.12; v1 +24%, q=0.028).
- Sector/city spikes shrink by the same re-attribution: Apparel last-10 +242%→+211%, Makkah +112%→+94%, Hotels +53%→+15%.

**Peak weeks** (`peak_counts.csv`, `peak_changes.csv`): 306 peaks (v1 300) and 11 troughs (v1 19); 28 weeks changed.
1. Payday dates (FIX-C calendar): four Burj-era salary months (Nov-2016, Feb-, Mar- and May-2017) move one week earlier (11 week rows). The corrected May-2020 payday changes 2 more rows (2020-05-17 changes type; the 2020-05-31 trough goes).
2. The summer-break term (+8.2% for a full summer week): 4 new summer peaks (2015-06-14, 2016-06-05, 2018-06-10, 2019-05-05), and 6 summer post-Eid / Eid weeks (2016–19, 2021, 2022) no longer pass the trough rule.
3. The smaller last-10 coefficient: 3 weeks change type from `ramadan_last10` to `salary_week` (2017-06-18, 2022-04-24, 2025-03-23).
4. The smaller Eid al-Adha penalty (−25% vs −28%) and the school-break term: the 2015-09-20 trough goes, and 2025-06-01 becomes a pre-Adha peak.

**Changepoints:**
- Monthly (now on the A3 model):
  - Dec-2017 impulse +15.1% confirmed (VAT pre-buying).
  - Jan-2019 +10.1% now a candidate.
  - Feb-2020 volatility break −42% confirmed.
  - A7's Jan-2018 and Nov-2020 candidates drop out.
- Weekly: same confirmed impulses (2023-01-22, 2024-06-16, 2024-11-24), plus 2026-03-08, which moves from candidate to confirmed. Candidates: 2022-02-20 becomes 2022-03-27, 2026-02-22 is new, and 2026-01-11 drops out.

**Forecast:** next 6 months within −0.7%..+1.6% of A7's medians; weekly within ±3.6% (2027-01-10, K-12 mid-year break). **Cashless:** unchanged (2030 value share 64/69/73%).

## 7. Other changes outside `scripts/forecast`
- `scripts/build_duckdb.py` (AUDIT-C D-C8, partial). The old file is in `work-logs/A7v2-backup/build_duckdb.py.orig` (sha256 a9f3bd0f… → 0951bc1c…). Changes:
  - (1) Parquet files under directories starting with `_` are skipped. Without that, `forecast/_v1/*.parquet` would have been **silently UNION-ed** into the live views of the same name.
  - (2) Stem collisions between non-shard files now print `[error]`, are not created, and set exit code 1.
  - Tested on a scratch DB with the real data (36 views, 0 skipped, exit 0) and on a synthetic collision case.
  - The live `finpulse.duckdb` was **not** rebuilt. The new files (`elasticity_official_windows`, `holdout_tests`, splice tables) have no views until the orchestrator rebuilds it.
- `docs/SCHEMA.md` was not edited (not my file). New columns: `peak_weeks.is_preliminary`, `peak_weeks.calendar_projected`, `changepoints.paired_impulse_12m`, `ablation.csv` CI/season/prev-level columns, `holdout_scores.params_frozen_at`.

## 8. Assumptions and caveats
- Calendar tables (A3 + FIX-C) are treated as exact. School calendars after their published range, and 2027 official windows, are projections (flagged).
- The weekly payday, school-break and summer effects are assumed constant over 2020–26. Pre-2020 peak rows are extrapolations.
- The seam-year ratio assumes the W3/W1 ratio is constant within 2023–24. Furniture still drifts, so treat Furniture level comparisons across 2024-01 with care (AUDIT-B D2(c)).
- Small samples: 13 Ramadan/Eid months in the monthly backtest and 3 in the holdout. The monthly calendar gain is borderline (p=0.051) and the holdout does not confirm it.
- **Open for the orchestrator:**
  - Rebuild the DuckDB.
  - SCHEMA additions.
  - The Saihat `beverage_food` label inconsistency (A2's parser/source).
  - The Hotels May-2018 candidate.
  - The per-day uplift wording in any portfolio copy (use the linear reading for 1–2-day events).
