# A5e: VERIFY round for test_human — selection, Opus prefill, VERIFY mode, scorer (2026-12-23)

Builder: A5e (Claude Opus). Scope: Jyad's decision (option A in `ORCHESTRATION.md`). Jyad checks about 200 test_human reviews with Opus answers pre-filled. He clicks ✓ All correct or fixes only the wrong question. The result is reported as **human-verified, with an anchoring caveat**, not as blind gold.

Ground rules kept:
- Python ran as `.venv\Scripts\python.exe -I` with UTF-8 stdout. No non-Claude LLM. Nothing was uploaded or published.
- No review text appears in notes, logs, reports or test output. The scratch dumps I read the reviews from were deleted, and so were all browser screenshots and page snapshots.
- **Independence.** I labeled the 200 reviews from the text alone. I did not look at `silver/` or at any human label: `select_verify_set.py` reads only the `review_uid` field of `human_labels.jsonl`. I opened nothing under `models\a6\…\test_human_local\` until my prefill was final and validated. After that I read only the column names and types of the predictions parquet, to build the scorer, and never a prediction value.
- Not touched: `silver/final/`, `splits.parquet`, `models/`, `space/`, `human_labels.jsonl` (still 4 lines, same timestamp), README, ORCHESTRATION.
- No server is left running. The temporary test server on port 8599 was stopped, and nothing listens on that port.

## For Jyad: launch command

```powershell
cd <repo-root>
.venv\Scripts\streamlit.exe run scripts\label_app.py --server.address localhost -- --verify
```

The browser opens at http://localhost:8501. Stop with `Ctrl+C` in PowerShell. Steps for each review:
- Read the review (big right-to-left box, app name and stars above it), then check the 6 answer cards.
- All right → **✓ All correct** (`Ctrl+Enter`). The review is saved and the next one opens.
- One wrong → **✎ change** on that card → pick the right answer → **💾 Save** (or `Ctrl+Enter`). If several are wrong, open each one, then save once.
- Hard to call → tick **Unsure**. The note is optional. Back = `Alt+B`, Skip = `Alt+S`, Go to # is in the sidebar.

Each review is saved at once. Closing is safe: the app reopens at the first unchecked review. Expect about 1–1.5 hours (≈15–25 s per review). The same steps are now at the top of `docs/HOW-TO-LABEL.md`.

After 200/200, score the round:

```powershell
.venv\Scripts\python.exe -I -X utf8 scripts\score_verified.py
```

This writes `reports\human-verification.md` and `.json`. Before 200/200 it stops with exit 2; add `--allow-partial` for a progress report with a PARTIAL banner.

## 1. Selection: `verify_set.jsonl` (task 1)

`scripts/select_verify_set.py` (seed 20261223, design `a5e-v1`; `--dry-run` prints without writing).
- **Input:** test_human (300) and aliases.csv. The keyword flags run on `ar_text.normalize(text)` in memory; nothing is printed.
- **Strata (certainty first):**
  - `kw`: every keyword-flagged review, 42 of 42, weight 1. Flags by family, and a review can have several: competitor 14, fees 12, quit 11, sharia 8, escalation 1. The single escalation hit is a complaint word. The keyword scan found no review naming SAMA or another outside authority anywhere in test_human.
  - `jyad`: Jyad's 3 blind-labeled reviews that are not flagged, weight 1. The 4th of his 4 is in `kw`. All 4 come first in verify order (verify_idx 0–3).
  - `app:<key>`: the other 255 reviews in 18 app strata. 155 are drawn by proportional largest-remainder allocation (at least 1 per stratum), simple random sampling inside each app.
- **Per app, all 300 → selected 200 (incl. kw/jyad):** al_rajhi 25→16, albilad 14→9, alinma 18→12, aljazira 13→9, anb 14→9, barq 19→13, bsf 13→9, d360 15→10, riyad 16→10, sab 15→10, saib 12→8, snb 22→14, stc_bank 17→12, tabby 23→16, tamara 21→15, tiqmo 13→9, urpay 18→12, vision_bank 12→7.
- **Weights** w = N_h / n_h run from 1.000 to 1.750 and sum to 300.0. Kish effective n = 193.6.
- **Stars, test_human N / selected n / weighted:** 1★ 130/83/121.1 · 2★ 20/14/20.5 · 3★ 75/52/76.3 · 4★ 8/6/9.9 · 5★ 67/45/72.1.
  - The weights restore the app shares exactly.
  - Star shares come out within 3 points by chance (1★ 40.4% weighted vs 43.3%), because the strata are apps, not stars.
- **Record:** `review_uid, verify_idx, order_idx, app_key, rating, stratum, kw_flags, N_h, n_h, weight, design, seed`. 200 lines, LF.
- **Verify order** = `order_idx`, the random shuffle from `build_batches.py`. A part-finished round is therefore close to a random subsample within strata, and the scorer re-weights it with N_h / m_h.

## 2. Opus prefill: `verify_prefill_opus.jsonl` (task 2)

- **Method.** I read each of the 200 texts and labeled it strictly by rubric v1.3, including the §12 rules A1–A10. Scripts did I/O and validation only.
  - Notes appear only where needed: 58 of them, at most 9 English words, never review text.
  - `ambiguous = true` on 58 reviews (29%): kw 18/42, app 39/155, jyad 1/3.
- **Validation.**
  - `validate_labels.py verify_set.jsonl verify_prefill_opus.jsonl` → **OK | 200/200 labeled | 200 lines**.
  - `--partial` against test_human.parquet → **OK | 200/300**.
- **Class distribution (n = 200):**

| Question | Prefill counts |
|---|---|
| friction | app_crash 50 · no_problem 47 · other_problem 32 · feature_missing 22 · login/OTP 18 · fees 15 · transfer 10 · customer_service 5 · credit 1 |
| churn_intent | frustrated_staying 118 · satisfied 70 · active_quit 8 · considering_switch 4 |
| competitor | none 180 · praises_or_moving 17 · prefers_this 3 (keys: unnamed 14, al_rajhi 2, barq 1, snb 1, tabby 1, other 1) |
| unmet_need | none 172 · other_need 12 · limits/bills/autopay 7 · instant_finance_bnpl 6 · cheaper_fx 2 · cards 1 |
| escalation | none 200 |
| sharia_fee_transparency | none 197 · hidden_or_unclear_fees 2 · sharia_compliance_concern 1 |

- **Typical close calls** (marked ambiguous, with a short note):
  - money held vs app error (transfer vs crash);
  - quit vs considering;
  - BNPL "interest" or deduction complaints (fees + BNPL need + hidden fees);
  - a review that says it believed the product was halal (fees + quit + Sharia concern);
  - parity statements with another app (prefers vs none).

## 3. VERIFY mode in `scripts/label_app.py` (task 3)

**Mode switch.** `-- --verify` or `FINPULSE_MODE=verify`. Label mode is unchanged and still the default; the localhost guard covers both modes. For tests, `FINPULSE_VERIFY_SET`, `FINPULSE_PREFILL_PATH` and `FINPULSE_VERIFIED_PATH` override the paths.

**What Jyad sees:**
- the review in a big RTL box (2.05 rem), with app name and stars;
- a "review i / 200 · status" line;
- an "AI found this hard to call" note when the prefill is ambiguous;
- six cards. Each card shows the question, the answer in the plain words of `docs/LABEL-DEFINITIONS-PLAIN.md` with its Arabic name, the one-line meaning, and the competitor target where relevant. After a fix it shows "changed by you (AI said: …)".

**Controls:**
- **✎ change** opens that card's options (radio with captions; the competitor card also has an app dropdown and a name box for "other"), with Save / Cancel.
- The big button is **✓ All correct · كلها صحيحة** (`Ctrl+Enter`). While an editor is open it becomes **💾 Save changes** (`Ctrl+Enter`).
- Back (`Alt+B`), Skip (`Alt+S`), Unsure, an optional note.
- Sidebar: progress n/200, the number of reviews that needed a fix, Go to #, First unverified, and the rubric and plain-definition expanders.

**Saving: one line per review in `human_verified.jsonl`.**
- Fields: `review_uid, app_key, rating, order_idx, verify_idx`, the 6 heads, `competitor_app_key, ambiguous, notes`, `was_changed` (a true/false per head), `n_changed, mode="verify", prefill, annotator, rubric_version, saved_at`.
- `was_changed` is measured against the prefill. For competitor it is also true when the class stayed but the target app, or the "other" name, changed.
- Every save is atomic: temp file, then fsync, then `os.replace` (with retries on Windows).
- The previous file is copied to `human_verified.jsonl.bak`. Each record is also appended to `human_verified.journal.jsonl`. Line endings are LF.
- Saving is blocked, with a message, if the file has an unreadable line.
- Re-saving a review (after Back) replaces its line.

**`scripts/validate_labels.py`.** `--human` now also accepts the VERIFY fields. It checks that `was_changed` maps all 6 heads to true/false, that `n_changed` equals its count, and that `mode == "verify"`.

## 4. Tests (task 4)

All four suites pass in the final run, after every edit:

| Test | Result |
|---|---|
| `scripts/test_label_app_verify.py` (Streamlit AppTest, temp files) | **OK** (5.1 s). Covers: guard; render (plain words + Arabic); All correct; change+Save; `.bak`, journal and atomic write (no `.tmp` left); multi-edit; competitor checks (missing key and unnamed "other" are blocked); other+name; Unsure+note; Back+re-save (one line per uid); Cancel; Skip; big-button save; resume; Go to; last-review clamp; bad-line block; validator `--human`; label mode still renders. Temp files removed, real files untouched |
| `scripts/test_label_app.py` (label mode) | **OK** |
| `scripts/test_validate_labels.py` | **OK** (19 error cases fail as expected) |
| `scripts/test_score_verified.py` (synthetic data only) | **OK**, 80 checks (see §5) |

**Visual check in a real browser** (Playwright, temporary server on port 8599, saving to a scratch file):
- At 1440×900 the review box, the 6 cards and ✓ All correct fit above the fold.
- ✎ change opens the editor, and the big button turns into 💾 Save changes.
- Real-browser saves work, by button and by `Ctrl+Enter`, and `Alt+B` goes back. The 2 saved test records passed `validate_labels --human --partial`.
- Afterwards the server was stopped and the scratch file, screenshots and snapshots were deleted. The real `human_verified.jsonl` was never created.

## 5. Scorer: `scripts/score_verified.py` (task 5)

Run it after Jyad finishes. It reads labels and predictions only and never touches review text or notes. It runs in about 1 s with 2,000 resamples. It computes:

**1. AI prefill vs Jyad**
- per question: changed n, kept % (raw, and weighted with a CI), Cohen's κ (raw, and weighted with a CI), and the top AI → Jyad changes;
- the share of reviews with all 6 answers kept;
- splits by the AI-unsure flag and by stratum;
- competitor none↔comparison flips and target-app changes;
- the rate of Jyad's Unsure ticks;
- a check that the stored `was_changed` flags agree with the label differences;
- **blind check:** Jyad's 4 earlier blind labels compared with the AI answer and his verified answer. Patterns: kept own / took the AI answer / changed a matching answer. This is a small probe for anchoring.

**2. A6 vs Jyad**
- Uses the A6 evaluation view (the same merges and thin classes as test_silver): per-head macro-F1, headline (5 heads), 4-head mean, accuracy and per-class P/R/F1.
- Numbers are **weighted** (w = N_h / m_h, ratio estimators for the 300) and unweighted. A headline on the reviews Jyad did not mark Unsure parallels test_silver's non-ambiguous number.
- CIs: stratified bootstrap with 2,000 resamples, seed 20261223. Rows are resampled inside each stratum.

**3. Label effect**
- Macro-F1 of A6 against Jyad minus A6 against the Opus prefill, on the same reviews with paired resamples. This separates the effect of the human fixes from the sampling difference between test_silver and test_human.
- It also reports the Opus prefill itself scored against Jyad.

**4. Rare classes, one-vs-rest:** SAMA, Sharia concern, hidden fees, either, active quit, considering, exit intent, praises, prefers, any comparison, credit, customer service, transfer, fees, any unmet need.
- Counts come with Wilson CIs, weighted P/R with bootstrap CIs. Fewer than 5 positives is marked ⚠ thin; no positives gives n/a.
- Each row sits beside the test_silver P/R and the CV out-of-fold P/R from `summary.json`.

**5. Silver comparison.** Read from `summary.json` → `final_run_metrics.test` (n = 250, headline 0.767 [0.720, 0.879]) and `test_non_ambiguous`. The 4-head silver CI [0.775, 0.874] is quoted from AUDIT-F §2.

**Safeguards**
- It runs `validate_labels.py` on the verified file (`--human`) and on the prefill (strict). It refuses invalid input (exit 1), an unfinished round (exit 2, unless `--allow-partial`) and verified reviews without a prediction (exit 1).
- It auto-detects the latest `models\a6\<YYYYMMDD-HHMMSS>\test_human_local\` predictions and uses only `split == "test_human"`. `--pred` and `--summary` override this.
- Outputs are written atomically.

**Tested on synthetic data only:** `scripts/test_score_verified.py`, 80 checks. **It was not run on real data.**
- **Fakes, all in a work folder:**
  - a human_verified file: the prefill with random edits, built like the app's records, which passes `--human` validation;
  - a predictions parquet with the exact 41-column A6 layout but random values, plus 100 extra test_human rows and 8 sibling rows that must be ignored;
  - blind labels for 4 reviews with known patterns.
- **Cross-checks:**
  - unweighted macro-F1 = A6 `common.prf`;
  - weighted macro-F1 = sklearn `f1_score(sample_weight=…)`;
  - κ = sklearn `cohen_kappa_score` (with and without weights);
  - rare-class counts and weighted P/R;
  - blind patterns = [21, 1, 1, 1, 0] as constructed;
  - perfect predictions score 1.000 on every head;
  - label effect = 1 − F1(vs prefill);
  - silver numbers 0.767 / 0.834.
- **Paths:** partial without the flag gives exit 2 with no output; with the flag the PARTIAL banner shows and coverage is 272 of 300. Invalid label → exit 1. Missing file → exit 2 with the launch hint. Missing prediction → exit 1. Auto-detect picks the latest valid run.
- **Privacy:** the outputs contain no Arabic, no uid and no note.
- The real `human_verified.jsonl` and `reports/human-verification.*` do not exist before or after the test.

## 6. Caveats to carry into any write-up

1. **Anchoring.** Jyad sees the AI answers first, so his labels lean towards the prefill. Prefill agreement is an upper bound. Call the labels "human-verified", never "blind gold".
2. **Same family.** The prefill is Opus, the silver labels are Opus, and A6 was trained on the Opus silver labels. Scores against verified labels can therefore flatter A6 when it shares Opus's mistakes. The label-effect column and the 4-review blind check are the guards. The blind check is tiny and descriptive only.
3. **AI-unsure hint.** The note was shown on 58 reviews (29%). It may draw closer checking there; the scorer splits change rates by it.
4. **Rare classes are thin in test_human,** which is sampled by app and stars.
   - The prefill holds: SAMA 0, Sharia concern 1, hidden fees 2, credit 1, customer service 5, active quit 8, considering 4, prefers 3.
   - Expect n/a or very wide CIs here. The CV out-of-fold table in `summary.json` remains the main rare-class evidence, and its recall is the more transferable number.
5. **The weighting is by design (app strata).** Weighted and unweighted results both appear in the report, and the weighted one is the estimate for test_human.

## 7. Files

| File | Change |
|---|---|
| `scripts/select_verify_set.py` | new: stratified selection |
| `data/processed/labeling/verify_set.jsonl` | new: 200 rows, strata and weights |
| `data/processed/labeling/verify_prefill_opus.jsonl` | new: 200 Opus labels (rubric v1.3) |
| `scripts/label_app.py` | VERIFY mode added; label mode unchanged |
| `scripts/validate_labels.py` | `--human` accepts and checks the VERIFY fields |
| `scripts/test_label_app_verify.py` | new: AppTest for VERIFY mode |
| `scripts/score_verified.py` | new: scorer (run after the round) |
| `scripts/test_score_verified.py` | new: synthetic-data test of the scorer |
| `docs/HOW-TO-LABEL.md` | VERIFY section added at the top |
| `work-logs/A5e-backup/` | pre-edit copies of `label_app.py` (12,114 B), `validate_labels.py` (9,266 B) and `HOW-TO-LABEL.md` (4,755 B). I edited the two scripts before copying them, so their backups were rebuilt by reversing my edits. The byte sizes match the originals exactly, both compile, and the diff to the current files holds only my edits. HOW-TO-LABEL.md was copied before editing (hash-checked) |

**Will be created by Jyad's round and the scorer:** `data/processed/labeling/human_verified.jsonl` (+ `.bak`, `human_verified.journal.jsonl`) and `reports/human-verification.md` (+ `.json`).

**Publish note for `A12-public-cleanup.md` step 3.** Two files now hold the local project path:
- `docs/HOW-TO-LABEL.md` (2 lines, was 1);
- this log (1 line).

`fix_local_paths.py` handles both, but its expected file and line counts go up by these.

## 8. Next steps

1. **Jyad** runs the VERIFY round with the launch command above.
2. **After 200/200**, run `score_verified.py`, then read `reports/human-verification.md`. Check the label effect and the blind check before quoting any number.
3. **Then** add the human-verified headline, with its CI and the anchoring caveat, next to the silver numbers in the README, the Space methodology tab and ORCHESTRATION.
