# AUDIT-L: label-quality audit of `silver/final` (rubric v1.3)

- Date: 2026-12-23. Auditor: AUDIT-L, an independent Claude Opus agent. It did not take earlier agents' conclusions on trust and re-derived every number below.
- Scope: `data/processed/labeling/silver/final/*.jsonl`, which holds 25 batches and 4,850 records, checked against `docs/RUBRIC.md` v1.3 and `label_schema.json` 1.3.
- Escalation was audited with Jyad's definition: only a complaint to SAMA or another outside authority, filed or explicitly threatened, counts.
- Privacy: review text appears only as short masked fragments («…»). Reviews are named by the first 10 characters of `review_uid`. No non-Claude model was used, and nothing was uploaded.

## Verdict

**PASS-WITH-FIXES.**

- The labels are fit for fine-tuning a multi-task MARBERT.
  - In a blind, stratified re-label of 302 reviews, the final label was definitely wrong on exactly one head of one review. That gives a population estimate of 0.1% [0.0, 1.4] for friction and 0.0% for every other head, with every upper 95% bound at or below 1.9%.
  - All six heads together matched on 87.1% of the sample, unweighted and over-sampled toward hard cases.
  - Most disagreements were genuinely ambiguous texts that the labels already flag `ambiguous=true`.
- Two clear-cut errors were fixed. Both were v1.3 rule A7 misses, where a forced-update complaint was labelled as a crash. After the fix, all 25 batches validate.
- The main open risk is evaluation, not label quality.
  - Several rare classes have 0 to 5 positives in val plus test_silver, so they cannot be evaluated on the silver evaluation splits. §8 says which heads to merge or exclude.
  - Six small rubric gaps (D2 to D7) cause most of the remaining disagreement. They should be settled before the human-verification round.

## 1. Method

### 1.1 Blind stratified re-label (task 1)

- I labelled 302 reviews from text, app and stars only, before looking at any final label, opusA/opusB label, note or adjudication-log entry. Only after unblinding did I compare.
- I put every disagreement into one class:
  - **final-wrong**: the rubric clearly gives my label;
  - **you-wrong**: the rubric clearly gives the final label, so the error is mine;
  - **rubric-gap**: the rubric is silent or contradicts itself;
  - **truly-ambiguous**: the text supports both labels under the rubric.
- Sampling used 14 mutually exclusive priority strata, where the first match wins, with seed 20261223.

| stratum | rule | N_h | n_h |
|---|---|---|---|
| ESC | escalation = SAMA/outside authority | 54 | 20 |
| SHARIA | sharia_compliance_concern | 185 | 18 |
| HIDDEN | hidden_or_unclear_fees | 73 | 14 |
| SME | sme_merchant_tools | 1 | 1 |
| CHURN_CONS | considering_switch | 74 | 14 |
| CHURN_QUIT | active_quit | 240 | 16 |
| COMP_PREF | prefers_this_over_competitor | 70 | 12 |
| COMP_PRAISE | praises_or_moving_to_competitor | 277 | 14 |
| ADJ | A/B disputed a head (adjudication log) | 168 | 30 |
| V13 | a v1.3 correction changed an agreed label | 80 | 22 |
| FRIC_RARE | credit_decision_limit or customer_service_unresolved | 107 | 16 |
| UNMET | unmet_need ≠ none | 393 | 20 |
| AMB | ambiguous = true | 570 | 30 |
| REST | everything else | 2,558 | 75 |
| **total** | | **4,850** | **302** |

- Estimates are stratified, with weights N_h/N and a finite-population correction.
- Each 95% interval is Clopper–Pearson on the effective sample size: n_eff = p(1−p)/var, or the design's Kish n_eff of 195.9 when the count is 0. So a head with no errors gets an upper bound of 1.9%.

### 1.2 Population checks on all 4,850 records (task 2)

- Label distribution per split and per app.
- 21 head-consistency rules: 10 hard contradictions and 11 soft patterns that I read by hand.
- Keyword sweeps:
  - escalation: SAMA / ساما / البنك المركزي / مؤسسة النقد / حماية المستهلك / وزارة التجارة / الجهات المختصة / court terms;
  - Sharia: ربا / ربوي / حلال / حرام / شرعي;
  - hidden fees;
  - quit: حذفت / سكرت حسابي / قفلت / أغلقت and similar;
  - SME.
