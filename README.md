# Saudi FinPulse · النبض المالي السعودي

Why customers leave Saudi banking apps, and how the Hijri calendar moves card spending. A data-analysis portfolio project by Jyad, built on public data and published as aggregates only.

- **App:** Streamlit on a Hugging Face Docker Space, `IJyad/saudi-finpulse` (private until release).
- **Aggregate tables:** Hugging Face dataset `IJyad/saudi-finpulse-stats` (private until release). Its card is in `docs/DATASET-CARD.md`.
- **Status on 2026-12-23:** every stage passed an independent audit with fixes. Jyad checked 200 held-out review labels by hand, with the AI answers pre-filled, and the app shows those scores next to the Claude-labelled ones.

## What it is

FinPulse joins two public Saudi sources through one calendar table.

- **App reviews.** Arabic reviews of 18 banking, wallet and buy-now-pay-later (BNPL) apps from Google Play and the App Store. The scraper collected 302,426 reviews; cross-app comparisons use the 62,559 Google Play Arabic reviews posted between 2025-03-01 and 2026-11-30.
- **Card spending.** SAMA point-of-sale (POS) statistics: weekly national, sector and city values, and monthly national values from 2016-01 to 2026-11 (131 months).

The calendar table carries Hijri dates, Ramadan and Eid windows, the government payday and school terms. A fine-tuned Arabic classifier labels every review, a forecasting module measures what the calendar does to spending, and a four-tab Streamlit app shows the results. The app reads small Parquet aggregates. Review text, review IDs, user names and law text stay on the local machine.

## The four tabs

| Tab | What you can check |
|---|---|
| **Churn radar** | An app scorecard against the market, a rage-quit index by app and week with 95% CIs, the friction mix, a "compared with or moving to" Sankey built from verified reviews, unmet needs per app, escalation flags built from verified complaints, complaint shifts after app updates, and a "Why they leave" section: exit drivers, a fix-first list per app and weekly early-warning alerts. |
| **POS engine** | Forecast fan charts, a backtest scorecard against seasonal naive, Ramadan/Eid error tables, the calendar ablation, city and sector calendar effects, and Vision 2030 cashless scenarios. |
| **Peak-load bridge** | Payment-failure complaints in payday, POS-peak and Ramadan weeks, with a leave-one-app-out check. |
| **Methodology and laws** | The pipeline, the label rubric, model quality and calibration, the human-check results, changepoint-to-law co-occurrence with official citations, and the limits. |

Every chart shows its n and opens a SQL / CSV drawer with the query, the DuckDB view behind it and download buttons.

## Findings

Eight results, each with its sample size and 95% confidence interval. Every number in this file comes from an audit log or from `reports/human-verification.md`, and `work-logs/A12-numbers.csv` maps each one to its source line.

1. **Hijri calendar terms cut weekly forecast error in Ramadan and Eid weeks by 68%** (95% CI 53–76%, p = 0.009; 22 distinct weeks over 3 seasons in the 2023–25 rolling-origin backtest). The 2026 holdout points the same way: on its 7 Ramadan/Eid weeks, MASE fell from 1.23 without calendar terms to 0.68 with them.

2. **The monthly calendar gain did not survive the holdout.** In the backtest, Hijri terms cut Ramadan/Eid-month error by 32% (95% CI 2–47%, p = 0.051, 13 months). On the 12-month 2026 holdout, the no-calendar SARIMA scored MASE 0.320 and the selected calendar model 0.365, so the project reports the monthly gain as not confirmed. Both models beat seasonal naive (0.662).

3. **Salary week lifts national card spending by 23%** (95% CI 21–25%) over an ordinary week of the same season and trend; the week after payday adds 12% (95% CI 10–13%). Ramadan's last ten nights add 27% per day (95% CI 16–38%). These estimates come from 333 weeks of national POS data, 2020-08 to 2026-12. They are regression associations and carry no causal claim.

4. **1.23% of reviews read as an outright quit** (95% CI 1.15–1.32%; 771 of 62,559 reviews). Across the 18 apps the rate runs from 0.2% (n = 814) to 5.4% (n = 316). Treat it as an index: it counts reviews with P(active quit) above 0.75 and under-counts real exits by about 20–35%.

