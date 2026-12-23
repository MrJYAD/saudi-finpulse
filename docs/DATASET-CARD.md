---
pretty_name: Saudi FinPulse statistics
license: cc-by-4.0
language:
- en
- ar
tags:
- finance
- banking
- fintech
- saudi-arabia
- time-series
- forecasting
- app-reviews
- aggregated-data
size_categories:
- 10K<n<100K
# Upload space/data/*.parquet and space/data/manifest.json into data/. One config per table.
configs:
- config_name: mart_churn_alert_events
  data_files: data/mart_churn_alert_events.parquet
- config_name: mart_churn_alert_validation
  data_files: data/mart_churn_alert_validation.parquet
- config_name: mart_churn_alert_weekly
  data_files: data/mart_churn_alert_weekly.parquet
- config_name: mart_churn_cx_proxies
  data_files: data/mart_churn_cx_proxies.parquet
- config_name: mart_churn_driver_models
  data_files: data/mart_churn_driver_models.parquet
- config_name: mart_churn_driver_robustness
  data_files: data/mart_churn_driver_robustness.parquet
- config_name: mart_churn_fix_first
  data_files: data/mart_churn_fix_first.parquet
- config_name: mart_churn_friction_mix
  data_files: data/mart_churn_friction_mix.parquet
- config_name: mart_churn_headlines
  data_files: data/mart_churn_headlines.parquet
- config_name: mart_churn_limits
  data_files: data/mart_churn_limits.parquet
- config_name: mart_review_headlines
  data_files: data/mart_review_headlines.parquet
- config_name: mart_review_app_scorecard
  data_files: data/mart_review_app_scorecard.parquet
- config_name: mart_review_ragequit_weekly
  data_files: data/mart_review_ragequit_weekly.parquet
- config_name: mart_review_post_update_events
  data_files: data/mart_review_post_update_events.parquet
- config_name: mart_review_post_update_summary
  data_files: data/mart_review_post_update_summary.parquet
- config_name: mart_review_migration_matrix
  data_files: data/mart_review_migration_matrix.parquet
- config_name: mart_review_migration_sankey
  data_files: data/mart_review_migration_sankey.parquet
- config_name: mart_review_unmet_needs
  data_files: data/mart_review_unmet_needs.parquet
- config_name: mart_review_escalation_monthly
  data_files: data/mart_review_escalation_monthly.parquet
- config_name: mart_review_escalation_law_refs
  data_files: data/mart_review_escalation_law_refs.parquet
- config_name: mart_review_bridge_weekly
  data_files: data/mart_review_bridge_weekly.parquet
- config_name: mart_review_bridge_peak_test
  data_files: data/mart_review_bridge_peak_test.parquet
- config_name: mart_pos_headlines
  data_files: data/mart_pos_headlines.parquet
- config_name: mart_pos_fan_chart
  data_files: data/mart_pos_fan_chart.parquet
- config_name: mart_pos_scorecard
  data_files: data/mart_pos_scorecard.parquet
- config_name: mart_pos_regime_errors
  data_files: data/mart_pos_regime_errors.parquet
- config_name: mart_pos_calendar_ablation
  data_files: data/mart_pos_calendar_ablation.parquet
- config_name: mart_pos_elasticity_city_monthly
  data_files: data/mart_pos_elasticity_city_monthly.parquet
- config_name: mart_pos_elasticity_sector_weekly
  data_files: data/mart_pos_elasticity_sector_weekly.parquet
- config_name: mart_pos_cashless_scenarios
  data_files: data/mart_pos_cashless_scenarios.parquet
- config_name: mart_pos_cashless_summary
  data_files: data/mart_pos_cashless_summary.parquet
- config_name: mart_bridge_calendar_weeks
  data_files: data/mart_bridge_calendar_weeks.parquet
- config_name: mart_changepoint_law_attribution
  data_files: data/mart_changepoint_law_attribution.parquet
- config_name: space_model_quality
  data_files: data/space_model_quality.parquet
- config_name: space_label_schema
  data_files: data/space_label_schema.parquet
- config_name: space_bridge_leave_one_out
  data_files: data/space_bridge_leave_one_out.parquet
- config_name: space_model_reliability
  data_files: data/space_model_reliability.parquet
- config_name: space_human_verification
  data_files: data/space_human_verification.parquet
---

# Saudi FinPulse statistics (aggregates only)

These are the tables behind the Saudi FinPulse app: churn and complaint statistics from Arabic reviews of 18 Saudi banking, wallet and BNPL apps, and calendar-adjusted forecasts of SAMA point-of-sale (POS) spending. Every row is an aggregate. The dataset holds no review text, no review IDs, no user names and no law text.

