# C1: churn-driver marts ("Why they leave", IBM voluntary / involuntary framing), 2026-12-23

Agent: C1 (Claude, Opus). Rules followed:
- `.venv\Scripts\python.exe -I`, with `sys.stdout.reconfigure(encoding="utf-8")`;
- scratch work in `%TEMP%\claude\…\scratchpad\C1`;
- no non-Claude model or external LLM. The IBM page was read once with Claude's own web fetch, using a generic prompt with no project data;
- nothing published or uploaded;
- aggregates only: no review text, user, review id or silver uid in any mart (privacy self-check in §5). The silver `notes` field is never read.

**Goal.** A "Why they leave" churn-drivers analysis in IBM's churn terms:
- which friction customers name (voluntary vs involuntary);
- which friction comes with a stated exit;
- which problem each app should fix first;
- two CX proxies;
- an honest list of what IBM-style churn analysis needs that review data cannot give.

**Parallel-safety.** I created only:
- `scripts/build_marts_churn_drivers.py`;
- seven `data/processed/marts/mart_churn_*.parquet` files (§2);
- this log.

No existing file was edited.
- The script registers no DuckDB view. It does not touch `finpulse.duckdb` (mtime still 18:32:22) or `docs/SCHEMA.md`.
- `build_duckdb.py` registers every parquet under `data/processed` as a view named after its file stem. The seven marts will therefore become views on its next run.
- No stem collides with another file. C2's marts are `mart_churn_alert_*`.
- I listed `data/processed/marts/` before and after each production run. The only differences are my seven files.
- A ready-to-paste SCHEMA entry and notes for the app section are in §10.

**Inputs (read-only; SHA-256 in §9).**
- A6 corpus predictions `models/a6/20261223-071506/out/predictions/a6_corpus_predictions.parquet` (142,603 rows), joined to `data/processed/reviews/reviews.parquet` on `review_uid`.
- `apps.csv`, for app names and app types.
- `scripts/common_window.py`. COMMON_WINDOW = Google Play, Arabic, usable reviews, 2025-03-01..2026-11-30. It holds 62,559 reviews from 18 apps.
- Silver labels `data/processed/labeling/silver/final/*.jsonl`: 4,850 rows. Only `review_uid`, `friction` and `churn_intent` are read.
- `data/processed/labeling/splits.parquet`, for the split and the selection stratum.
- The A6 5-fold out-of-fold predictions `models/a6/20261223-071506/cv/marbertv2_f0..f4/oof.parquet`.
- The final temperatures in `out/model/a6_config.json`.
- A8b's `mart_review_app_scorecard.parquet`, used for a cross-check only.
- Quality figures and aggregation rules quoted in the caveats come from `reports/human-verification.md` and `work-logs/AUDIT-F.md`.

## 1. Reproduce

```
.venv\Scripts\python.exe -I scripts\build_marts_churn_drivers.py
.venv\Scripts\python.exe -I scripts\build_marts_churn_drivers.py --out DIR --checks-json FILE
```

- The first command writes the 7 marts to `data\processed\marts`.
- The second writes them to another folder. It also writes a JSON manifest with the config, every check, the mart and input SHA-256 values, and package versions.
- A run takes about 75 s.
- The build is deterministic:
  - single-threaded BLAS;
  - seeded generators (`stable_seed`);
  - sorted rows;
  - zstd level 9;
  - no timestamps in the files.
- Every threshold is in `CONFIG` at the top of the script.

## 2. Marts

| mart | rows × cols | grain | holds |
|---|---|---|---|
| `mart_churn_friction_mix` | 96 × 55 | scope (app / app_type / market_pooled / market_app_mean) × group (involuntary / voluntary / other_problem / no_problem) | Share of problem reviews; share of quit and exit-intent reviews; exit rate inside the group. All with Wilson CIs. Also the `*_credit_as_involuntary` columns, and the difference vs the other apps (Newcombe CI, BH q). |
| `mart_churn_driver_models` | 150 × 51 | model × term (24 models) | Odds ratios with the primary CI and three alternative CIs; descriptive rate per term (Wilson CI); BH q; flags. |
| `mart_churn_driver_robustness` | 118 × 57 | comparison × outcome × row type × term | Population vs silver, silver vs same-rows model labels, subsets. Agreement in direction, rank and size. Six-fit consistency. Exit composition on the same rows. |
| `mart_churn_fix_first` | 456 × 49 | outcome × scope × level (class / group) × item | Population attributable fraction (PAF), with week-cluster bootstrap CIs and i.i.d. CIs for comparison. Excess events, rank with rank CI, share of draws ranked first, and the fix-first and clear flags. |
| `mart_churn_cx_proxies` | 24 × 50 | scope (18 apps, 4 app types, 2 market rows) | Effort proxy (stands in for CES) and satisfaction proxy (stands in for CSAT), with CIs. Differences vs the other apps, ranks, and the quit and exit context. |
| `mart_churn_headlines` | 8 × 14 | headline | CH1–CH8: statement, value, CI, n, unit, source mart and filter. |
| `mart_churn_limits` | 12 × 13 | IBM-style analysis | Available here (none / proxy / partial), what we have instead, the proxy mart, why it is not the same thing, and the source. |

Every mart has `config_id`, `definition` and `caveat`. The population marts also have:
- `review_window` and `aggregation`;
- the `meets_min_cell*` flags (n ≥ 20, SCHEMA rule 1);
- where relevant, the `meets_min_events*` flags: at least 10 events per model term, and at least 20 exit reviews per app for the PAF ranking.

SHA-256 of the final build:

| file | SHA-256 |
|---|---|
| `mart_churn_cx_proxies.parquet` | `1716096d20d1b448801eeebafe7b2bdd16933859a62218ff515af0437c5d726d` |
| `mart_churn_driver_models.parquet` | `a27c883b046975d1d4357a42574adca4fe2df33c2a0e277c93f4947742ef42ab` |
| `mart_churn_driver_robustness.parquet` | `9fff3b186dfac1b64cd51ceef6a60492ccb86f3b75cf4d7fc8f328b0e44f3ddb` |
| `mart_churn_fix_first.parquet` | `19c283a03836760b7cc738a2f33c807bd9589e5a3dc674abb5c948500b49e945` |
| `mart_churn_friction_mix.parquet` | `63d89d351acc612e97d32a4b179bf9cec81fe918e972b8e9e0f464e1082b3497` |
| `mart_churn_headlines.parquet` | `36ca78b565339b8785f39a073dd1bdcf2da2fe299b724fab0d4417aa243688ba` |
| `mart_churn_limits.parquet` | `df016fdf39fb6287af3dbe27a5c2a76d6d25ffbb39f35e21c2573658864a1a9e` |
| `scripts/build_marts_churn_drivers.py` (2,025 lines) | `9f338b885c4870822eb8d3bfe6a29beb1ceeb439a02c42d2b72ec30e336a1398` |

## 3. Method in plain words

### 3.1 IBM framing