5. **Reviewers who name a competitor mostly compare, and few describe a move.** A Claude Opus reader checked 493 candidates and confirmed 431 reviews with a named destination (verified precision 89.7%, 95% CI 86.7–92.0%); 76 of the 431 state a move. The comparisons stay inside the category: 165 of 172 flows from bank apps name another bank, and 137 of 138 flows from BNPL apps name the other BNPL app. Al Rajhi is the most-named destination at 33.9% of flows (95% CI 29.6–38.5%), which also tracks its size: it has the most reviews in the window (n = 13,929).

6. **App updates do not set off a general complaint spike.** Across 383 releases of 14 apps, the complaint share moved −0.53 points between the 30 days before a release and the 14 days after (95% CI −2.48 to +0.82, cluster bootstrap over apps). Single releases still move: 45 show a significant rise and 35 a significant fall (Benjamini–Hochberg q < 0.05). Releases overlap, and only 11 are isolated.

7. **Payment-failure complaints rise in the week after payday, and one wallet carries the effect.** A binomial GLM with app and month fixed effects over 1,562 app-weeks (62,242 reviews) gives an odds ratio of 1.17 (95% CI 1.04–1.31, p = 0.009). With Barq left out, p = 0.66. Until a second app shows it, read it as a Barq pattern.

8. **Most complaints describe something that broke, and login failures top the fix list.** Of the 29,998 window reviews that name a problem, 65.5% (95% CI 65.0–66.0%) describe an involuntary failure such as a failed transfer, a login lock or a crash, and that group leads in 16 of the 18 apps. Voluntary complaints (fees, service, credit decisions, missing features) carry 1.38 times the rage-quit odds of involuntary ones in the same app (95% CI 1.12–1.70), but the gap is fragile: with credit decisions counted as involuntary it falls to 1.04 (95% CI 0.83–1.29), and the credit-decision odds ratio of 2.13 drops to 0.76 on the Claude silver labels, so credit is a lead, not a finding. Login and OTP problems rank first in 6 of the 10 apps with at least 20 rage-quit reviews and sit behind 24.7% of rage-quit reviews market-wide (95% CI 21.2–28.4%, population attributable fraction). Of 2,052 app-week tests on three measures, 21 weekly alerts pass a Benjamini–Hochberg check, against about 6 per run when each app's weeks are shuffled, so an alert is a prompt to read that week's reviews.

## How it was built

```mermaid
flowchart LR
  R[Play + App Store reviews] --> M[Clean and mask PII]
  M --> S[Splits and batches]
  S --> A[Two Claude Opus label passes]
  A --> J[Opus adjudication and label audit]
  J --> F[MARBERTv2 fine-tune on RunPod]
  F --> P[Predictions for 142,603 reviews]
  F --> V[Human check in VERIFY mode]
  Q[SAMA POS and bulletin] --> T[Tidy, splice, calendar features]
  C[Hijri and Gregorian calendar] --> T
  T --> B[Rolling-origin backtests and forecasts]
  L[Law titles, articles and dates] --> K[Changepoint-to-law matching]
  B --> K
  P --> D[Marts as DuckDB views]
  B --> D
  K --> D
  D --> X[Space export]
  X --> APP[Streamlit Space]
```

### Data and privacy

- `scripts/scrape_reviews.py` collected each app's reviews once, at slow rates: the full Google Play history the store exposes, and the App Store RSS feed, which stops at 500 reviews per app.
- `scripts/clean_reviews.py` drops reviews dated before 2020, flags language and low-content reviews, and masks phone numbers, national IDs, card numbers, IBANs, emails and social-media handles. An audit hardened the masker: 0 of 78 adversarial forms survive it, and `scripts/test_pii.py` runs 67 unit cases plus 12 data checks.
- Review IDs are salted hashes, and the scraper never writes user names. Regex masking cannot catch personal names inside free text, which is why review text never leaves the machine.

### Labels: Claude Opus silver labels