- **App:** Hugging Face Space `IJyad/saudi-finpulse`. **Code:** GitHub repo `saudi-finpulse`. Both stay private until release.
- **Built** on 2026-12-23 by `scripts/export_space_data.py`. `data/manifest.json` lists every file with its SHA-256, the columns the export dropped and the privacy checks it ran.
- **Owner:** Jyad (`IJyad` on Hugging Face).

## Tables

Each table is its own config. Column definitions are in `docs/SCHEMA.md` of the code repo; most rows also carry `definition`, `caveat` and n columns.

**Review aggregates.** Google Play Arabic reviews of 18 apps, 2025-03-01 to 2026-11-30 (62,559 reviews), labelled by a fine-tuned Arabic text classifier.

| Table | Rows | One row is |
|---|---|---|
| `mart_review_headlines` | 8 | one headline result (R1–R8) with its n, CI, definition and caveat |
| `mart_review_app_scorecard` | 342 | app (18 apps plus all apps) × 18 measures: 9 friction-mix shares, 3 churn-mix shares and 6 summary rates |
| `mart_review_ragequit_weekly` | 1,820 | app (18 apps plus 2 market rows) × Sunday–Saturday week, 91 weeks |
| `mart_review_post_update_events` | 8,682 | app version event × metric: 1,447 events × 6 metrics |
| `mart_review_post_update_summary` | 342 | basis × app × metric |
| `mart_review_migration_matrix` | 362 | source app × named destination, verified reviews only |
| `mart_review_migration_sankey` | 73 | one Sankey link: 60 app-level and 13 app-type-level links |
| `mart_review_unmet_needs` | 114 | app × need: 5 needs plus "any need" |
| `mart_review_escalation_monthly` | 378 | app × month, 18 apps × 21 months, verified complaints to SAMA or another outside body |
| `mart_review_escalation_law_refs` | 27 | complaint type × cited law article: citation, source link and how it was checked |
| `mart_review_bridge_weekly` | 1,820 | app (18 apps plus 2 market rows) × week, failure complaints with calendar columns |
| `mart_review_bridge_peak_test` | 114 | one model or descriptive row for payday, POS-peak, Ramadan and Eid weeks |

**POS forecasting.** SAMA national, sector and city POS values, monthly from 2016-01 and weekly to 2026-12.

| Table | Rows | One row is |
|---|---|---|
| `mart_pos_headlines` | 8 | one headline result (H1–H7) with its n, CI, definition and caveat |
| `mart_pos_fan_chart` | 3,218 | target × period × actual or forecast, 22 targets |
| `mart_pos_scorecard` | 783 | target × evaluation (backtest or 2026 holdout) × subset × model |
| `mart_pos_regime_errors` | 113 | target × evaluation × model role, Ramadan/Eid next to normal periods |
| `mart_pos_calendar_ablation` | 216 | national target × fold design × feature level (A0…A5) × subset |
| `mart_pos_elasticity_city_monthly` | 99 | city (10 cities plus Total) × calendar effect (9) |
| `mart_pos_elasticity_sector_weekly` | 144 | sector (11 sectors plus Total) × calendar effect (12) |
| `mart_pos_cashless_scenarios` | 758 | basis × scenario × month |
| `mart_pos_cashless_summary` | 9 | basis × scenario |

**Calendar and laws.**

| Table | Rows | One row is |
|---|---|---|
| `mart_bridge_calendar_weeks` | 677 | Sunday–Saturday week, 2015–2027, with payday, Hijri, uplift and forecast columns |
| `mart_changepoint_law_attribution` | 62 | changepoint × dated law event inside its window, for 11 changepoints |

**App helper tables.** `space_model_quality` (test metrics per question), `space_model_reliability` (confidence against accuracy per question on the 250 test reviews, before and after temperature scaling), `space_label_schema` (label classes and questions, no examples), `space_bridge_leave_one_out` (bridge odds ratios with one app left out) and `space_human_verification` (the human check: model macro-F1 per question against 200 human-verified test reviews next to the test_silver scores, and how often the checker changed the AI answers). The export derives them from model metrics, test-set predictions, the human-verification report and build manifests; `manifest.json` gives their sources and row counts.

## Sources and terms, as far as known

