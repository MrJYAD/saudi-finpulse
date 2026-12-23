# C2: churn-alert marts (weekly anomaly flags for exit intent, complaints and involuntary failures), 2026-12-23

Agent: C2 (Claude, Opus). Rules followed:
- `.venv\Scripts\python.exe -I`, with `sys.stdout.reconfigure(encoding="utf-8")`;
- scratch work in `%TEMP%\claude\…\scratchpad\C2`;
- no external or non-Claude model;
- nothing published or uploaded;
- aggregates only: no review text, user or review id in any mart (privacy self-check in §5).

**Goal.** IBM-style churn "anomaly detection": flag the weeks in which an app's exit-intent, complaint or involuntary-failure rate jumps above its own normal level. Control false alarms across the many app-weeks, and attach release and calendar context. That context is co-occurrence, not cause.

**Parallel-safety.** I created only these files:
- `scripts/build_marts_churn_alerts.py`;
- `data/processed/marts/mart_churn_alert_weekly.parquet`, `mart_churn_alert_events.parquet` and `mart_churn_alert_validation.parquet`;
- this log.

No existing file was edited:
- The script creates no DuckDB view, and it does not touch `finpulse.duckdb` or `docs/SCHEMA.md`.
- `build_duckdb.py` will register the three files as views on its next run (view name = file stem).
- A ready-to-paste SCHEMA entry is in §9.
- I listed `data/processed/marts/` before and after the production run. The only difference is the three new files.

**Inputs (read-only).**
- The A6 corpus predictions (142,603 rows), joined to `reviews.parquet` on `review_uid`.
- `apps.csv`, `app_coverage.csv` and `releases.parquet`.
- A8a's `mart_bridge_calendar_weeks`.
- A8b's `mart_review_ragequit_weekly` and `mart_review_post_update_events`, used for cross-checks only.
- `common_window.py`. COMMON_WINDOW (Play, Arabic, usable) holds 62,559 reviews. Of these, 62,242 fall in the 91 full Sun–Sat weeks (starts 2025-03-02..2026-11-22). These are the same week key and the same rows as A8b.

## 1. Reproduce
```
.venv\Scripts\python.exe -I scripts\build_marts_churn_alerts.py              # writes the 3 marts (~60 s)
.venv\Scripts\python.exe -I scripts\build_marts_churn_alerts.py --out DIR    # dry run elsewhere
```
- **Environment:** Python 3.11.9, pandas 3.1.2, numpy 2.4.6, pyarrow 26.0.1, scipy 1.17.1, BLAS threads = 1.
- **Build metadata:** the full CONFIG, the input SHA-256s and the package versions are stored in each file's Parquet metadata (key `c2_build`). The allowed file list had no room for a manifest file.
- **Determinism:** two scratch runs and the production run gave byte-identical files (SHA-256 in §2), and the two scratch logs were identical.
  - Placebo shuffles use `numpy.random.default_rng([20261223, shuffle, app])`.
  - Rows are sorted, and no output carries a timestamp.

## 2. Marts
| mart | rows × cols | grain | SHA-256 (first 16) |
|---|---|---|---|
| `mart_churn_alert_weekly` | 4,914 × 66 | 18 apps × 3 metrics × 91 Sun–Sat weeks. **Chart this one**: observed rate, baseline, bands, p / q, flags, placebo share, context | f153a9e3968121da |
| `mart_churn_alert_events` | 95 × 74 | one row per raw alert (21 of them pass FDR), with effect ranks and the context in words | 3884da821cdead7e |
| `mart_churn_alert_validation` | 402 × 12 | section × metric × config × statistic: alert rates, placebo, p-chart comparison, sensitivity, co-occurrence, cross-checks | 347fb888f4c340f6 |

Meta columns:
- Every row of the weekly and events marts carries `aggregation`, `definition`, `caveat`, `config_id` and `review_window`.
- Validation rows carry `definition`, `caveat` and `config_id`.
- Every number sits next to its n.

## 3. Method in plain words (every threshold is in CONFIG at the top of the script)