- Near-duplicates: char_wb 3–5-gram TF-IDF with cosine ≥ 0.80, on Arabic-normalized text.
- Targeted residual sweeps for each v1.3 rule (A3, A4, A7, A8, A9) and for TB14.

## 2. Blind re-label results

### 2.1 Agreement (me vs final as delivered, before fixes)

| head | raw agreement (n=302, over-sampled) | Cohen κ | stratum-weighted agreement (population) |
|---|---|---|---|
| friction | 277/302 = 91.7% | 0.904 | 93.5% |
| churn_intent | 294/302 = 97.4% | 0.953 | 98.5% |
| competitor | 301/302 = 99.7% | 0.988 | 99.6% |
| competitor_app_key | 301/302 = 99.7% | — | 99.6% |
| unmet_need | 289/302 = 95.7% | 0.853 | 96.8% |
| escalation | 302/302 = 100% | 1.000 | 100% |
| sharia_fee_transparency | 300/302 = 99.3% | 0.967 | 99.8% |
| all six heads | 263/302 = 87.1% | — | — |
| ambiguous flag | 261/302 = 86.4% | 0.715 | — |

There were 50 disagreeing head-labels on 39 reviews:

| head | final-wrong | rubric-gap | truly-ambiguous | you-wrong (auditor) |
|---|---|---|---|---|
| friction | 1 | 2 | 16 | 6 |
| churn_intent | 0 | 0 | 5 | 3 |
| competitor (+ key) | 0 | 1 (+1) | 0 | 0 |
| unmet_need | 0 | 0 | 8 | 5 |
| escalation | 0 | 0 | 0 | 0 |
| sharia_fee_transparency | 0 | 0 | 1 | 1 |
| **total** | **1** | **3 (+1)** | **30** | **15** |

- The final `ambiguous` flag is informative. 27 of the 30 truly-ambiguous rows were already flagged.
- Only 6 of the 184 sampled reviews flagged unambiguous had any disagreement (3.3%), against 33 of the 118 flagged ambiguous (28%).

**Rare-class precision in its own stratum** (my blind label equals the final class):

| class | result |
|---|---|
| SAMA/outside authority | 20/20 |
| sharia concern | 18/18 |
| hidden fees | 14/14 after review (13/14 blind; the miss was my error) |
| sme_merchant_tools | 1/1 |
| considering_switch | 14/14 |
| active_quit | 16/16 |
| prefers_this | 12/12 |
| praises_or_moving | 13/14 (1 rubric-gap, D4) |
| credit/CS friction | 15/16 (the miss was my error) |
| unmet exact class | 17/20 |

In the REST and AMB strata I found no rare class that the final labels missed.

### 2.2 Estimated label noise per head (population of 4,850, 95% CI)

| head | auditor disagreement | **final definitely wrong** (lower bound of noise) | wrong + rubric gap | **contestable** = wrong + gap + ambiguous (upper bound of noise) | auditor's own error |
|---|---|---|---|---|---|
| friction | 6.5% [3.9, 10.1] | **0.1% [0.0, 1.4]** | 0.6% [0.1, 2.3] | **5.0% [2.7, 8.5]** | 1.5% [0.4, 3.6] |
| churn_intent | 1.5% [0.5, 3.6] | **0.0% [0.0, 1.9]** | 0.0% [0.0, 1.9] | **1.1% [0.3, 3.1]** | 0.4% [0.0, 1.9] |
| competitor | 0.4% [0.0, 2.2] | **0.0% [0.0, 1.9]** | 0.4% [0.0, 2.2] | **0.4% [0.0, 2.2]** | 0.0% [0.0, 1.9] |
| competitor_app_key | 0.4% [0.0, 2.2] | **0.0% [0.0, 1.9]** | 0.4% [0.0, 2.2] | **0.4% [0.0, 2.2]** | 0.0% [0.0, 1.9] |
| unmet_need | 3.2% [1.5, 5.9] | **0.0% [0.0, 1.9]** | 0.0% [0.0, 1.9] | **2.1% [0.8, 4.4]** | 1.2% [0.3, 3.1] |
| escalation | 0.0% [0.0, 1.9] | **0.0% [0.0, 1.9]** | 0.0% [0.0, 1.9] | **0.0% [0.0, 1.9]** | 0.0% [0.0, 1.9] |
| sharia_fee_transparency | 0.2% [0.0, 1.6] | **0.0% [0.0, 1.9]** | 0.0% [0.0, 1.9] | **0.1% [0.0, 1.4]** | 0.1% [0.0, 1.4] |

