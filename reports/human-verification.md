# Human verification of the A6 test set (VERIFY round)

Generated 2026-12-23T18:14:00+0300 by `scripts/score_verified.py` (a5e-score-1). The script reads labels and model predictions only: no review text and no notes.

- **Verified:** 200 / 200 reviews by jyad (2026-12-23 to 2026-12-23).
- **AI prefill:** `verify_prefill_opus.jsonl` (Claude Opus, rubric v1.3). Jyad saw these answers first and clicked ✓ All correct or fixed a question.
- **Model:** A6 predictions `a6_test_human_predictions.parquet` (run folder `20261223-071506`), test_human rows only.
- **Silver numbers:** `out/metrics/summary.json` of run folder `20261223-071506` (the same run).
- **Validation:** verified labels: OK | 200/200 labeled | 200 lines; prefill: OK | 200/200 labeled | 200 lines.

> **Human-verified, not blind gold.** Jyad judged each review with the AI answers on screen. People tend to accept an answer they are shown (anchoring), so these labels lean towards the Opus prefill. Read the agreement in section 2 as an upper bound. Scores against these labels may be a little optimistic for any model that makes the same mistakes as Opus, and the A6 model was trained on Opus labels. Section 3 has a small blind check.

## Headline

| Measure | Weighted to the 300 test_human reviews [95% CI] | Unweighted, the 200 verified [95% CI] | test_silver (n = 250, Opus labels) [95% CI] |
|---|---|---|---|
| A6 headline macro-F1 (5 heads) | 0.753 [0.695, 0.805] | 0.758 [0.700, 0.809] | 0.767 [0.720, 0.879] |
| A6 4-head mean (no Sharia/fees) | 0.784 [0.730, 0.828] | 0.788 [0.734, 0.833] | 0.834 [0.775, 0.874] |
| A6 headline, reviews Jyad did not mark Unsure | 0.753 [0.695, 0.805] |  | 0.797 [0.732, 0.933] (non-ambiguous, n = 190) |
| Reviews where Jyad kept all 6 AI answers | 99.1% [97.8%, 100.0%] | 99.0% | — |

The silver 4-head CI is quoted from AUDIT-F section 2 (test_silver bootstrap).

## 1. What was verified

| Stratum | Reviews in test_human (of 300) | Verified | Weight N_h / m_h |
|---|---|---|---|
| Keyword-flagged (SAMA/complaint, riba/halal, fees, quitting, competitors) | 42 | 42 | 1.00 |
| Jyad's earlier blind reviews (not keyword-flagged) | 3 | 3 | 1.00 |
| App strata (18 apps, random within each app) | 255 | 155 | 1.56 to 1.75 |

- Weighted numbers estimate the score on all test_human reviews, which are stratified by app and stars like test_silver. Each verified review stands for N_h / m_h reviews of its stratum. Unweighted numbers describe the verified reviews as drawn; keyword-flagged reviews are over-represented there on purpose.
- Weights run from 1.000 to 1.750; Kish effective sample size 193.6.
- 95% CIs: stratified bootstrap, 2000 resamples, seed 20261223; rows are resampled inside each stratum, including the fully taken keyword and Jyad strata (the reviews are treated as a sample of all app reviews). Precision/recall counts use Wilson intervals.
- Scores use the A6 evaluation view, as for test_silver: unmet SME tools → other need; praises + prefers → any comparison; quit + considering → exit intent. Thin classes (SAMA, Sharia concern, considering, prefers) stay out of the macro averages and are reported in section 5. Escalation has no macro-F1 because only `none` is left.

## 2. How often Jyad changed the AI prefill