**Metrics.** These follow the A8b CONFIG measures and the AUDIT-F §5 rules.
- `quit`: exit intent as the rage-quit index, the share of reviews with P(active_quit) > 0.75.
  - This is the brief's "exit-intent rate". It equals A8b's `quit_rate`, not A8b's broader `exit_intent_rate` (quit or considering), which appears here as a sensitivity row.
  - My weekly n and quit counts equal `mart_review_ragequit_weekly` in all 1,638 app-weeks.
- `complaint`: the mean calibrated P(friction ≠ no_problem). This is A8b's rule.
- `involuntary_failure`: the mean calibrated P(transfer / payment / card failure + login / OTP / Nafath lock + crash / slowness / bug). All three classes are common, so AUDIT-F allows the mean probability.

**Baseline.**
- For each app and week, the baseline is the 12 weeks before it, skipping the week just before it (a gap of 1). It uses past weeks only.
- A baseline week counts only if the app is covered and the week has at least 1 review.
- A baseline needs ≥ 8 such weeks and ≥ 100 reviews.
- The first week that can be tested is 2025-05-04.

**Test: a predictive beta-binomial ("if nothing changed, how likely is a count this high?").**
- The week's true rate is drawn from a beta distribution:
  - Its mean is the baseline's pooled rate, with a Jeffreys half count: (sum + 0.5) / (n + 1).
  - Its variance has two parts. The first is how much the baseline weeks varied beyond sampling noise (one-way ANOVA moment estimator; 0 when they vary no more than chance). The second is the uncertainty of the baseline rate itself.
- The week's reviews are then binomial around that rate. As a result, a small week gets wide limits from its own sampling noise, while a large week gets limits set by the app's normal week-to-week swing.
- The p-value is one-sided: p = P(count ≥ observed).
  - It is exact for the 0/1 quit count.
  - For complaint and involuntary failure, the weekly "count" is a sum of probabilities. Such a soft count has no exact tail, so p is interpolated linearly between the two neighbouring whole counts.
  - The argmax versions of both metrics (whole counts, exact test) reproduce 10 of 10 and 9 of 10 of their FDR alerts (§4.6), so the interpolation does not drive the results.
- Guards:
  - a week needs n ≥ 20 to be tested (SCHEMA rule 1);
  - an alert needs ≥ 3 events (soft counts for the two probability metrics).
- Flags:
  - raw = p < 0.05;
  - FDR = Benjamini-Hochberg q < 0.05 within each metric, over all tested app-weeks. This is the A8b convention. `q_value_all_metrics` pools the three metrics.
- Chart bands:
  - `band_lo` and `band_hi` are the central 90% of rates expected at that week's n.
  - An observed rate is above `band_hi` exactly when p < 0.05. Checked: 0 disagreements in 2,052 tested cells.
  - `band_hi_fdr` is the rate needed to pass the metric's BH cut. Checked: 0 disagreements with q < 0.05.
- Effect sizes:
  - `excess_pts` = 100 × (observed − baseline), with a MOVER CI;
  - `rate_ratio` = observed / baseline;
  - `effect_h` = Cohen's h, the arcsine difference. It puts jumps at low base rates (quit is about 1%) and high base rates (complaint is about 50%) on one scale.
  - `volume_ratio_vs_baseline` = the week's n divided by the baseline's mean weekly n.

**Placebo.**
- Weeks are shuffled within each app. Only covered weeks are shuffled, and one shuffle is applied to all metrics.
- There are 200 seeded shuffles. Each re-runs the whole pipeline: baseline, test and BH.
- `placebo_fdr_share` / `placebo_raw_share` = how often a week is flagged again when it is moved to a random slot in its app's history.

**Context.**
- Releases are A8b version events: the first Play review with a new version string that has ≥ 5 reviews and is neither stale nor left-censored; when several versions appear on the same day, the highest is kept.
  - I rebuilt them from the reviews: 1,479 events, with 0 mismatches against `releases.parquet`.
  - All 1,447 events of `mart_review_post_update_events` are found, with the same `version_level`.