- Rubric v1.3 (`docs/RUBRIC.md`) asks six questions of each review: the main friction (9 classes), churn intent, competitor comparison, unmet need, escalation to SAMA or another outside authority, and Sharia or hidden-fee concerns. Jyad approved the definitions.
- Two independent Claude Opus passes labelled 4,850 reviews. They disagreed on 262 reviews, and a third Opus agent adjudicated those.
- An independent Opus audit re-labelled 302 reviews blind, stratified toward hard cases. It matched the final label on 91.7% of friction labels and on 95.7% to 100% of the other questions, and it fixed 2 labels.
- **The Claude-family limit.** The annotators, the adjudicator and every auditor are Claude models, so blind spots they share on dialect or sarcasm stay invisible, and their agreement is an upper bound on accuracy.
- **Human check, VERIFY mode.** Jyad, a native Saudi Arabic speaker, checked 200 of the 300 held-out test_human reviews. The Claude Opus answers sat on screen, and Jyad confirmed or fixed each of the six. Jyad changed 2 of 1,200 answers and kept all six on 198 of 200 reviews (99%).
- **The anchoring caveat.** A checker who sees the AI answer first leans towards it. Jyad had labelled 4 of these reviews blind beforehand; there the AI disagreed with the blind answer twice, and both times Jyad took the AI answer in the VERIFY round. Read the human-verified labels as an upper bound, not as blind gold. `scripts/score_verified.py` scores the round into `reports/human-verification.md`.

### Model: MARBERTv2 fine-tuned on RunPod

- One MARBERTv2 encoder with six classification heads, trained on 4,000 labels, temperature-scaled on 600 validation reviews and tested on 250 held-out reviews. Model and seed selection used validation data only.
- Training ran on a rented RunPod GPU for $0.27; the local PC ran CPU smoke tests and CPU inference only.
- Test macro-F1 is 0.767 (95% CI 0.720–0.879) against 0.158 for the zero-shot base model. One test row drives the wide interval, so the app shows the mean over the four questions without Sharia/fees next to it: 0.834 (95% CI 0.775–0.874). The plan's target was 0.78; the point estimate falls short of it and the interval includes it.
- **Against the human-verified labels**, weighted to all 300 test_human reviews, the headline macro-F1 is 0.753 (95% CI 0.695–0.805) and the 4-question mean 0.784 (95% CI 0.730–0.828). Jyad's two fixes moved the headline by −0.001, so his corrections explain almost none of the gap to test_silver.
- **Unmet need is weak on human-verified data:** 0.545 (95% CI 0.399–0.699) against 0.712 on test_silver. Jyad changed no unmet-need answer, so human corrections did not cause the gap, and the two intervals overlap. The app's unmet-needs chart carries this caveat.
- **Escalation stays unmeasured on human data.** None of the 200 reviews mentions SAMA or another outside authority. Its quality numbers stay the 5-fold CV F1 of 0.775 on silver labels and the Claude blind-check precision under Limitations.
- The model labelled 142,603 reviews. An audit re-scored 500 random rows on CPU and matched the GPU labels on 0.998 to 1.000 of rows per question.
- Summed probabilities overstate rare classes by 1.3× to 3.7×, so the app never sums them. The rage-quit index uses a threshold, and the escalation and migration counts come from candidate lists that a Claude Opus reader checked one review at a time.

### Forecasting: Hijri features and a rolling-origin backtest

- **Features.** Six mutually exclusive Hijri day categories (Ramadan days 1–19, the last ten nights, Eid al-Fitr, post-Eid, pre-Adha, Eid al-Adha), the government payday as its rule changed over time (Hijri month, then a solar month, then the Gregorian 27th with weekend shifts), school breaks and official Eid windows. A nested ablation adds one group at a time, from A0 (none) to A5.
- **Models.** Seasonal naive, ETS, SARIMA and SARIMAX, and direct Ridge and LightGBM models per lead.
- **Protocol.** Rolling origin with an expanding window and a one-period embargo. Quarterly origins give 15 monthly folds from 2021-12 and 12 weekly folds from 2023-01. The holdout is the last 12 months and the last 52 weeks. Significance comes from a Diebold–Mariano test with a Newey–West variance and the Harvey–Leybourne–Newbold correction, with block-bootstrap CIs.
- **Audit.** A perturbation test found no look-ahead: corrupting every value after the origin changed earlier forecasts by exactly 0. An independent full re-run reproduced all 37 output files byte for byte. The holdout has been looked at three times, and one monthly specification change followed a look, so the report calls it "lightly used".
- Details: `reports/forecast-methods.md`.

### Marts, laws and the app