| Question | Changed | Kept (unweighted) | Kept (weighted) [95% CI] | Cohen's κ | κ weighted [95% CI] | Most common changes (AI → Jyad) |
|---|---|---|---|---|---|---|
| Main problem | 1 / 200 | 99.5% | 99.4% [98.3%, 100.0%] | 0.994 | 0.993 [0.979, 1.000] | other_problem → app_crash_slow_bug (1) |
| Leaving? | 1 / 200 | 99.5% | 99.7% [99.0%, 100.0%] | 0.991 | 0.994 [0.980, 1.000] | active_quit → considering_switch (1) |
| Competitor comparison | 0 / 200 | 100.0% | 100.0% [100.0%, 100.0%] | 1.000 | 1.000 [1.000, 1.000] | — |
| Unmet need | 0 / 200 | 100.0% | 100.0% [100.0%, 100.0%] | 1.000 | 1.000 [1.000, 1.000] | — |
| Escalation (SAMA) | 0 / 200 | 100.0% | 100.0% [100.0%, 100.0%] | n/a | n/a | — |
| Sharia / hidden fees | 0 / 200 | 100.0% | 100.0% [100.0%, 100.0%] | 1.000 | 1.000 [1.000, 1.000] | — |
| **All 6 answers kept** | 2 / 200 reviews changed | 99.0% | 99.1% [97.8%, 100.0%] |  |  |  |

- 2 of 1200 answers changed. Kappa is n/a or 0 when one side uses a single class; the AI prefill gave one answer to every review on: Escalation (SAMA), so read those rows by their counts.
- Competitor: 0 reviews went from none to a comparison, 0 from a comparison to none, and in 0 the class stayed but the target app changed (counted as a change above).
- Reviews the AI marked unsure (n = 58): Jyad changed at least one answer in 3.4%; other reviews (n = 142): 0.0%. The app showed an 'AI found this hard to call' note on the unsure ones.
- By stratum: kw (n = 42) 2.4% of reviews changed; jyad (n = 3) 0.0% of reviews changed; app (n = 155) 0.6% of reviews changed.
- Jyad ticked Unsure on 0.0% of reviews (0.0% weighted); both he and the AI were unsure on 0.
- The stored was_changed flags agree with the label differences.

## 3. Blind check: Jyad's earlier labels on the same reviews

Jyad labeled 4 of these reviews blind (no AI answer shown) in `human_labels.jsonl` before the VERIFY round. Comparing his blind answer, the AI answer and his verified answer per question (4 × 6 = 24 answers):

| Pattern | Answers |
|---|---|
| all three agree | 22 |
| AI differed from his blind answer, he kept his own | 0 |
| AI differed from his blind answer, he took the AI answer | 2 |
| AI matched his blind answer, he changed it | 0 |
| three different answers | 0 |

'He took the AI answer' is where anchoring would show (or a second thought). The sample is tiny: descriptive only.

## 4. A6 model vs the human-verified labels

| Question | Macro-F1 weighted [95% CI] | Macro-F1 unweighted [95% CI] | Accuracy (weighted) | test_silver macro-F1 (n = 250) [95% CI] | Human-verified − silver |
|---|---|---|---|---|---|
| Main problem | 0.787 [0.678, 0.839] | 0.783 [0.677, 0.836] | 81.4% | 0.782 [0.694, 0.842] | +0.004 |
| Leaving? | 0.903 [0.827, 0.957] | 0.905 [0.833, 0.956] | 93.5% | 0.935 [0.877, 0.970] | -0.032 |
| Competitor comparison | 0.902 [0.826, 0.960] | 0.920 [0.855, 0.970] | 96.9% | 0.905 [0.820, 0.970] | -0.003 |
| Unmet need | 0.545 [0.399, 0.699] | 0.545 [0.407, 0.701] | 88.9% | 0.712 [0.550, 0.837] | -0.167 |
| Escalation (SAMA) | n/a | n/a | 100.0% | n/a | n/a |
| Sharia / hidden fees | 0.628 [0.493, 0.844] | 0.638 [0.491, 0.860] | 98.1% | 0.498 [0.495, 1.000] | +0.130 |
| **Headline (5 heads)** | 0.753 [0.695, 0.805] | 0.758 [0.700, 0.809] |  | 0.767 [0.720, 0.879] | -0.014 |
| **4-head mean (no Sharia/fees)** | 0.784 [0.730, 0.828] | 0.788 [0.734, 0.833] |  | 0.834 [0.775, 0.874] | -0.050 |

The silver and human-verified CIs come from different reviews, so compare them by overlap only. The table below removes that sampling difference: the same reviews scored against the Opus prefill and against Jyad's labels, with paired resamples.