- A week "has a release" when a release's 14-day post window (the event day + 13 days, the A8b post-update window) overlaps it.
- Calendar flags come from `mart_bridge_calendar_weeks`, on the same week key: salary week, week after payday, Ramadan and Eid. `has_calendar_event` is any of these four. POS peak is a separate column.

## 4. Findings (COMMON_WINDOW, Google Play, Arabic usable reviews; 95% CIs)

### 4.1 Alert rates
- **Tested:** 684 app-weeks per metric (2,052 cells), in 15 of the 18 apps.
  - Sab, saib and tiqmo never have a week with n ≥ 20.
  - Bsf (1 week), anb (3), aljazira (4) and vision_bank (4) are almost never tested.
  - Untested app-weeks per metric:
    - 291 with n < 20;
    - 441 whose baseline has fewer than 100 reviews;
    - 188 with fewer than 8 baseline weeks, including the 9-week build-up;
    - 34 before vision_bank's coverage starts.
- **Raw alerts (p < 0.05 and ≥ 3 events): 95 of 2,052 tested cells = 4.6% [3.8%, 5.6%].** They fall in 69 distinct app-weeks.
  - exit intent (quit): 15 of 684 = 2.2% [1.3%, 3.6%];
  - complaint: 47 = 6.9% [5.2%, 9.0%];
  - involuntary failure: 33 = 4.8% [3.5%, 6.7%].
- **21 alerts survive FDR (BH q < 0.05):** quit 1, complaint 10, involuntary failure 10.
  - They fall in 14 app-weeks at 6 apps. Alerts per app: tabby 7, Al Rajhi 5, Alinma 4, barq 2, Tamara 2, stc bank 1; app-weeks per app: tabby 4, Al Rajhi 3, Alinma 2, barq 2, Tamara 2, stc bank 1 (I1 correction: the list gave alerts, not app-weeks).
  - BH over all three metrics together keeps 20 (quit 2, complaint 8, involuntary failure 10).
- **Raw alerts are about what chance alone gives, so treat them as a watch list only.** Shuffled data give 11.8 / 36.7 / 37.4 raw alerts per shuffle, against 15 / 47 / 33 in the real data. The FDR alerts are the signal.

### 4.2 Placebo: weeks shuffled within each app (200 shuffles)
| | quit | complaint | involuntary failure |
|---|---|---|---|
| tested weeks with p < 0.05: real (n = 684) | 3.2% | 6.9% | 4.8% |
| same, placebo, nominal 5% (2.5–97.5% of shuffles) | 2.7% [1.9, 3.4] | 5.3% [4.2, 6.5] | 5.4% [4.2, 6.7] |
| p < 0.01: real / placebo (nominal 1%) | 1.0% / 0.7% | 3.5% / 2.0% | 3.1% / 1.9% |
| p < 0.001: real / placebo (nominal 0.1%) | 0.29% / 0.14% | 1.6% / 0.80% | 1.6% / 0.55% |
| FDR alerts: real / mean per shuffle [2.5–97.5%] | 1 / 0.18 [0, 1] | 10 / 3.8 [1, 8] | 10 / 2.3 [0, 6] |
| shuffles with ≥ 1 FDR alert | 16% | 98% | 95% |

What this means:
- **The raw alert rate falls to the nominal level.** With the time order destroyed, about 5% of weeks have p < 0.05. For quit the share is 2.7%, because small whole counts make the exact test conservative. The per-week false-alarm rate is therefore what it claims to be.
- **The FDR survivors fall, but not to zero:** from 21 to about 6.3 per shuffle.
  - They come from a few weeks. The 5 most-flagged weeks give 46% (complaint) and 59% (involuntary failure) of all placebo FDR hits.
  - One long episode gives 49% of the complaint hits (369 of 751) and 65% of the involuntary-failure hits (302 of 464): tabby, mid-July to late August 2026, when complaint stayed at 43–82% for about 6 weeks. Most of the rest come from single weeks at snb, alinma, stc bank and Tamara.
  - 33 of the 35 quit hits come from barq's late-August to mid-September 2025 weeks.
  - Such weeks are extreme for their app wherever they are placed.
  - In the real time order, only the first weeks of the tabby episode alert: 07-19 (raw) and 07-26 (FDR). Once the episode enters the baseline, the between-week sd rises from 9.5 to 21 pts, and the later weeks fall inside the band.