- `scripts/build_marts_a8a.py` builds 12 label-free marts (forecasts, elasticities, cashless scenarios, laws, calendar) and `scripts/build_marts_a8b.py` builds 12 review marts. Each number sits next to its n, a definition and a caveat. Both builds are deterministic.
- **Laws.** The project matches changepoints in the forecast residuals to dated law events inside a [T−1, T] window, ranks the matches by topical relevance and checks each citation against the official text through a Saudi Laws MCP server. Only 3 monthly changepoints have a medium-relevance law nearby, and none of the 13 high-relevance payments and banking laws has a dated event in any window.
- **The app** loads slim Parquet copies of the marts into an in-memory DuckDB and never runs a model. The final QA pass traced 42 of 42 on-screen numbers to their marts and audits, and its privacy sweep found 0 review IDs and no review or law text in the Space files.

### Audit trail

Claude Opus agents ran every audit under `docs/AUDIT-BRIEF.md`. The reports are in `work-logs/`.

| Stage | Audit | Verdict |
|---|---|---|
| Data gate (reviews, macro, calendar, laws) | `GATE1-review.md` | PASS-WITH-FIXES |
| App reviews | `AUDIT-A.md` | PASS-WITH-FIXES |
| SAMA and GASTAT series | `AUDIT-B.md` | PASS-WITH-FIXES |
| Calendar, laws and aliases | `AUDIT-C.md`, fixed in `FIX-C.md` | PASS-WITH-FIXES |
| Splits and labeling setup | `AUDIT-D.md` | PASS-WITH-FIXES |
| Forecasting | `AUDIT-E.md` | PASS-WITH-FIXES |
| Final labels | `AUDIT-L.md` | PASS-WITH-FIXES |
| Fine-tuned model | `AUDIT-F.md` | PASS-WITH-FIXES |
| App QA and plan conformance | `A10-QA.md`, `A11-plan-audit.md` | PASS-WITH-FIXES |

## Limitations

- **One store and one window for comparisons.** Cross-app numbers use Google Play Arabic reviews from 2025-03-01 to 2026-11-30. App Store feeds stop at 500 reviews per app, so they serve as snapshots. Vision Bank's Play history starts on 2025-10-25. Several brands launched new apps in 2021–2025 and their legacy apps were not collected, so brand numbers describe the new apps' users.
- **App mix moves national trends.** One or two apps dominate each year of reviews (SAB is 98% of 2020, SNB 48% of 2022), so national class shares before 2025 mostly measure the mix. The app compares apps inside the common window only.
- **Silver labels.** Claude Opus wrote the training and test labels, and Claude Opus audited them.
- **Anchored human check.** Jyad checked 200 held-out reviews with the AI answers on screen and kept 1,198 of 1,200 of them. The human-verified scores are an upper bound, and the check did not cover the escalation and migration readings.
- **Weak unmet-need labels.** Unmet need scores 0.545 against the human-verified labels, so the app's per-app needs give a rough ranking, not precise rates.
- **Escalation precision.** A Claude reader confirmed 87 of 127 escalation candidates (precision 68.5%, 95% CI 60.0–75.9%). The model alone reached 0.65 precision on a blind check, and recall is unknown, so every escalation count is a lower bound. The human check held no escalation case.
- **Monthly calendar gain not confirmed.** On the 2026 holdout the no-calendar model won (MASE 0.320 against 0.365), and that holdout is lightly used.
- **Laws show co-occurrence only.** A law dated near a changepoint is context. No test in this project links a law to a change in spending or complaints.
- **No SAMA circulars.** The law corpus holds 514 laws and regulations; SAMA's rulebook and circulars are absent, so the app cannot check complaints against banking rules.
- **No dialect slices.** Calibration and errors are not broken down by dialect (Najdi, Hijazi, MSA, Arabizi), because the project has no dialect tagger. Sarcasm has no separate error analysis either.
- **Weak classes stay hidden.** Hidden fees (cross-validated F1 0.29), "considering a switch" on its own and "prefers this app" are never shown, and the Sharia-concern class is not charted.
- **Cashless shares are scenarios.** ATM withdrawals stand in for cash, so the shares differ from SAMA's official e-payment indicator.

## Reproduce

Raw data is not in this repository. Review text, review IDs, labels, model weights and law texts stay on the owner's machine, under Saudi Arabia's Personal Data Protection Law (PDPL), the app stores' terms and the gated law dataset's terms. A clone can run the Space, run its tests and read every mart. Rebuilding the review side means collecting the reviews again.