| Question | A6 vs Jyad (weighted) | A6 vs Opus prefill, same reviews | Label effect [95% CI] | Share of resamples > 0 | Opus prefill vs Jyad (weighted) [95% CI] |
|---|---|---|---|---|---|
| Main problem | 0.787 | 0.790 | -0.004 [-0.011, 0.000] | 0% | 0.997 [0.990, 1.000] |
| Leaving? | 0.903 | 0.903 | +0.000 [0.000, 0.000] | 0% | 1.000 [1.000, 1.000] |
| Competitor comparison | 0.902 | 0.902 | +0.000 [0.000, 0.000] | 0% | 1.000 [1.000, 1.000] |
| Unmet need | 0.545 | 0.545 | +0.000 [0.000, 0.000] | 0% | 1.000 [1.000, 1.000] |
| Escalation (SAMA) | n/a | n/a | n/a | n/a | n/a |
| Sharia / hidden fees | 0.628 | 0.628 | +0.000 [0.000, 0.000] | 0% | 1.000 [1.000, 1.000] |
| **Headline (5 heads)** | 0.753 | 0.754 | -0.001 [-0.002, 0.000] | 0% | 0.999 [0.998, 1.000] |
| **4-head mean** | 0.784 | 0.785 | -0.001 [-0.003, 0.000] | 0% | 0.999 [0.998, 1.000] |

- Label effect = macro-F1 against Jyad minus macro-F1 against the Opus prefill on the same reviews. Negative: Jyad's fixes moved labels away from A6's answers, so Opus-style (silver) labels flatter the model. Positive: A6 agrees with Jyad more than with Opus.
- 'Opus prefill vs Jyad' scores the AI annotator itself against the human; it is inflated by anchoring.

## 5. Rare classes (one-vs-rest, A6 vs Jyad)

