# AUDIT-D: labeling infrastructure (A5a), Sonnet silver labels, rubric v1.2 (2026-12-23)

Auditor: Opus 5.5 at max effort, following `docs/AUDIT-BRIEF.md`.
- Scratch work: `<scratch>\AUDIT-D\`. Files holding review text were deleted at the end.
- Everything needed to reproduce the numbers is in the project.
- No review text appears in this report. Arabic fragments are short paraphrases.

## Verdict: **PASS-WITH-FIXES**

The A5a splits and batches are correct and leak-free at the group level, and they reproduce exactly.
- Every number in the A5a log that I re-derived matched.
- Nothing blocks labeling.

What I fixed:
- the validator was too lax;
- localhost-only binding depended on the working folder;
- nothing protected the frozen splits and batches from a re-run;
- `agreement.py` was broken;
- one test was fragile.

The Sonnet silver labels are decent: 85–98% agreement per head with a blind Opus pass (population-weighted 89–99%). Most of the disagreement comes from rubric gaps and genuinely ambiguous dialect, not from Sonnet errors.

Rubric v1.2 settles all 25 reported gaps with tie-break rules. No class was added; the data did not justify any of the three candidates.

---

## 1. Verified claims

| # | claim (source) | how verified | result |
|---|---|---|---|
| 1 | `splits.parquet` has 142,911 rows with unique `review_uid` = the usable rows (ar, not low-content) (A5a) | recomputed from the current `reviews.parquet`; joined app_key/store/rating | ✓ same uid set; 0 app/store/rating mismatches |
| 2 | dedup: 122,136 groups, 118,182 singletons, 24,729 rows in multi-member groups, 338 groups ≥10, 18 groups ≥100 | recounted from `splits.parquet` | ✓ exact |
| 3 | 0 dup groups span {test_human, test_silver, val, train}; the 29 crossing groups are eval reps + their `eval_dup_excluded` siblings | groupby on `dup_group` | ✓ 0 cross; 29 = rep + siblings; all 46 `eval_dup_excluded` rows sit in eval groups, none with train |
| 4 | exact-duplicate leakage after the Gate-1 PII re-clean (296 texts changed after the split) | recomputed `dedup_key` on the current text | ✓ 0 keys cross sides (1 key now spans 2 groups on the same side) |
| 5 | near-duplicate leakage at the 0.8 Jaccard threshold | brute-force exact 5-gram Jaccard of every eval key against all 123k train keys (sparse products, independent of the LSH) | **✗ minor (D6)**: test_human 0, test_silver 2, val 3 eval rows have a ≥0.8 twin in train_pool (LSH misses). None is in `train_label_set`. |
| 6 | stratification: 50/25/25 rating mix, ≥10 per app, Apple quota | recount per split | ✓ 150/75/75, 125/63/62, 300/150/150; per-app minimum 12/11/16; all 18 apps have Apple rows; per-app counts equal `split_stats.json` |
| 7 | label set: 4,000 = 1,600 random + 343×6 + 342 heuristic | recount of `sel_reason` | ✓ `sel_reason` is set only in `train_label_set`; every `heur_X` row has X in `heur_hits`; at most 1 row per dup group; per-heuristic hit/in-set/in-random counts equal `split_stats.json` |
| 8 | label set rating mix 2,198 / 154 / 1,648; random part uniform over rows | recount | ✓; random-part mix ≈ train rows (pos 59.5% vs 61.6%, neg 37.2% vs 35.4%, mid 3.3% vs 2.9%) |
| 9 | batches: 25 files, 4,850 rows, `{review_uid, app_key, rating, text}`, "0 stale rows" | every row joined to the current `reviews.parquet` and `splits.parquet` | ✓ each uid in its split; union = the 3 splits; 0 stale text; 0 app/rating mismatches; test_human = 300, `order_idx` 0..299 |
| 10 | batch membership is stable and reproducible | dry run of `build_batches` logic against the files; a full rebuild on a scratch copy | ✓ 4,850/4,850 rows in the same file and position; the rebuild is byte-identical for 26/26 files (25 batch files + `test_human.parquet`) |
| 11 | PII-clean batches | `pii_hits` on all batch text and test_human; `scripts/test_pii.py` | ✓ 0 hits, PASS |
| 12 | label app saves, resumes and pre-fills; blocks incomplete saves | `test_label_app.py` (extended) | ✓ |
| 13 | label app is localhost-only | AppTest from a different working folder; live launch + `netstat` | **✗ before the fix (D2)**: `server.address` was `None` outside `finpulse\`. ✓ after the fix: a launch from another folder listens on `127.0.0.1:8501` only and the health check is ok |
| 14 | orchestrator: test_silver passA vs passB friction κ 0.91 … all-6 88.4% | `agreement.py` (fixed) | ✓ exact (all 4,300 overlap rows: friction κ 0.93, unmet κ 0.87, all-6 89.0%) |
| 15 | zero-shot output is degenerate | recount of the predictions file | ✓ friction = app_crash 50/50, escalation never `none`, competitor 40/50 praises, sharia never `none` (8 friction options, pre-v1.1, as logged) |
| 16 | heuristic precision eyeball: sharia ≈7/10, escalation ≈9/10, churn ≈3/10, competitor ≈6/10 | proxy: share of `heur_X` picks that Sonnet passA labeled with the target class (random base rate 0.4–2.9%) | partly: sharia **43%**, escalation **77%** (both overstated), churn 31% ✓, competitor 63% ✓ |
| 17 | Sonnet files validate | old and new validator on all 48 files | ✓ old: all OK except passB/train_004 (50/200). The new validator also flags 2 self-competitor keys (D1). |
| 18 | `human_labels.jsonl` does not exist (Jyad has not started) | file check, before and after every test | ✓ absent throughout; the tests use a temp file |

---

## 2. Sonnet silver labels vs Opus (portfolio finding)

### Design
- **Sample:** 200 reviews from the 4,850 labeled batch rows: 141 train_label_set, 38 val, 21 test_silver. 172 of them are also in passB.
- **Strata:** mutually exclusive cells built from the archived Sonnet labels.
  - RARE (90): either pass gave a rare class; 16 class cells, roughly equal quotas.
  - AMB (45): either pass set `ambiguous=true`.
  - HMISS (20): a rare-class regex fired but Sonnet said none or default.
  - REST (45).
  - AMB, HMISS and REST are each split eval/train.
- **Estimates:** design weights N/n give population estimates for the 4,850 rows, with a within-cell bootstrap for the 95% CI.
- **Blindness:**
  - The sampler wrote the items without strata or labels.
  - I labeled all 200 under rubric v1.1 before opening any Sonnet label, and froze the file with sha256 `1ccf582a…cbb0`. The archived `opus_audit_sample_blind.jsonl` has that hash.
  - The decisions I applied in gap cases became the v1.2 rules.
- **Reproduce:**
  - `python -I -X utf8 scripts/opus_audit.py design` re-derives the identical sample (True);
  - `python -I -X utf8 scripts/opus_audit.py compare` prints the table below.

### Agreement table (blind Opus labels)

| head | passA agree (κ), n=200 | passA, population-weighted [95% CI] | passB agree (κ), n=172 | Sonnet A vs B (κ), same 172 |
|---|---|---|---|---|
| friction | 85.5% (0.83) | 89.0% [84.6, 92.8] | 84.9% (0.82) | 89.5% (0.88) |
| churn_intent | 98.0% (0.96) | 99.0% [97.8, 99.9] | 97.1% (0.95) | 98.3% (0.97) |
| competitor | 97.5% (0.87) | 98.1% [96.1, 99.5] | 99.4% (0.96) | 98.8% (0.92) |
| unmet_need | 91.5% (0.74) | 95.6% [93.2, 97.5] | 91.3% (0.72) | 96.5% (0.88) |
| escalation | 96.0% (0.80) | 95.9% [92.4, 98.7] | 97.1% (0.83) | 98.3% (0.89) |
| sharia_fee_transparency | 98.0% (0.81) | 99.0% [98.3, 99.7] | 99.4% (0.94) | 99.4% (0.93) |
| **all 6 heads exact** | **71.0%** | **78.7%** | 73.8% (weighted 83.0%) | — |

- **Competitor key:** where both flag a competitor, the key agrees 18/18 (A) and 15/15 (B).
- **`ambiguous` flag vs Opus:** κ 0.37 (A) and 0.57 (B), so the flag is unreliable. Opus flagged 38.5% of this enriched sample.
- **Where the disagreement sits:** on items Opus flagged ambiguous, friction agreement is 66% against 98% on clear items (unmet_need 80% vs 98%).
- **By stratum:** friction agreement is 62% in the Sonnet-ambiguous stratum and 96% in REST.
- **After review** (`opus_audit_sample.jsonl`, v1.2-consistent), passA agreement:

| head | friction | churn | competitor | unmet | escalation | sharia | all-6 (weighted) |
|---|---|---|---|---|---|---|---|
| passA agree | 88.5% | 99.0% | 97.5% | 92.5% | 97.0% | 99.0% | 77.0% (82.4%) |

### Error decomposition: 67 head-level passA vs Opus-blind disagreements
These are listed one by one in `silver/opus_audit_disagreements.csv`.

| category | n | share |
|---|---|---|
| **S**: Sonnet clearly wrong under v1.1 | 11 | 16% |
| **O**: the blind Opus label was the weaker one on review | 12 | 18% |
| **G**: one of the reported rubric gaps (now settled in v1.2) | 19 | 28% |
| **A**: genuinely ambiguous text; both labels defensible | 25 | 37% |

By head:
- friction 29: S 3, O 7, G 6, A 13;
- churn 4: S 1, O 2, A 1;
- competitor 5: S 1, G 2, A 2;
- unmet_need 17: S 3, G 9, A 5;
- escalation 8: S 3, O 2, G 1, A 2;
- sharia 4: O 1, G 1, A 2.

### Sonnet error patterns (per-class recall/precision of passA against Opus-blind)
1. **Implicit repeat contacts are missed.** `mentions_repeat_contact_or_tickets` recall is 0.63 (12/19), precision 0.92. Typical misses: «كل ما اكلم الدعم…», «انتهت جميع المحاولات», «كل مرة يقولون اتصل…».
2. **Competitor statements without an explicit "better".** `praises_or_moving_to_competitor` recall is 0.71, precision 1.00. Misses: parity («مثل بعض البنوك»), moving to an unnamed provider («[review fragment removed]»), and "pricier than the others".
3. **Needs.** `instant_finance_bnpl` recall is 0.58: complaints about BNPL terms (grace period, half down payment, a 200 SAR cap) were labeled `none`. The reverse also happens: a *malfunctioning existing* feature became a need (an international-transfer option that disappears; a stuck international transfer → FX). `other_need` has P 0.57 / R 0.44.
4. **Friction boundaries.**
   - A purchase that was charged but never created was labeled `fees_charges_refund` instead of `transfer_payment_card_fail` (tie-break 3).
   - `other_problem` is the noisiest class (P 0.63 / R 0.57).
   - Fee-reduction wishes are split between `fees_charges_refund` and `feature_missing_request` inconsistently across similar reviews.
5. **Churn.** «[review fragment removed]» ("or you'll lose us") was read as `frustrated_staying`, not as a conditional exit.
6. **Self-agreement is not accuracy.** Sonnet A vs B agrees more than Sonnet vs Opus on every head (unmet κ 0.88 vs 0.74; friction 0.88 vs 0.83). The 88–89% all-6 A/B figure overstates label quality, as the ORCHESTRATION caveat warned.

The blind Opus labels were weaker on 12 items, chiefly:
- calling an IVR-code failure a login problem when the review is about the support line;
- over-reading implied needs;
- reading regret as an exit signal;
- counting one sitting of unanswered calls as repeat contact.

These are corrected in the final file.

**Caveats.**
- Both models are Claude-family, and the cross-family check was dropped (Decision 02). Opus is **not gold**; Jyad's 300 human labels remain the anchor.
- The sample is enriched for rare and ambiguous items. Use the weighted column for population statements and the unweighted one for "hard cases". With n = 200, see the CIs.

**Portfolio sentence:**
> On a 200-review stratified audit, Sonnet silver labels matched a blind Opus re-annotation on 85–98% of heads (κ 0.74–0.96; population-weighted 89–99%). Only 16% of the disagreements were clear Sonnet errors; most were rubric gaps (28%) or genuinely ambiguous dialect (37%). Two Sonnet passes agreed with each other more than with Opus on every head, so same-model agreement overstates quality.

---

## 3. Defects

| id | severity | defect and evidence | status |
|---|---|---|---|
| D1 | major | **`validate_labels.py` was not strict enough and contradicted the rubric.** It accepted: a competitor key equal to the reviewed app (2 rows: passB/train_007 line 88, train_017 line 5); the literal placeholder `other:<name>`; a key with `competitor=none` and no key with a competitor; unknown or missing fields; non-string notes; an empty key `""`. It also *rejected* the rubric's own `other:<name>` format, which the label app wrote. The rubric, ANNOTATOR-BRIEF, app and validator used three different conventions. | **fixed**: one format (app key / `other` / `unnamed` / null, null exactly when `competitor=none`, never the own app); strict field set; notes ≤12 words and no Arabic for LLM output; `--partial` and `--human` modes; parquet batches; globs. New `test_validate_labels.py` covers 18 error cases. |
| D2 | major | **"Localhost only" depended on the working folder.** Only `finpulse\.streamlit\config.toml` existed (project-level, read from the CWD). From any other folder, `server.address` is unset, which binds all interfaces (AppTest from another CWD: `None`). | **fixed**: added `scripts\.streamlit\config.toml` (script-level, CWD-independent; verified live: `127.0.0.1:8501` from another folder). The app now refuses to render any review unless the bind is loopback. The documented command adds `--server.address localhost`. |
| D3 | major | **The frozen invariant was unprotected.** Re-running `make_splits.py` would silently overwrite `splits.parquet` and all batches, and it can no longer reproduce the same draw (text changed after the split). `build_batches.py` deleted and rewrote all files with no membership check, so a row-order change in `reviews.parquet` would silently reshuffle batch membership under existing labels. | **fixed**: `make_splits.py` refuses if `splits.parquet` exists (unless `--force`). `build_batches.py` plans in memory and refuses if any file's membership or order would change (unless `--force`). Verified on a scratch copy: the refusal touched no file; a no-op rebuild is byte-identical (26/26). |
| D4 | minor | `label_app.py` hard-coded `RUBRIC_VERSION = "1.1"`, wrote `other:<name>` keys, and silently dropped unreadable lines of `human_labels.jsonl`. | **fixed**: version read from the schema; `other` + `notes: "… \| other: <name>"` (v1.1 keys are still pre-filled correctly); unreadable lines are counted and shown as a warning. |
| D5 | minor | `agreement.py` crashed after the passes were moved to `silver/_archive_sonnet/` (hard-coded `silver/passA`). | **fixed**: defaults to the archive; `--a/--b` compare any folder or file; duplicate-uid check; deprecated pandas `join` suffix args replaced. |
| D6 | minor | Residual near-duplicate leakage from LSH false negatives. Eval rows with a ≥0.8 Jaccard twin in train_pool: test_human 0, test_silver 2, val 3. At ≥0.7: 7/11/19, with 1 val twin in `train_label_set`. | **not fixable** (splits are frozen). Listed in `data/processed/labeling/eval_neardup_flags.csv` for a sensitivity check (metrics with and without these rows). |
| D7 | minor | `test_label_app.py` addressed radios by index. AppTest orders them by column, so `radio[2]` is churn, not competitor. The old test passed by coincidence. | **fixed**: radios are looked up by label. |
| D8 | minor | `sme_merchant_tools` has 2 Sonnet labels in 4,850 rows, far below Decision 02's ≥50–100 floor for minority classes. `credit_decision_limit` (57), `cards_cashback_rewards` (59), `hidden_or_unclear_fees` (66), SAMA (72) and `prefers_this` (77) are near the floor. | **recommended** (judgment): add a targeted extra batch from train_pool (new files; existing membership untouched), or merge SME into `other_need` for modeling only. |
| D9 | minor | The A5a log overstates heuristic precision for sharia (≈7/10 vs a 43% Sonnet proxy) and escalation (≈9/10 vs 77%). The main sharia false positives are «حرام عليكم»/«حرامي» and positive «بدون فوائد». | report only; the oversampling still lifts these classes 10–100× over random. |
| D10 | minor | passB is incomplete: train_005/006 are missing and train_004 has 50/200, so A-vs-B covers 4,300 rows. | report only (archived; not used for training). |
| D11 | info | 25 rubric gaps reported by the annotators, plus 5 more found in this audit. | **fixed**: rubric v1.2 (§5 below). |

---

## 4. Changes made

Backups (with SHA256SUMS) are in `data/processed/labeling/_backup_AUDIT-D_2026-12-23/`. They cover RUBRIC.md, ANNOTATOR-BRIEF.md, HOW-TO-LABEL.md, label_schema.json, label_app.py, validate_labels.py, test_label_app.py, agreement.py, make_splits.py and build_batches.py.

**Not changed:**
- `splits.parquet` (mtime 2026-12-22 23:48);
- batch files and `test_human.parquet` (mtime 2026-12-23 00:04);
- all `review_uid` values;
- the Sonnet archive.

| file | before → after |
|---|---|
| `docs/RUBRIC.md` | v1.1 → **v1.2**: same heads and class ids. New rules: §0 key format and `ambiguous` definition; §1 rules 1 and 8; friction tie-break 2 rewritten and 11–19 added; churn 7–8; competitor superlative/parity/unnamed/"worse than others"; unmet definitions + fee-wish routing; escalation 2–4; sharia 2–6. 23 new edge-table rows; §11 changelog. |
| `data/processed/labeling/label_schema.json` | 1.1 → **1.2**: `competitor_app_key_values` = 18 keys + `other` + `unnamed` (dropped `other:<name>`); added `competitor_app_key_rule`, `ambiguous_rule`, `notes_rule`, `changelog`; `desc_en`/`desc_ar` updated for 24 classes. Class ids and `jeb_option_ar` are unchanged (asserted), so `zeroshot_baseline.py` is unaffected. |
| `scripts/validate_labels.py` | rewritten (D1). Same 2-argument CLI still works. |
| `scripts/test_validate_labels.py` | **new**: synthetic-only unit test → `OK … 18 error cases fail …`. |
| `scripts/label_app.py` | localhost guard, schema-driven version and key list, `other` format, skipped-line warning, 2 extra sidebar rules (D2, D4). |
| `scripts/.streamlit/config.toml` | **new**: script-level copy of the project config (D2). |
| `scripts/test_label_app.py` | adds the guard test, `other` format (missing name blocked), rubric 1.2, `validate_labels --human` on the saved file, no duplicate line on Back, the real file untouched; radio lookup by label. **Re-run: OK**, also from another working folder. |
| `scripts/agreement.py` | D5. |
| `scripts/make_splits.py`, `scripts/build_batches.py` | overwrite and membership guards with `--force` (D3). The `build_batches` write path is otherwise identical (plan → check → write → PII check). |
| `scripts/opus_audit.py` | **new**: reproduces the sample design and the Sonnet-vs-Opus tables. |
| `docs/ANNOTATOR-BRIEF.md`, `docs/HOW-TO-LABEL.md` | v1.2 key format, validator rules, localhost flag, short v1.2 highlights, `--human` check command. |
| `data/processed/labeling/silver/` | **new** (git-ignored, no review text): `opus_audit_sample.jsonl` (final, validator format, v1.2-consistent), `opus_audit_sample_blind.jsonl` (frozen blind labels), `opus_audit_sample_design.csv`, `opus_audit_disagreements.csv`, `opus_audit_compare_*.json`. |
| `data/processed/labeling/eval_neardup_flags.csv` | **new** (D6). |

Tests re-run, all passing:
- `test_label_app.py` OK;
- `test_validate_labels.py` OK;
- `test_pii.py` PASS;
- `validate_labels.py --partial "batches/*.jsonl" silver/opus_audit_sample.jsonl` OK (200/4,850), and the same for the blind file.

The final audit labels differ from the blind ones in 19 heads and 12 `ambiguous` flags, each with its reason:
- 13 are corrections after review: the 12 "O" items (#20, 44, 48, 52, 85 friction, 91, 127, 130, 145, 166, 197, 199), plus #85 unmet_need, an "A" item where I adopted Sonnet's reading;
- 6 follow v1.2 rules (#38, 133×2, 110, 81, 47);
- 12 `ambiguous` flags were cleared where a v1.2 rule now settles the case.

---

## 5. Rubric v1.2 changelog (full table in `docs/RUBRIC.md` §11)

**No new classes.** I sized the candidates on the 142,911 usable reviews with regexes, then hand-read the hits that fall in the labeled pool:

| candidate | share of reviews | rows in the labeled pool | decision |
|---|---|---|---|
| card/SIM delivery delays | ≈0.14% | 16 of 4,850 | rule (Sonnet scattered these over 6 classes) |
| account-opening refusal | ≈0.08% | 8 | rule (Sonnet put 6 of 8 in login) |
| app migration (old vs new app) | 2.2% (SNB 1,169, Alinma 738, Riyad 355) | 132 | rule: it is a *cause* that already maps to symptom classes (crash 55, other 31, login 29, missing feature 9). Migration analysis is better done with `app_version`/release dates than with a label. |

Rules for the 25 reported gaps:
- **Freeze vs login:** freezing, closing or slowness at any screen → crash. Authentication failures → login: code, Nafath, biometric, device, session expiry, logout to the login screen, or an error at sign-in. "يطلعني من التطبيق" alone → crash.
- **Complaint + request:** the failure goes to friction, the request to unmet_need. "Please fix" is not a need.
- **Escalation, vague target:** «رفعت شكوى» → repeat/ticket, with no `ambiguous` needed.
- **Escalation, threats:** a threat to an outside body, or a complaint "against you", → formal. A sarcastic mention counts.
- **Old vs new version:** the symptom decides. Vague "bad since the update" → crash. A preference for the old design → other_problem. "Bring back the old app" → unmet none.
- **Star/text contradiction:**
  - a complaint is a complaint even at 5★ (`frustrated_staying` + `ambiguous`);
  - praise at 1★ → satisfied + `ambiguous`;
  - stars decide only for text with no evaluation, or evenly balanced text.
- **Superlatives and parity:** "أفضل بنك" → none. Parity ("like other banks/Tabby") and "pricier than the others" → praises_or_moving (key or `unnamed`).
- **Garbled text:** labeled from the stars, other heads none, `ambiguous`.
- **Accounts and cards:**
  - an account-opening refusal (any reason) → login;
  - a card or SIM not delivered or issued → other_problem;
  - a BNPL account blocked for payment or credit reasons → credit, while access blocks → login;
  - collection harassment → other_problem, unless the fee itself is the complaint.
- **Riba and religious content:**
  - late fee + riba → fees + Sharia;
  - non-financial religious objections (music) → none;
  - idioms («حرام عليكم», «حرامي», «علي الحرام») → none.
- **Needs:**
  - domestic transfer fees, top-up methods, cash deposit, salary timing and domestic-worker salaries → `limits_bills_autopay_controls` (now defined as domestic money movement and controls);
  - Samsung Pay and tap-to-pay → `cards_cashback_rewards`.
- **BNPL limit vs terms:** a limit or acceptance issue, even a polite "raise my limit", → `credit_decision_limit`. Wishes about terms (months, grace period, stores) → `feature_missing_request`. In both cases unmet_need = `instant_finance_bnpl`.
- **Churn:**
  - a reinstall is not churn;
  - short exit phrases count only when clearly the reviewer's own departure;
  - moving to an unnamed bank → competitor `unnamed`, with churn labeled separately.
- **Beneficiaries:** a failed add or activation → transfer fail; its OTP not arriving → login; a complaint about the waiting period or verification step → other_problem + limits need.
- **Policies:** a minimum top-up is a design limit → missing feature + limits. The app opening a browser or store page → crash.

Added from this audit:
- fee-reduction wishes → `fees_charges_refund`;
- a generic «فيه مشكلة في التطبيق، أصلحوها» → crash;
- counting contacts: one sitting of unanswered calls is a single contact, and third-party contacts do not count;
- conditional vs firm exits;
- fraud vs hidden fee: "theft" or "too high" alone is not a hidden fee;
- the `ambiguous` definition.

---

## 6. Residual risks and recommendations
1. **Frozen splits are not reproducible from code**, because text changed after the split. `splits.parquet` is the source of truth; never use `--force` once labels exist.
2. **Near-duplicates (D6):** report eval metrics with and without the rows in `eval_neardup_flags.csv`.
3. **Eval design:** the eval splits keep one representative per dup group, so template praise is down-weighted against the population (documented by A5a). Reweight with `group_size` for population-level claims.
4. **Thin minority classes (D8).** Decide before the Opus relabel whether to add an SME-targeted batch or merge the class for modeling.
5. **Rubric length:** v1.2 has 19 friction tie-breaks. For the Opus relabel, give the annotator the full rubric plus the §9 edge table. Validate every batch with the new validator; it now rejects self-competitor keys and other inconsistencies the old one let through.
6. **Labels are not gold.** The Opus audit labels and the coming Opus relabel are the same family as the Sonnet passes. Quality claims must rest on Jyad's 300 human labels, with Opus-vs-human agreement as the headline.
7. **Zero-shot baseline:** the stored output uses the 8 pre-v1.1 friction options (as logged). Re-run it on the final eval split before the comparison table.
8. **Which audit file to use:** `opus_audit_sample.jsonl` is the v1.2-consistent reference for checking the Opus relabel. Use `opus_audit_sample_blind.jsonl` only for the Sonnet-vs-Opus finding above.
