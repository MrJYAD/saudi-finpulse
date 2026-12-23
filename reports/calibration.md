# Label model: quality and calibration (FinPulse R1)

Written by A10/A11 (2026-12-23) from `space/data/space_model_quality.parquet` (built by `scripts/export_space_data.py` from the A6 run `models/a6/20261223-071506`, as checked by AUDIT-F) and `out/metrics/cv_thin.json`. Every number below is read from those files by script, not retyped. No review text.

*A12b (2026-12-23) added the "Reliability diagrams" section from `space/data/space_model_reliability.parquet`. `scripts/export_space_data.py` builds it from the same run's `runs/marbertv2_s2026/preds.npz`, reading only the test labels and logits; the file's uid arrays are never loaded. No earlier number changed.*

## Setup
- **Model:** MARBERTv2, fine-tuned with one head per question on RunPod. Training labels: 4,000 Claude Opus silver labels (rubric v1.3, two independent Opus passes plus Opus adjudication).
- **Calibration:** temperature scaling per head, fitted on the validation split (600 reviews).
- **Test:** 250 test_silver reviews. Their reference labels are Claude Opus silver labels, not human labels.
- **Human check (A13 update):** Jyad verified 200 of the 300 test_human reviews with the Opus answers pre-filled and changed 2 of 1,200 answers. Against those labels, weighted to all 300, the headline macro-F1 is 0.753 [0.695, 0.805] and the 4-head mean 0.784 [0.730, 0.828]; unmet need drops to 0.545 [0.399, 0.699]. Anchoring makes these an upper bound. The round did not re-measure calibration, so every calibration number below stays on test_silver. Details: `reports/human-verification.md`.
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

## Reliability diagrams (test_silver, n = 250; added by A12b)

Shown in the Space, tab 4, next to the model-quality table. The table behind it (`space_model_reliability`, 120 rows = 6 questions × before/after × 10 bins) holds bin aggregates only: no uids, no text.

- **Method.** Top-label confidence. "Before" is the raw softmax; "after" divides each head's logits by its temperature. The 250 reviews are sorted by confidence (stable sort) and cut into 10 equal-mass bins of 25. Each bin shows its mean confidence against its accuracy, with a Wilson 95% interval.
- **ECE, two ways.** 15 equal-width bins is A6's definition: the recomputed values and CIs equal A6's `summary.json` to 1e-12. 10 equal-mass bins is the binning of the chart.
- **CIs.** Percentile intervals over A6's 2,000 bootstrap resamples (seed 12345), drawn once and shared by all questions. The change (after − before) is paired: both are computed on the same resamples.
- **Noisy at n = 250.** With 25 reviews per bin, a bin's accuracy is uncertain by ±0.07 to ±0.18 (Wilson half-widths). Single bins are rough.

| question | T | ECE, 15 equal-width bins: before → after | change [95% CI] | ECE, 10 equal-mass bins: before → after | change [95% CI] | largest bin gap (equal-mass): before → after |
|---|---|---|---|---|---|---|
| Primary friction | 1.37 (fitted on val) | 0.089 [0.068, 0.143] → 0.049 [0.049, 0.115] | -0.040 [-0.055, +0.012] | 0.069 [0.047, 0.121] → 0.033 [0.037, 0.109] | -0.036 [-0.049, +0.025] | -0.202 → -0.060 |
| Churn intent | 1.27 (fitted on val) | 0.048 [0.026, 0.079] → 0.032 [0.023, 0.067] | -0.015 [-0.022, +0.011] | 0.037 [0.018, 0.069] → 0.028 [0.021, 0.063] | -0.010 [-0.013, +0.014] | -0.129 → -0.070 |
| Competitor comparison | 1.02 (fitted on val) | 0.024 [0.014, 0.041] → 0.025 [0.015, 0.041] | +0.000 [+0.000, +0.001] | 0.018 [0.006, 0.036] → 0.018 [0.006, 0.036] | +0.000 [+0.000, +0.001] | -0.122 → -0.119 |
| Unmet need | 1.24 (fitted on val) | 0.040 [0.027, 0.071] → 0.034 [0.026, 0.066] | -0.006 [-0.027, +0.019] | 0.025 [0.014, 0.056] → 0.029 [0.022, 0.060] | +0.005 [-0.008, +0.022] | -0.119 → +0.072 |
| Escalation | 1.00 (fallback T = 1) | 0.003 [0.002, 0.005] → 0.003 [0.002, 0.005] | +0.000 [+0.000, +0.000] | 0.003 [0.002, 0.005] → 0.003 [0.002, 0.005] | +0.000 [+0.000, +0.000] | +0.021 → +0.021 |
| Sharia / fee transparency | 1.02 (fitted on val) | 0.005 [0.004, 0.017] → 0.006 [0.004, 0.018] | +0.000 [-0.000, +0.001] | 0.010 [0.004, 0.022] → 0.010 [0.004, 0.023] | +0.000 [-0.000, +0.001] | +0.057 → +0.060 |

Gap = accuracy − mean confidence; negative means overconfident.
- **Primary friction is the clear case.** Before scaling, 6 of 10 bins have a mean confidence above their accuracy's Wilson interval, so the model is overconfident. The worst bin has mean confidence 0.80 and accuracy 0.60. After T = 1.37 every bin's interval contains its mean confidence, and the largest gap shrinks from −0.20 to −0.06.
- **The improvement is not established at n = 250.** The paired 95% CI of the ECE change includes 0 for friction, churn intent and unmet need, the three questions whose temperature is clearly above 1, under both binnings.
- **Churn intent:** the largest gap falls from −0.13 to −0.07. After scaling, the 3 highest bins (confidence ≥ 0.99) each have 24 of 25 correct. One error in 25 puts the Wilson upper limit (0.993) just below their mean confidence, so these flags are weak.
- **Unmet need:** equal-width ECE falls (0.040 → 0.034) but equal-mass ECE rises (0.025 → 0.029); both changes' CIs include 0. The largest gap flips from −0.12 (overconfident) to +0.07 (underconfident).
- **Competitor, escalation, sharia/fees:** T ≈ 1 (escalation is T = 1 by fallback), so before and after nearly coincide. For these questions 232, 250 and 247 of the 250 test reviews have the reference label "None". Most bins therefore sit near confidence 1, the low ECE mostly reflects the majority class, and the diagram says little about the rare classes.
- **ECE bias.** ECE is biased upward, and so are its bootstrap resamples, so a point estimate can sit below its own CI (friction after scaling, equal-mass: 0.033 against [0.037, 0.109]).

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
- **Dialect slices:** no calibration or error audit by dialect (Najdi, Hijazi, MSA, Arabizi). There is no dialect tagger, and the reliability diagram pools all test reviews.
- **SAMA Care cross-check:** escalation counts are Claude-verified review counts. They are not checked against SAMA Care or other official complaint statistics.
- **Calibration on human-verified labels:** not measured. The VERIFY round scored macro-F1 only (see Setup and `reports/human-verification.md`).

The reliability diagrams that A11 listed as missing are now in the section above (A12b).