Run every step from the repo root with the project's Python 3.11 environment: `.venv\Scripts\python.exe -I scripts\<script>`. Library versions are recorded in `data/processed/marts/_manifest_a8a.json` and `_manifest_a8b.json`; the repo has no root lock file yet.

1. **Reviews:** `find_app_ids.py` → `scrape_reviews.py` → `clean_reviews.py` → `test_pii.py`
2. **SAMA and GASTAT:** `fetch_sama_pos_weekly.py` → `fetch_sama_portal_trees.py` → `fetch_sama_portal.py` → `fetch_sama_bulletin.py` → `fetch_gastat.py` → `tidy_macro.py` → `write_sources.py` → `summarize_macro.py`. The audited `series_v2.parquet` comes from `work-logs/AUDIT-B-backup/build_series_v2.py`, which has not moved into `scripts/` yet.
3. **Calendar:** `build_calendar.py` → `test_calendar.py`
4. **Laws and aliases:** `parse_laws.py` → `test_parse_laws.py` → `build_subset.py` → `run_law_decisions.py` (GPU, `IJyad/jeb`) → `build_aliases.py` → `test_aliases.py`
5. **Splits and labels:** `make_splits.py` → `build_batches.py`. Claude Opus agents then write two label passes and an adjudication into `data/processed/labeling/silver/`, and `validate_labels.py` and `agreement.py` check them. `select_verify_set.py` picks the VERIFY reviews, `label_app.py -- --verify` (localhost only) serves the human round, and `score_verified.py` writes `reports/human-verification.md` and `.json`.
6. **Fine-tune:** `bash scripts/a6/smoke_test.sh` (CPU), then `A6_SECRETS=<file with RUNPOD_API_KEY> bash scripts/a6/pod_run.sh` in Git Bash (RunPod; `DRY_RUN=1` stops before creating a pod), then `scripts/a6/score_test_human.py` and `scripts/a6/posthoc.py` on the local CPU.
7. **Forecasts:** `scripts/forecast/run_all.py --jobs 12` (about 12 minutes; `--skip-backtests` reuses the cached backtests).
8. **DuckDB views:** `build_duckdb.py`
9. **Marts:** `build_marts_a8a.py`, then `build_marts_a8b.py`
10. **Space data and tests:** `export_space_data.py`, then from `space/`: `..\.venv\Scripts\python.exe -I tests\test_app.py`

The mart builds and the Space export are deterministic: a re-run writes byte-identical Parquet files.

## Repo map

```
finpulse/
├── README.md            this file
├── scripts/             collection, cleaning, calendar, laws, labels, marts, Space export
│   ├── a6/              fine-tune: local runner, pod job, training, prediction, metrics
│   └── forecast/        backtests, ablation, elasticity, cashless scenarios, figures
├── data/
│   ├── processed/       calendar, forecast, laws (no article text), macro, marts, aliases
│   └── reference/       school and holiday calendars, slim MCP citation logs (law_attribution/public/)
├── docs/                SCHEMA.md (data layer), RUBRIC.md and label docs, AUDIT-BRIEF.md, DATASET-CARD.md
├── reports/             forecast-methods.md, calibration.md, human-verification.md, exec-memo.md, x-drafts.md, figures/
├── space/               the Streamlit Space: app.py, fp/, data/, tests/, Dockerfile
├── decisions/           design decisions (UI and language, labeling design)
└── work-logs/           build logs, audit reports, ORCHESTRATION.md, A12-numbers.csv
```

Git ignores `data/raw/`, `data/processed/reviews/`, `data/processed/labeling/`, `data/processed/laws/articles.parquet`, `models/`, every `*.duckdb*` file, `.venv/`, the full MCP logs, the two full law marts that paraphrase articles, and two stale debug pickles.

## Privacy, license and use

- Published tables are aggregates with a minimum cell of 20 reviews, flagged per row in `meets_min_cell`.
- Law references are titles, article numbers and links to the official pages on laws.boe.gov.sa. They give context and are not compliance findings.
- Nothing here is legal or investment advice.
- License: code under MIT (`LICENSE`); published data tables under CC BY 4.0. SAMA remains the source of the underlying statistics.