| Signal | Jyad positives (≈ in test_human) | AI prefill positives | A6 predicted | Both | Precision [Wilson] | Recall [Wilson] | Precision weighted [CI] | Recall weighted [CI] | test_silver P / R (support, n = 250) | CV out-of-fold P / R (support, n = 4,600) |
|---|---|---|---|---|---|---|---|---|---|---|
| SAMA / outside-authority complaint ⚠ thin | 0 (≈0 of 300) | 0 | 0 | 0 | n/a (never predicted) | n/a (none in the labels) | n/a | n/a | n/a / n/a (0) | 0.754 / 0.796 (54) |
| Sharia-compliance concern ⚠ thin | 1 (≈1 of 300) | 1 | 0 | 0 | n/a (never predicted) | 0.000 [0.000, 0.793] | n/a | 0.000 [0.000, 0.000] | 1.000 / 1.000 (2) | 0.895 / 0.880 (184) |
| Hidden / unclear fees ⚠ thin | 2 (≈2 of 300) | 2 | 5 | 1 | 0.200 [0.036, 0.624] | 0.500 [0.095, 0.905] | 0.179 [0.000, 0.667] | 0.500 [0.000, 1.000] | 0.000 / 0.000 (1) | 0.304 / 0.280 (75) |
| Sharia or hidden fees (either) ⚠ thin | 3 (≈3 of 300) | 3 | 5 | 2 | 0.400 [0.118, 0.769] | 0.667 [0.208, 0.939] | 0.359 [0.000, 1.000] | 0.667 [0.000, 1.000] | — | 0.760 / 0.734 (259) |
| Active quit | 7 (≈8 of 300) | 8 | 9 | 6 | 0.667 [0.354, 0.879] | 0.857 [0.487, 0.974] | 0.634 [0.281, 1.000] | 0.880 [0.570, 1.000] | — | — |
| Considering a switch | 5 (≈6 of 300) | 4 | 5 | 3 | 0.600 [0.231, 0.882] | 0.600 [0.231, 0.882] | 0.640 [0.000, 1.000] | 0.640 [0.000, 1.000] | — | 0.536 / 0.481 (77) |
| Exit intent (quit or considering) | 12 (≈14 of 300) | 12 | 14 | 11 | 0.786 [0.524, 0.924] | 0.917 [0.646, 0.985] | 0.753 [0.488, 1.000] | 0.928 [0.747, 1.000] | 0.900 / 1.000 (9) | 0.855 / 0.843 (351) |
| Praises / moving to a competitor | 17 (≈20 of 300) | 17 | 18 | 15 | 0.833 [0.608, 0.942] | 0.882 [0.657, 0.967] | 0.780 [0.573, 1.000] | 0.898 [0.734, 1.000] | — | — |
| Prefers this app over a competitor ⚠ thin | 3 (≈4 of 300) | 3 | 4 | 2 | 0.500 [0.150, 0.850] | 0.667 [0.208, 0.939] | 0.506 [0.000, 1.000] | 0.609 [0.000, 1.000] | — | 0.735 / 0.704 (71) |
| Any competitor comparison | 20 (≈24 of 300) | 20 | 22 | 18 | 0.818 [0.615, 0.927] | 0.900 [0.699, 0.972] | 0.764 [0.577, 0.933] | 0.887 [0.722, 1.000] | 0.875 / 0.778 (18) | 0.840 / 0.849 (509) |
| Credit decision / limit ⚠ thin | 1 (≈1 of 300) | 1 | 1 | 1 | 1.000 [0.207, 1.000] | 1.000 [0.207, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.750 / 1.000 (6) | 0.483 / 0.420 (69) |
| Customer service unresolved | 5 (≈8 of 300) | 5 | 3 | 3 | 1.000 [0.439, 1.000] | 0.600 [0.231, 0.882] | 1.000 [1.000, 1.000] | 0.661 [0.000, 1.000] | 0.833 / 0.714 (7) | 0.576 / 0.535 (99) |
| Transfer / payment / card failed | 10 (≈13 of 300) | 10 | 12 | 6 | 0.500 [0.254, 0.746] | 0.600 [0.313, 0.832] | 0.498 [0.200, 0.798] | 0.576 [0.240, 0.894] | 0.812 / 0.722 (18) | 0.698 / 0.776 (434) |
| Fees / charges / refund | 15 (≈17 of 300) | 15 | 15 | 12 | 0.800 [0.548, 0.930] | 0.800 [0.548, 0.930] | 0.739 [0.508, 1.000] | 0.789 [0.559, 1.000] | 0.857 / 0.667 (9) | 0.777 / 0.780 (450) |
| Any unmet need (not none) | 28 (≈39 of 300) | 28 | 33 | 22 | 0.667 [0.496, 0.802] | 0.786 [0.605, 0.898] | 0.653 [0.480, 0.805] | 0.783 [0.632, 0.927] | — | — |

- ⚠ thin = fewer than 5 human positives: descriptive only; the CIs are very wide.
- test_human was sampled by app and stars, not by signal, so it holds few rare positives. The A5e keyword scan found no test_human review naming SAMA or another outside authority, so SAMA will most likely have no positives (recall n/a).
- CV out-of-fold numbers come from the training pool, which was enriched for rare classes: precision there is higher than in the population, and recall is the more transferable number.

## 6. Per-class detail (A6 vs Jyad, evaluation view, weighted)

**Main problem** (`friction`)

| Class | Jyad support (raw / weighted) | A6 predicted | Both | Precision | Recall | F1 [95% CI] |
|---|---|---|---|---|---|---|
| login_otp_nafath_lock | 18 / 27.0 | 20 | 13 | 0.640 | 0.768 | 0.698 [0.516, 0.850] |
| transfer_payment_card_fail | 10 / 12.5 | 12 | 6 | 0.498 | 0.576 | 0.535 [0.230, 0.771] |
| app_crash_slow_bug | 51 / 78.4 | 53 | 43 | 0.819 | 0.846 | 0.832 [0.746, 0.900] |
| fees_charges_refund | 15 / 17.4 | 15 | 12 | 0.739 | 0.789 | 0.763 [0.573, 0.921] |
| credit_decision_limit | 1 / 1.0 | 1 | 1 | 1.000 | 1.000 | 1.000 [1.000, 1.000] |
| customer_service_unresolved | 5 / 7.5 | 3 | 3 | 1.000 | 0.661 | 0.796 [0.000, 1.000] |
| feature_missing_request | 22 / 32.3 | 21 | 16 | 0.771 | 0.722 | 0.745 [0.577, 0.873] |
| other_problem | 31 / 47.9 | 26 | 21 | 0.823 | 0.680 | 0.745 [0.606, 0.852] |
| no_problem | 47 / 76.0 | 49 | 46 | 0.954 | 0.978 | 0.966 [0.927, 0.994] |

**Leaving?** (`churn_intent`)

| Class | Jyad support (raw / weighted) | A6 predicted | Both | Precision | Recall | F1 [95% CI] |
|---|---|---|---|---|---|---|
| exit_intent | 12 / 13.9 | 14 | 11 | 0.753 | 0.928 | 0.831 [0.624, 0.965] |
| frustrated_staying | 118 / 177.0 | 116 | 110 | 0.952 | 0.937 | 0.944 [0.914, 0.970] |
| satisfied | 70 / 109.1 | 70 | 65 | 0.936 | 0.932 | 0.934 [0.891, 0.970] |

**Competitor comparison** (`competitor`)

| Class | Jyad support (raw / weighted) | A6 predicted | Both | Precision | Recall | F1 [95% CI] |
|---|---|---|---|---|---|---|
| any_comparison | 20 / 24.0 | 22 | 18 | 0.764 | 0.887 | 0.821 [0.677, 0.926] |
| none | 180 / 276.0 | 178 | 176 | 0.990 | 0.976 | 0.983 [0.971, 0.994] |

**Unmet need** (`unmet_need`)

| Class | Jyad support (raw / weighted) | A6 predicted | Both | Precision | Recall | F1 [95% CI] |
|---|---|---|---|---|---|---|
| instant_finance_bnpl | 6 / 7.4 | 6 | 5 | 0.796 | 0.865 | 0.829 [0.467, 1.000] |
| cheaper_fx_international_transfer | 2 / 3.3 | 5 | 2 | 0.427 | 1.000 | 0.599 [0.000, 1.000] |
| cards_cashback_rewards | 1 / 1.6 | 1 | 0 | 0.000 | 0.000 | 0.000 [0.000, 0.000] |
| limits_bills_autopay_controls | 7 / 8.8 | 9 | 4 | 0.429 | 0.594 | 0.498 [0.160, 0.762] |
| other_need | 12 / 17.9 | 12 | 5 | 0.399 | 0.384 | 0.392 [0.143, 0.617] |
| none | 172 / 261.0 | 167 | 161 | 0.967 | 0.938 | 0.952 [0.927, 0.973] |

**Escalation (SAMA)** (`escalation`)

| Class | Jyad support (raw / weighted) | A6 predicted | Both | Precision | Recall | F1 [95% CI] |
|---|---|---|---|---|---|---|
| mentions_sama_or_formal_complaint (thin) | 0 / 0.0 | 0 | 0 | n/a | n/a | n/a |
| none | 200 / 300.0 | 200 | 200 | 1.000 | 1.000 | 1.000 [1.000, 1.000] |

**Sharia / hidden fees** (`sharia_fee_transparency`)

| Class | Jyad support (raw / weighted) | A6 predicted | Both | Precision | Recall | F1 [95% CI] |
|---|---|---|---|---|---|---|
| sharia_compliance_concern (thin) | 1 / 1.0 | 0 | 0 | n/a | 0.000 | 0.000 [0.000, 0.000] |
| hidden_or_unclear_fees | 2 / 2.0 | 5 | 1 | 0.179 | 0.500 | 0.264 [0.000, 0.691] |
| none | 197 / 297.0 | 195 | 194 | 0.997 | 0.988 | 0.992 [0.984, 0.998] |

## 7. Inputs and reproducibility

| Input | File | sha256 (first 16) |
|---|---|---|
| verify_set | `verify_set.jsonl` | `4f8a76deb831a7b3` |
| prefill | `verify_prefill_opus.jsonl` | `4edece1259cbb7c8` |
| verified | `human_verified.jsonl` | `76c614adc97b1437` |
| predictions | `a6_test_human_predictions.parquet` | `c9e91709b02e8456` |

Re-run: `.venv\Scripts\python.exe -I -X utf8 scripts\score_verified.py`. All numbers are also in `human-verification.json`.