- These numbers describe the data as delivered. The one sampled final-wrong label (#80) is now fixed, so the post-fix sample estimate of definite errors is 0.0% [0.0, 1.9] on every head.
- The population sweep found and fixed one more error of the same type (D1). That is consistent with the friction estimate of about 5 expected errors in 4,850.
- The real noise for model training is the "contestable" column: about 5% on friction, 2% on unmet_need and 1% on churn. These are texts where two careful readers can disagree under the current rubric.

## 3. Population checks (all 4,850 records)

### 3.1 Distributions

Class support per split, after the fixes:

| head: class | train (4,000) | val (600) | test_silver (250) | val+test |
|---|---|---|---|---|
| friction: app_crash_slow_bug | 670 | 148 | 71 | 219 |
| friction: login_otp_nafath_lock | 563 | 77 | 33 | 110 |
| friction: no_problem | 1,166 | 138 | 57 | 195 |
| friction: other_problem | 321 | 83 | 28 | 111 |
| friction: feature_missing_request | 307 | 75 | 21 | 96 |
| friction: fees_charges_refund | 418 | 32 | 9 | 41 |
| friction: transfer_payment_card_fail | 406 | 28 | 18 | 46 |
| friction: customer_service_unresolved | 90 | 9 | 7 | 16 |
| friction: credit_decision_limit | 59 | 10 | 6 | 16 |
| churn: frustrated_staying / satisfied | 2,173 / 1,499 | 387 / 190 | 163 / 78 | 550 / 268 |
| churn: active_quit | 254 | 20 | 8 | 28 |
| churn: **considering_switch** | 74 | 3 | 1 | **4** |
| competitor: praises_or_moving | 408 | 30 | 18 | 48 |
| competitor: **prefers_this** | 66 | 5 | 0 | **5** |
| unmet: BNPL / LIM / ON / CARD / FX | 171 / 128 / 115 / 59 / 57 | 24 / 18 / 18 / 22 / 18 | 7 / 6 / 8 / 2 / 7 | 31 / 24 / 26 / 24 / 25 |
| unmet: **sme_merchant_tools** | 1 | 0 | 0 | **0** |
| escalation: **SAMA/outside authority** | 53 | 1 | 0 | **1** |
| sharia: **sharia_compliance_concern** | 181 | 3 | 2 | **5** |
| sharia: hidden_or_unclear_fees | 63 | 12 | 1 | 13 |
| ambiguous = true | 26.7% | 26.5% | 24.0% | — |

- Train and the evaluation splits differ by design. Train is 1,600 random reviews plus 2,400 heuristic-enriched ones (343 or 342 per heuristic tag). Val and test_silver are app- and star-stratified.
- So train prevalence is not population prevalence, and thresholds must be calibrated on val.
- Per-app profile:

| app | n | stars | NO% | top friction | exit% | comp% | unmet% | BNPL | CRD | SAMA | SH | HID | amb% |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| al_rajhi | 728 | 2.9 | 33 | crash | 5.8 | 9.8 | 6.9 | 3 | 0 | 6 | 1 | 4 | 26 |
| albilad | 92 | 2.4 | 23 | login | 4.3 | 12.0 | 14.1 | 2 | 0 | 0 | 0 | 0 | 20 |
| alinma | 279 | 2.6 | 22 | crash | 7.9 | 14.7 | 9.0 | 1 | 1 | 0 | 2 | 1 | 30 |
| aljazira | 68 | 2.9 | 32 | other | 4.4 | 7.4 | 14.7 | 0 | 0 | 0 | 1 | 2 | 37 |
| anb | 83 | 3.0 | 29 | crash | 3.6 | 10.8 | 13.3 | 1 | 1 | 0 | 0 | 0 | 27 |
| barq | 464 | 2.4 | 19 | transfer | 8.8 | 6.7 | 15.5 | 0 | 0 | 12 | 1 | 12 | 29 |
| bsf | 80 | 2.1 | 15 | crash | 8.8 | 13.8 | 16.2 | 0 | 0 | 0 | 0 | 0 | 26 |
| d360 | 147 | 2.3 | 22 | transfer | 11.6 | 17.7 | 21.8 | 0 | 0 | 6 | 0 | 1 | 29 |
| riyad | 181 | 2.4 | 22 | crash | 9.4 | 14.4 | 8.8 | 1 | 0 | 1 | 1 | 1 | 26 |
| sab | 137 | 2.0 | 18 | crash | 8.8 | 19.7 | 8.8 | 1 | 0 | 1 | 0 | 0 | 23 |
| saib | 42 | 2.8 | 33 | crash | 4.8 | 16.7 | 9.5 | 0 | 0 | 0 | 0 | 0 | 19 |
| snb | 528 | 2.4 | 24 | crash | 5.1 | 12.1 | 5.9 | 0 | 1 | 6 | 0 | 1 | 22 |
| stc_bank | 258 | 2.5 | 26 | login | 9.3 | 8.9 | 17.8 | 1 | 0 | 4 | 2 | 4 | 25 |
| tabby | 731 | 3.3 | 44 | fees | 8.3 | 8.1 | 15.6 | 90 | 49 | 6 | 101 | 11 | 23 |
| tamara | 524 | 3.3 | 41 | fees | 6.9 | 13.0 | 23.1 | 100 | 23 | 2 | 77 | 22 | 27 |
| tiqmo | 75 | 2.1 | 9 | crash | 17.3 | 8.0 | 24.0 | 0 | 0 | 4 | 0 | 3 | 33 |
| urpay | 387 | 1.9 | 9 | transfer | 6.7 | 10.3 | 14.7 | 0 | 0 | 6 | 0 | 14 | 34 |
| vision_bank | 46 | 3.0 | 33 | feature | 6.5 | 4.3 | 34.8 | 2 | 0 | 0 | 0 | 0 | 33 |

- The per-app pattern is plausible.
  - BNPL needs, credit decisions and Sharia concerns concentrate in tabby and tamara.
  - The 3 credit_decision_limit labels in banks are loan or finance refusals.
  - I read all 8 Sharia labels in non-BNPL apps, and they are valid.
  - Wallets and remittance apps (barq, urpay, d360) lead on transfer failures and SAMA complaints.

### 3.2 Head consistency

- The 10 hard rules all have 0 violations:
  - no_problem with quit, considering or frustrated churn;
  - no_problem with hidden fees;
  - feature_missing_request with unmet none;
  - prefers_this with quit or considering;
  - a competitor key equal to the reviewed app;
  - a key that does not match its class;
  - an `other` key with no name in the notes;
  - unmet set with friction no_problem;
  - 4–5★ frustrated without the ambiguous flag.
- I read the soft patterns by hand, and all are defensible:
  - 87 "complaint plus request" cases (TB5);
  - 40 minor problems inside praise (TB6);
  - 24 frustrated reviews with an exit word (none is a missed move);
  - "best after X" labelled as X being better;
  - the rest have under 10 hits each.
- One borderline inconsistency is D6.

### 3.3 Keyword sweeps

- **Escalation, precision.** I read all 54 positives: the 20 in the sample plus the 34 outside it. All 54 are the reviewer's own complaint, filed or threatened, to a named or unmistakable outside body:
  - SAMA under any of its names, including سندك and samacares;
  - the Ministry of Commerce;
  - the Royal Court;
  - "الجهات المختصة/المعنية";
  - courts and lawsuits.
- One is borderline and already flagged ambiguous: a complaint "being raised" right after citing SAMA rules.
- **Escalation, recall.** 42 keyword hits are labelled none, and all are correctly none:
  - urging others to complain;
  - the bank pointing the reviewer to SAMA;
  - sarcasm such as «[review fragment removed]»;
  - SAMA named for its regulations;
  - other people's complaints;
  - false keyword matches such as invite codes, «سمة» (SIMAH) and «للجنه».
- Jyad's definition is applied correctly, and no retired `mentions_repeat_contact_or_tickets` label remains.
- **Sharia.**
  - 80 strong-keyword hits labelled not-SH: none is a miss. They are positive mentions, false matches such as ميسرة or مرابحة deposits, and hidden-fee cases that stress the fee (TB1).
  - 29 SH labels without a strong keyword: all are valid, using wording such as «حرام شرعاً», «حلال؟» or «متوافق مع الشريعة».
  - 266 weak-keyword hits, of which 99 needed reading: no misses. A bare "this fee is حرام" is none plus ambiguous, as TB4 requires (3 records).
- **Hidden fees.** 13 hits, no misses.
- **Quit.**
  - 242 hits with a deletion or closing word but not labelled quit: all correct. They are reinstall troubleshooting (TB3), "why did you delete feature X", advice to others (A9), or deleting a competitor's app.
  - 145 active_quit labels without a keyword: genuine exits, phrased as "last time", "moved my salary", "transferred to …".
- **SME.** 58 hits, nearly all consumer shopping words (متاجر/التاجر). One inconsistency is D7.

### 3.4 Near-duplicates

- 125 pairs have cosine ≥ 0.80, and none are exact duplicates after normalization.
- 13 pairs have different labels. All differ legitimately: negation or polarity, or "best after X" vs "better than X" vs a superlative about the app itself.
- 30 pairs cross from train into val or test_silver. All are short generic texts of 70 characters or fewer, and no pair has both texts 60 characters or longer. There is no meaningful leakage.

### 3.5 v1.3 residual sweeps (rules applied after A and B labelled under v1.2)

| sweep | candidates read | clear errors |
|---|---|---|
| A7: crash label + update wording (3 overlapping sweeps), plus a reverse check of other_problem + update wording | 142 unique crash labels (of 260 crash labels with an update word; the rest name a symptom) + 48 other_problem | **2 (fixed, D1)** |
| A4: crash label + thrown out or error at entry | 49 | 0 (1 rubric gap, D2) |
| A3: superlatives with or without a comparison group | 18 | 0 |
| A8: "resolved" wording, not no_problem | 138 | 0 |
| A9: third-person exit remarks labelled quit or considering | 54 | 0 |
| TB14: beneficiary failures not labelled transfer | 17 | 0 (judgment cases, all flagged ambiguous) |

## 4. Verified claims

| claim (source) | how verified | result |
|---|---|---|
| 25 final batches, 4,850 records (task, A5d) | loaded all files; unique `review_uid` count | ✅ 4,850 unique |
| final uid set and order identical to `batches/`; batch→split matches `splits.parquet` (A5d) | compared line by line; crosstab of file split vs `splits.parquet` | ✅ 0 mismatches; 4,000 / 600 / 250 |
| all 25 batches pass `validate_labels.py` (A5d) | re-ran the validator on all 25 before and after the fixes | ✅ 25/25 OK both times; `test_validate_labels.py` OK |
| 262 disputed reviews and 283 disputed heads, sided A/B/neither = 160/116/7 (A5d) | recomputed from `adjudication_log.parquet` (rows with label_a ≠ label_b, excluding key rows) | ✅ exact |
| 118 v1.3 corrections on 116 reviews (A5d) | log rows with label_a = label_b, not retired: 124 = 117 head rows on 115 reviews + 7 key rows (6 paired with a competitor change, 1 key-only) | ✅ consistent with A5d's counting |
| 375 mechanical escalation remaps; log has 791 rows (A5d) | log counts | ✅ |
| SAMA/outside authority = 54 (train 53, val 1, test_silver 0) (A5d) | crosstab | ✅; all 54 read and valid (§3.3) |
| sme_merchant_tools = 1, in train (A5d) | count | ✅ |
| ambiguous = 1,288 (26.6%) (A5d) | count | ✅ 26.56% |
| A5d §6 per-split class table | recomputed | ✅ before my fixes; now off by 2 friction labels (D9) |
| escalation follows Jyad's definition | read all 54 positives and all 42 keyword negatives | ✅ |
| v1.3 rules applied consistently (A5d) | residual sweeps (§3.5) plus the blind sample | ⚠️ 2 A7 misses found and fixed; otherwise consistent |

## 5. Defects

| id | severity | defect | evidence | fix |
|---|---|---|---|---|
| D1 | minor | Two forced-update complaints were labelled `app_crash_slow_bug`, against v1.3 A7 ("a normal forced update that only blocks the app until it is downloaded → other_problem") | `242c7847ad` (alinma 1★, train_020 line 70) «[review fragment removed]», no crash, loop or failed install named, blind #80. `ab3bbc171d` (urpay 1★, train_016 line 36) «[review fragment removed]». Both A and B said crash under v1.2. Neither is in the adjudication log, so A5d's v1.3 pass missed them. Comparable "asks for an update every time I enter" reviews in final are already `other_problem` (I read 48 of them), matching A7's own example «كل ما أفتحه يطلب تحديث» | **Fixed**: friction → `other_problem`. Other heads unchanged (unmet none, as A7 requires) |
| D2 | minor | A4 overlaps itself. The crash bullet ("closes … at any screen including entry") and A4(c) ("thrown out … right after entering the password") both fit «[review fragment removed]» | blind #6 `e66c287c19` (d360): final crash, A4(c) reads as login. Three more login/crash disputes are in the same zone (#36, #83, #249). Together they are the largest single source of friction disagreement (4 of 25 rows) | Recommended rubric wording, §7.3 |
| D3 | minor | A7 ("updates too often → other") and TB13 ("vague negativity about an update → crash") both fire on «[review fragment removed]» | #13 `c56f6c5fe5`, #114 `cd886c92fe67` (truly ambiguous) | Add a precedence: if a specific update is called bad, TB13 (crash); if only frequency or forcing is mentioned, A7 (other) |
| D4 | minor | Competitor head: "alternatives are many" («[review fragment removed]») is labelled praises_or_moving, `unnamed`, while churn stays frustrated. The rubric is silent, but A9 already treats the same phrase as a dismissal for churn | #28 `1c5cdf5303` (stc_bank 3★) | Recommend `none` unless a move, an intent to move or a comparison is stated |
| D5 | minor | TB14 covers beneficiaries but not saved billers | #135 `3c0cc896ab` (aljazira 5★): saved billers vanish and re-adding errors; final crash | Extend TB14 to billers (→ transfer_payment_card_fail) or state crash explicitly |
| D6 | minor | A riba remark inside praise with no named fee is labelled `no_problem` in one review and `other_problem` in another | `a2d98a6cdb` «[review fragment removed]» → NO; `ea161127f7` «[review fragment removed]» → OTH. Both are flagged ambiguous | Rule: praise-dominant text → no_problem; complaint-dominant text → other_problem (extends TB3) |
| D7 | minor | sme_merchant_tools is a near-empty class and is applied inconsistently | the only SME label is blind #188 (a business-app request); `b90f03869f` (bsf, "a separate app for businesses") is other_need | Merge SME into other_need at train and eval time (§8) |
| D8 | **major (evaluation design, not a label error)** | Rare classes have almost no evaluation support. test_silver has 0 SAMA, 0 prefers_this, 1 considering_switch, 2 Sharia, 1 hidden-fee and 0 SME; val+test_silver has 1 / 5 / 4 / 5 / 13 / 0 | §3.1 table | Splits are frozen, so this cannot be fixed here. Merge or exclude per §8 |
| D9 | minor (docs) | `silver/adjudication_stats.json` (`final_distribution`, `distribution_all`) and the A5d §6 table are stale by my 2 fixes. Train friction: crash 672→670, other 319→321. All splits: 891→889 and 430→432 | file inspected | Regenerate if any script reads it. I did not edit A5d's artifacts |

There is no blocker. Splits, batch membership, `review_uid` values and the schema are intact.

## 6. Changes made

- **Backup.** All 25 final files were copied before any edit to `data/processed/labeling/_backup_AUDIT-L_2026-12-23/silver_final/`, with `SHA256SUMS.txt` holding the pre-edit hashes. `sha256sum -c` passes 25/25 on the backup. Against the live `final/`, exactly 2 files now differ (train_016 and train_020).
- **Edits.** Only the `friction` field changed. `ambiguous` stays `false`, the notes and every other field are unchanged, and line order and `review_uid` are preserved:

| review_uid | file:line | head | before | after | reason |
|---|---|---|---|---|---|
| `242c7847ad57…` | train_020.jsonl:70 | friction | app_crash_slow_bug | other_problem | v1.3 A7: a forced update that only blocks use until it is downloaded |
| `ab3bbc171de4…` | train_016.jsonl:36 | friction | app_crash_slow_bug | other_problem | same |

- **Log.** `work-logs/AUDIT-L-changes.csv` holds the 2 rows, with full uid, batch, line, head, old, new and reason.
- **Validation after the edits.** `scripts/validate_labels.py` reports OK on all 25 batches (125/125, 200/200 and so on, 0 errors, 0 warnings). `scripts/test_validate_labels.py` reports OK.
- **Not touched:** `splits.parquet`, `batches/`, `opusA/`, `opusB/`, `adjudication_log.parquet`, `adjudication_stats.json`, `label_schema.json`, `RUBRIC.md`.
- **Artifacts (no review text)** are in `work-logs/AUDIT-L-artifacts/`:
  - `blind_labels_auditor.csv`: my 302 blind labels by `review_uid`, with stratum and N_h/n_h;
  - `design.csv`;
  - `disagreements_classified.csv`: all 50 rows, with category and reason;
  - `noise_estimates.csv`;
  - the scripts. Any Arabic in them is search keywords only. The scripts expect scratch inputs that no longer exist, so they document the method rather than run as is.
- **Scratch.** My scratch files, including the blind sample and every file holding review text, were deleted after this report was written.

## 7. Definition review and the three v1.3 rules sent to Jyad

### 7.1 A2: a riba objection to a fee clause is `fees_charges_refund` + `sharia_compliance_concern`, even if no fee was charged

**Recommendation: confirm.**

- It extends TB3 (late fee + riba → FEE + SH) with no new boundary.
- It removes a question the text rarely answers: was this reviewer actually charged?
- The SH co-label keeps religious objections separable. 122 of the 186 SH records are FEE, 34 are other_problem and 23 are no_problem.
- In the sample, the SH stratum agreed 18/18. The one related disagreement (#203, "hope it stays interest-free", with no fee named) is genuinely ambiguous.
- Analytics should know that `fees_charges_refund` includes clause objections. Filter FEE ∧ ¬SH for disputes about money that was actually charged.
- Pair the confirmation with the D6 rule, because the riba boundary between no_problem and other_problem inside praise is the remaining weak point.

### 7.2 A3: "best/worst I've used" is competitor `none`

**Recommendation: confirm.**

- It is the clearest of the three rules and the easiest for a model to learn.
- Targeted sweeps found 0 violations among 18 candidates. The prefers_this stratum agreed 12/12.
- It matches v1.2's superlative rule. A comparison still needs named or grouped providers.

### 7.3 A4: "can't enter" is `login_otp_nafath_lock`

**Recommendation: confirm for bare «ما أقدر أدخل» and for errors at the sign-in step, but reword A4 before the human round.** This zone produces the most friction disagreement (D2).

- Proposed single test: *did the reviewer get past sign-in?*
  - **No**: login. This covers errors, rejections, and being thrown out or closed right after submitting a password, code or Nafath, including «يقلع/يقفل بعد كلمة السر».
  - **Yes**, the account or home screen appeared: crash.
  - **Before any credentials** (the app will not open, a blank or black screen, hangs at the logo): crash.
  - **Can't tell**: crash + ambiguous, which is TB2's existing default.
- Drop "including entry" from the crash bullet, or limit it to "before credentials are entered".
- Keep the device-security exception («جهازك غير آمن» → crash) as it is.

### 7.4 Other unclear or overlapping definitions

- A7 vs TB13 (D3).
- "Alternatives exist" vs a competitor move (D4).
- Billers vs beneficiaries (D5).
- Riba remarks inside praise (D6).
- SME vs other_need (D7).
- Two smaller ones:
  - A cancel or modify request for a remittance that does not say "international" (LIM vs FX, #210).
  - "Balanced" 3★ churn falls back on stars, which proved unstable in 3 of 5 churn disputes.
- None of these produced a clear labelling error. They are the source of the ~5% contestable friction rate.

## 8. Fitness for multi-task MARBERT; heads to exclude or merge

**Fit for fine-tuning: yes.** Definite noise is ≤ 1.9% per head (upper 95% bound), and contestable noise is about 5% at worst (friction).

Recommendations for A6:

1. **unmet_need**: merge `sme_merchant_tools` into `other_need` for both training and evaluation. With 1 example it cannot be learned, and it is applied inconsistently (D7). That leaves 6 classes, each with 24–31 positives in val+test.
2. **escalation**: train it (53 positives) with class weights, but **exclude it from silver val/test metrics**, since val has 1 positive and test_silver has 0.
   - Evaluate it by stratified 5-fold cross-validation on train, or on a small targeted set drawn from the unlabelled pool with the existing `heur_escalation` tag and verified by humans.
   - The label is high precision (54/54 read), so a keyword-assisted head is also a reasonable fallback.
3. **sharia_fee_transparency**: train 3 classes, but keep `sharia_compliance_concern` (5 in val+test) and `hidden_or_unclear_fees` (13) out of headline macro-F1. Evaluate them by cross-validation or a targeted set. A binary "any concern" (18 in val+test) can be reported as a diagnostic.
4. **churn_intent**: train 4 classes, but for evaluation merge `active_quit` + `considering_switch` → `exit_intent` (val 23, test 9). considering_switch alone has 4 evaluation examples.
5. **competitor**: train 3 classes, but for evaluation merge `praises_or_moving` + `prefers_this` → `any_comparison` (val 35, test 18). prefers_this alone has 5, and test_silver has 0.
6. **friction**: keep all 9 classes. Report credit_decision_limit (16) and customer_service_unresolved (16) with bootstrap CIs, because their evaluation support is thin.
7. **Ambiguity.**
   - Report test metrics on all records and on `ambiguous=false`.
   - Down-weight `ambiguous=true` records in training (for example to 0.5), or use A/B soft labels on disputed heads. The flag isolates most disputes: 28% disagreement when flagged against 3.3% when not.
8. **Prior shift.** Train is 60% heuristic-enriched, so calibrate thresholds on val, not on train priors, and do not read train prevalence as market prevalence.
9. **Headline metric.** Use macro-F1 on test_silver over the merged evaluation label sets above, plus per-class F1 by cross-validation for every class with fewer than 10 test positives. Treat the human `test_human` set as the final arbiter.

## 9. Residual risks

1. **Correlated errors.** Annotator A, annotator B, the adjudicator and this auditor are all Claude Opus. Shared blind spots on dialect, sarcasm or idioms cannot be seen here, so agreement is an upper bound on accuracy. Human gold (VERIFY mode, `test_human`) is still required.
2. **Precision of the estimates.** n = 302 gives upper bounds of 1.4–2.3% on definite errors and up to 8.5% on contestable friction labels. The REST stratum (2,558 records) was sampled at 75. Rare-class recall outside the sample rests on keyword sweeps, which miss paraphrases.
3. **Open rubric gaps (D2–D7).** About 5% of friction labels and 2% of unmet labels stay contestable until Jyad decides.
4. **The three v1.3 rules are still unconfirmed.** If Jyad rejects one, the affected labels must be re-derived:
   - A2: the 122 FEE+SH records, of which an unknown share are uncharged objections;
   - A3: the superlative records;
   - A4: the entry-related login/crash labels.
5. **Stale derived stats (D9)** if any downstream script reads `adjudication_stats.json`.
6. **Earlier audit artifacts.** `silver/opus_audit_*` files from an earlier audit still sit in `silver/`. I did not use or check them, so they should not be read as describing the current `final/`.