| Source | What this dataset uses | Terms |
|---|---|---|
| Google Play and Apple App Store reviews of 18 apps | Counts, shares, means and model-based rates per app, week or month | The reviews were collected once, at slow rates, for non-commercial research. The stores' terms cover the reviews themselves; this dataset does not redistribute them. |
| SAMA statistics: weekly POS reports, the monthly statistical bulletin and the open-data portal (sama.gov.sa) | Observed POS values in the fan chart; forecasts, errors, elasticities and scenarios derived from them | Public statistics. The project recorded no explicit open-data license, so cite SAMA as the source and check SAMA's terms before reuse. |
| Saudi laws from the Bureau of Experts at the Council of Ministers (laws.boe.gov.sa), read through the gated dataset `IJyad/saudi-laws-data` | Law titles, article numbers, dates and links to the official pages | The gated dataset may not be redistributed, so no law text appears here. Titles and links point to public official pages. |
| Calendar facts: Umm al-Qura dates via `hijridate`, announced Ramadan and Eid dates, Ministry of Finance payday rules, Ministry of Education school calendars | Calendar columns in the bridge and forecast tables | Derived by the project. The source facts sit in `data/reference/calendar/` of the code repo. |
| Model outputs: Arabic text classifier fine-tuned on agentic-system labels | Every review-based rate | No model, label file or prediction file ships here. |

**License of this dataset:** CC BY 4.0 for the derived tables. SAMA remains the source of the underlying statistics; cite it.

## How the numbers were made

1. Reviews were cleaned and PII-masked locally; review text never left the machine.
2. Two independent agentic-system passes labelled 4,850 reviews under rubric v1.3, a third pass adjudicated the 262 disagreements, and a separate audit pass re-labelled 302 reviews blind.
3. An Arabic text classifier trained on those labels reached a test macro-F1 of 0.767 (95% CI 0.720–0.879) on 250 held-out reviews, against 0.158 for the zero-shot base model, and labelled 142,603 reviews.
   - Jyad, a native Saudi Arabic speaker, then checked 200 other held-out reviews with the agentic system's answers pre-filled and changed 2 of 1,200 answers. Against those human-verified labels the model scores 0.753 (95% CI 0.695–0.805), with unmet need the weakest question at 0.545.
4. Forecasts use Hijri, payday and school-break features, rolling-origin backtests with a one-period embargo, and a 2026 holdout of 12 months and 52 weeks.
5. Two deterministic builds turned the predictions and forecasts into marts, and the export slimmed them into these tables.

## Reading rules

- **Rage-quit** counts reviews with P(active quit) > 0.75. A blind check found precision 0.93 at that threshold, and the index under-counts exits by about 20–35%.
- **Escalation and migration** counts come only from candidates that the agentic system confirmed (verified precision 68.5% and 89.7%). Recall is unknown, so the counts are lower bounds.
- **Rare classes** are never summed as probabilities: summed probabilities overstate them 1.3× to 3.7×.
- **Human-verified scores** (`space_human_verification`) come from a check with the AI answers on screen, so read them as an upper bound. Escalation has no human-verified score: none of the 200 checked reviews names SAMA or another outside authority.
- **Unmet needs** are the weakest labels on the human check, so `mart_review_unmet_needs` gives a rough ranking per app, not precise rates.
- **Monthly calendar gains** are not confirmed on the 2026 holdout (no-calendar MASE 0.320 against 0.365).
- **Weekly per-day uplifts** use the exp(7b) − 1 convention, which overstates short gains and understates short drops. The elasticity tables carry all three readings.
- **Changepoint-to-law rows** show co-occurrence in a time window and carry no causal claim.
- **Cashless paths** are scenarios, with ATM withdrawals standing in for cash.
- **Small cells.** Rows with fewer than 20 reviews carry `meets_min_cell = false`.

## Privacy

Saudi Arabia's Personal Data Protection Law (PDPL) and the store terms set the line: aggregates only. Before writing these tables, the export scanned every string cell against the 302,426 source reviews (no shared 6-word run) and the 16,259 law articles (no shared 7-word run outside public law titles), and found 0 review IDs. A separate QA sweep confirmed the result.

## Limitations

- One agentic system wrote the training and test labels and also audited them, so shared blind spots stay invisible. The human check of 200 held-out reviews ran with the agentic system's answers on screen, and Jyad kept 1,198 of 1,200 of them, so its scores are an upper bound and its labels are not blind gold.
- Cross-app tables cover Google Play only; App Store feeds stop at 500 reviews per app. Several brands' legacy apps were not collected.
- National review shares before 2025 mostly reflect which apps were reviewed, so the review tables stay inside the 2025-03-01 to 2026-11-30 window.
- No breakdown by dialect, and no SAMA circulars in the law corpus.
- The 2026 forecast holdout has been looked at three times, so treat it as lightly used.

## Citation

Jyad (IJyad). *Saudi FinPulse statistics.* Hugging Face dataset `IJyad/saudi-finpulse-stats`, 2026.
