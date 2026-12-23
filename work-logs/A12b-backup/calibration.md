# Label model: quality and calibration (FinPulse R1)

Written by A10/A11 (2026-12-23) from `space/data/space_model_quality.parquet` (built by `scripts/export_space_data.py` from the A6 run `models/a6/20261223-071506`, as checked by AUDIT-F) and `out/metrics/cv_thin.json`. Every number below is read from those files by script, not retyped. No review text.

## Setup
- **Model:** MARBERTv2, fine-tuned with one head per question on RunPod. Training labels: 4,000 Claude Opus silver labels (rubric v1.3, two independent Opus passes plus Opus adjudication).
- **Calibration:** temperature scaling per head, fitted on the validation split (600 reviews).
- **Test:** 250 test_silver reviews. Their reference labels are Claude Opus silver labels, not human labels.
- **Human check:** the human VERIFY round (about 200 test_human reviews) is still pending.
- **Zero-shot baseline:** the base encoder `IJyad/jeb`.

## Per question (test_silver, n = 250)

| question | macro-F1 [95% CI] | zero-shot | gain [95% CI] | ECE before → after [CI after] | temperature | note |
|---|---|---|---|---|---|---|
| Primary friction | 0.782 [0.694, 0.842] | 0.049 | +0.733 [0.650, 0.793] | 0.089 → 0.049 [0.049, 0.115] | 1.37 (fitted on val) |  |
| Churn intent | 0.935 [0.877, 0.970] | 0.387 | +0.548 [0.486, 0.608] | 0.048 → 0.032 [0.023, 0.067] | 1.27 (fitted on val) |  |
| Competitor comparison | 0.905 [0.820, 0.970] | 0.158 | +0.747 [0.644, 0.829] | 0.024 → 0.025 [0.015, 0.041] | 1.02 (fitted on val) |  |
| Unmet need | 0.712 [0.550, 0.837] | 0.189 | +0.523 [0.365, 0.664] | 0.040 → 0.034 [0.026, 0.066] | 1.24 (fitted on val) | SME / merchant tools merged into 'Other need' at training |
| Escalation | — | — | — | 0.003 → 0.003 [0.002, 0.005] | 1.00 (fallback T = 1) | No SAMA rows in test_silver, so test F1 is undefined; 5-fold CV F1 0.775 [0.680, 0.860]. Temperature fit fell back to T = 1 |
| Sharia / fee transparency | 0.498 [0.495, 1.000] | 0.006 | +0.492 [0.476, 1.000] | 0.005 → 0.006 [0.004, 0.018] | 1.02 (fitted on val) | Test F1 rests on a handful of positives (one test row drives the headline CI). Findings from this head are not shown |

- **Headline: mean macro-F1 over 5 questions:** 0.767 [0.720, 0.879].
  - Zero-shot: 0.158; gain +0.609 [0.562, 0.724].
  - One test row drives the wide CI. The plan's target was 0.78; the point estimate is below it, and the CI includes it.
- **Mean over 4 questions (without sharia/fees):** 0.834 [0.775, 0.874]. Quote it next to the headline.
- **Escalation:** there are no SAMA rows in test_silver, so its test F1 is undefined; the cross-validated F1 is below.
- **ECE CIs:** the bootstrap CIs of ECE are biased upward, because ECE itself is.
- **What temperature scaling does not fix:** it corrects top-label confidence, not class priors. Summed probabilities still overstate rare classes 1.3–3.7× (AUDIT-F), so rare classes are reported through thresholds or Claude-verified counts.

## Thin classes: 5-fold cross-validation on train + val (n = 4,600 out-of-fold)

| class | support | precision | recall | F1 [95% CI] |
|---|---|---|---|---|
| escalation · mentions_sama_or_formal_complaint | 54 | 0.754 | 0.796 | 0.775 [0.680, 0.860] |
| sharia_fee_transparency · sharia_compliance_concern | 184 | 0.895 | 0.880 | 0.888 [0.853, 0.919] |
| churn_intent · considering_switch | 77 | 0.536 | 0.481 | 0.507 [0.400, 0.602] |
| competitor · prefers_this_over_competitor | 71 | 0.735 | 0.704 | 0.719 [0.632, 0.800] |
| sharia_fee_transparency · hidden_or_unclear_fees | 75 | 0.304 | 0.280 | 0.292 [0.197, 0.385] |

## How the Space uses these labels (AUDIT-F rules)
- **Rage-quit index:** the share of reviews with P(active quit) > 0.75. Precision is about 0.93 at that threshold. It is an index, not a prevalence.
- **Trends:** mean calibrated probability.
- **Escalation and migration:** counted only from Claude-verified candidate lists (escalation 87 of 127 confirmed; migration 442 of 493). Model counts are never shown.
- **Never shown:** hidden or unclear fees, prefers-this-over-competitor, and considering-switch on its own.
- **Not charted:** the sharia concern class.
- **Not modelled:** SME / merchant tools (1 training example), merged into 'Other need' at training.

## Not done (see `work-logs/A11-plan-audit.md`)
- **Reliability diagrams:** the Space shows ECE before and after scaling, but no binned reliability curve.
- **Dialect slices:** no calibration or error audit by dialect (Najdi, Hijazi, MSA, Arabizi). There is no dialect tagger.
- **Human-verified evaluation:** pending.