Source: IBM Think, "What is customer churn?" (Keith O'Brien, Amanda Downie), https://www.ibm.com/think/topics/customer-churn.

What the page defines:
- **Churn rate** = customers lost in a period ÷ customers at its start × 100. The page's example is 300 of 75,000 = 0.4%.
- **Voluntary churn**: the customer leaves by choice, after a change in preference. Examples are a competitor, price, or a bad experience or service.
- **Involuntary churn**: issues "often beyond a customer's control". The page lists technical or payment problems, a discontinued product, a company no longer paying for a user, and a change of job.
- The page cites Recurly: an average churn rate of 4% splits into 3% voluntary and 1% involuntary.
- **Revenue measures**: MRR = subscribers × ARPU; revenue churn = revenue lost ÷ MRR × 100.
- **Model types**: predictive, preventive, survival analysis, anomaly detection.
- **Warning signals**: CSAT, NPS and CES.

How this work applies it:
- The data are app reviews, not customers.
- The IBM split is applied to the friction a review names, not to churn events.
- The outcome is an exit stated in a review, not a closed account.
- §4.8 lists what cannot be done at all.

### 3.2 Voluntary vs involuntary, and the credit question

| group | friction classes (A6 argmax) | IBM reading |
|---|---|---|
| involuntary | transfer_payment_card_fail, login_otp_nafath_lock, app_crash_slow_bug | something failed, and the customer cannot control it |
| voluntary | fees_charges_refund, customer_service_unresolved, credit_decision_limit, feature_missing_request | the customer judges the price, the service or the offer |
| other_problem (kept separate) | a complaint that names none of the seven classes | cannot be placed |
| no_problem (kept separate) | no complaint | not friction |

C2's `involuntary_failure` metric uses the same three involuntary classes, so the two sections agree.

**credit_decision_limit is a debatable placement.**

The case for involuntary:
- The customer cannot control a lender's decision. A refused instalment plan or a cut limit is imposed on them.
- The refusal often comes at checkout, the same moment a card decline happens.
- IBM's involuntary list includes payment problems and decisions made by someone else (a company no longer paying for a user).

Why I kept it voluntary:
1. **Nothing failed.** The product worked as designed. The reviewer is judging the offer: how much credit, and on what terms. That is a value judgement like a fee, and IBM puts price and the offer under voluntary.
2. **The lever is commercial.** The fix is risk policy, limits and how a refusal is explained, not engineering reliability. Keeping "it broke" apart from "I don't like the deal" keeps the split actionable: the involuntary group goes to engineering, the voluntary group to product, pricing and service.
3. **A refusal does not end the relationship.** The customer can still use the app. Leaving is their response to the offer, which is the core of voluntary churn.

What changes if credit is moved. Every mart carries both versions: the `*_credit_as_involuntary` columns and the `group_credit_inv_*` models.
- **The market mix barely moves.**
  - Involuntary goes from 65.5% to 66.8% of problem reviews, and voluntary from 22.2% to 20.8%.
  - In BNPL, involuntary goes from 45.5% to 54.8%: tabby 55.1% → 64.1%, Tamara 27.1% → 36.9%. Tamara stays voluntary-led.
- **The group contrast is pivotal** (§4.3).
  - Model labels: the voluntary vs involuntary quit odds go from 1.38 [1.12, 1.70] to 1.04 [0.83, 1.29].
  - Silver labels: they go from 1.62 [1.17, 2.23] to 1.45 [1.06, 1.98].

### 3.3 Exit outcomes (AUDIT-F rules)

- **Primary: quit** = P(active_quit) > 0.75. This is the AUDIT-F rage-quit rule, with population precision about 0.93 and recall about 0.66. COMMON_WINDOW holds 771 quit reviews.
- **Secondary: exit intent** = P(active_quit) + P(considering_switch) > 0.75, meaning quit or considering. There are 1,180 such reviews. considering_switch is never shown on its own.
- Friction class = A6 argmax. No summed probabilities are used for rare classes.
- A stated exit nearly always comes with a complaint. Only 1 of the 771 quits, and 1 of the 1,180 exits, is in a no_problem review (n = 32,561).

### 3.4 Driver models

**Model.**
- Logistic regression of the exit outcome on friction-class dummies, with app fixed effects.
- It is fitted on the 29,998 problem reviews. Among no_problem reviews almost nobody exits (1 quit in 32,561), so no_problem would predict "no exit" almost perfectly.

**Reference class: other_problem**, a complaint that names no specific problem ("bad app", "worst bank"). The odds ratio of class k answers this question: within the same app, compared with a complaint that names no specific problem, how much more or less likely is a review about k to state a quit?
- **Why not no_problem:** the near-perfect separation above.
- **Why not the commonest class (crash):** it is the least exit-prone class (0.48%), and it is part of the involuntary group being compared.
- **The reference does not change the ranking**, or the ratio between any two classes. Changing it divides every odds ratio by the same number. Only the CIs change.
- **Caveat:** other_problem collects exit statements that name no specific complaint. Its quit rate is therefore high (4.66%, n = 3,692), and most odds ratios fall below 1. This says the reference is exit-heavy. It does not say that problems lower exits.

**Group model.** The same model with group dummies, with involuntary as the reference. It gives voluntary vs involuntary, plus other_problem as a separate term.

**Standard errors.**
- **Primary:** cluster-robust CR1 by app × Sun–Sat week (1,543 clusters in the main models).
  - Reviews of one app in one week share shocks, such as an outage or a fee change, so they may be correlated.
  - 1,543 clusters are plenty for the sandwich estimator.
- **Why not by app**, the brief's default:
  - With 18 apps and app fixed effects, clustering by app understates the uncertainty of a class that sits in few apps. This is the few-treated-clusters problem (MacKinnon & Webb).
  - Credit is exactly that case: 87% of the 404 credit reviews are tabby or Tamara.
  - Its by-app CI [1.85, 2.46] is narrower even than the model-based CI [1.46, 3.10].
- **Sensitivity CIs, reported for every term:**
  - app jackknife: leave one app out, CV3, t with 17 df, the conservative choice with few clusters;
  - CR1 by app, with t on 17 df;
  - model-based;
  - the range of the odds ratio when one app is left out.
- `same_conclusion_all_ci_methods` flags terms whose CIs disagree about the side of 1.
- **BH q** over the class (or group) terms of each model; significant = q < 0.05.

**Stars.**
- Stars are left out of the main model. A low rating is part of how an unhappy reviewer expresses the problem, so it is a mediator. Adjusting for it would remove part of the effect we want to see.
- Sensitivity models add stars: 1★ as the reference, then 2★, 3★ and 4–5★.

**Fitting and guards.**
- A custom Newton–Raphson fit, checked against statsmodels GLM for all 24 models (§5).
- `meets_min_events` requires at least 10 events in a term.

### 3.5 Robustness: is the pattern a model artefact?

**The silver labels:**
- 4,850 reviews labelled by Claude Opus under RUBRIC v1.3.
- They are not human gold, and the same model family labelled the A6 training data.
- They are not a population sample:
  - 2,400 of the 4,000 training rows were picked by rare-class keyword heuristics, 343 of them by a quit keyword;
  - the val and test sets are stratified by stars;
  - they cover all dates and both stores (4,622 Play, 228 Apple).
- So compare directions and rankings, not sizes.

**Three comparisons:**
1. **Population model vs silver labels.** Different rows and a different labeller. Does the pattern hold in independent, higher-quality labels?
2. **Silver vs model labels on the same 4,850 rows.** Each model label is made without that row's own label. This isolates the labeller.
   - The 4,600 train and val rows use the 5-fold out-of-fold probabilities. The OOF files are raw, so the final temperatures (friction 1.372, churn 1.268) are applied.
   - The 250 test_silver rows use the final model.
3. **Subsets:**
   - silver inside COMMON_WINDOW;
   - silver without the quit-keyword stratum;
   - the population without the 2,171 silver-labelled window rows, which the model was trained on.

**How agreement is measured:**
- **Same direction:** the odds ratio is on the same side of 1. A reference-free version checks the same side of the average class.
- **Spearman rank correlation** of the eight classes. The CI comes from 2,000 draws of the two fits' covariances. When the two fits share rows, it comes from a paired bootstrap instead (500 draws, rows resampled within app).
- **Median fold difference:** the median over classes of exp(|log OR_b − log OR_a|).
- **Per-class contrasts:** the ratio of the two odds ratios, with CI and p.
- **Consistency across six fits**, one row per class: main, population without the silver rows, silver, same-rows model, silver in the window, and silver without the quit keyword.

### 3.6 "Fix this first": population attributable fraction (PAF)

**Definition.** For app a and class k:
- excess_k = exit reviews in k − n_k × r0, where r0 is the app's exit rate among its no_problem reviews;
- PAF_k = excess_k ÷ all exit reviews of the app.

It answers this question: if reviews about k had the app's no-problem exit rate, how many of the app's exit reviews would not be there?

**In practice r0 ≈ 0.**
- Market-wide, 1 quit in 32,561 no_problem reviews.
- Per app, 0, except stc bank with 1 of 3,919.
- So the PAF is in practice the class's share of the app's exit reviews. It grows with how common the class is and how exit-prone it is.

**CIs.**
- Percentile bootstrap with 2,000 draws, resampling Sun–Sat weeks within each app, so that one week's burst of complaints moves together.
- A review-level bootstrap is stored for comparison. The median ratio of CI widths is 1.001.

**Guards.**
- An app is ranked only if it has at least 20 exit reviews.
- A class is ranked only if it has n ≥ 20 reviews in that app.
- other_problem is not ranked, because it is not actionable.
- `boot_share_rank1` is the share of bootstrap draws in which the class ranks first. "Clear" means 0.95 or more.

**Assumptions, stated plainly. None is tested here.**
1. The class–exit association is causal.
2. No other problem would take the place of the fixed one.
3. The reviews would still be written.
4. The labels are right.
5. Each review has one main problem.

Read the ranking as "where exit reviews come from", not as a forecast of customers saved. It is associational, not causal.

### 3.7 CES / CSAT proxies

- **Effort proxy (stands in for CES):** the share of reviews whose main problem is customer_service_unresolved, with a Wilson CI. It is also reported as a share of problem reviews.
- **Satisfaction proxy (stands in for CSAT):** the mean Play star rating (t CI) and the share of 4–5★ reviews (Wilson CI).
- Both are labelled PROXY in the mart. Neither is a survey:
  - reviews are self-selected and public;
  - stars are not tied to a service interaction;
  - the effort proxy misses the effort inside other complaints. For example, repeated OTP attempts count as login, not as effort.

## 4. Findings

Scope: COMMON_WINDOW (Google Play, Arabic, usable reviews, 2025-03-01..2026-11-30), with 95% CIs. All findings are associational.

### 4.1 What customers complain about: mostly things that failed (CH1)

- **Two-thirds of complaints are failures.** Of the 29,998 problem reviews:
  - 65.5% [65.0, 66.0] are involuntary-type friction (19,648 reviews): failed transfers or payments, login / OTP / Nafath locks, and crashes;
  - 22.2% [21.7, 22.7] are voluntary-type (6,658): fees, unresolved service, credit decisions and missing features;
  - 12.3% [11.9, 12.7] name no specific problem (3,692).
- Another 32,561 reviews (52% of the window) name no problem at all.
- **Failures lead almost everywhere.** The unweighted average over the 18 apps is 60.9% [59.9, 61.9] involuntary. Involuntary is the largest group in 16 of the 18 apps.
- **Banks are dominated by failures:** 77.0% [76.4, 77.7] involuntary and 9.4% [8.9, 9.9] voluntary (n = 14,943).
- **BNPL is split:** 45.5% [43.9, 47.1] involuntary vs 44.2% [42.7, 45.8] voluntary (n = 3,779).

| app | type | problem reviews | involuntary % [95% CI] | voluntary % [95% CI] | no specific problem % | involuntary % if credit counted involuntary | quits |
|---|---|---|---|---|---|---|---|
| Alinma Bank | bank | 1,507 | 82.3 [80.3, 84.1] | 9.2 [7.9, 10.8] | 8.5 | 82.5 | 22 |
| Al Rajhi Bank | bank | 8,894 | 80.4 [79.5, 81.2] | 8.0 [7.5, 8.6] | 11.6 | 80.5 | 103 |
| SAB (Saudi Awwal Bank) | bank | 328 | 75.3 [70.4, 79.7] | 5.8 [3.7, 8.9] | 18.9 | 75.3 | 5 |
| Arab National Bank | bank | 373 | 72.4 [67.6, 76.7] | 9.9 [7.3, 13.4] | 17.7 | 72.4 | 2 |
| Banque Saudi Fransi | bank | 554 | 71.1 [67.2, 74.7] | 8.8 [6.8, 11.5] | 20.0 | 71.1 | 9 |
| Riyad Bank | bank | 995 | 70.7 [67.7, 73.4] | 12.8 [10.8, 15.0] | 16.6 | 71.0 | 21 |
| Bank Albilad | bank | 730 | 70.3 [66.9, 73.5] | 9.7 [7.8, 12.1] | 20.0 | 70.7 | 8 |
| SAIB (Saudi Investment Bank) | bank | 130 | 69.2 [60.8, 76.5] | 11.5 [7.1, 18.2] | 19.2 | 69.2 | 3 |
| SNB AlAhli | bank | 1,097 | 66.9 [64.1, 69.6] | 14.9 [12.9, 17.1] | 18.2 | 67.3 | 37 |
| urpay | wallet | 1,564 | 62.8 [60.4, 65.1] | 27.7 [25.5, 30.0] | 9.5 | 62.9 | 53 |
| Barq | wallet | 5,142 | 59.1 [57.8, 60.4] | 32.3 [31.0, 33.6] | 8.6 | 59.1 | 158 |
| D360 Bank | digital_bank | 1,242 | 57.6 [54.9, 60.4] | 29.9 [27.4, 32.5] | 12.5 | 57.8 | 61 |
| tabby | bnpl | 2,482 | 55.1 [53.2, 57.1] | 34.2 [32.4, 36.1] | 10.7 | 64.1 | 95 |
| stc bank | digital_bank | 2,978 | 51.8 [50.0, 53.6] | 32.7 [31.0, 34.4] | 15.5 | 52.3 | 115 |
| Bank AlJazira | bank | 335 | 51.3 [46.0, 56.6] | 20.0 [16.1, 24.6] | 28.7 | 51.9 | 4 |
| tiqmo | wallet | 254 | 42.9 [37.0, 49.1] | 39.8 [33.9, 45.9] | 17.3 | 43.7 | 17 |
| Vision Bank | digital_bank | 96 | 30.2 [21.9, 40.0] | 47.9 [38.2, 57.8] | 21.9 | 31.2 | 8 |
| Tamara | bnpl | 1,297 | 27.1 [24.7, 29.5] | 63.5 [60.8, 66.0] | 9.5 | 36.9 | 50 |

Eight apps have fewer than 20 quits. Their per-app quit shares carry `meets_min_cell_quits = false` and should not be shown.

### 4.2 What the quitters complain about: value problems are over-represented (CH2)

- **The quits split differently from the complaints.** Of the 771 rage-quit reviews:
  - involuntary-type friction accounts for 47.5% [44.0, 51.0] (366);
  - voluntary-type for 30.1% [27.0, 33.4] (232);
  - no specific problem for 22.3% [19.5, 25.4] (172);
  - no problem at all for 1.
- So voluntary friction is 22% of complaints but 30% of quits. Involuntary friction is 66% of complaints but 47% of quits.
- **Quit rate inside each group:**

| group | quit rate [95% CI] | n |
|---|---|---|
| involuntary | 1.86% [1.68, 2.06] | 19,648 |
| voluntary | 3.48% [3.07, 3.95] | 6,658 |
| no specific problem | 4.66% [4.02, 5.39] | 3,692 |
| no problem | 1 review | 32,561 |

- **With exit intent** (quit or considering, 1,180 reviews), the involuntary share rises to 55.6% [52.7, 58.4] and the voluntary share falls to 25.5% [23.1, 28.1]. Failures produce many "thinking of switching" reviews but fewer outright quits.
- **By type:**
  - Banks: involuntary friction is 59.8% [53.1, 66.2] of 214 quits, and voluntary 7.9% [5.0, 12.4].
  - BNPL: voluntary friction is 64.1% [56.1, 71.5] of 145 quits.

### 4.3 Voluntary vs involuntary in the same app: voluntary carries more quits, but the evidence is moderate (CH3)

- **The estimate.** Within the same app, a review about voluntary-type friction has 1.38 [1.12, 1.70] times the odds of a quit of a review about involuntary-type friction.
  - Sample: 29,998 problem reviews, 770 quits; p = 0.003; CI clustered by app-week.
- **It is fragile.**
  - It varies by app. The app-jackknife CI is [0.83, 2.30], and leaving one app out gives values from 1.13 to 1.52.
  - In model labels it rests on credit decisions. With credit counted as involuntary it is 1.04 [0.83, 1.29].
- **Silver labels agree on the direction and hold up better.**
  - 1.62 [1.17, 2.23] (n = 3,489, 282 quits).
  - 1.45 [1.06, 1.98] with credit moved.
  - Model labels on the same silver rows give 1.21 [0.84, 1.73] (n = 3,444, 210 quits).
- **For exit intent the gap is smaller:**

| fit | voluntary vs involuntary OR [95% CI] |
|---|---|
| model labels (1,179 exits) | 1.20 [1.005, 1.42]; app jackknife [0.85, 1.69] |
| credit counted as involuntary | 0.97 [0.81, 1.17] |
| silver labels | 1.37 [1.03, 1.82] |
| same-rows model labels | 0.93 [0.69, 1.25] |

**Plain words.** People who complain about the deal (fees, credit, service) say "I'm leaving" somewhat more often than people whose app failed. How much more depends on where credit decisions are placed and on a few apps. A failure is more often met with "I'm thinking of switching" than with a quit.

### 4.4 Which problems come with a quit (CH4)

Each odds ratio compares a quit with a complaint that names no specific problem, in the same app.
- The reference has a quit rate of 4.66% [4.02, 5.39] (n = 3,692).
- Sample: 29,998 problem reviews, 770 quits; CIs clustered by app-week.
- The last column is the six-fit consistency check from §4.5.

| class | group | n | quits | quit rate | OR [95% CI] | BH q | app-jackknife CI | same side of 1 in all 6 fits? |
|---|---|---|---|---|---|---|---|---|
| Credit decision / limit | voluntary | 404 | 48 | 11.9% | 2.13 [1.50, 3.02] | < 0.001 | [1.82, 2.50] | no |
| Fees / charges / refund | voluntary | 1,808 | 117 | 6.5% | 1.16 [0.91, 1.48] | 0.23 | [0.82, 1.65] | no |
| Login / OTP / Nafath lock | involuntary | 5,580 | 191 | 3.4% | 0.75 [0.60, 0.92] | 0.007 | [0.57, 0.97] | yes, below 1 |
| Transfer / payment / card failure | involuntary | 4,012 | 127 | 3.2% | 0.59 [0.47, 0.75] | < 0.001 | [0.44, 0.80] | yes, below 1 |
| Customer service unresolved | voluntary | 1,072 | 22 | 2.1% | 0.38 [0.25, 0.58] | < 0.001 | [0.25, 0.57] | no |
| Missing feature / request | voluntary | 3,374 | 45 | 1.3% | 0.23 [0.13, 0.41] | < 0.001 | [0.07, 0.79] | yes, below 1 |
| App crash / slowness / bug | involuntary | 10,056 | 48 | 0.5% | 0.11 [0.08, 0.16] | < 0.001 | [0.08, 0.17] | yes, below 1 |

**Plain words.**
- The rarest complaint, a refused credit or a cut limit, is the one most often paired with a quit: 12% of those reviews say "I'm leaving".
- Crashes are the commonest complaint (a third of problem reviews) but rarely come with a quit (0.5%).
- Failures and feature requests are less exit-prone than a generic complaint in every fit.

**Exit intent** (quit or considering, 1,179 exits):
- Credit 2.39 [1.71, 3.34] (52 exits, 12.9%).
- Fees 1.10 [0.88, 1.39] and customer service 0.95 [0.71, 1.29]: not different from a generic complaint.
- Login 0.82 [0.69, 0.99], with q = 0.054, so not significant after BH.
- Transfer 0.65 [0.53, 0.81].
- Crash 0.38 [0.31, 0.46] (218 exits, 2.2%).
- Missing feature 0.29 [0.18, 0.47].

Crash and customer-service reviews carry many "thinking of switching" statements.

**With stars** (a sensitivity check, since stars are a mediator):
- Fees rises to 1.36 [1.06, 1.73]. The app-jackknife CI is [0.99, 1.85], so the CI methods disagree.
- Credit is 2.40 [1.69, 3.40].
- Login 0.86 [0.70, 1.06] and missing feature 0.60 [0.35, 1.04] lose significance.
- Crash stays at 0.14 [0.11, 0.20].
- Stars themselves: 4–5★ reviews have 0.057 [0.030, 0.110] times the quit odds of 1★ reviews (11 quits in 5,719 vs 729 in 20,385).

**Training rows do not drive the result.** Dropping the 1,585 silver-labelled problem reviews that the model was trained on changes nothing:
- n = 28,413, 641 quits;
- same direction in 7 of 7 classes;
- median fold difference 1.03.

### 4.5 Robustness on the 4,850 silver labels (CH5)

The direction holds for failures and feature requests. It does not hold for credit, fees and service.

**Population vs silver.**
- Quit (3,489 silver problem reviews, 282 silver quits): same direction in 4 of 7 classes; class ranking Spearman ρ 0.52 [0.33, 0.81].
- Exit intent (360 silver exits): same direction in 4 of 7; ρ 0.74 [0.41, 0.91].
- Magnitude: a class's odds ratio typically differs by a factor of 2.3 between the two for quits (median fold difference), and 1.17 for exit intent.

**Consistent in all six fits** (OR < 1 in 6 of 6, for both quit and exit intent):
- login;
- transfer;
- crash;
- missing feature.

**Not consistent:**

| class | population OR | silver OR [95% CI] | silver n | silver quits |
|---|---|---|---|---|
| credit | 2.13 | 0.76 [0.37, 1.56] | 75 | 12 |
| fees | 1.16 | 0.72 [0.47, 1.11] | 459 | 63 |
| customer service | 0.38 | 1.15 [0.63, 2.12] | 106 | 18 |

**Is the gap from the labeller or from the sample?** The same-rows comparison separates the two.

- **Overall, the labeller understates quits inside specific complaints.**
  - On the same rows, silver and model labels rank the classes alike: ρ 0.86 [0.45, 0.96], same direction in 6 of 7.
  - But the model's odds ratios are lower for 6 of 7 classes (median ratio 0.61). They are significantly lower for crash, fees, customer service and missing feature.
  - The model's quit rule finds 66% of silver quits (187 of 282), and fewer inside specific complaints. For example, the quit rate among customer-service reviews is 7.1% of 98 model-labelled reviews vs 17.0% of 106 silver-labelled ones.
- **Customer service: the gap is the labeller.**
  - On the same rows, silver gives 1.15 and the model 0.40: ratio 0.34 [0.10, 0.87], p = 0.02.
  - Its low population odds ratio is likely a measurement artefact.
- **Credit: the gap is the sample, not the labeller.**
  - On the same rows, silver gives 0.76 and the model 0.84: ratio 1.11 [0.51, 2.36].
  - The silver sample therefore cannot confirm the population's 2.13. But it is a small, non-random sample: 75 credit reviews with 12 quits.
  - Its reference class is far more exit-heavy: 14.6% quits (n = 432), against 4.7% in the population.
  - The credit class is also the least reliably labelled. On the same rows the model finds 45% of silver credit reviews (34 of 75), with precision 0.51. There is only 1 human-verified positive.

**Composition of quits on the same rows**, as model share minus silver share, in percentage points:

| class | model − silver [95% CI] |
|---|---|
| login | +4.3 [−0.3, 9.1] |
| crash | −4.7 [−9.0, −0.3] |
| missing feature | −3.1 [−5.7, −1.1] |
| customer service | −3.1 [−6.2, 0.4] |
| no specific problem | +4.2 [−1.0, 10.2] |

The model moves quits away from specific complaints, towards login and "no specific problem".

**Bottom line.** Read the population odds ratios for direction and rank more than for size. The robust statement is that failures and feature requests come with fewer quits than a generic complaint. Whether credit, fees and service come with more quits is not settled.

### 4.6 Fix this first (CH6)

**Market-wide.** Share of the 771 quit reviews attributable to each problem (PAF, with a week-cluster bootstrap CI):

| problem | PAF of quits [95% CI] | n reviews | quits |
|---|---|---|---|
| Login / OTP / Nafath lock | 24.7% [21.2, 28.4] | 5,580 | 191 |
| Transfer / payment / card failure | 16.5% [13.6, 19.3] | 4,012 | 127 |
| Fees / charges / refund | 15.2% [12.7, 18.0] | 1,808 | 117 |
| Credit decision / limit | 6.2% [4.7, 7.9] | 404 | 48 |
| App crash / slowness / bug | 6.2% [4.4, 8.1] | 10,056 | 48 |
| Missing feature / request | 5.8% [2.7, 9.4] | 3,374 | 45 |
| Customer service unresolved | 2.8% [1.7, 4.1] | 1,072 | 22 |
| No specific problem (not actionable) | 22.3% [19.2, 25.9] | 3,692 | 172 |

By group: involuntary 47.4% [43.4, 51.4], voluntary 30.1% [26.2, 34.1].

**Per app.** Ten apps have at least 20 quits. The other 8 have 2–17 quits and are not ranked.

| app | quits | fix first | PAF [95% CI] | runner-up | share of draws ranked first | clear? |
|---|---|---|---|---|---|---|
| Al Rajhi Bank | 103 | login | 35.0% [25.6, 45.7] | crash 13.6% [7.4, 21.0] | 1.000 | yes |
| Alinma Bank | 22 | login | 45.5% [22.2, 70.6] | crash 13.6% [0.0, 31.2] | 0.973 | yes |
| Barq | 158 | transfer | 39.2% [30.6, 49.3] | login 15.8% [9.1, 24.7] | 0.993 | yes |
| D360 Bank | 61 | login | 27.9% [16.7, 39.6] | transfer 23.0% [10.9, 34.6] | 0.644 | no |
| Riyad Bank | 21 | login | 33.3% [14.3, 56.0] | transfer 14.3% [0.0, 30.0] | 0.927 | no |
| SNB AlAhli | 37 | login | 54.1% [37.0, 71.4] | fees 5.4% [0.0, 13.9] | 1.000 | yes |
| stc bank | 115 | login | 36.4% [26.8, 45.5] | fees 19.1% [11.2, 27.9] | 0.985 | yes |
| tabby | 95 | credit | 31.6% [23.4, 40.5] | fees 21.1% [13.4, 28.9] | 0.946 | no (just) |
| Tamara | 50 | fees | 52.0% [37.5, 65.8] | credit 24.0% [13.3, 35.4] | 0.991 | yes |
| urpay | 53 | transfer | 34.0% [20.8, 46.7] | fees 30.2% [18.0, 42.9] | 0.633 | no |

**Plain words.**
- In six of the ten apps (Al Rajhi, Alinma, D360, Riyad, SNB, stc bank), login / OTP / Nafath problems account for the biggest share of quit reviews.
- At Barq and urpay it is failed transfers and payments; at tabby, credit decisions; at Tamara, fees.
- The top problem is clear (ranked first in at least 95% of draws) in six apps.
- At D360 and urpay the top two problems are close.
- Alinma and Riyad rest on only 22 and 21 quits.

**With exit intent** (quit or considering; 12 apps have at least 20 exits), crashes move up:
- Crashes rank first at Al Rajhi: 41.5% [35.2, 48.1] of 236 exits, clear.
- They also rank first, but not clearly, at Bank Albilad, Alinma and Riyad.
- Market-wide, the crash PAF rises from 6.2% to 18.5% [15.9, 21.1] of 1,180 exits.
- Crash reviews threaten to leave more often than they announce a quit.

**How to read it.** The no-problem exit rate is about 0, so the PAF here is in practice the class's share of exit reviews. The counterfactual is the strongest assumption in this mart: that fixing a problem would bring those reviewers down to the no-problem exit rate.

### 4.7 CES / CSAT proxies (CH7): PROXIES, not surveys

**Effort proxy.**
- Market: 1.71% [1.62, 1.82] of reviews say their main problem is unresolved customer service (1,072 of 62,559).
- Wallets are far above banks: 4.72% [4.34, 5.13] (n = 11,049) vs 0.90% [0.79, 1.02] (n = 27,530).

**Satisfaction proxy.**
- Average Play stars 3.49 [3.48, 3.51] (n = 62,559). 60.6% [60.2, 61.0] of reviews are 4–5★.
- BNPL averages 4.29 [4.26, 4.31] (n = 14,746); banks average 3.28 [3.26, 3.30] (n = 27,530).

**How the proxies relate to exits across the 18 apps** (Spearman, n = 18 apps):
- Lower average stars go with more exit intent: ρ −0.73 [−0.90, −0.38].
- They are not clearly linked to outright quits: ρ −0.35 [−0.72, 0.17].
- The effort proxy is not clearly related to either: ρ 0.35 [−0.17, 0.72] with quits, and 0.38 [−0.14, 0.73] with exit intent.
- The high-star BNPL apps have the most voluntary-driven quits. Satisfaction proxies and exit drivers measure different things.

| app | reviews | effort proxy: unresolved-service share % [95% CI] | satisfaction proxy: avg stars [95% CI] | 4–5★ share % [95% CI] | quit index % (quits) | exit intent % (exits) |
|---|---|---|---|---|---|---|
| Barq | 8,608 | 4.89 [4.45, 5.37] | 3.12 [3.08, 3.16] | 51.2 [50.2, 52.3] | 1.84 (158) | 2.46 (212) |
| urpay | 2,125 | 4.61 [3.80, 5.59] | 2.58 [2.50, 2.66] | 36.7 [34.6, 38.7] | 2.49 (53) | 2.78 (59) |
| SAB (Saudi Awwal Bank) | 361 | 3.32 [1.91, 5.72] | 1.70 [1.56, 1.85] | 15.0 [11.6, 19.0] | 1.39 (5) | 4.43 (16) |
| stc bank | 6,897 | 2.17 [1.86, 2.55] | 3.58 [3.53, 3.62] | 62.8 [61.6, 63.9] | 1.67 (115) | 2.16 (149) |
| D360 Bank | 1,970 | 2.03 [1.49, 2.75] | 2.87 [2.79, 2.96] | 44.7 [42.5, 46.9] | 3.10 (61) | 4.21 (83) |
| Banque Saudi Fransi | 783 | 1.28 [0.70, 2.33] | 2.54 [2.41, 2.67] | 35.9 [32.6, 39.3] | 1.15 (9) | 3.58 (28) |
| Alinma Bank | 2,748 | 1.27 [0.92, 1.77] | 3.33 [3.26, 3.40] | 56.6 [54.7, 58.4] | 0.80 (22) | 1.97 (54) |
| Al Rajhi Bank | 13,929 | 0.99 [0.84, 1.17] | 3.02 [2.99, 3.06] | 47.9 [47.1, 48.8] | 0.74 (103) | 1.69 (236) |
| Tamara | 5,758 | 0.83 [0.63, 1.10] | 4.39 [4.36, 4.42] | 83.8 [82.8, 84.7] | 0.87 (50) | 0.96 (55) |
| Bank AlJazira | 1,011 | 0.79 [0.40, 1.55] | 3.94 [3.84, 4.04] | 71.8 [69.0, 74.5] | 0.40 (4) | 1.38 (14) |
| Arab National Bank | 814 | 0.74 [0.34, 1.60] | 3.51 [3.39, 3.64] | 60.7 [57.3, 64.0] | 0.25 (2) | 0.98 (8) |
| tabby | 8,988 | 0.71 [0.56, 0.91] | 4.22 [4.19, 4.25] | 79.8 [78.9, 80.6] | 1.06 (95) | 1.25 (112) |
| Bank Albilad | 1,492 | 0.67 [0.36, 1.23] | 3.27 [3.17, 3.37] | 55.3 [52.8, 57.8] | 0.54 (8) | 1.81 (27) |
| tiqmo | 316 | 0.63 [0.17, 2.28] | 2.26 [2.07, 2.45] | 28.5 [23.8, 33.7] | 5.38 (17) | 5.38 (17) |
| Vision Bank | 367 | 0.54 [0.15, 1.96] | 4.27 [4.12, 4.42] | 80.7 [76.3, 84.4] | 2.18 (8) | 3.00 (11) |
| SNB AlAhli | 3,359 | 0.51 [0.32, 0.81] | 3.96 [3.90, 4.02] | 72.9 [71.4, 74.4] | 1.10 (37) | 1.58 (53) |
| Riyad Bank | 2,682 | 0.37 [0.20, 0.69] | 3.77 [3.71, 3.84] | 68.1 [66.3, 69.9] | 0.78 (21) | 1.49 (40) |
| SAIB (Saudi Investment Bank) | 351 | 0.28 [0.05, 1.60] | 3.73 [3.54, 3.92] | 67.2 [62.2, 71.9] | 0.85 (3) | 1.71 (6) |

tiqmo has the highest quit index: 5.38% [3.39, 8.45] (17 of 316).

### 4.8 Limits: what IBM-style churn analysis needs that we cannot do (CH8)

| IBM-style analysis | here | what we have instead |
|---|---|---|
| Churn rate | proxy | Rage-quit index: stated intent among reviewers, not a share of customers. Recall is about 0.66. |
| Voluntary vs involuntary churn rates | proxy | Friction mix and exit composition (this work). These are complaints and stated exits, not churned customers. |
| Revenue churn / MRR | none | No revenue data, and no customer identity in reviews. |
| Survival analysis (time to churn) | none | No tenure and no follow-up of a reviewer. Reviews must not be linked to people. |
| Predictive churn model | none | A6 predicts what a review says, not who leaves. |
| Preventive churn model | partial | The PAF what-if (this work) and the release windows (A8b). Neither is an experiment. |
| Anomaly detection | partial | C2's weekly churn alerts, plus A8b's rage-quit and escalation series. Feedback only, no usage data. |
| CSAT | proxy | Play stars. |
| CES | proxy | The share of reviews whose main problem is unresolved service. |
| NPS | none | No "would you recommend" question. |
| CLV and retention cohorts | none | Nothing at customer level. |
| Causal driver effects | none | Associations only. |

6 of the 12 analyses cannot be done, because there is no customer-level, revenue or usage data. The mart also gives the data each analysis needs, why the proxy is not the same thing, and the source.

## 5. Checks

All checks are asserted by the build unless marked otherwise.

| check | result |
|---|---|
| Corpus rows; probabilities sum to 1; stored label = argmax; quit ⊆ exit intent | 142,603 rows; max error 4.6e-8 (friction) and 4.8e-8 (churn); all pass |
| COMMON_WINDOW | 62,559 reviews, 18 apps, 2025-03-01..2026-11-30; 771 quits, 1,180 exit-intent reviews, 29,998 problem reviews |
| Friction mix and quit / exit counts per app vs A8b `mart_review_app_scorecard` | 0 mismatches |
| Silver files | 4,850 rows: 4,000 train, 600 val, 250 test_silver; 4,622 Play, 228 Apple. 282 quits, 360 exits, 3,489 problem rows |
| OOF label replay: the `__y` labels in the OOF files equal the silver labels | exact |
| Model vs silver on the same rows | Friction agreement 0.814. Quits: model 211, silver 282, both 187, so precision 0.886 and recall 0.663. Per class, precision / recall: credit 0.51 / 0.45; customer service 0.59 / 0.55; the other problem classes 0.67–0.82 |
| 24 logistic fits vs statsmodels GLM | Max \|Δ coefficient\| below 3e-13. Max relative Δ of the cluster SE below 5e-13. Converged in 6–9 Newton steps. Every app jackknife OK |
| Apps dropped for no outcome variation | aljazira (same-rows model, quit); albilad and saib (silver in window, quit); saib (silver in window, exit) |
| Paired bootstrap | 500 draws, 0 failed |
| PAF bootstrap | 2,000 draws; 0 draws without baseline reviews; median CI width, cluster ÷ i.i.d., 1.001 |
| Privacy | 375 string cells checked. No forbidden column, review id, silver uid or hex run. 0 review texts (all of them, normalised) share a 6-word run with any mart string |
| Independent re-derivation (scratch, separate pandas code; not part of the build) | PAF and week-cluster CIs for 3 app × class cells, against the mart: Tamara fees 52.0% [37.2, 66.7] vs [37.5, 65.8]; Barq transfer 39.2% [30.6, 49.4] vs [30.6, 49.3]; Al Rajhi login 35.0% [25.7, 46.2] vs [25.6, 45.7]. Also the market mix and quit shares, Spearman ρ 0.524, and the effort and star proxies for 3 apps. All match |

## 6. Determinism

1. **Version 1.** Two scratch runs (runA, runB) and production run 1. All seven parquet files and the JSON manifest were byte-identical.
2. **Two text-only edits** were made after that:
   - The anomaly-detection row of the limits table now points to C2's alert marts.
   - The model caveat now names the two weakest classes, with their same-rows precision and recall.
   - I compared the version-1 and final marts with pandas, column by column. Every column except `caveat` is identical, and in the limits mart, so is everything except the three text cells of that one row. The numbers did not change.
3. **Final version.** One scratch run (runD) and production run 3. All seven files and the JSON manifest are byte-identical. The final hashes are in §2.

Environment: Python 3.11.9, pandas 3.1.2, numpy 2.4.6, pyarrow 26.0.1, scipy 1.17.1, statsmodels 0.15.0.

## 7. Limitations and open issues

1. **Associational, not causal.** Reviewers are a self-selected minority, and a stated quit is not a closed account. An angrier reviewer may both name a problem and state an exit.
2. **Measurement error.**
   - The friction head scores macro-F1 0.787 [0.678, 0.839] on human-verified data. This is an upper bound, because the verifier saw the AI answers.
   - The weakest classes:
     - transfer: human-verified F1 0.535;
     - credit: 1 human positive; same-rows precision 0.51 and recall 0.45 against silver;
     - customer service: 0.59 / 0.55.
   - The quit rule under-detects quits inside specific complaints. This pushes the odds ratios of specific classes down relative to other_problem.
   - Both heads come from one multi-task model, so their errors may be correlated.
3. **Credit is a lead, not a finding.**
   - It is the most exit-prone class in the population model, but the silver labels do not confirm it.
   - It is the least reliably labelled class.
   - 87% of its reviews are in two BNPL apps.
4. **The voluntary > involuntary contrast is conditional.** It depends on where credit is placed (in model labels) and on the app mix: the app-jackknife CI includes 1.
5. **PAF.**
   - The baseline is about 0, so the PAF is a share of exit reviews.
   - The counterfactual is strong.
   - Only 10 apps have enough quits to be ranked, and 4 of the 10 rankings are not clear.
6. **Silver labels are Claude Opus labels**, not human gold, from the same family as the A6 training labels, drawn from a non-random sample. Agreement with them shows the pattern is not specific to the A6 model. It does not show the pattern is true.
7. **The proxies are not CES or CSAT** (§3.7).
8. **Integration (open):**
   - The DuckDB views are not registered yet. The next `build_duckdb.py` run registers them by file stem.
   - SCHEMA.md needs an entry; a draft is in §10.
   - The app section still has to be built.
   - `mart_churn_headlines` covers C1 only (CH1–CH8), not C2's alerts.

## 8. Files

- Created: `scripts/build_marts_churn_drivers.py`.
- Created: `data/processed/marts/mart_churn_friction_mix.parquet`, `mart_churn_driver_models.parquet`, `mart_churn_driver_robustness.parquet`, `mart_churn_fix_first.parquet`, `mart_churn_cx_proxies.parquet`, `mart_churn_headlines.parquet` and `mart_churn_limits.parquet`.
- Created: `work-logs/C1-churn-drivers.md` (this log).
- Scratch only: prototypes, run folders and the JSON manifest of the final build (`prod3_checks.json`) under `%TEMP%\claude\…\scratchpad\C1`. None is needed to rebuild.

## 9. Input SHA-256 (first 16 hex characters)

| input | SHA-256 |
|---|---|
| `models/a6/20261223-071506/out/predictions/a6_corpus_predictions.parquet` | 0a39baf7ead49423 |
| `data/processed/reviews/reviews.parquet` | 19888e616e284b05 |
| `data/processed/reviews/apps.csv` | 9df594ed44741f44 |
| `data/processed/labeling/splits.parquet` | 5ce452957b26b77b |
| `models/a6/20261223-071506/out/model/a6_config.json` | 08643b40c040bc90 |
| `data/processed/marts/mart_review_app_scorecard.parquet` (cross-check) | c7ca2b81f927ea9c |
| `scripts/common_window.py` | 295c3c8b4eb8932e |
| `scripts/ar_text.py` | fb9ffb98ce34f0fa |
| `models/a6/20261223-071506/cv/marbertv2_f0/oof.parquet` | 0f4cb677c4a40b22 |
| `models/a6/20261223-071506/cv/marbertv2_f1/oof.parquet` | 06338017235248bc |
| `models/a6/20261223-071506/cv/marbertv2_f2/oof.parquet` | 11db8fcf7d69ed07 |
| `models/a6/20261223-071506/cv/marbertv2_f3/oof.parquet` | 09e47c3aeab05f46 |
| `models/a6/20261223-071506/cv/marbertv2_f4/oof.parquet` | 68f10f83ec241a08 |
| `data/processed/labeling/silver/final/test_silver_001.jsonl` | dc012a41f94aa58b |
| `data/processed/labeling/silver/final/test_silver_002.jsonl` | a12dbf6bba8c16ab |
| `data/processed/labeling/silver/final/train_001.jsonl` | 517ba4ef7e531432 |
| `data/processed/labeling/silver/final/train_002.jsonl` | ef8a1879de9e4cd5 |
| `data/processed/labeling/silver/final/train_003.jsonl` | d4e55174943ea956 |
| `data/processed/labeling/silver/final/train_004.jsonl` | e1a18447a57357a3 |
| `data/processed/labeling/silver/final/train_005.jsonl` | 1c1ce79faf5a2436 |
| `data/processed/labeling/silver/final/train_006.jsonl` | 53cab38b27a1c203 |
| `data/processed/labeling/silver/final/train_007.jsonl` | cc80c3d964a4e978 |
| `data/processed/labeling/silver/final/train_008.jsonl` | 76bc10557d44579c |
| `data/processed/labeling/silver/final/train_009.jsonl` | 841d84d130f8c1f2 |
| `data/processed/labeling/silver/final/train_010.jsonl` | bc4ec5cbb85ef839 |
| `data/processed/labeling/silver/final/train_011.jsonl` | 34a83f5d70f138ea |
| `data/processed/labeling/silver/final/train_012.jsonl` | dbf8580c6f6094a8 |
| `data/processed/labeling/silver/final/train_013.jsonl` | 67ca1edac12e39c5 |
| `data/processed/labeling/silver/final/train_014.jsonl` | dc92a1f9e7dfa846 |
| `data/processed/labeling/silver/final/train_015.jsonl` | 52dcfb453b882b8c |
| `data/processed/labeling/silver/final/train_016.jsonl` | eafa04e32ec6fe1b |
| `data/processed/labeling/silver/final/train_017.jsonl` | 98c7682b3feb6f05 |
| `data/processed/labeling/silver/final/train_018.jsonl` | 9246a2f74b67b80e |
| `data/processed/labeling/silver/final/train_019.jsonl` | de3333ada227ec45 |
| `data/processed/labeling/silver/final/train_020.jsonl` | be1c5b62e2483503 |
| `data/processed/labeling/silver/final/val_001.jsonl` | 806df2b3d3e82213 |
| `data/processed/labeling/silver/final/val_002.jsonl` | 57a296782c8e7f72 |
| `data/processed/labeling/silver/final/val_003.jsonl` | 9f02d930a46767be |

## 10. For the integrator

### Suggested SCHEMA.md entry (for the SCHEMA owner to paste)

**Churn-driver marts (owner: C1)**, in `data/processed/marts/`, built by `scripts/build_marts_churn_drivers.py`.

Shared rules:
- COMMON_WINDOW (Play, Arabic, usable, 2025-03-01..2026-11-30), unless a row says otherwise.
- Outcomes: quit = P(active_quit) > 0.75 (primary); exit_intent = P(active_quit + considering_switch) > 0.75 (secondary).
- Friction = A6 argmax.
- Groups:
  - involuntary = transfer_payment_card_fail, login_otp_nafath_lock, app_crash_slow_bug;
  - voluntary = fees_charges_refund, customer_service_unresolved, credit_decision_limit, feature_missing_request;
  - other_problem and no_problem are kept separate.
- Everything is associational, not causal.

| view | grain | key columns | reading rules |
|---|---|---|---|
| `mart_churn_friction_mix` | scope × group | share_of_problems (+CI), share_of_quits and share_of_exits (+CI), quit_rate_in_group and exit_intent_rate_in_group (+CI), `*_credit_as_involuntary`, diff_vs_rest_pts, q_vs_rest, `meets_min_cell_*` | scope ∈ app, app_type, market_pooled, market_app_mean. Hide app-level quit and exit shares where `meets_min_cell_quits` / `_exits` is false (8 apps have fewer than 20 quits). no_problem has no share_of_problems. |
| `mart_churn_driver_models` | model_id × term | odds_ratio, ci_lo, ci_hi (CR1 by app-week), q_value, significant, n_in_term, events_in_term, rate_in_term (+CI), `*_jackknife_app`, `*_cluster_app`, `*_model_based`, or_loao_min / or_loao_max, same_conclusion_all_ci_methods, meets_min_events | Population fits: main_quit (primary), main_exit_intent, group_quit and group_credit_inv_quit (and the exit versions), stars_* and unlabelled_* (sensitivities). silver_* and same_rows_* are robustness fits (all dates, both stores): never show them as population estimates. Reference rows (is_reference) carry the base rate and no odds ratio. |
| `mart_churn_driver_robustness` | comparison × outcome × row_type × term | summary rows: same_direction counts, spearman_rho (+CI), median_fold_difference, terms_contrast_significant; term rows: value_a, value_b, contrast (+CI, p); consistency rows: n_fits_or_below_1, direction_consistent_all_fits, fits_detail; composition rows | Read directions and ranks, not sizes. |
| `mart_churn_fix_first` | outcome × scope × level × item | paf (+CI, week-cluster; `*_iid`), excess_events (+CI), rank_actionable (+rank CI), boot_share_rank1, is_fix_first, fix_first_is_clear, meets_min_events_app, meets_min_n_item | Rank only where `ranked` is true. other_problem is not actionable. The baseline is about 0, so paf ≈ the class's share of exit reviews. |
| `mart_churn_cx_proxies` | scope | ces_proxy_share_of_reviews / _of_problems (+CI), csat_proxy_avg_stars (+CI), csat_proxy_top2_share (+CI), differences vs the rest, ranks, quit and exit context | Always label these as PROXY, never as CES or CSAT. |
| `mart_churn_headlines` | headline_id | statement, value, ci_lo, ci_hi, n, unit, source_mart, source_filter | C1 only (CH1–CH8). |
| `mart_churn_limits` | item_order | analysis, available_here (none / proxy / partial), what_we_have_instead, proxy_in_marts, why_not_equivalent, source | Static table. |

### App section "Why they leave": suggested views

1. **What they complain about.** 100% stacked bars of `share_of_problems` per app, for the involuntary, voluntary and other_problem groups (`mart_churn_friction_mix`, scope = app), with the market_pooled bar on top. Add a toggle for `share_of_problems_credit_as_involuntary`.
2. **What the quitters complain about.** `share_of_quits` by group for market_pooled and app_type. All four app types have at least 145 quits.
3. **Which problems come with a quit.** A forest plot of the `main_quit` odds ratios on a log scale. Show n_in_term and events_in_term. Mark the four classes that are consistent in all six fits (robustness consistency rows) apart from the three that are not.
4. **Fix this first.**
   - Per-app table: `mart_churn_fix_first` with outcome = quit, scope = app, level = class and is_fix_first. Show paf with its CI and a "clear" badge.
   - Market bar chart of paf per class: scope = market_pooled, level = class.
   - Optional toggle to exit_intent.
5. **CX proxies.** A dot plot of average stars and the effort share per app, with CIs. Label both as proxies.
6. **What we can't measure.** The limits table.

Do not show:
- considering_switch on its own;
- silver_* or same_rows_* rows as population numbers;
- quit shares for apps with fewer than 20 quits;
- PAF ranks for apps that are not ranked;
- odds ratios with `meets_min_events = false` unless they are flagged.

## I1 audit note (2026-12-23)

I1 recomputed every C1 headline with independent code (117 of 117 values match): PASS WITH FIXES. One fix: CH7's
`source_filter` now reads `scope='market_pooled'`. That changed one cell, so the headline mart and the script hashes
above are superseded: `mart_churn_headlines.parquet` 687e54d1…, script 227b3f28…. Details: `work-logs/I1-audit.md`.
