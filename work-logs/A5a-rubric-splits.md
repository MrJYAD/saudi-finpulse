# A5a: annotation rubric, dedup + splits, LLM batches, human labeling app, zero-shot hook (2026-12-22/23)

Status: all 5 deliverables done and tested. No labels exist yet (Jyad's labeling and the LLM annotation are next).

## Files
- `docs/RUBRIC.md`: binding rubric v1.0 (6 heads, definitions, tie-breaks, 2–4 paraphrased dialect examples per class, edge-case table, LLM output format)
- `data/processed/labeling/label_schema.json`: machine-readable twin (en/ar names and descriptions, jeb question and option phrases). A check confirms every class id appears in RUBRIC.md.
- `scripts/ar_text.py`: shared normaliser, `dedup_key`, heuristic regexes, alias-pattern loader
- `scripts/make_splits.py` → `splits.parquet`, `batches/*.jsonl`, `test_human.parquet`, `split_stats.json` (all numbers below come from that file). Run: `python -I -X utf8 scripts/make_splits.py` (~3 min, deterministic, seed 20261222)
- `scripts/label_app.py` + `.streamlit/config.toml` (binds to **localhost only**, usage stats off) + `scripts/test_label_app.py`
- `docs/HOW-TO-LABEL.md`
- `scripts/zeroshot_baseline.py` → `data/processed/labeling/predictions/zeroshot_jeb_val_n50.parquet`
- `data/processed/labeling/` is already git-ignored.

## Dedup
Normalisation (`ar_text.normalize`): strip tashkeel and tatweel; أإآٱ→ا, ى→ي, ة→ه; Latin lower-cased; runs of 3 or more identical characters → 1. The dedup key also removes punctuation and emoji and collapses consecutive repeated words ("جدا جدا جدا" → "جدا").
Near-duplicate step: exact-key groups first, then MinHash (128 perms) + LSH (threshold 0.8) on character 5-gram shingles of the unique keys. **Every LSH candidate pair is then checked against the exact Jaccard (≥ 0.8)** before union-find.

| | |
|---|---|
| usable rows (ar, not low-content) | 142,911 |
| unique dedup keys | 123,266 |
| LSH candidate pairs / verified ≥0.8 | 2,711 / 1,203 |
| final dup groups | **122,136** (118,182 singletons) |
| rows in multi-member groups | 24,729 (17%) |
| groups ≥10 / ≥100 rows | 338 / 18 |

Largest groups are all one-line praise templates spread across 14–18 apps: «ممتاز جدا» 2,109 · «اكثر من رائع» 599 · «تطبيق ممتاز جدا» 524 · «ممتاز بارك الله فيكم» 517 · «جميل جدا» 312 · «جزاكم الله خير» 267 · «خدمه ممتازه جدا» 252 · «رائع جدا» 251 · «تطبيق رائع جدا» 240 · «التطبيق لا يعمل» 221 (mean 1.34★, the only negative one in the top 12) · «جيد جدا» 211.

## Splits (`splits.parquet`: review_uid, split, dup_group, sel_reason + group_size, app_key, store, rating, heur_hits, competitor_keys)
| split | rows | note |
|---|---|---|
| test_human | **300** | 150 / 75 / 75 (1–2★ / 3★ / 4–5★); 273 Play / 27 Apple; 12–25 per app |
| test_silver | **250** | 125 / 63 / 62; 224 / 26; 11–19 per app |
| val | **600** | 300 / 150 / 150; 559 / 41; 16–61 per app |
| eval_dup_excluded | 46 | non-representative members of eval-sampled dup groups (kept out of train and eval) |
| train_label_set | **4,000** | 1,600 random + 2,400 heuristic; ratings neg 2,198 / mid 154 / pos 1,648 |
| train_pool | 137,715 | unlabeled remainder (train = train_label_set ∪ train_pool) |

How the eval splits were sampled: one random representative per dup group was eligible, and the three eval splits were drawn in turn (test_human → test_silver → val) from groups not used yet. Per-app quota = 10 + the remainder split by √(app size). Rating buckets used a 2-D largest-remainder allocation to hit exactly 50/25/25. Store: Apple quota per app = max(1, proportional) where the app has Apple rows. Leakage check (run after the build): **0 dup groups** span more than one of {test_human, test_silver, val, train}. The 29 groups that do span splits pair an eval representative with its own `eval_dup_excluded` siblings, which is intended. review_uid is unique, and splits.parquet has 142,911 rows.

**Batches:** `train_001…020` (200 each), `val_001…003` (200), `test_silver_001…002` (125 each). Fields `{review_uid, app_key, rating, text}`. Text is unchanged, with no app name prepended. Rows are shuffled, so heuristic picks are mixed with random ones, and `sel_reason` is **not** in the batches (annotators stay blind to it).
`test_human.parquet` = 300 rows in a seeded random order (`order_idx`). The app reads it.

## Rare-class heuristics (regex on normalised text; patterns in `ar_text.HEURISTICS`)
Selection priority: rarest first, equal quotas (~343), with any leftover rolling forward. At most one review per dup group. Random part first (uniform over train-pool rows, one per group).

| heuristic | hits (all usable) | hits (train pool) | selected by it | in label set (any reason) | of which in random 1,600 |
|---|---|---|---|---|---|
| sharia | 1,063 | 1,051 | 343 | 389 | 12 |
| escalation | 1,393 | 1,379 | 343 | 402 | 16 |
| churn_quit (added) | 1,916 | 1,893 | 343 | 433 | 31 |
| competitor (aliases ≠ own app + generic "بنك ثاني/باقي البنوك/أحسن منكم") | 3,608 | 3,550 | 343 | 517 | 35 |
| unmet_need | 8,336 | 8,249 | 343 | 647 | 82 |
| fees | 2,795 | 2,749 | 343 | 543 | 26 |
| otp_nafath | 5,885 | 5,800 | 342 | 561 | 83 |

The random column shows how rare these signals are: in a purely random 1,600, sharia/escalation hits are each about 1%. With oversampling, every rare head should now reach the design's ≥50–100 floor, provided the heuristic precision holds.
Precision eyeball (10 random selections each): sharia ≈ 7/10 real (false hits are «حرام عليكم» / «حرامي»), escalation ≈ 9/10, churn_quit ≈ 3/10 (most are **"deleted and reinstalled"** troubleshooting; the rubric covers this), competitor ≈ 6/10 true comparisons (the rest are transfer-destination mentions or bill names such as "فاتورة stc pay").
Alias frequency check (A4's request): 404 normalised alias terms, **257 have 0 hits**. 17 apps are named in other apps' reviews (al_rajhi 1,117, tabby 386, tamara 343, stc_bank 192, alinma 117, sab 81, snb 73, barq 66 …). Top terms: الراجحي 4,273, تابي 3,263, تمارا 2,527, الانماء 1,018. The safer patterns were used for ambiguous aliases. A safer piece that is itself ambiguous (bare «ساب») was dropped, and «تبي» is never used.

## Label app
`streamlit run` works headless (health endpoint `ok`, localhost:8501 only). `test_label_app.py` (Streamlit AppTest) checks: render with 6 radio heads; an incomplete submit is blocked with an error and nothing is saved; a full fake label is saved and the app advances to #2; a fresh session resumes at #2; Back shows the saved labels pre-filled. The test writes to a temp file via `FINPULSE_LABELS_PATH` and deletes it. **The real `human_labels.jsonl` does not exist yet.** Record fields: the 6 heads, competitor_app_key, ambiguous, notes, annotator, rubric_version, saved_at, order_idx, app_key, rating. The file is append-only and the last line per uid wins.
Command for Jyad (in `finpulse`): `.venv\Scripts\streamlit.exe run scripts\label_app.py`

## Zero-shot hook
Each head is one multi-way jeb question (question_ar + jeb_option_ar from the schema), run in forward and reversed option order and averaged, max_len 256. Ran on 50 val reviews in seconds on GPU. Output: 1,400 rows (review × head × option, `is_pred`).
**The result is degenerate, as A4 and Decision 02 predicted:** friction = app_crash_slow_bug for 50/50, escalation never `none` (26 SAMA / 24 repeat), competitor 40/50 "praises competitor", sharia_fee never `none`. Rating proxy: churn=`satisfied` for only 4/12 of the 4–5★ reviews. Useful only as the "zero-shot" row of the final comparison table. Do not use it for analytics.

## Update 2026-12-23 (orchestrator decisions + Gate-1 PII re-clean)
- **Rubric v1.1:** new friction class **`credit_decision_limit`**, so friction now has 9 classes. It covers a rejected BNPL/finance application, not-eligible, and a credit limit reduced, frozen, or not raised. New tie-breaks 7–10 in RUBRIC.md: a decline vs a technical checkout error (`transfer_payment_card_fail`), credit vs transfer limits, vs `fees_charges_refund` (only when the anger is about money not returned), and vs `customer_service_unresolved` (the decision is the root cause). Rejection is removed from `other_problem`, the edge-case table is updated, and `label_schema.json` is at 1.1 (a check confirms all class ids appear in the rubric). label_app records `rubric_version` 1.1.
- **Accepted by the orchestrator:** `satisfied` includes neutral; Sharia covers doubts and complaints only; escalation needs 2+ contacts or a ticket.
- **Stale-text fix:** new `scripts/build_batches.py` rebuilds all batch JSONL files and `test_human.parquet` from the **current** reviews.parquet, joined on review_uid. Splits are unchanged and file membership/order is identical (25/25 files). `make_splits.py` now calls it, so future re-splits can't write stale text. Verified against the current reviews.parquet: **0 stale rows** in 4,850 batch rows and in 300 test_human rows. `build_batches.py` runs the PII checks on every written file and fails hard on any hit, and `scripts/test_pii.py` run on all batch + test_human texts → PASS (0 emails, 0 IBANs, 0 phones, 0 non-800 9+ digit runs).
- Re-tested the app: AppTest save/resume passes (the fake label uses `credit_decision_limit` and goes to a temp file that is then deleted). The headless launch is healthy on localhost:8501. The real `human_labels.jsonl` still does not exist.
- The zero-shot hook reads the schema, so it picks up the 9th option automatically. The earlier 50-review output (8 options) was not re-run.

## Rubric notes
1. (resolved: `credit_decision_limit` added)
2. `churn_intent=satisfied` also covers **neutral** reviews and questions (accepted).
3. `sharia_compliance_concern` is strict: positive Sharia mentions → `none` (accepted).
4. `escalation=mentions_repeat_contact_or_tickets` needs 2+ contacts or a ticket (accepted).
5. `cheaper_fx_international_transfer` is interpreted broadly (availability of countries/corridors, not just price).
6. 3★ reviews are scarce in the label set (154), because the population has only about 3% 3★.

## Assumptions
- Eval splits sample **one representative per dup group**, so template praise is down-weighted in eval relative to the population. Other members of the sampled groups go to `eval_dup_excluded` (46 rows), which keeps eval sizes exact with zero leakage.
- `train_label_set` is a separate split value. It is drawn from the train pool, and "train" = train_label_set ∪ train_pool. The random 40% is uniform over train-pool **rows** with at most one per group, so `group_size` in `splits.parquet` is kept for later reweighting.
- val uses the same app/rating/store stratification as the test sets (not population-proportional). Calibration on val should be reweighted if population-level calibration is needed.
- I added a 7th heuristic, `churn_quit`, for the rare `active_quit` class, and generic competitor phrases. Both were beyond the brief.
- "Collapse repeats" = runs of 3 or more identical characters → 1, plus repeated consecutive words (dedup key only).
- Store stratification: proportional with at least 1 Apple review per app. The brief left the ratio open.
- The fake-label test used a temp file instead of the real path, which is safer and has the same code path (the path comes from an env var, defaulting to the real file).
- The rubric link in the sidebar is a `file://` link. Browsers may block it, so the full rubric is also rendered in a sidebar expander.
- `.streamlit/config.toml` binds the server to localhost, so review text is not exposed on the LAN (by default Streamlit listened on all interfaces).