- **For long episodes, the beta's tail is too thin.** Under shuffling, p < 0.001 occurs 5–8 times more often than nominal for complaint and involuntary failure. Read the q-values as screening scores, not as exact error rates.
- **`placebo_fdr_share` separates the two kinds of alert.**
  - 17 of the 21 FDR alerts are flagged in fewer than 10% of shuffles. They stand out only against the weeks just before them. This is a timing anomaly, the thing the alert is meant to catch.
  - The other 4 are extreme for the app at any time: tabby 2026-07-26 (complaint 33%, involuntary failure 29%), stc bank 2026-04-26 complaint (15%), and tabby 2026-02-15 involuntary failure (11%).
- **A plain binomial p-chart fails this placebo badly**, so the week-to-week overdispersion is real and the beta-binomial is needed.
  - Without the between-week variance, 21% (complaint) and 18% (involuntary failure) of shuffled weeks have p < 0.05. That is about 4 times the nominal level.
  - The p-chart gives 91 and 76 FDR alerts per shuffle.
  - On the real data it would flag 60 and 55 FDR alerts.

### 4.3 Top 10 FDR alerts by effect size (Cohen's h; `rank_effect_fdr` in the events mart)
CI methods:
- observed rate: Wilson for quit, and a t interval clipped to [0, 1] for the other two;
- baseline: a beta with the baseline's sampling variance;
- excess: MOVER.

| # | metric | app | week | n | observed | baseline | excess, pts | q | placebo share | co-occurs with |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | complaint | Alinma | 2026-04-26 | 24 | 91.9% [81.0, 100] | 41.3% [34.5, 48.3] | +50.6 [37.6, 61.2] | 0.005 | 0.02 | salary week; patch 1.10.5 seen that day; snb and stc bank also flagged |
| 2 | complaint | Tamara | 2026-02-15 | 37 | 72.4% [57.8, 87.0] | 19.7% [15.7, 24.0] | +52.7 [37.5, 67.8] | 0.0005 | 0.06 | Ramadan week; 4 releases (6.0.5–6.3.0) in 3 weeks; tabby also flagged |
| 3 | involuntary failure | tabby | 2026-07-26 | 286 | 56.7% [51.4, 62.1] | 10.4% [6.8, 14.7] | +46.3 [39.5, 52.7] | 0.0002 | 0.29 | salary week; releases 4.85.1 and 4.85.2; 3.7× normal volume |
| 4 | involuntary failure | Alinma | 2026-04-26 | 24 | 81.4% [67.4, 95.3] | 32.1% [25.8, 38.7] | +49.3 [33.9, 64.6] | 0.012 | 0.03 | salary week; barq, snb and stc bank also flagged |
| 5 | complaint | Tamara | 2026-02-22 | 33 | 67.7% [52.4, 83.0] | 20.4% [15.2, 26.1] | +47.3 [31.0, 63.4] | 0.029 | 0.02 | salary week and Ramadan week |
| 6 | involuntary failure | Al Rajhi | 2025-11-23 | 643 | 79.9% [77.3, 82.4] | 36.4% [28.6, 44.5] | +43.5 [35.0, 51.7] | 0.018 | 0.01 | salary week; minor 7.4.0 two days earlier; 3.3× normal volume; Alinma also flagged |
| 7 | complaint | tabby | 2026-07-26 | 286 | 67.1% [61.9, 72.3] | 26.0% [19.6, 33.0] | +41.1 [32.3, 49.4] | 0.047 | 0.33 | as #3 |
| 8 | complaint | stc bank | 2026-04-26 | 33 | 78.0% [64.2, 91.7] | 42.3% [38.0, 46.7] | +35.7 [21.3, 50.1] | 0.025 | 0.15 | salary week; no release; Alinma and snb also flagged |
| 9 | involuntary failure | tabby | 2026-02-15 | 135 | 33.9% [26.2, 41.6] | 6.2% [4.8, 7.7] | +27.7 [19.9, 35.6] | < 0.0001 | 0.11 | Ramadan week; 3 releases; Tamara also flagged |
| 10 | involuntary failure | tabby | 2026-07-19 | 121 | 37.6% [29.3, 45.9] | 9.5% [6.4, 13.2] | +28.1 [19.0, 36.9] | 0.026 | 0.09 | releases 4.83.2 and 4.84.0; urpay also flagged |

