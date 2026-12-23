# A5d: adjudication of the Opus silver labels, rubric v1.3 (2026-12-23)

Adjudicator: Opus 5.5 at max effort, following `docs/AUDIT-BRIEF.md`.
- Python was run as `.venv\Scripts\python.exe -I`. Scratch work was kept in `<scratch>\A5d\`, and files holding review text were deleted at the end.
- No other model or external LLM was used. Nothing was published or uploaded.
- Inputs were `batches/*.jsonl`, `silver/opusA/*.jsonl` and `silver/opusB/*.jsonl`. The archived Sonnet labels, `opus_audit_sample*` and the human labels were **not** used as evidence.
- No review text appears in this report.

## Summary

| item | count |
|---|---|
| reviews | 4,850 (25 batches: train 4,000 · val 600 · test_silver 250) |
| A-vs-B disagreements resolved | **262 reviews, 283 disputed heads** (no key-only disputes) |
| sided with A / B / neither | **160 / 116 / 7** (60 of the 283 decided with a v1.3 rule) |
| v1.3 corrections to labels A and B agreed on | **118 label changes on 116 reviews**, counted separately (117 heads + 1 key-only) |
| escalation, mechanical (Jyad's decision) | 375 agreed `mentions_repeat_contact_or_tickets` → `none` |
| final files | `data/processed/labeling/silver/final/<batch>.jsonl`, 25 files, same record format; **all 25 pass `validate_labels.py` (OK, no warnings)** |
| log | `data/processed/labeling/silver/adjudication_log.parquet`, 791 rows |
| stats | `data/processed/labeling/silver/adjudication_stats.json` |
| rare class (< 30 train) | **`sme_merchant_tools`: 1 train, 0 val, 0 test_silver** (§8) |

**Streamlit label app:** it is running right now on `localhost:8501`. Jyad needs to **refresh the page** to see the 2-class escalation head. No restart is needed: the schema cache is keyed on the schema file's mtime.

---

## 1. Method

1. **Disagreement table.** Every review where opusA and opusB differ on any head, or on `competitor_app_key` with the same competitor class, counts. That gives 262 reviews and 283 heads (friction 130, churn 40, competitor 9, unmet 76, escalation 14, sharia 14).
2. **Adjudication.** I read the full text of all 262 reviews and decided every disputed head under the rubric (v1.2 plus the v1.3 addendum). A third option was allowed. Each decision has a reason of at most 12 English words. Decisions that rely on a v1.3 rule carry `rule_v13 = True`.
3. **v1.3 sweep over agreed labels.** Keywords only found candidates; I read every candidate.
   - First pass: candidate lists per rule (A1–A10 plus escalation). In all, 1,313 distinct reviews were read in this pass.
   - Second pass:
     - broader patterns that skip reviews already read (169 candidates);
     - a read of the A/B notes of every review that stays flagged `ambiguous` (333 + 36 + 145 note lines), looking for labels that conflict with v1.3.
   - The second pass found 6 more conflicts: A7 ×2, A4 ×2, A3 ×1, A8 ×1. The first-pass patterns had missed them because of unusual wording or a typo.
4. **Build (scripted, deterministic).** For each review, in batch order:
   - start from the opusA record;
   - apply the disputed-head decisions;
   - apply the v1.3 corrections to agreed heads;
   - map the retired escalation class to `none`;
   - set `ambiguous` (§6) and `notes`.

   Then write one file per batch and run the validator on each.
5. **Notes field.**
   - Each record takes the notes of the annotator whose labels match the final record best (A on a tie). For agreed reviews that is A's note, or B's if A's is empty.
   - One note was rewritten, for the A10 key change (`b135c6b828…`: "Enjaz (albilad) and stc cited as cheaper").
   - Every `other` key has its name in notes.
   - One record (`0872f5538e…`, key `tamara`) keeps a note that names a second competitor as `other: madfu`. That is allowed, because §4 says to name the other competitors in notes.

## 2. Disagreements by head

| head | disputed | sided A | sided B | neither |
|---|---|---|---|---|
| friction | 130 | 72 | 57 | 1 |
| churn_intent | 40 | 26 | 13 | 1 |
| competitor | 9 | 6 | 3 | 0 |
| unmet_need | 76 | 42 | 31 | 3 |
| escalation | 14 | 7 | 5 | 2 |
| sharia_fee_transparency | 14 | 7 | 7 | 0 |
| **total** | **283** | **160** | **116** | **7** |

The 9 competitor decisions also set the key. These appear as 9 `competitor_app_key` rows in the log (A 6, B 3).

Disagreements by split: train 220 reviews, val 32, test_silver 10.

**Most common disagreement pairs** (unordered pair → final):

| head | pair (n) | final |
|---|---|---|
| friction | crash ↔ login (18) | login 12, crash 6 (v1.3 A4 test) |
| friction | crash ↔ transfer (16) | crash 11, transfer 5 (tie-break 1: no money outcome → crash) |
| friction | fees ↔ other_problem (12) | fees 12 (riba objections to fee clauses, A2) |
| friction | crash ↔ other_problem (12) | other_problem 10 (forced updates A7, general verdicts), crash 2 |
| friction | fees ↔ transfer (8) | transfer 6, fees 1, no_problem 1 |
| churn | frustrated ↔ satisfied (20) | frustrated 13, satisfied 7 (complaint-dominant text vs praise) |
| churn | active_quit ↔ frustrated (9) | active_quit 6, frustrated 3 |
| churn | active_quit ↔ considering (7) | considering 4, active_quit 2, frustrated 1 |
| competitor | none ↔ praises/moving (5) | none 3, praises 2 |
| competitor | none ↔ prefers (4) | none 4 (experience superlatives, A3) |
| unmet | none ↔ other_need (26) | none 19, other_need 6, bnpl 1 |
| unmet | limits ↔ none (11) | none 7, limits 3, bnpl 1 |
| unmet | cards ↔ none (9) | cards 6, none 3 |
| unmet | bnpl ↔ other_need (7) | bnpl 7 (BNPL fee wishes, A1) |
| escalation | repeat ↔ none (11) | none 11 (class retired) |
| escalation | repeat ↔ SAMA (2) | none 2 (no named outside body, or not the reviewer's own complaint) |
| escalation | SAMA ↔ none (1) | none 1 |
| sharia | hidden ↔ none (9) | hidden 5, none 4 |
| sharia | none ↔ concern (3) | none 3 |

Agreement of each annotator with the final labels over all 4,850 reviews:

| head | A | B |
|---|---|---|
| friction | 97.7% | 97.3% |
| churn_intent | 99.6% | 99.3% |
| competitor | 99.8% | 99.8% |
| unmet_need | 98.8% | 98.6% |
| sharia_fee_transparency | 99.9% | 99.9% |

The escalation figures are 91.6% for A and 91.6% for B. This drop comes from the redefinition, not from annotator error.

## 3. The ten recurring gaps → `docs/RUBRIC.md` §12 (v1.3 addendum)

| rule | gap | v1.3 rule (short) | agreed labels corrected |
|---|---|---|---|
| A1 | BNPL/finance fee wishes | a wish to lower, remove or replace a BNPL/finance fee, including a conditional demand → unmet `instant_finance_bnpl` | 25 (other_need 21, none 3, limits 1 → bnpl) |
| A2 | riba objection to a fee clause | → friction `fees_charges_refund` + sharia concern, charged or not, also inside praise. Clarified in this pass: advice to pay on time to avoid riba → `no_problem` + concern; a "but" doubt inside praise → fees | 4 (other_problem 3, no_problem 1 → fees) |
| A3 | "best/worst I've used" | experience superlative → competitor `none`; others must be named or grouped. Clarified: a positive market superlative stays `none`; "never tried a worse one" is an experience superlative | 6 (prefers 5, praises 1 → none; key unnamed → null) |
| A4 | "can't enter" vs crash | ejected at or right after sign-in, or an error at sign-in → login. The app's own behaviour, or a sign-in that succeeds and the app then fails → crash. Clarified: an operational test (an account that "opens" then closes → crash); device-security blocks → crash | 32 (crash → login) |
| A5 | onboarding blocked by a crash | → `login_otp_nafath_lock` (TB15 beats TB2) | 0 (agreed labels already followed it) |
| A6 | single contacts, unnamed complaints | settled by Jyad's escalation decision → `none` | see §4 |
| A7 | updates too frequent | → `other_problem`; an update loop or failed install → crash; an update that broke something → the symptom | 14 (crash → other_problem) |
| A8 | problem already resolved | nothing negative left → `no_problem` / `satisfied` | 7 (friction 6 → no_problem, churn 1 → satisfied) |
| A9 | third-person or generalized exits | own departure (I/we) needed, otherwise `frustrated_staying`/`satisfied` | 5 (considering → frustrated) |
| A10 | remittance brands | a bank's own transfer brand = that bank (Enjaz → albilad, QuickPay → snb, Telemoney → anb, Tahweel Al Rajhi → al_rajhi, Alinma Express → alinma) | 1 (key other → albilad) |
| escalation re-check | strict v1.3 definition | the reviewer's own complaint to a named outside body only | 24 (SAMA → none 23, repeat → SAMA 1) |

All 118 corrections are in the log with `label_a == label_b`, `sided_with = "neither"` and `rule_v13 = True`. Their reasons end with the rule id, for example "(v1.3 A4)". By split: train 102 reviews, val 10, test_silver 4.

`label_schema.json` is now `schema_version` **1.3**. No class was added or renamed. The only removal is the escalation class retired by Jyad's decision (§4). Reasons written while adjudicating as "(v1.3 R#)" were normalised to "(v1.3 A#)" in the log.

## 4. Escalation redefinition (decided by Jyad, overrides the rubric)

**New definition.** Escalation means going to SAMA or another outside authority to report or complain, nothing else.

**Schema and tools.**
- `mentions_repeat_contact_or_tickets` was removed from `RUBRIC.md` (§6 rewritten; §0, §2 tie-break 4 and one §9 row updated; changelog §13 says "decided by Jyad").
- It was also removed from `label_schema.json`, where it survives only under `"retired_classes": {"escalation": {"mentions_repeat_contact_or_tickets": "none"}}`.
- The question, descriptions and zero-shot `jeb_option_ar` texts were rewritten.
- `scripts/label_app.py` and `scripts/validate_labels.py` were updated (§9).

**Final labels.**
- Every repeat-contact label became `none`:
  - 375 agreed labels, mechanically, logged with the reason "retired repeat-contact class maps to none (Jyad, v1.3)";
  - 13 disputed heads by decision.
- **Re-check, repeat → SAMA.** I scanned all 376 agreed repeat-contact reviews for outside-authority names: SAMA / Central Bank / SAMA Care, Ministry of Commerce, consumer protection, police, court or lawsuit or lawyer, "competent authorities", and similar. I read every hit. One review changed to `mentions_sama_or_formal_complaint` (`5644913260…`, a complaint filed with the Ministry of Commerce).
- **Re-check, SAMA → none.** I re-read all 79 SAMA-labelled reviews under the strict definition. 23 agreed labels → `none`:
  - urging others to complain;
  - rhetorical or sarcastic mentions;
  - an outside body that is only implied;
  - other people's complaints;
  - "how do I complain?" questions that name no body.
- **Result.** The final escalation head is `none` 4,796 and `mentions_sama_or_formal_complaint` 54 (train 53, val 1, test_silver 0).

**Human labels.** `data/processed/labeling/human_labels.jsonl` was backed up first.
- It has 4 lines, all escalation `none`, so there was nothing to remap. The file is unchanged (sha256 `bcfad85f…`). I re-checked it at the end.
- `validate_labels.py --human` gives OK with 4 warnings: the lines say `rubric_version` 1.2 while the schema is 1.3. This is expected. New saves from the app write 1.3.

## 5. Final `ambiguous` flag

Policy:
- For disputed reviews, I set the flag in my decision.
- For agreed reviews, the flag is A OR B.
- The flag was cleared where every note that set it cites only a gap that v1.3 settles. This follows the §12 rule "do not set ambiguous only because one of these rules settled the case". There are 124 such reviews:

| group | reviews |
|---|---|
| corrected reviews whose flag cited only the settled gap | 51 |
| agreed reviews whose flag cited only escalation contact-counting, which Jyad's decision makes moot | 22 |
| agreed reviews whose flag cited only another settled gap (A1–A9), with the label already v1.3-consistent | 51 |

The lists of uids are in `adjudication_stats.json` under `ambiguous_cleared`.

| split | final | A | B | A or B |
|---|---|---|---|---|
| train | 26.7% (1,069) | 25.1% | 27.6% | 29.9% |
| val | 26.5% (159) | 26.2% | 25.3% | 28.8% |
| test_silver | 24.0% (60) | 24.4% | 25.2% | 27.6% |
| all | **26.6% (1,288)** | 25.2% | 27.2% | 29.7% |

## 6. Final class distribution per split

| head | class | train | val | test_silver |
|---|---|---|---|---|
| friction | no_problem | 1,166 | 138 | 57 |
| | app_crash_slow_bug | 672 | 148 | 71 |
| | login_otp_nafath_lock | 563 | 77 | 33 |
| | fees_charges_refund | 418 | 32 | 9 |
| | transfer_payment_card_fail | 406 | 28 | 18 |
| | other_problem | 319 | 83 | 28 |
| | feature_missing_request | 307 | 75 | 21 |
| | customer_service_unresolved | 90 | 9 | 7 |
| | credit_decision_limit | 59 | 10 | 6 |
| churn_intent | frustrated_staying | 2,173 | 387 | 163 |
| | satisfied | 1,499 | 190 | 78 |
| | active_quit | 254 | 20 | 8 |
| | considering_switch | 74 | 3 | 1 |
| competitor | none | 3,526 | 565 | 232 |
| | praises_or_moving_to_competitor | 408 | 30 | 18 |
| | prefers_this_over_competitor | 66 | 5 | 0 |
| unmet_need | none | 3,469 | 500 | 220 |
| | instant_finance_bnpl | 171 | 24 | 7 |
| | limits_bills_autopay_controls | 128 | 18 | 6 |
| | other_need | 115 | 18 | 8 |
| | cards_cashback_rewards | 59 | 22 | 2 |
| | cheaper_fx_international_transfer | 57 | 18 | 7 |
| | sme_merchant_tools | **1** | 0 | 0 |
| escalation | none | 3,947 | 599 | 250 |
| | mentions_sama_or_formal_complaint | 53 | 1 | 0 |
| sharia_fee_transparency | none | 3,756 | 585 | 247 |
| | sharia_compliance_concern | 181 | 3 | 2 |
| | hidden_or_unclear_fees | 63 | 12 | 1 |

The batch-name split matches `splits.parquet` for all 4,850 reviews (train → `train_label_set`). `splits.parquet` and batch membership were not changed.

> **A10 note (2026-12-23):** AUDIT-L later fixed 2 train friction labels (`app_crash_slow_bug` → `other_problem`). The final train counts are now **670** `app_crash_slow_bug` and **321** `other_problem` (all splits: 889 and 432). `adjudication_stats.json` was recomputed from the final labels; the table above shows the A5d state.

## 7. Log format (`adjudication_log.parquet`)

The columns are `review_uid, head, label_a, label_b, final, sided_with, reason, rule_v13` (bool). Each row is one changed or disputed head. The row types are:

| rows | what | how to select |
|---|---|---|
| 283 | disputed heads (§2) | `label_a != label_b` and `head != "competitor_app_key"` |
| 9 | keys set by those competitor decisions | `label_a != label_b` and `head == "competitor_app_key"` |
| 117 + 7 | v1.3 corrections to agreed heads, plus 7 key rows (6 follow A3, 1 is the A10 key-only change) | `label_a == label_b` and the reason does not start with "retired" |
| 375 | mechanical escalation remap | the reason starts with "retired repeat-contact" |

- `sided_with` is computed from the original labels: `A`, `B`, or `neither` (a third option, or a correction to a label both annotators agreed on).
- A null `final` in a key row means "no competitor".
- I cross-checked every row against the final files: there were 0 mismatches.

## 8. Rare-class warning and recommendations (nothing merged)

**WARNING: `unmet_need = sme_merchant_tools` has 1 training example**, and 0 in val and 0 in test_silver. In the raw labels A had 2 and B had 1. A fine-tune cannot learn this class, and no silver split can evaluate it.

- **Recommendation:** map `sme_merchant_tools` → `other_need` in the fine-tune's label map, at training time only. Keep the original label in the data. Report the class as "not modelled" and leave it out of macro-averaged metrics.
- If the class matters for the portfolio, collect targeted examples before training: business accounts, POS/merchant acceptance, payment links. Pull them from the train pool by keyword and have them hand-labelled. Do not up-weight a single example.

No other class has fewer than 30 training examples. The following classes are trainable but have **almost no val/test_silver support**, so their per-class silver metrics would be noise:

| class | train | val | test_silver |
|---|---|---|---|
| escalation `mentions_sama_or_formal_complaint` | 53 | 1 | 0 |
| sharia `sharia_compliance_concern` | 181 | 3 | 2 |
| churn `considering_switch` | 74 | 3 | 1 |
| competitor `prefers_this_over_competitor` | 66 | 5 | 0 |
| sharia `hidden_or_unclear_fees` | 63 | 12 | 1 |
| unmet `cards_cashback_rewards` | 59 | 22 | 2 |

Recommendations for these classes:
- Use class-weighted or focal loss. SAMA escalation is now only 1.1% of the data.
- Evaluate these classes on the human test set (`test_human.parquet`), or on pooled val + test_silver. Do not report per-class F1 on test_silver alone.
- Consider a stratified re-draw if more labelling is planned. That decision is for Jyad and the coordinator; I did not change any split.

## 9. Files changed (before → after) and backups

Backups are in `data/processed/labeling/_backup_A5d_2026-12-23/`, with `SHA256SUMS.txt` holding the hashes taken before any edit.

| file | before | after |
|---|---|---|
| `docs/RUBRIC.md` | v1.2 | v1.3: header; §6 rewritten (2 classes, "decided by Jyad"); §0, §2 TB4 and a §9 row updated; **§12 addendum A1–A10** with a 15-row edge-case table; §13 changelog. Three clarifications made during the sweep: the A2 advice/"but" bullet, the A3 market and "never tried a worse" sentences, and the A4 operational test with the device-security note. 129 diff lines. |
| `data/processed/labeling/label_schema.json` | 1.2, escalation with 3 classes | 1.3, escalation with 2 classes, `retired_classes` map, changelog entry 1.3, new escalation question, descriptions and `jeb_option_ar` |
| `scripts/label_app.py` | `load_static()` cached for the life of the server; prefill used the saved value as is | the cache is keyed on the schema mtime (a refresh picks up v1.3); retired values pre-fill as their replacement; sidebar rule 7 defines escalation; "Unsure" becomes rule 8 |
| `scripts/validate_labels.py` | a retired value gets the generic "not a class id" error | a retired value gets "…was retired in schema 1.3; use 'none'"; docstring says v1.3 |
| `scripts/test_label_app.py` | asserts rubric 1.2 | asserts 2 escalation options with no "Repeat" option, and rubric 1.3 |
| `scripts/test_validate_labels.py` | 18 error cases | 19: new case "retired class (v1.3)" checks the message |
| `docs/HOW-TO-LABEL.md`, `docs/ANNOTATOR-BRIEF.md` | point to v1.2 | point to v1.3 (2 lines each) |
| `data/processed/labeling/human_labels.jsonl` | 4 lines | unchanged (backed up; nothing to remap) |
| new: `silver/final/*.jsonl` (25), `silver/adjudication_log.parquet`, `silver/adjudication_stats.json`, this log | none | written by A5d |

Not changed:
- `splits.parquet`, `batches/`, `silver/opusA`, `silver/opusB`;
- the Sonnet archive, the `opus_audit*` files and `predictions/`;
- every `review_uid`.

## 10. Tests and validation (re-run after all changes)

- `validate_labels.py batches/<b>.jsonl silver/final/<b>.jsonl` gives OK for all 25 batches: full coverage, batch order kept, no warnings.
- `scripts/test_validate_labels.py`: OK. The valid file passes and all 19 error cases fail as they should, including the retired class.
- `scripts/test_label_app.py`: OK (escalation renders with 2 classes, rubric 1.3, validator `--human`, resume, prefill). The test writes to a temporary labels file. The real `human_labels.jsonl` keeps sha256 `bcfad85f…` after the test.
- `validate_labels.py --human test_human.parquet human_labels.jsonl`: OK with 4 warnings (`rubric_version` 1.2 vs schema 1.3).

## 11. Open points and residual risks

1. **Old label files now fail the v1.3 validator** because they contain the retired class: opusA/opusB (25 + 25 files), the Sonnet archive and the `opus_audit*` files. They are historical, so I left them unchanged. Use `silver/final/` from now on.
2. **Zero-shot (jeb) escalation options changed.** `predictions/zeroshot_jeb_val_n50.parquet` was produced with the old 3-option escalation prompt, so its escalation column is stale.
3. `scripts/opus_audit.py` line 37 still lists the retired class. It is a historical audit tool and was left unchanged. Update it before any rerun.
4. The keyword sweeps cannot guarantee completeness. The second pass found 6 conflicts the first pass had missed. A few unusual phrasings may still hold a v1.3 conflict among agreed labels. The two annotators agreed on 94.6% of reviews on all six heads, which bounds the risk.
5. Ambiguous flags on agreed reviews were cleared only where the A/B notes show that the reason was a settled gap. Other flags keep the conservative A-or-B union, so the final rate (26.6%) is above A alone (25.2%).
6. The judgment calls behind the A2, A3 and A4 clarifications (§9) were mine, made to keep the sweep consistent. Jyad may want to confirm them.
