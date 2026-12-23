# AUDIT-F: audit of A6, the multi-task MARBERTv2 review classifier

- Date: 2026-12-23. Auditor: AUDIT-F, an independent Claude Opus 5.5 agent at max effort, following `docs/AUDIT-BRIEF.md`.
- Scope:
  - `work-logs/A6-finetune.md` (§11 holds the results);
  - `scripts/a6/`;
  - `models/a6/20261223-071506/`;
  - `work-logs/AUDIT-L.md`.
- Rules followed:
  - **Compute.** CPU only, with the GPU hidden (`CUDA_VISIBLE_DEVICES=-1`). No pod was created and nothing was trained.
  - **Python.** `.venv\Scripts\python.exe -I`. Scratch work went in `%TEMP%\claude\…\scratchpad\AUDIT-F\`.
  - **Models.** No non-Claude model was used.
  - **Privacy.**
    - Nothing was published or uploaded.
    - Review text appears below only as short masked fragments «…». Reviews are named by the first 10 characters of `review_uid`.
    - `human_labels.jsonl` was only checked for existence. No test_human label was read.
    - test_human *text* was read only inside the near-duplicate computation (§1), which printed nothing.
- Every number below was recomputed by my own code (`work-logs/AUDIT-F-artifacts/scripts/`). Where I reused A6 code, the text says so.

## Verdict: **PASS-WITH-FIXES**

**What is sound.** The model, the evaluation and the corpus file are sound, and they reproduce exactly.
- There is no leakage: not from test_human or its near-duplicates, and not from test_silver into selection or calibration.
- Every metric in A6 §11 recomputes to 4 decimals with independent code.
- The saved fp16 model re-scores 500 random corpus rows on CPU with argmax agreement of 0.998 to 1.000.

**What needs fixing.** The fixes are all about *how the corpus predictions are used*. No A6 artefact needed changing, and none was changed.

1. **Population precision is lower than the silver and CV figures suggest**, for two of the four rare classes the marts need.
   - My blind spot check of never-labelled reviews gave argmax precision of:
     - SAMA escalation **0.65** [0.47, 0.80];
     - praises_or_moving_to_competitor **0.64** [0.42, 0.81];
     - active_quit 0.73 [0.58, 0.84] (0.93 at P > 0.75);
     - transfer_payment_card_fail 0.85 [0.64, 0.94] (1.00 at P > 0.75).
   - The errors are systematic, and they are exactly the rubric's negative examples (§4.4).
2. **Expected counts (Σ calibrated p) are biased upward for rare classes.**
   - Temperature scaling fixes top-label confidence, not class priors.
   - On val+test_silver, Σp exceeds the silver count by 1.3× to 3.7×: active_quit 1.34×, sharia concern 2.7×, considering 3.5×, SAMA 3.7×.
   - On the corpus, 202 of the 364 "expected" SAMA events come from the 137k rows with p < 0.1.
   - Do not use Σp for rare classes (§5).
3. **The migration matrix cannot come from A6 alone.**
   - The model has no `competitor_app_key` output.
   - The competitor false positives are mostly reviews that *name another bank or brand*: a transfer destination or source, a merchant, or an own legacy brand. An alias regex would keep them.
4. **Reporting (minor).**
   - The headline CI [0.720, 0.879] is driven by one test row (§2).
   - considering_switch and prefers_this are listed in the corpus shares without a caveat.

## 1. Leakage, splits and uids (task 1)

| check | method | result |
|---|---|---|
| splits are well-formed | `splits.parquet` | 142,911 unique uids: train_pool 137,715 · train_label_set 4,000 · val 600 · test_human 300 · test_silver 250 · eval_dup_excluded 46 |
| no dup group spans two splits | group × split family | **0** groups span more than one of {test_human, test_silver, val, train}. 29 groups pair an eval representative with its own `eval_dup_excluded` siblings, as designed: test_human 7 groups / 8 siblings, test_silver 7 / 18, val 15 / 20 |
| corpus file = usable minus exclusions | uid sets | **142,603 = 142,911 − 300 test_human − 8 siblings, exactly**. Uids unique, `split` column equal to splits.parquet, 0 test_human or sibling uids |
| training and eval files | silver/final, all 7 `preds.npz`, CV OOF | silver/final has 4,850 uids = train_label_set ∪ val ∪ test_silver. The npz val/test uids are exactly val (600) and test_silver (250), disjoint, for all 6 runs and the ablation. CV OOF has 4,600 = train_label_set ∪ val, each once, 920 per fold, 0 test_silver, 0 test_human. `test_human_local` has 308 rows, the 300 plus 8 siblings, with 0 overlap with the corpus file |
| labels used = frozen labels | per-file sha256; label replay | The 25 silver/final hashes equal `logs/bundle_manifest.json` (25/25). **0 mismatches** between the labels in the run artefacts (4,600 OOF + 850 val/test) and today's files. Both AUDIT-L fixes (`242c7847ad`, `ab3bbc171d` → other_problem) are present. The quoted fingerprint `3e9e8da8fdc4879d` could not be reproduced because its formula is not documented. The per-file check above makes it redundant |
| near-duplicates of test_human, recomputed on **current** text (post re-clean) | exact 5-gram Jaccard of `ar_text.dedup_key`, brute force over all 123,265 keys (not LSH) | test_human vs train_label_set, val and test_silver: **0 twins at ≥ 0.7**. vs train_pool: 0 at ≥ 0.8; 7 at 0.7–0.8. Those 7 train_pool rows are unlabelled and sit in the corpus file only, not in training or val |
| eval rows vs training rows | same | test_silver vs train_label_set: 0 at ≥ 0.7. val vs train_label_set: 1 at ≥ 0.7, 0 at ≥ 0.8. The AUDIT-D LSH misses (≥ 0.8 twins in train_pool: test_silver 2, val 3) are unlabelled, so they do not touch training |
| AUDIT-D D6 sensitivity (A6 did not report it) | headline without the 11 test_silver rows in `eval_neardup_flags.csv` | **0.765** vs 0.767: no effect |
| test_silver never used for selection or calibration | code read (`train.py`, `aggregate.py select`, `run_pod.sh`) and replay from npz | Encoder = mean **val** headline (MARBERTv2 0.7872 vs jeb 0.7743). Seed = best val (s2026, 0.7881). E\* = median val best epoch (7). Temperatures on val. CV pool = train + val. The T = 1 fallback rule depends on val composition only. Test enters only the reports and the informational paired comparisons |

The dedup and split logic in `make_splits.py` (exact key, then MinHash/LSH with exact-Jaccard verification, union-find, one representative per group, leftovers to `eval_dup_excluded`) is sound.
- Its only weakness is LSH false negatives, which AUDIT-D already found.
- My brute-force recomputation on post-clean text finds no new cross-split twin at ≥ 0.8.
- The unique-key count drops by only 1 (123,266 → 123,265).

## 2. Metrics recomputed from the saved predictions (task 2)

Independent code (`f2_metrics.py`, `f3_paired.py`):
- sklearn `f1_score(labels=…, zero_division=nan)`;
- my own eval-view mapping, built from `label_schema.json`;
- an explicit per-bin ECE loop;
- my own bootstrap seeds.

| head | macro-F1 A6 → audit | 95% CI (exact replay of A6's seed → independent seed 777) | acc · ECE before→after · NLL before→after |
|---|---|---|---|
| friction (9) | 0.7822 → **0.7822** | [0.694, 0.842] → [0.697, 0.844] | 0.804 · 0.089→0.049 · 0.707→0.649, all identical |
| churn (exit_intent, frustrated, satisfied) | 0.9353 → **0.9353** | [0.877, 0.970] → [0.878, 0.970] | identical |
| competitor (any_comparison, none) | 0.9053 → **0.9053** | [0.820, 0.970] → [0.811, 0.968] | identical |
| unmet (6, SME→other_need) | 0.7122 → **0.7122** | [0.550, 0.837] → [0.546, 0.838] | identical |
| sharia (hidden, none) | 0.4980 → **0.4980** | [0.495, 1.000] → [0.495, 1.000] | identical |
| **headline** | 0.7666 → **0.7666** | [0.720, 0.879] → [0.720, 0.883] | non-ambiguous (n = 190) 0.7972, identical |

- **Per-class P/R/F1 and supports.** 0 mismatches over every eval-view class.
- **Headline exclusions are as A6 says:**
  - escalation has no macro (only `none` remains);
  - SAMA and sharia_compliance_concern are thin and left out;
  - quit + considering → exit_intent;
  - praises + prefers → any_comparison;
  - SME → other_need.
- **The headline CI is an artefact (minor).**
  - 39.4% of resamples do not contain the single hidden-fee test row (theory: e⁻¹). In those resamples the sharia term jumps from 0.50 to about 1.0, so the CI is bimodal:
    - resamples *with* the row: [0.718, 0.797];
    - resamples *without* it: [0.727, 0.895].
  - A6 explains this in §11.4, but the headline is quoted elsewhere with [0.720, 0.879] alone (status line, ORCHESTRATION.md).
  - Quote the 4-head mean **0.834 [0.775, 0.874]** beside it.
- **Paired bootstrap, MARBERTv2 minus jeb** (test, seed means):
  - −0.0096 [−0.063, 0.015], P(diff > 0) = 0.16, reproduced to 3 d.p.;
  - without the sharia term: −0.012 [−0.046, 0.021];
  - val +0.013.
  - The encoders are equivalent within noise. The val-only selection rule was applied correctly.
- **Fine-tuned vs zero-shot jeb:**
  - +0.609 [0.563, 0.729] with my seed (A6: [0.562, 0.724]); P = 1.00.
  - The zero-shot output is degenerate as claimed: friction is app_crash for 100% of rows, escalation SAMA for 100%, sharia never `none`, churn considering 66%.
- **CV thin-class table** (5 classes): identical. Extra classes from the same OOF:
  - active_quit P 0.79 / R 0.80;
  - praises P 0.82 / R 0.83;
  - transfer P 0.70 / R 0.78.
  - A6's breakdowns also reproduce: considering → quit 23 / frustrated 14; hidden → none 52; hidden-predicted rows are `none` 43 times.
- **Other A6 numbers that reproduce:**
  - fp16 artefact on test_silver: 0.768; 1 row flips each on friction and churn.
  - Text-only ablation: +0.014 [−0.010, 0.038].
  - Every run's val and test headline.

## 3. Calibration (task 3)

- **The temperatures are sane.**
  - Refitting on val logits gives friction 1.372, churn 1.268, competitor 1.016, unmet 1.244 and sharia 1.016. These are identical to A6's: mild over-confidence, corrected.
  - Val NLL improves: friction 0.646 → 0.599, churn 0.241 → 0.229, unmet 0.339 → 0.325.
  - Test top-label ECE improves for friction, churn and unmet, and is flat for competitor and sharia.
- **Two cross-checks.**
  - NLL-optimal T on the CV fold models' OOF: 1.47, 1.20, 1.21, 1.31 and 1.16. These point the same way. The fold models trained 7 epochs, so they are more over-confident.
  - Val reweighted to the population's app × star mix (ESS 217): T = 1.33, 0.95, 0.95, 1.25 and 1.01. Population-weighted test ECE at the shipped T is 0.065, 0.046, 0.027, 0.033 and 0.006. The changes are small, so there is no reason to refit.
- **The escalation T = 1 fallback is justified, but its probabilities are not population probabilities.**
  - Val has 1 SAMA row, so NLL falls monotonically as T → 0. The fit reaches the 0.05 bound, and val NLL there is 0.0000 against 0.0040 at T = 1. The fit is degenerate, and 0.05 would have saturated every corpus probability.
  - On the 54 OOF positives the NLL-optimal T is 0.78, so T = 1 is reasonable *in distribution*. OOF reliability at T = 1, as mean p → observed rate: 0.17 → 0.13, 0.39 → 0.38, 0.63 → 0.43, 0.86 → 0.57, 0.97 → 0.92.
  - In the population (prevalence about 0.1%), however, precision at P ≥ 0.75 is only 0.73 (§4.4). Σp is 364 against 143 argmax rows.
- **Class-wise calibration-in-the-large is poor for rare classes.**
  - Neither A6's metrics nor its top-label ECE can show this: top-label ECE measures confidence in the predicted class, not the total probability mass a rare class receives across the corpus.
  - Counts on val + test_silver (850 rows), silver vs argmax vs Σ calibrated p:

    | class | silver | argmax | Σp | Σp / silver |
    |---|---|---|---|---|
    | app_crash_slow_bug | 219 | 205 | 210.2 | 0.96 |
    | transfer_payment_card_fail | 46 | 51 | 48.2 | 1.05 |
    | instant_finance_bnpl | 31 | 28 | 31.3 | 1.01 |
    | praises_or_moving | 48 | 48 | 54.0 | 1.13 |
    | active_quit | 28 | 30 | 37.6 | **1.34** |
    | fees_charges_refund | 41 | 52 | 58.5 | 1.43 |
    | credit_decision_limit | 16 | 19 | 23.4 | 1.46 |
    | sharia_compliance_concern | 5 | 10 | 13.4 | **2.7** |
    | considering_switch | 4 | 4 (0 correct) | 13.9 | **3.5** |
    | SAMA escalation | 1 | 1 | 3.7 | **3.7** |

  - The cause is enriched training plus √-inverse class weights, which push mass toward rare classes. A single per-head temperature cannot remove that.
  - On the 137k-row corpus the long tail dominates. For SAMA, 137,376 rows with p < 0.1 (median p 0.0003) contribute 202 expected events, against 143 argmax rows.

## 4. Corpus predictions (task 4)

### 4.1 Integrity

| check | result |
|---|---|
| file hashes | Parquet sha256 equals its sidecar. `out/SHA256SUMS` verifies 34/34. The model sha256 equals `a6_config.json` |
| probabilities and labels | On every head, probabilities sum to 1 (to 1e-5), the label is the argmax, conf is the max, and there is no NaN |
| row count | 142,603, which matches the usable reviews minus the exclusions (§1) |
| same input, same output | Only 6 friction groups out of 125,105 (dedup-key × app × stars) get more than one class. These are near-ties from punctuation, emoji or bf16 |

### 4.2 Per-app, per-month and template sanity (train_pool, 137,715 rows)

- **Per app: no app has more than 50% of any non-default class.** The largest cells are plausible and match AUDIT-L's silver per-app profile:
  - transfer_payment_card_fail: barq 20.4%, urpay 17.6%, tiqmo 10.2%;
  - fees: tiqmo 12.0%;
  - BNPL need: tamara 8.7%, tabby 6.6%;
  - FX need: d360 8.9%, barq 7.2%;
  - sharia concern: tabby and tamara 1.2–1.3%, every other app ≤ 0.2%.
- **No template spikes.** For every rare class, the 5 most frequent dedup keys cover ≤ 3.5% of its predictions (SAMA 3.5%, prefers 2.7%, everything else ≤ 2.1%).
- **Monthly spikes** (share > 3× the class median, with month n ≥ 300) are all explained:

  | spike | cause | verdict |
  |---|---|---|
  | app_crash 2022-10 (50.5%) and 2022-11 (42.4%) | SNB: 4,554 reviews in 2022-10 against about 150 a month before; crash share 57% against 19% in other months | I read 8 of them: 7 are real crash/slow complaints and 1 is an A7-type forced-update annoyance. **A genuine event** (SNB app migration) |
  | FX need 2025-08 (4.4%) and 2025-09 (8.8%) | barq 28% (380 rows) against 4% in other months; d360 24% | I read 8: **8/8 ask for Yemen transfers to come back**, which the rubric labels FX. **A genuine event** (corridor removed) |
  | customer_service from 2025-08 | barq 6.1% and urpay 8.6%; barq grew to 12–15% of all reviews | mostly app mix |
  | BNPL need and sharia concern 2021–2022 | 2021 reviews are 78% tabby + tamara; within tabby, sharia 4.9% against 1.1% later | app mix plus an early-BNPL riba theme |

- **App mix drifts hard over time.** The share of reviews per year is dominated by one or two apps:
  - 2020: 98% SAB;
  - 2021: 51% tabby, 27% tamara;
  - 2022: 48% SNB;
  - 2024: 41% al_rajhi.

  **National class-share series before 2025 mostly measure app mix.** Use per-app series, or the COMMON (2025-03-01..2026-11-30) or ROBUST window.

### 4.3 Spot check: design

- 176 **train_pool** rows: unlabelled population rows that the model never trained on.
- **Blind labelling.** I labelled all six heads from app, stars and masked text only, under rubric v1.3, *before* unblinding. Then I adjudicated every disagreement as:
  - **model-wrong**: the rubric clearly gives my label;
  - **ambiguous**: the text supports both readings.
- Strata:
  - **60 simple random rows**;
  - **25 rows for each of the 4 mart classes**, drawn from the argmax predictions: 15 with calibrated P ≥ 0.75 and 10 with P < 0.75. Precision is weighted to the population by stratum, with N_h from the corpus, and given a stratified Wilson CI;
  - **16 spike probes** (§4.2).
- Labels (no text) are in `AUDIT-F-artifacts/spotcheck_blind_labels.csv`.

Random 60, model vs my blind label, with Wilson 95% CIs:

| head | agreement |
|---|---|
| friction | **54/60 = 0.90 [0.80, 0.95]**. Of the 6 disagreements, 3 are model-wrong (praise-only text at 1★ labelled other; customer service labelled fees at p = 0.32; Samsung Pay absence labelled other) and 3 are ambiguous (A7 vs TB13; abroad-login vs crash; a multi-issue review) |
| churn | 58/60 = 0.97 [0.89, 0.99] |
| competitor | 59/60 = 0.98 [0.91, 1.00]. The 1 miss is «[review fragment removed]», which is prefers_this |
| unmet, escalation, sharia | 60/60 each (almost all `none`) |
| all six heads | 52/60 = 0.87 [0.76, 0.93] |

### 4.4 Per-class precision in the population (the classes the marts use)

| class (train_pool argmax N) | P ≥ 0.75 stratum | P < 0.75 stratum | **argmax precision, strict** [95% CI] | lenient (ambiguous = correct) |
|---|---|---|---|---|
| **SAMA escalation** (143: 107 + 36) | 11/15 = 0.73 [0.48, 0.89] | 4/10 [0.17, 0.69] | **0.65 [0.47, 0.80]** | 0.72 [0.55, 0.85] |
| **active_quit** (1,914: 1,291 + 623) | **14/15 = 0.93 [0.70, 0.99]** | 3/10 [0.11, 0.60] | **0.73 [0.58, 0.84]** | 0.79 [0.63, 0.90] |
| ↳ as exit_intent (quit or considering) | **15/15 [0.80, 1.00]** | 5/10 | 0.84 [0.71, 0.92] | 0.87 [0.73, 0.94] |
| **praises_or_moving_to_competitor** (3,690: 2,980 + 710) | 10/15 = 0.67 [0.42, 0.85] | 5/10 [0.24, 0.76] | **0.64 [0.42, 0.81]** | 0.71 [0.49, 0.86] |
| **transfer_payment_card_fail** (6,260: 3,027 + 3,233) | **15/15 = 1.00 [0.80, 1.00]** | 7/10 [0.40, 0.89] | **0.85 [0.64, 0.94]** | 0.90 [0.69, 0.97] |

At P ≥ 0.9:
- SAMA 6/8;
- quit 8/8;
- praises 7/11;
- transfer 8/8.

For comparison, the enriched CV gave SAMA 0.75, quit 0.79, praises 0.82 and transfer 0.70. **Population precision is lower for SAMA and praises** because their typical false positives are rare in the heuristic-enriched training data.

The false positives are systematic, and they are the rubric's own negative examples.

- **SAMA (8 model-wrong, 2 ambiguous of 25):**
  - a complaint with no outside body named: «[review fragment removed]» `8e70c6405a`, «[review fragment removed]» `2de0c410e8`, and one more;
  - a complaint to the bank itself;
  - urging *others* to complain: «[review fragment removed]» `12a71d8716` at **p = 0.99**, and «[review fragment removed]» `e6991e45b1`;
  - SIMAH «سمة» named as the credit bureau;
  - «البنك الدولي» in an agent's reply.
- **praises_or_moving (8 model-wrong, 2 ambiguous):**
  - another bank as a **transfer destination or source**: «[review fragment removed]» `c528d226f1`, and a Riyad → stc transfer at p = 0.97 `aafbf1572b`;
  - **own legacy brands**: Alawwal in a SAB review (p = 0.98, `d68177ece8`) and QuickPay in an SNB review;
  - a merchant (Amazon);
  - "alternative channels" inside a device-security error message (`8e275781d1`, p = 0.78);
  - advice to leave, or a complaint, that names no other provider (2 rows).
  - Ambiguous: "there are a thousand other banks", a rubric gap (AUDIT-L D4).
- **active_quit (4 model-wrong, 2 conditional, 2 ambiguous):** all errors sit in the P < 0.75 stratum.
  - deleting the *review* rather than the app;
  - a resolved problem with a past intention to leave (A8);
  - advice to others (A9);
  - conditional threats, which are considering_switch and are correct as exit_intent.
- **transfer_payment_card_fail (2 model-wrong, 1 ambiguous):** all in the P < 0.75 stratum. A finance refusal (should be credit) and an unauthorised debit (should be fees).

**SAMA recall probe.**
- 20 train_pool rows name an outside body *and* use a complaint word, yet have P(SAMA) < 0.5. I read 15 of them: 6 are clear misses and 2 are borderline (`sama_recall_probe.csv`).
- Three of the clear misses say the complaint *was escalated to SAMA or the Central Bank*, at p = 0.03–0.13.
- Four misses sit at p = 0.44–0.49.
- CV recall is 0.80, so expect recall of about 0.7–0.8 in the population.

**Competitor recall.** Among the 100 rare-class rows, the model missed 4 praises_or_moving rows, including two explicit named comparisons (stc pay and barq better, p = 0.01 and 0.30).

**Rough prevalence in train_pool,** computed as n_argmax × spot-check precision / CV recall:

| class | estimated count | share |
|---|---|---|
| SAMA | about 116 | 0.08% |
| active_quit | about 1,740 | 1.3% |
| praises_or_moving | about 2,820 | 2.0% |
| transfer_payment_card_fail | about 6,800 | 5.0% |

- A6's "read rare-class shares as upper bounds" holds for the first three, but not for transfer.
- Labelled rows inside the corpus file carry near-silver predictions. For example, 57 of the 200 corpus rows with P(SAMA) ≥ 0.5 are not train_pool rows, and almost all of them are labelled rows.

## 5. Thresholds and aggregation per mart (task 5)

Two general rules:
- **Use Σ calibrated p (expected counts) only for common classes** (crash, login, transfer, no_problem, frustrated/satisfied, unmet as a whole). There Σp/silver is 0.96–1.07.
- **For rare classes, use thresholded counts and treat them as an index.**
  - Or correct them: count × precision / recall from the table in §4.4.
  - Never use Σp for SAMA, considering, sharia, credit, fees or prefers.

| mart metric (plan) | head / class | recommended rule | evidence | caveat to show |
|---|---|---|---|---|
| **Weekly rage-quit index** ("P > 0.75, as rates") | churn active_quit | **Keep P(active_quit) > 0.75.** Rate = count / all reviews, per app-week. Secondary series: exit intent, P(quit) + P(considering) > 0.75 (2,076 rows against 1,291) | Population precision 0.93 [0.70, 0.99] at > 0.75. CV at > 0.75: P 0.88, R 0.66. Exit intent at > 0.75: CV P 0.92, R 0.80 | An index, not prevalence: it under-counts by about 20–35%. Per-app weekly counts are small, so use 4-week rolling windows, n ≥ 200 reviews per cell and Wilson CIs. Never show considering_switch alone (0/4 correct on val+test) |
| **Post-update spike delta** (14 d after vs 30 d before) | friction app_crash (+ login) | Mean calibrated probability Σp/n per app in each window; argmax share as a robustness check | Common class: Σp/silver 0.96; friction ECE 0.049; test F1 0.82; random agreement 0.90 | Report n and a bootstrap CI per window (≥ 50 reviews each). Some forced-update annoyances land in crash (A7/TB13 overlap, AUDIT-L D3) |
| **Bank → fintech migration matrix + Sankey** | competitor praises_or_moving + destination | **Not from the model alone.** Candidates: P(praises) ≥ 0.9 **and** churn argmax ∈ {quit, considering} **and** exactly one alias hit that is not an own brand (750 train_pool rows pass the first two filters). Then one Claude verification pass under rubric §4 before display | Population precision 0.64 [0.42, 0.81]; at P ≥ 0.9, 7/11. The FPs carry bank names (transfer destinations, own brands), so the alias regex keeps them. praises ∧ exit-churn: 16/17 competitor-correct [0.73, 0.99] | Label it "stated moves and comparisons in reviews", not market flows. The model has no destination output (`competitor_app_key`) |
| **Top unmet needs per bank (NBO)** | unmet_need | Argmax share per bank; n ≥ 300 reviews per bank | Test macro-F1 0.71; Σp/silver 1.01 (BNPL) and 1.08 (FX); random 60/60 | sme_merchant_tools is not modelled. cards_cashback is weakest (test F1 0.40, n = 2). The barq/d360 FX spike in Aug–Sep 2025 is real (the Yemen corridor) |
| **Regulatory escalation flag** | escalation SAMA | **Never publish model counts.** Candidate set = P(SAMA) ≥ 0.4 **and** a named-body regex (`f7_thresholds.py`): 157 corpus rows. Add regex-only "filed with [body]" hits for recall. **Verify every candidate** (Claude Opus under rubric §6, or Jyad) before it reaches a mart | Argmax precision 0.65 [0.47, 0.80]. The gate keeps 20/27 sample positives, 16 of them true (0.80 [0.58, 0.92]), and drops only false positives. It matches 47/54 silver positives (0.87). Σp is 2.5× the argmax count | T = 1, so the probabilities are not calibrated. Expected recall is about 0.7–0.8 |
| **Tab 3 bridge** (salary/Ramadan peaks vs payment-failure spikes) | friction transfer_payment_card_fail | Weekly Σp/n **per app**, combined with fixed app weights inside the COMMON window. Argmax share as a robustness check. P > 0.75 only when a high-precision list is needed (precision 1.00, CV recall 0.57) | Σp/silver 1.05; argmax precision 0.85 [0.64, 0.94] | Wallets dominate this class, and barq's share of reviews went from 2.3% (2024) to 14.6% (2026). Without per-app normalisation, the "spikes" are app mix |

**Heads safe to show in the app**

| head | safe? | caveat |
|---|---|---|
| friction (9 classes) | **yes** | Test macro-F1 0.78; population agreement about 0.90–0.95. `other_problem` is weakest (F1 0.68); credit and CS rest on small n |
| churn: satisfied / frustrated | **yes** | none |
| churn: active_quit or exit intent | **yes, at P > 0.75** | an index, not prevalence |
| churn: considering_switch alone | **no** | merge it into exit intent |
| competitor "any comparison" share | **with caveat** | population precision about 0.64–0.71 |
| competitor prefers_this, migration flows | **no** | unless verified |
| unmet_need | **yes** | aggregate shares only; SME not modelled |
| escalation | **no** | verified flags only |
| sharia: concern | **caveat** | BNPL apps only. CV P 0.90 on enriched data, but 5/10 on population-like rows |
| sharia: hidden fees | **no** | CV F1 0.29 |

## 6. Reproducibility (task 6)

- **Sample.** 500 simple-random corpus rows, plus 100 rows predicted as one of the 4 mart classes. Re-scored locally on CPU (GPU hidden) from the saved fp16 `model.safetensors`, in two independent ways:
  - (a) **my own re-implementation from `a6_config.json`** (transformers + safetensors only: meta prefix, pair encoding, mean pooling, linear heads, per-head T);
  - (b) A6's `predict_frame`.
- **(a) vs (b): identical** (max |Δp| = 0.0). The documented spec is complete.
- **vs the pod's corpus file, on the 500 random rows:**
  - argmax agreement: competitor, escalation, sharia and churn **1.000**; friction and unmet **0.998**. Both differences are the same single row, a near-tie with pod top-2 margins of 0.005 and 0.007;
  - max |Δp| is 0.015; the 99th percentile is ≤ 0.005.
- **On the 100 rare rows:** 100% agreement. The cause of the tiny differences is GPU bf16 autocast vs CPU fp32. Results are in `rescore_cpu_vs_pod.csv`.

## 7. Verified claims (A6 → how → result)

| claim | how verified | result |
|---|---|---|
| test_human + 8 siblings never uploaded or predicted on the pod | uid sets of the corpus file, npz, OOF and bundle manifest | ✅ 0 in every pod artefact |
| corpus = 142,603 (137,715 + 4,850 + 38) | splits arithmetic | ✅ exact |
| selection on val only; MARBERTv2 s2026; E\* = 7 | replay from npz | ✅ |
| test headline 0.767 [0.720, 0.879]; per-head table §11.4 | independent sklearn recompute + replay | ✅ identical (CI caveat in §2) |
| MARBERTv2 − jeb = −0.010 [−0.063, 0.015] | own bootstrap | ✅ |
| fine-tuned − zero-shot = +0.609 [0.562, 0.724] | own bootstrap | ✅ +0.609 [0.563, 0.729] |
| CV thin-class table §11.6 | recompute from OOF + Wilson | ✅ identical |
| T per head; escalation fallback only | refit on val logits; val minority counts (452/213/35/100/1/15) | ✅ |
| ECE/NLL before → after | per-bin loop | ✅ identical |
| fp16 artefact: 1 flip each for friction and churn; 0.768 | recompute from the corpus file | ✅ |
| text-only ablation +0.014 [−0.010, 0.038] | own bootstrap | ✅ |
| CPU vs pod near-identical | 500 + 100 rows, two implementations | ✅ (§6) |
| labels = silver/final after AUDIT-L | per-file sha256 + label replay | ✅ (fingerprint formula undocumented) |
| corpus shares §11.8 | recount | ✅; rare-class caveats in §3 and §4.4 |
| "rare-class shares are upper bounds" | spot check / CV recall | ⚠️ true for SAMA, quit and praises; not for transfer |

## 8. Defects

| id | severity | defect | evidence | fix |
|---|---|---|---|---|
| F1 | **major** (downstream) | "Calibrated" probabilities over-state rare classes, so expected counts are biased 1.3–3.7× upward. Temperature scaling corrects confidence, not the class priors shifted by enriched training and class weights | §3 table; corpus Σp/argmax: SAMA 2.55, considering 2.27, credit 1.73, sharia 1.77, quit 1.35 | **Recommended:** the §5 rules (no Σp for rare classes; thresholds or precision/recall correction). Describe the probabilities as "top-label calibrated". Optional later fix: a per-class bias (prior) correction fitted on human-verified data. Not applied |
| F2 | **major** (downstream) | Population precision of mart classes is below the silver/CV figures: SAMA 0.65, praises 0.64, active_quit 0.73 (argmax), with systematic rubric-negative false positives | §4.4; `spotcheck_blind_labels.csv` | **Recommended:** the §5 thresholds, the named-body gate and a verification pass for escalation and migration. Not applied |
| F3 | **major** (gap for A8b) | The migration matrix needs a destination app, which the model does not predict. The competitor false positives carry bank names, so an alias regex cannot separate them | §4.4, §5 | **Recommended:** the candidate filter + Claude verification pass, or present the matrix as verified "stated moves" only |
| F4 | minor | The headline CI [0.720, 0.879] is driven by one test row: 39% of resamples drop it and the sharia term goes from 0.50 to about 1.0 | §2 | **Recommended:** quote the 4-head mean 0.834 [0.775, 0.874] beside it in the status line and ORCHESTRATION.md |
| F5 | minor | considering_switch (val+test: 0/4 correct; CV F1 0.51) and prefers_this (0 test support) are listed in the corpus shares without a caveat | `summary.md`, §11.8 | **Recommended:** report only the merged exit_intent and any_comparison |
| F6 | minor | The AUDIT-D D6 near-duplicate sensitivity check was not reported | §1 | **Resolved here:** 0.765 vs 0.767, no effect |
| F7 | minor (docs) | The label fingerprint `3e9e8da8fdc4879d` is not reproducible; its formula is undocumented | §1 | Document the formula. The per-file hashes verify |

**There is no blocker.**
- No leakage.
- No logic bug in `scripts/a6/`.
- The paths I read line by line are sound: label spaces, metrics, bootstrap, temperature, CV folds, length batching, save/load, the predict path and the privacy assertions.

## 9. Changes made

- **No A6 script, model, prediction file, label or split was changed.**
- Added:
  - `work-logs/AUDIT-F.md`;
  - `work-logs/AUDIT-F-artifacts/`, containing:
    - `spotcheck_blind_labels.csv`: 176 rows of uid, design, stratum, model classes and confidences, my blind labels and the adjudication; no text;
    - `sama_recall_probe.csv`;
    - `rescore_cpu_vs_pod.csv`;
    - `corpus_distribution.txt`: counts and shares only;
    - `scripts/`: the audit scripts. Any Arabic in them is regex keywords only. They expect scratch inputs, so they document the method rather than run as is.
- The scratch files that held review text or dedup keys were deleted after this report was written.

## 10. Residual risks

1. **Same-family judging.** My blind labels are another Claude reading (Opus), so they inherit Claude blind spots. Each class has only n = 25, so the CIs are wide. The test_human VERIFY round remains the arbiter.
   - test_human is app- and star-stratified, so it will hold very few SAMA or praises positives.
   - Add a human check of a sample of *model-positive* rare predictions, like §4.4, before publishing those marts.
2. **Recall comes from the enriched CV.** Population recall may be lower: the recall probe found explicit "filed with the Central Bank" reviews at p ≈ 0.03–0.13, and the model missed named-competitor comparisons.
3. **Personal names survive masking.** Masked text can still contain personal names: one probe review carries a reviewer's full name, and another lists staff names. Regex masking cannot catch names, and these texts were in the uploaded `infer.parquet`. A6's "no residual PII pattern" claim is true only for patterns. Never display review text in the app.
4. **App mix drives time series.** Per-year app composition swings (98% SAB in 2020, 48% SNB in 2022), so national class-share series before 2025 are mostly composition.
5. **Mixed label quality inside the corpus file.** It mixes model predictions on the 4,850 labelled rows (near-silver quality; about 28% of the corpus SAMA positives) with predictions on unlabelled rows. Either use the silver labels for those rows consistently, or flag them.
6. **One spot-check sample.** The precision figures come from one sample of 25 per class. If A8b changes a threshold, re-estimate precision at the new operating point.