### 4.4 What the alerts describe (episodes and shared weeks)
- **tabby (7 FDR alerts).** Two episodes:
  - 2026-02-08 and 02-15: complaint 38–43% against about 20%, and involuntary failure 30–34% against about 6%;
  - the onset of the July 2026 episode (07-19 and 07-26). §4.2 describes how this episode ran on.
- **Al Rajhi (5).**
  - 2025-11-23: 643 reviews, 3.3 times a normal week, with involuntary failure at 80% against 36%.
  - 2026-11-15 and 11-22: complaint 71–78% against 52%, and involuntary failure 59–67% against 37%. These weeks came after 12 calm weeks (between-week sd 0–1.6 pts).
  - The 5 Al Rajhi alerts are flagged in 0–1.1% of shuffles. Al Rajhi has had such levels before: January–March 2026 sat near 80%. What is new is the jump against the 12 weeks just before.
- **Alinma (4):** 2025-11-23 (the same week as Al Rajhi's spike) and 2026-04-26.
- **The week of 2026-04-26** is a salary week (payday Monday 27 April).
  - Complaint raw alerts at Alinma, snb and stc bank.
  - Involuntary-failure raw alerts at Alinma, barq, snb and stc bank.
  - 3 of these pass FDR.
  - Four banks in one week hints at a shared cause, such as a national service outage. Nothing here proves it.
- **Exit intent.** The only FDR alert is barq 2025-08-31:
  - 18 of 398 reviews: 4.5% [2.9%, 7.0%] against a 1.0% baseline, +3.5 pts [1.8, 6.1], q = 0.014;
  - 3.9 times barq's normal volume, in the week after payday.
  - It falls in barq's August–September 2025 episode. AUDIT-F read reviews from that period and traced barq's spike in FX-transfer needs to the closure of the Yemen transfer corridor.
  - In the week of 2026-05-03 (the week after payday), barq, stc bank and urpay each have a raw exit-intent alert. Each rests on 4 reviews, and none passes FDR.
- **Tamara (2):** complaint at 68–72% against 20% on 2026-02-15 and 02-22.
  - Caution: Tamara's usable Arabic Play reviews in the window fell from 457 in January 2026 to 161 in February. They stayed at 61–113 a month afterwards, while its complaint rate rose (`volume_ratio_vs_baseline` 0.33–0.36).
  - Who reviews Tamara changed, for an unknown reason, so these alerts may not reflect service quality.

### 4.5 Co-occurrence with releases and the calendar (not cause)
- **Background rates.**
  - 87% of tested app-weeks have a release in the 14-day window (Al Rajhi 99%, tabby 100%).
  - 51% of tested app-weeks are a salary week, the week after payday, a Ramadan week or an Eid week.
  - So "co-occurs with a release" means almost nothing on its own.
- **Raw alerts (69 app-weeks) vs the other 615 tested weeks.** There is no enrichment (Mantel-Haenszel odds ratios by app):
  - release: 84% vs 87%, OR 0.66 [0.32, 1.36] (I1 correction: the lower bound is 0.3248);
  - any calendar event: 54% vs 51%, OR 1.12 [0.68, 1.84];
  - salary week: 26% vs 24%, OR 1.16 [0.66, 2.04].
- **FDR alerts (14 app-weeks):**
  - salary week: 7 of 14 = 50% vs 24%, OR 3.5 [1.2, 10.2], CMH p = 0.014;
  - Ramadan: 3 of 14 = 21% vs 5%, OR 4.5 [1.2, 16.7], p = 0.016;
  - release: 13 of 14 vs 87%, OR 1.1 [0.1, 9.0].
- **Involuntary-failure raw alerts:** salary week 14 of 33 = 42% vs 23%, OR 2.5 [1.2, 5.1], p = 0.010.
- **None of the 35 context comparisons survives BH** (smallest q = 0.19), and weeks inside one episode are not independent.
  - The salary-week pattern echoes A8b's bridge result (payday effects on transfer failure, carried by one or two apps).
  - It is worth a look, but it is not a finding.

### 4.6 Sensitivity
**Baseline window.** Each cell gives the FDR alerts, with the number that are also primary FDR alerts in brackets. Placebo means use 50 shuffles, except the primary row, which uses 200.

| window | quit | complaint | involuntary failure | placebo FDR per shuffle (complaint, involuntary) |
|---|---|---|---|---|
| 8 weeks, gap 1 | 0 | 16 (8) | 15 (10) | 6.6, 5.0 |
| 12 weeks, gap 0 | 0 | 4 (4) | 5 (5) | 4.3, 2.9 |
| **12 weeks, gap 1 (primary)** | 1 | 10 | 10 | 3.8, 2.3 |
| 12 weeks, gap 2 | 3 (1) | 10 (9) | 13 (9) | 4.5, 2.5 |
| 16 weeks, gap 1 | 2 (1) | 11 (10) | 7 (7) | 2.9, 1.4 |
| 26 weeks, gap 1 | 0 | 9 (7) | 4 (2) | 1.3, 0.6 |

- **The gap matters.** Without it, the second week of a two-week episode is compared with a baseline that already holds the first week, and the FDR alerts drop to 4 and 5.
- **Longer baselines cut the placebo survivors** (26 weeks: 1.3 and 0.6 per shuffle), but they test 63 fewer weeks per metric and react more slowly.
- **The brief's 12 weeks plus a 1-week gap is a middle point.** Most primary FDR alerts recur with 12 weeks / gap 2 and with 16 weeks / gap 1.

**Metric rule.**
- Complaint as argmax (whole counts, exact test): 11 FDR alerts, including all 10 primary ones; 45 of the 47 raw alerts are shared.
- Involuntary failure as argmax: 12 FDR alerts, including 9 of the 10 primary ones; 32 of the 33 raw alerts are shared.
- A8b's broader exit intent (P(quit) + P(considering) > 0.75): 2 FDR alerts, one of them barq 2025-08-31; 14 of the 15 raw alerts are shared.

## 5. Checks (all asserted by the build unless marked)
| check | result |
|---|---|
| corpus and window | 142,603 predictions; COMMON_WINDOW 62,559 reviews (= A8b); 62,242 in the 91 full weeks; in the two heads used (friction, churn_intent), probabilities sum to 1 and the label = argmax |
| weekly n and quit counts vs `mart_review_ragequit_weekly` | 0 mismatches in 1,638 app-weeks |
| own beta-binomial tail vs `scipy.stats.betabinom.sf`, on every tested cell of the 3 metrics | max abs diff 3.3e-12; the pmf sums to 1 within 1.6e-11 |
| two scoring passes (p only; p + bands) | identical p-values and p-chart p-values |
| bands vs the test | observed > `band_hi` ⟺ p < 0.05: 0 disagreements in 2,052 tested cells; observed > `band_hi_fdr` ⟺ q < 0.05: 0 |
| Mantel-Haenszel code vs statsmodels `StratifiedTable` (scratch, not asserted) | identical OR, CI and CMH p to 5 decimals |
| release events vs `releases.parquet` and the A8b post-update events | 0 mismatches (1,801 versions); all 1,447 A8b events found, with the same level |
| calendar join | 91 of 91 weeks, all `in_review_common_window` |
| predictive beta at its concentration floor (recorded, not an error) | 3 app-weeks: albilad 2026-10-25 and 11-01 (complaint), and vision_bank 2026-10-04 (quit, untested because n = 10). In both apps the review volume jumped: albilad went from about 10 to 100–200 reviews a week from 2026-10-11, with complaint falling from about 85% to 12–20%. Their baselines therefore mix two populations. The floor keeps the band as wide as a beta allows, so these weeks cannot alert |
| bookkeeping | 4,914 rows = 18 × 3 × 91, with unique keys; events = raw alerts; FDR ⊆ raw ⊆ tested; every tested week has n ≥ 20 |
| privacy: every string cell of the 3 marts (1,986 distinct; I1 correction: the build check reports 1,986) | no forbidden column; no long hex run; 0 review texts share a 6-word run with a mart |
| reproducibility | 2 scratch runs and the production run byte-identical |

## 6. Limitations
1. **The labels are model predictions** (A6 MARBERTv2), and the human VERIFY round is pending. Quit is an index: its recall is about 0.66.
2. **The beta's tail is too thin for long episodes (§4.2).**
   - q-values are optimistic in the extreme tail.
   - Read each FDR alert together with `placebo_fdr_share`.
   - A heavier-tailed model, or a 16–26-week baseline, would trade timeliness for fewer such hits.
3. **Raw alerts are close to what chance gives (§4.1).** Show them as a watch list only.
4. **Weeks inside an episode are not independent.**
   - With a 1-week gap, the first two weeks of an episode are tested cleanly. A third week is compared with a baseline that holds the first, so long episodes alert only at their start.
   - The test is one-sided, so improvements are never flagged.
5. **Coverage.**
   - 15 apps are tested at least once.
   - Sab, saib and tiqmo are never tested. Bsf, anb, aljazira and vision_bank are tested in only 1–4 weeks.
   - Nothing is tested before 2025-05-04.
6. **Who reviews can change.** Tamara from February 2026, albilad from October 2026 and vision_bank from late August 2026 show such shifts. A jump in `volume_ratio_vs_baseline` can be a population change rather than a service change.
7. **Context flags rarely tell weeks apart.**
   - 87% of tested weeks have a release in the window, and 51% have a payday, Ramadan or Eid flag.
   - Release dates are the first review that carries the version, so they are a lower bound on adoption.
8. **The soft-count tail is an interpolation**, because a sum of probabilities has no exact tail. The argmax check (§4.6) shows that it does not drive the alerts.
9. **Not yet registered.** The marts are not DuckDB views yet, and SCHEMA.md is not updated (parallel-safety). Running `build_duckdb.py` adds the views, and the §9 text can be pasted into SCHEMA.md.

## 7. Files
- `scripts/build_marts_churn_alerts.py`: the build. CONFIG sits at the top.
- `data/processed/marts/mart_churn_alert_weekly.parquet`, `mart_churn_alert_events.parquet` and `mart_churn_alert_validation.parquet`.
- `work-logs/C2-churn-alerts.md`: this log.

## 8. Input SHA-256 (first 16; full values are in each file's `c2_build` metadata)
| input | SHA-256 |
|---|---|
| `models/a6/20261223-071506/out/predictions/a6_corpus_predictions.parquet` | 0a39baf7ead49423 |
| `data/processed/reviews/reviews.parquet` | 19888e616e284b05 |
| `data/processed/reviews/apps.csv` | 9df594ed44741f44 |
| `data/processed/reviews/app_coverage.csv` | 77cf7bf7b910f224 |
| `data/processed/reviews/releases.parquet` | dae857f66e31595a |
| `data/processed/marts/mart_bridge_calendar_weeks.parquet` | 3173cfeafde451b0 |
| `data/processed/marts/mart_review_ragequit_weekly.parquet` (cross-check) | 193484cc55f808ea |
| `data/processed/marts/mart_review_post_update_events.parquet` (cross-check) | ef4c5c8927e43548 |
| `scripts/common_window.py` | 295c3c8b4eb8932e |
| `scripts/ar_text.py` (privacy check) | fb9ffb98ce34f0fa |

If an input changes, the output bytes change too, because these hashes sit in the metadata.

Provenance note:
- Another agent rewrote the A8b marts (`mart_review_*`, `_manifest_a8b.json`) and `finpulse.duckdb` at 18:32 on 2026-12-23. This was before all of my build runs (scratch runs and production run at about 18:56–19:03).
- After my production run, the files on disk still had exactly the hashes above.
- The rage-quit cross-check passed against the rewritten mart: the same n and quit counts in all 1,638 app-weeks.
- If the A8b marts are rebuilt again, re-run this script so that the metadata hashes stay current.

## 9. Suggested SCHEMA.md entry (for the SCHEMA owner to paste)
```
## Churn-alert marts (owner: C2) — `data/processed/marts/`
Built by `scripts/build_marts_churn_alerts.py` (`.venv\Scripts\python.exe -I scripts\build_marts_churn_alerts.py`;
`--out DIR` writes elsewhere; the script creates no views: `build_duckdb.py` registers them by file stem). Deterministic:
2 scratch runs + the production run byte-identical (2026-12-23). CONFIG, input SHA-256s and versions are in each file's
Parquet metadata (key `c2_build`). Inputs: the A6 corpus predictions + reviews (COMMON_WINDOW, A8b week key and rules),
releases.parquet (A8b version-event logic), mart_bridge_calendar_weeks; A8b rage-quit and post-update marts as cross-checks.

| view | rows | grain | main columns | notes |
|---|---|---|---|---|
| `mart_churn_alert_weekly` | 4,914 | app × metric × Sun–Sat week | n_reviews, observed_count/_rate (+CI), has_baseline, is_tested, not_tested_reason, baseline_first/last_week, baseline_weeks, baseline_n_reviews, baseline_rate (+CI), between_week_sd, volume_ratio_vs_baseline, expected_count, excess_count, band_lo, band_hi, band_hi_fdr, excess_pts (+CI), rate_ratio, effect_h, p_value, p_value_binomial, q_value, q_value_all_metrics, is_alert_raw, is_alert_fdr, is_alert_fdr_all_metrics, placebo_n_tested, placebo_raw_share, placebo_fdr_share, calendar flags (bridge_event, event_window_id, payday_date, is_salary_week, is_post_salary_week, is_ramadan_week, is_eid_week, is_pos_peak_week, has_calendar_event), release context (n_releases_in_window, has_release_in_window, release_dates/_versions/_levels, days_from_latest_release_to_week_end) | metrics: quit (P(active_quit) > 0.75 = A8b quit_rate), complaint and involuntary_failure (mean calibrated probability). Baseline = 12 weeks ending 2 weeks back (gap 1), >= 8 weeks and >= 100 reviews. Test = one-sided predictive beta-binomial (between-week variance + baseline error); tested when n >= 20; alert needs >= 3 events; raw p < 0.05, FDR = BH q < 0.05 within metric. Above band_hi <=> p < 0.05. Chart this one |
| `mart_churn_alert_events` | 95 | one row per raw alert | alert_level (fdr 21 / raw_only 74), rank_effect_fdr, rank_effect_all, coincides_with (words), coincides_release, coincides_calendar, n_other_apps_alert_same_week, other_apps_alert_same_week + all weekly columns | co-occurrence, not cause |
| `mart_churn_alert_validation` | 402 | section × metric × config × statistic | value, ci_lo, ci_hi, n, n_unit, definition | sections: alerts, placebo, placebo_binomial_pchart, binomial_pchart_real, sensitivity_window, sensitivity_metric, context (MH OR by app, CMH p, BH q), crosscheck |

**Reading rules.** (1) Show FDR alerts; raw alerts are about the chance rate (a watch list). (2) Show each alert with its n,
observed and baseline rates and CIs; grey weeks with is_tested = false. (3) placebo_fdr_share: low = a jump against the
weeks just before; high = extreme for the app at any time. (4) Release and calendar flags are co-occurrence: 87% of tested
weeks have a release in the window and 51% a payday / Ramadan / Eid flag; no context comparison survives BH.
(5) Tamara's 2026 alerts follow a fall in its review volume (who reviews changed).
```

## I1 audit note (2026-12-23)

I1 recomputed the series, baselines, p-values, flags and placebo with independent code and found no look-ahead in
the baselines: PASS WITH FIXES. One fix: the model caveat in all three marts quoted the pre-VERIFY scores; it now
quotes the human-verified ones, checked against `reports/human-verification.json` at build time (new hashes in
`work-logs/I1-audit.md`, section 5). Three slips in this log were corrected in place (lines 121, 200 and 246).
