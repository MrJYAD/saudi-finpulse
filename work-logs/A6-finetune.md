# A6: multi-task fine-tune of the review classifier

- Date: 2026-12-23. Builder: A6, Claude Opus 5.5 at max effort.
- Rules followed:
  - `docs/AUDIT-BRIEF.md` privacy rules: no review text printed or logged, nothing published or uploaded, no non-Claude model used.
  - Hard rules from the brief:
    - training ran only on RunPod;
    - this PC ran only CPU smoke tests and the D4 CPU inference, with the GPU hidden;
    - every pod was deleted, and `pod list -a` shows 0.
- Status: **Phase 2 done (§11).**
  - Model: MARBERTv2, seed 2026.
  - test_silver headline macro-F1: **0.767 [0.720, 0.879]**. Zero-shot jeb on the same rows: 0.158.
  - Corpus predictions are written.
  - Spend: **$0.27 of the $2.40 cap**. Balance: $3.916.
- Phase 1 (sections 1–10) was the build, written before GO. Sections 1–9 are left as written then.
  - §4 lists the files added in Phase 2.
  - §11 records what changed in Phase 2.
- Labels: `silver/final` as frozen after AUDIT-L.
  - 25 files; fingerprint `3e9e8da8fdc4879d` (sha256 over the per-file hashes).
  - AUDIT-L's 2 friction fixes are present (`242c7847ad`, `ab3bbc171d` → `other_problem`).
  - Rubric/schema: v1.3, which Jyad approved, including A2–A4.

## 1. What will be trained

A shared encoder, mean-pooled, then dropout 0.1, then **6 linear softmax heads** with the schema's classes.
- Exception: `unmet_need` has 6 outputs, because `sme_merchant_tools` → `other_need` at training time (it has 1 example; A5d §8, AUDIT-L D7).
- The stored labels are unchanged.

| item | choice |
|---|---|
| encoders | **UBC-NLP/MARBERTv2** (primary), pinned to commit `fe88db9db8`; **IJyad/jeb** encoder, pinned to commit `dd3f2435dd` |
| jeb as an encoder | Loads cleanly: the `enc.*` tensors of jeb's ArabicDecisionModel go into a `BertModel` (199 tensors, no missing or unexpected keys); jeb's 2-layer head and scorer are dropped. The weights' sha256 `73d28421…` matches the Hub ETag and is re-checked on the pod. |
| tokenizer | MARBERTv2's `vocab.txt` is byte-identical to jeb's (sha256 `4cbe17fd…`); the token ids were identical on 256 sample rows |
| input | `[CLS] تطبيق <Arabic app name> تقييم <stars> من 5 [SEP] <masked text> [SEP]`, one segment. The annotators saw the app and the stars; the rubric needs the app for own-brand names and the stars for content-free text. The prefix is 6–9 tokens; rows average about 34 tokens (labeled) and 23 (corpus); max_len is 192 |
| loss | Weighted CE per head, summed over heads. Class weight = (n_max/n_c)^0.5, capped at 10, and normalised so that its expected value is 1. Focal and plain CE are available as flags. |
| ambiguity | `ambiguous=true` rows get sample weight 0.5 (AUDIT-L §8.7). The class weights are computed on the weighted counts, so the class balance does not change. |
| optimiser | AdamW: encoder lr 3e-5, heads lr 5e-4, wd 0.01, 10% warmup then linear decay, grad clip 1.0, bf16 autocast, batch 32 in length-grouped batches |
| stopping | Max 8 epochs, patience 2, monitored on the **val headline macro-F1** (§2) |
| seeds | 13, 42, 2026 per encoder, interleaved so that a run cut short still covers both encoders |
| calibration | One temperature per head, fitted on val by NLL (bounded 1-D search). Heads whose temperature hits a bound are flagged. |
| selection | Encoder = the higher **mean val** headline over its seeds (a tie goes to MARBERTv2). Final model = that encoder's best-val seed. Test is never used for selection. |

## 2. Evaluation design (the coordinator's message, AUDIT-L §8/D8)

**Evaluation-only merges.** The stored labels are unchanged.
- `sme_merchant_tools` → `other_need`.
- `praises_or_moving` + `prefers_this` → `any_comparison`.
- `active_quit` + `considering_switch` → `exit_intent`.
- The model predicts native classes; the merge maps the predicted class.

**Thin classes are left out of the silver macro**: SAMA escalation and `sharia_compliance_concern`. `considering_switch` and `prefers_this` are merged away.

**Headline.** The mean, over friction (9 classes), churn (3), competitor (2), unmet (6) and sharia (`hidden`, `none`), of the eval-view macro-F1.
- Escalation has no silver macro: only `none` remains once its thin class is removed.
- Macro-F1 uses sklearn's `labels=` semantics with `zero_division=nan`. The code matched sklearn on 200 random cases.

**Reported on test_silver** (all 250 rows, and the 190 rows with `ambiguous=false`):
- headline and per-head macro-F1, each with a paired bootstrap 95% CI (2,000 resamples);
- per-class P/R/F1 with support and a CI, with thin rows marked;
- accuracy;
- ECE (15 bins) and NLL **before and after** temperature scaling, with an ECE CI.

**Thin classes are reported separately via stratified 5-fold CV over train_label_set + val** (4,600 rows):
- Folds are stratified on a priority key: SAMA, then Sharia concern, then considering, then prefers, then hidden fees.
- Encoder and seed = the selected run. Each fold trains for E* = the median best epoch, on the same 8-epoch LR schedule, with no peeking.
- Out-of-fold P/R/F1 are reported with Wilson CIs (P, R) and a bootstrap CI (F1).
- Expected out-of-fold positives: SAMA 54, Sharia concern 184, considering 77, prefers 71, hidden fees 75.
- `hidden_or_unclear_fees` is added (it is in the macro but has 1 test positive). The any-concern, exit and any-comparison binaries are added as diagnostics.
- Caveats, also written into the report:
  - train is 60% heuristic-enriched, so precision is optimistic for the population;
  - E* comes from val (a single integer).

**Encoder comparison.** A paired bootstrap of the test headline difference, using each encoder's seed means, plus mean ± sd over seeds on val and on test.

**Zero-shot jeb baseline** (§5).

**Artifact check.** The downloaded fp16 model is re-scored by `predict.py` on the test_silver rows and must reproduce the in-process argmax.

## 3. Privacy: exactly what leaves this PC (`prepare_data.py`; any failed check aborts the run)

| file | rows | content |
|---|---|---|
| `labeled.parquet` (0.5 MB) | 4,850 (train 4,000 / val 600 / test_silver 250) | review_uid, split, app_key, rating, **masked** text, the 6 labels, ambiguous |
| `infer.parquet` (9.9 MB) | 142,603 (train_pool 137,715 + labeled 4,850 + eval_dup_excluded 38) | review_uid, split, app_key, rating, masked text |
| `label_schema.json`, `manifest.json` | n/a | schema; counts, sha256 hashes and check results (no text) |

**Never uploaded:**
- `test_human` (300 rows), and the **8 `eval_dup_excluded` rows that are near-duplicates of test_human reviews** (same dup group);
- usernames (there is no such column); unmasked or raw text; dates, versions, notes, competitor keys;
- `test_human.parquet` and `human_labels.jsonl`.

**Checks that passed on the full corpus:**
- column allowlist;
- 0 test_human uids;
- labeled ⊂ infer;
- ratings are 1–5 and app keys are known;
- **`clean_reviews.mask()` changes 0 of 142,603 texts**, so no residual PII pattern remains.

**app_key and rating.** These go beyond the brief's literal "uid, masked text, labels", because the model reads them (§1). They are not PII. If the orchestrator wants them dropped, run with `--no-meta` (decision D1 in §8).

**Secrets.**
- Only `RUNPOD_API_KEY` is read, by `grep`, never by sourcing the file; it is never echoed.
- `HF_TOKEN` is never loaded, because both encoder repos are public and ungated (checked).
- The DRY_RUN logs were scanned and contain no secret value and no e-mail.

The bundle and the upload tar are deleted when the runner exits.

## 4. Files (all in `scripts/a6/`)

| file | role |
|---|---|
| `common.py` | label spaces and eval view, metrics (macro-F1, P/R/F1, ECE, NLL, temperature, Wilson, bootstrap), CV folds, encoder loading, tokenisation, model, save/load |
| `prepare_data.py` | LOCAL: builds the bundle and runs the privacy assertions |
| `train.py` | one main run (encoder × seed) or one CV fold; writes `metrics.json`, `preds.npz` (val/test logits) and `model/` (fp16 safetensors + tokenizer + `a6_config.json` with temperatures) |
| `predict.py` | batch inference: calibrated per-head class, confidence and all class probabilities, plus a sidecar JSON with throughput and class shares |
| `aggregate.py` | `select` (val-only, paired test diff, E*), `cv` (thin-class report), `final` (`summary.json` + `summary.md`, artifact check) |
| `zeroshot.py` | `--existing` scores the old zero-shot file; `--run` runs jeb zero-shot with the v1.3 options |
| `preflight.py` | on the pod: GPU info, pinned downloads, sha256 checks, tokenizer equality, a forward pass per encoder; a failed encoder is dropped, so the job runs on jeb alone if MARBERTv2 fails |
| `pod/run_pod.sh` | the job on the pod: install (the image's torch is pinned) → preflight → grid → select → CV → package → predict → zero-shot → summary → checksums. Writes `out/STATUS` and `out/PROGRESS`. |
| `pod/requirements.txt` | the same versions as the local `.venv` that ran the smoke test (transformers 5.27.1 etc.) |
| `pod_run.sh` | LOCAL runner, described below |
| `smoke_test.sh`, `smoke_checks.py` | the CPU smoke test (§6) |
| `score_test_human.py` | added in Phase 2 (D4). LOCAL CPU inference on test_human (300) plus its 8 near-dup siblings, stored separately; also re-scores 64 test_silver rows to compare CPU with the pod |
| `posthoc.py` | added in Phase 2. LOCAL, no model and no text: fine-tuned vs zero-shot with a paired bootstrap; test metrics of the shipped fp16 file |

`pod_run.sh` steps:
1. Balance and existing-pod checks.
2. Build the bundle, then the tar.
3. GPU plan.
4. Create the pod, trying the GPU options in order.
5. **EXIT/INT/TERM trap**: delete the pod, sweep any pod carrying this run's name, confirm with `runpodctl pod list`, record the balance.
6. **Dead-man switch on the pod**: it deletes itself at the cap + 3 min, using the pod-scoped `RUNPOD_POD_ID`/`RUNPOD_API_KEY` from PID 1's environment.
7. sha256-checked upload, then `nohup` job.
8. Poll every 45 s.
9. sha256-checked fetch.

Other runner behaviour:
- `DRY_RUN=1` stops before pod creation.
- Options are overridable: `GPU_PLAN`, `BUDGET_USD` (2.40), `HARD_MAX_MIN` (120).

## 5. Zero-shot baseline (what exists; stale)

`predictions/zeroshot_jeb_val_n50.parquet` holds 50 **val** reviews, order-averaged. It is stale on 2 heads:
- friction had 8 options, without `credit_decision_limit`;
- escalation used the old 3-option prompt that includes the retired repeat-contact class, whose probability is now folded into `none`.

It was scored against the final labels with the same eval view (`zeroshot.py --existing`):

| head | macro-F1 (n=50) | what it predicts |
|---|---|---|
| friction (stale) | 0.048 | `app_crash_slow_bug` for 50/50 |
| churn_intent | 0.305 | `considering_switch` 33/50 |
| competitor | 0.245 | `praises_or_moving` 40/50 |
| unmet_need | 0.230 | `other_need` 26/50 |
| sharia_fee_transparency | 0.030 | never `none` (hidden 32, concern 18) |
| escalation (stale) | n/a (no macro) | SAMA 19/50, even after folding |
| **headline** | **0.172 [0.122, 0.209]** | degenerate, as A4 and A5a found |

Because it is stale and is on val rather than test, the pod also re-runs zero-shot jeb **with the v1.3 options on test_silver**: 3,000 passes, under 1 min. The final report compares that run with the fine-tune on the same rows and the same eval view.

## 6. CPU smoke test (`bash scripts/a6/smoke_test.sh`): PASS

**Setup.**
- `CUDA_VISIBLE_DEVICES=-1`. An empty value is not enough on this Windows torch build: it leaves `is_available()` True with 0 devices. The GPU stayed hidden either way.
- The bundle was built over the full corpus with every privacy check, then cut to **64 labeled rows** (32 train / 16 val / 16 test) plus 64 extra infer rows.
- `run_pod.sh` ran end to end in smoke mode on CPU: **1 optimizer step per run**.
  - jeb used its **real local weights**.
  - MARBERTv2 used a **random init** built from its pinned Hub config and tokenizer. Only small files (config, tokenizer, vocab) were downloaded, not the 654 MB weights.
  - 2-fold CV ran, followed by predict, zero-shot on 4 rows, and the summary.

**Result: 12/12 unit checks and 15/15 output checks PASS; `EXIT:0`; about 130 s wall time.**
- Unit checks:
  - P/R/F1 and macro-F1 match sklearn (`zero_division=nan`) on 200 random cases; ECE matches a naive loop; Wilson(5/10) is correct; the temperature search recovers T=3 (2.93);
  - the label spaces: merges, thin classes, the 5 headline heads, retired → none;
  - **the MARBERTv2-style load**: `BertModel.from_pretrained` on a `bert.*`-prefixed pickle `pytorch_model.bin` with `cls.*` and pooler keys, under `weights_only=True`, gave 0 missing keys and identical weights.
- Outputs:
  - preflight: jeb sha256 OK, both vocab hashes OK, tokenizers identical on the sample;
  - both encoders trained and evaluated (test CIs, non-ambiguous subset, temperatures);
  - val-only selection and the paired comparison;
  - the CV out-of-fold set covers the 48-row pool exactly once and the thin table has all 5 rows;
  - the model artifact's sha256 matches;
  - corpus predictions: probabilities sum to 1 and the label is the argmax;
  - the **fp16 artifact reproduces the in-process test argmax 1.000 on all 6 heads**;
  - `summary.md` and `SHA256SUMS` were written;
  - **no review text appears in any metrics, log or summary file**.
- Stage times on CPU, final run (127 s wall time): preflight 14 s, grid (2 runs) 31 s, select 1 s, CV 27 s, predict 15 s, zero-shot 14 s. The CV folds used the 8-epoch LR schedule.
- The smoke metrics are meaningless by design (1 step on 16-row splits).
- Afterwards the smoke data (masked text), the weights and the predictions were deleted, along with my earlier full-corpus scratch bundle.
- `runpodctl pod list -a` shows 0 pods on the account: no pod was created in Phase 1.
- A `DRY_RUN=1` of `pod_run.sh` also passed: balance $4.19, 0 pods, bundle and privacy checks, a 10.6 MB upload tar, and the GPU plan with live prices. It created nothing and left no secrets in its logs (`models/a6/_dryrun_20261223-062630/`).
- Fixes made while testing:
  - Windows mmap clean-up in a unit test;
  - CUDA detection now also requires `device_count() > 0`;
  - the smoke infer subset now includes the test rows, as the real bundle does.
- Semgrep flagged the deliberate synthetic `torch.save` in `smoke_checks.py`. It writes our own temp file to exercise the safe `.bin` loader, is documented in the code, and the line is marked `nosemgrep`.

## 7. Pod time and cost estimate

**Live prices** (`runpodctl gpu list`, 2026-12-23):
- secure: RTX 4000 Ada $0.28/h, RTX 3090 $0.50/h, A40 $0.59/h, L4 $0.69/h, RTX 4090 $0.89/h;
- community: RTX 4090 $0.34/h, RTX 3090 $0.22/h, but community cloud does not guarantee a public SSH port;
- RTX A5000: not offered right now.

**Default plan**: secure RTX 4000 Ada first, then secure 3090, A40, L4, A6000 and 4090, then community 4090 and 3090.
- The 4000 Ada is A5000-class (20 GB). The job needs about 5 GB of VRAM.
- To prefer the 4090, set `GPU_PLAN="SECURE|NVIDIA GeForce RTX 4090"`; it costs about $0.10–0.25 more and finishes about 30% sooner.

These figures are estimates: no GPU benchmark was allowed on this PC. They come from FLOPs and memory traffic for 162M parameters, about 34 tokens per row, and 125 steps per epoch.

| stage | RTX 4090 | RTX 4000 Ada / L4 | basis |
|---|---|---|---|
| create → SSH, image pull | 3–8 min | 3–8 min | runpod/pytorch image, often cached |
| upload 10.6 MB + pip | 1–2 min | 1–2 min | |
| preflight, 1.36 GB of weights from HF | 1–2 min | 1–2 min | |
| **grid: 2 encoders × 3 seeds** | **4–7 min** | **6–12 min** | 3–13 s/epoch, about 4–7 epochs, plus about 20 s per run (load, 3×2,000 bootstrap, save) |
| select + paired bootstrap | < 0.5 min | < 0.5 min | |
| CV, 5 folds × E* epochs | 2.5–4 min | 3.5–6 min | |
| **full-corpus inference, 142,603 rows (about 3.3 M tokens)** | **0.5–1 min** | **1–2 min** | bf16, length-sorted batches of 256 |
| zero-shot test_silver + summary | about 1 min | about 1 min | |
| fetch about 360 MB (fp16 model 330 MB + predictions) | 1–6 min | 1–6 min | home downlink speed unknown |
| **total pod time** | **about 16–30 min** | **about 20–42 min** | |

**Cost**: RTX 4000 Ada **$0.09–0.19**; 3090 $0.15–0.29; A40 $0.18–0.34; L4 $0.23–0.48; secure 4090 **$0.24–0.45**; community 4090 $0.09–0.17.
- The asked scope alone (2 encoders × 3 seeds + full-corpus inference) is about 75% of these figures. CV adds 2.5–6 min and zero-shot under 1 min.
- **Realistic worst case** is under $0.75: one failed SSH attempt (≤10 min) plus the slow end of every range on an L4.
- **Enforced ceiling**:
  - the runner computes `MAX_MIN = min(120, (2.40 − spent)/price)`;
  - it stops the job 12 min before that limit, fetches, then deletes;
  - the pod self-deletes at the limit + 3 min.
  - At most that is $1.78 even on the secure 4090.
- Expected balance afterwards: about $3.7–4.1, from $4.19.

## 8. Decisions for the orchestrator before GO

- **D1, app and stars as model input** (uploads app_key and rating, which are not PII). Default: on. Alternative: `--no-meta`.
- **D2, SME at training time**: merged into other_need, so the model never predicts SME, and it is reported as "not modelled". The coordinator wrote "for evaluation only"; I read that as "stored labels unchanged". Flag: `--no-train-merge`.
- **D3, GPU**: secure RTX 4000 Ada first (cheapest reliable), or force the 4090 (§7).
- **D4, test_human**: it is never uploaded. When the VERIFY-mode human round needs predictions for it (300 rows plus 8 near-dup siblings), `predict.py` can score them **locally on CPU**, which is inference only and takes about 15 s. Is local inference OK?
- **D5, ambiguous weight**: 0.5 by default (AUDIT-L). Set it to 1.0 if you prefer plain training.

## 9. Residual risks

1. **The real-pod path is untested until GO.** Untested parts:
   - the `--min-cuda-version 12.8` and `--volume-in-gb` flags;
   - arming the dead-man switch, which depends on RunPod injecting `RUNPOD_API_KEY` into PID 1's environment (documented in RunPod's docs);
   - the actual throughput.
   Mitigations:
   - GPU fallback;
   - the local watchdog;
   - a sweep by run name on every exit;
   - an immediate delete of any pod whose create reply could not be parsed;
   - pip constraints that keep the image's torch;
   - a preflight that fails fast before any training.
2. **MARBERTv2 is published only as a pickle `.bin`.** It is loaded with `weights_only=True` (the restricted unpickler) at a pinned commit, on an ephemeral pod. Its real weights were not loaded on this PC; that happens in the pod preflight. If it fails, the job continues on jeb alone.
3. **Escalation has no silver test signal at all** (test_silver 0 SAMA, val 1). Its quality evidence will be the CV only, on an enriched sample.
4. **Prior shift.** Train is 60% heuristic-enriched, and the class weights push toward rare classes. Temperature scaling fixes the confidence scale but not the priors, so rare-class precision on the 137k corpus may be below the test_silver figures. Corpus shares should be read with that caveat until the human check.
5. **Correlated labels.** Same-family (Claude) labels: test_silver scores measure agreement with the Opus silver labels. `test_human` (VERIFY mode) remains the arbiter (AUDIT-L §9).
6. **Corpus predictions** also cover the 4,850 labeled rows (as model predictions). Analytics may prefer the silver labels for those rows.

## 10. Phase 2 (only after GO)

```
cd <repo-root>
bash scripts/a6/pod_run.sh                 # Git Bash, foreground; optional: DRY_RUN=1 first; GPU_PLAN=... to force a GPU
```

Results go to `models\a6\<timestamp>\` (gitignored):
- `out\model\` — fp16 safetensors, tokenizer, `a6_config.json` with temperatures;
- `out\metrics\summary.md` and `summary.json`, `selection.json`, `cv_thin.json`, and the zero-shot JSON;
- `out\predictions\a6_corpus_predictions.parquet`;
- per-run `metrics.json` and `preds.npz`;
- `RUN_INFO.json`, with the GPU, uptime, cost, balance before and after, and pods left (must be 0).

## 11. Phase 2 results (GO received 2026-12-23; decisions D1–D5 applied as given)

Results folder: `models\a6\20261223-071506\` (gitignored). Every number below comes from:
- `out\metrics\summary.md` and `summary.json`;
- `out\metrics\posthoc_finetuned_vs_zeroshot.json`;
- `test_human_local\*.json`.

### 11.1 Pods, cost and clean-up

| attempt | pod / GPU | what happened | pod time | cost |
|---|---|---|---|---|
| 0 (06:43) | none created | Git Bash rewrote `--volume-mount-path /workspace` into a Windows path, and the API rejected every option. **Fix:** drop the flag; RunPod mounts the volume at /workspace by default. | 0 | $0 |
| 1 (06:45–07:06) | `0p38w3elmoft0m`, SECURE RTX 4000 Ada, $0.28/h | jeb trained normally. **All 3 MARBERTv2 runs crashed** in `model.train()` (cause in 11.2). The job ended `EXIT:0:partial` after 960 s. While the job ran, I edited `pod_run.sh`. Bash reads a script as it runs, so after the launch call returned it hit a syntax error. The EXIT trap then deleted the pod **before the fetch**, and run 1's results (jeb-only) were lost. The pod was deleted; `pod list` showed 0. | 17 min | $0.096 |
| 2 (07:15–07:52) | `ejl7nrcetvw9cl`, SECURE RTX 4000 Ada, $0.28/h | `EXIT:0`; every stage ran. Both tars were fetched and sha256-checked, then the pod was deleted. | 36.7 min | $0.177 |

- **Total spend: $0.273**, against the $2.40 cap. The balance went from $4.1896 to **$3.9163** (07:58, after billing settled).
- `runpodctl pod list -a` = **0 pods**, checked independently after the runner exited. Current spend is $0/h.
- Each pod armed its dead-man switch (pod-scoped key from PID 1's environment) for the cap + 3 min.
- The upload bundle and tar were deleted by the runner's trap.
- Integrity: run 2's two tars matched their sha256 on transfer, and locally all 34 files listed in `out\SHA256SUMS` verify.
- Run 2 stage times (s):

  | install | preflight | grid (6 runs) | select | CV (5 folds) | package | predict 142,603 rows | zero-shot | ablation | total |
  |---|---|---|---|---|---|---|---|---|---|
  | 707 | 59 | 565 | 5 | 353 | 2 | 42 | 17 | 90 | 1,843 |

  The install was slow because that host downloaded from PyPI at about 0.3 MB/s. Run 1's host needed about 2.5 min for install and preflight together.

### 11.2 What changed between run 1 and run 2

1. **Hub kernels (the MARBERTv2 crash).**
   - Cause: in transformers 5.27.1, `from_pretrained()` defaults to `use_kernels=True` (env `USE_HUB_KERNELS`, default YES). `model.train()` on CUDA then re-kernelizes GELU with the Hub repo `kernels-community/activation` v2. Resolving that version needs the Hub, so it fails under `HF_HUB_OFFLINE=1`.
   - Why only MARBERTv2: jeb is built with `BertModel(config)` and was never kernelized.
   - Why the CPU smoke test missed it:
     - the kernel mapping covers only CUDA, ROCm and XPU;
     - the smoke test built MARBERTv2 from its config.
   - **Fix** (`common.py`, `pod/run_pod.sh`):
     - `use_kernels=False`, plus `USE_HUB_KERNELS=NO` everywhere;
     - a guard that raises if a model comes back kernelized;
     - a new unit check.
   - Effect: both encoders now use plain torch GELU, and no compiled code is downloaded.
   - Verified:
     - locally, with a tiny saved BertModel: by default, `set_use_kernels(True)` is called on load; with the fix, it never is;
     - on the pod: all 3 MARBERTv2 runs trained.
2. **Launch hang.**
   - Cause: `cd … && nohup … &` puts the whole `&&` list into a background subshell. That subshell kept the ssh channel open, so in run 1 the launch call blocked until the job ended. The poll loop (progress, time-cap stop) never ran; the pod's dead-man switch was the only cap.
   - **Fix:** only the `nohup` command goes to the background.
   - Run 2 showed progress every 45 s.
3. **Escalation temperature.**
   - Problem: run 1 fitted T_escalation = 0.05, the search bound. Val has 1 SAMA row, so NLL keeps falling as T → 0, and every escalation probability saturates to 0 or 1 in float32.
   - **New rule** (`train.py --temp-min-minority 10`): fit T only if val has ≥ 10 rows outside the head's majority class and the fit is not at a bound; otherwise T = 1, and the head is flagged (`temperature_fallback_T1`).
   - The rule follows from the val composition alone, not from test. Val rows outside the majority class: friction 452, churn 213, competitor 35, unmet 100, sharia 15, escalation 1. **Only escalation is affected.**
4. **Lesson recorded:** never edit a bash script while it runs. Run 1's results were lost that way; the cost was $0.096 and one extra pod.

After these fixes, the CPU smoke test passed again (`EXIT:0`, 140 s):
- 13/13 unit checks;
- 19/19 output checks.

The new checks cover hub kernels being off, and the temperature fallback being recorded and applied.

### 11.3 Encoder choice (selection on val only, as specified)

| run | best epoch | val headline | test headline [95% CI] |
|---|---|---|---|
| jeb_s13 | 8 | 0.767 | 0.770 [0.724, 0.879] |
| jeb_s42 | 7 | 0.779 | 0.784 [0.743, 0.902] |
| jeb_s2026 | 7 | 0.777 | 0.773 [0.723, 0.889] |
| marbertv2_s13 | 8 | 0.787 | 0.766 [0.725, 0.878] |
| marbertv2_s42 | 7 | 0.787 | 0.765 [0.721, 0.856] |
| **marbertv2_s2026** (final) | 5 | **0.788** | 0.767 [0.720, 0.879] |

**Means over seeds:**
- jeb: val 0.774 (sd 0.006), test 0.776 (sd 0.007);
- MARBERTv2: val 0.787 (sd 0.001), test 0.766 (sd 0.001).

**Rule:** the encoder with the higher mean val headline → **MARBERTv2**; then its best-val seed → **marbertv2_s2026**. E* = 7 for the CV.

**Paired bootstrap on test_silver (seed means), MARBERTv2 minus jeb:** −0.010 [−0.063, 0.015], P(diff > 0) = 0.16.
- Val and test disagree on the order, and neither difference is significant on test.
- The two encoders are equivalent within noise. MARBERTv2 is far more stable across seeds (sd 0.001 vs 0.006–0.007).

**Reproducibility:** jeb s13 and s42 gave the same val and test values to 4 decimals in run 1 and run 2.

### 11.4 Selected model on test_silver (eval view; n = 250; non-ambiguous n = 190)

| head | macro-F1 [95% CI] | non-ambiguous [95% CI] | accuracy | ECE before → after | NLL before → after | T |
|---|---|---|---|---|---|---|
| friction (9 classes) | **0.782** [0.694, 0.842] | 0.843 [0.743, 0.905] | 0.804 | 0.089 → 0.049 | 0.707 → 0.649 | 1.37 |
| churn_intent (3) | **0.935** [0.877, 0.970] | 0.949 [0.860, 0.992] | 0.936 | 0.048 → 0.032 | 0.270 → 0.248 | 1.27 |
| competitor (2) | **0.905** [0.820, 0.970] | 0.908 [0.778, 1.000] | 0.976 | 0.024 → 0.025 | 0.087 → 0.087 | 1.02 |
| unmet_need (6) | **0.712** [0.550, 0.837] | 0.788 [0.498, 0.951] | 0.936 | 0.040 → 0.034 | 0.235 → 0.232 | 1.24 |
| escalation | n/a: test has 0 SAMA rows | n/a | 1.000 | 0.003 → 0.003 | 0.003 → 0.003 | 1.00 (fallback) |
| sharia_fee_transparency (hidden, none) | **0.498** [0.495, 1.000] | 0.499 [0.496, 1.000] | 0.992 | 0.005 → 0.006 | 0.038 → 0.038 | 1.02 |
| **headline** (mean of the 5 heads) | **0.767** [0.720, 0.879] | **0.797** [0.732, 0.933] | | | | |

**Per-class F1 (test_silver):**
- friction: from 0.679 (`other_problem`) to 0.918 (`no_problem`). `login_otp_nafath_lock` 0.743, `app_crash_slow_bug` 0.815.
- churn: `exit_intent` 0.947 (n=9).
- competitor: `any_comparison` 0.824 (n=18).
- unmet classes: 0.40–0.86 on 2–8 rows each.
- The full table is in `summary.md`.

**Sharia** (read with care):
- The macro covers `hidden_or_unclear_fees` and `none`.
- test_silver has **one** hidden-fees row, and the model misses it. That gives F1 0, so the macro is 0.498, and the CI runs up to 1.000 in resamples without that row.
- Use the CV figure in 11.6 instead: hidden fees F1 0.29. That class really is weak: 58% of its labeled rows are flagged ambiguous.
- For reference only, not as a replacement headline: the mean over the other 4 heads is 0.834.

**Calibration:**
- Temperature scaling helps where val pins it down:
  - friction ECE 0.089 → 0.049, NLL 0.707 → 0.649;
  - churn ECE 0.048 → 0.032;
  - unmet ECE 0.040 → 0.034.
- competitor and sharia have T ≈ 1.02, so the ECE barely changes (within ±0.001).
- Escalation uses T = 1 (11.2, item 3). Its probabilities are **uncalibrated** but no longer saturated.
- The bootstrap CIs of ECE are biased upward, because ECE itself is: friction's calibrated ECE of 0.049 sits at the lower end of its CI [0.049, 0.115].

**Shipped fp16 file vs the evaluated model:**
- The corpus file comes from fp16 weights on GPU with bf16 autocast. On test_silver it differs from the evaluated fp32 model on 1/250 rows for friction and for churn (near-ties), and on 0 rows for the other heads.
- Its own test headline is 0.768 [0.725, 0.881]: friction 0.772, churn 0.954.

### 11.5 Fine-tuned vs zero-shot jeb (v1.3 options, order-averaged; same 250 rows and eval view; paired bootstrap, 2,000 resamples)

| head | zero-shot | fine-tuned | difference [95% CI] |
|---|---|---|---|
| friction | 0.049 | 0.782 | +0.733 [0.650, 0.793] |
| churn_intent | 0.387 | 0.935 | +0.548 [0.486, 0.608] |
| competitor | 0.158 | 0.905 | +0.747 [0.644, 0.829] |
| unmet_need | 0.189 | 0.712 | +0.523 [0.365, 0.664] |
| sharia_fee_transparency | 0.006 | 0.498 | +0.492 [0.476, 1.000] |
| **headline** | **0.158** | **0.767** | **+0.609 [0.562, 0.724]**, P(diff > 0) = 1.00 |
| headline, non-ambiguous (n = 190) | 0.146 | 0.797 | +0.651 [0.586, 0.789] |

Zero-shot is not stale this time (all v1.3 options), but it is still degenerate:
- friction: `app_crash_slow_bug` for 100% of rows;
- escalation: SAMA for 100% of rows;
- sharia: never `none`;
- competitor: `praises_or_moving` for 88% of rows;
- churn: `considering_switch` for 66% of rows.

This is the same failure that A4 and A5a reported, and that Phase 1 §5 reproduced on val.

### 11.6 Thin classes: stratified 5-fold CV over train + val

n = 4,600 out-of-fold rows; MARBERTv2, seed 2026, 7 epochs, argmax.

| class | support | predicted | precision [Wilson 95%] | recall [Wilson 95%] | F1 [bootstrap 95%] |
|---|---|---|---|---|---|
| escalation: SAMA / formal complaint | 54 | 57 | 0.754 [0.629, 0.848] | 0.796 [0.671, 0.882] | **0.775** [0.680, 0.860] |
| sharia_compliance_concern | 184 | 181 | 0.895 [0.842, 0.932] | 0.880 [0.826, 0.920] | **0.888** [0.853, 0.919] |
| considering_switch | 77 | 69 | 0.536 [0.420, 0.649] | 0.481 [0.373, 0.590] | **0.507** [0.400, 0.602] |
| prefers_this_over_competitor | 71 | 68 | 0.735 [0.620, 0.826] | 0.704 [0.590, 0.798] | **0.719** [0.632, 0.800] |
| hidden_or_unclear_fees (extra) | 75 | 69 | 0.304 [0.208, 0.421] | 0.280 [0.191, 0.390] | **0.292** [0.197, 0.385] |
| sharia, any concern (diagnostic) | 259 | 250 | 0.760 | 0.734 | 0.747 [0.703, 0.788] |
| churn, exit intent: quit + considering (diagnostic) | 351 | 346 | 0.855 | 0.843 | 0.849 [0.818, 0.878] |
| competitor, any comparison (diagnostic) | 509 | 514 | 0.840 | 0.849 | 0.845 [0.820, 0.867] |

**How to read these:**
- train_label_set is 60% heuristic-enriched, so these precisions are optimistic for the population; recall transfers better.
- `considering_switch` misses 40 of its 77 rows: 23 go to `active_quit` and 14 to `frustrated_staying`. That is why the eval view merges quit and considering: exit intent scores F1 0.85.
- Hidden fees is the weak spot:
  - 52 of its 75 rows are predicted `none`;
  - 43 of the 69 rows predicted hidden fees are `none` in silver;
  - 58% of its labeled rows are flagged ambiguous, against 26% for `none`.
  Treat its corpus predictions as low-precision.

### 11.7 Text-only ablation (D1; MARBERTv2 seed 2026 without the app/stars prefix; diagnostic only, never selectable)

- val: 0.762 without the prefix, against 0.788 with it.
- test: 0.752 [0.712, 0.867] against 0.767.
- Paired test difference, prefix minus text-only: **+0.014 [−0.010, 0.038]**, P(diff > 0) = 0.90.
- So the metadata helps a little, and the test CI includes 0. Keeping app + stars (D1) costs nothing in privacy terms: both are masked metadata, not PII.

### 11.8 Deliverables

- **Full-corpus predictions:** `models\a6\20261223-071506\out\predictions\a6_corpus_predictions.parquet`
  - Contents: 142,603 rows (train_pool 137,715 + labeled 4,850 + 38 eval_dup_excluded; test_human and its 8 siblings are excluded); 41 columns.
  - Columns:
    - `review_uid` and `split`;
    - per head: `<head>` (native class), `<head>_conf`, and `<head>__<class>` (calibrated probabilities, float32).
  - `sme_merchant_tools` is never predicted: it is merged into `other_need` (D2).
  - Integrity: sha256 `0a39baf7ead49423…`; sidecar `.json` alongside.
  - Inference: forward pass in 17 s on the RTX 4000 Ada (8,259 rows/s); 16 rows were truncated at 192 tokens.
  - Predicted shares:

    | head | shares |
    |---|---|
    | friction | `no_problem` 54.0%, `app_crash` 16.7%, `login` 7.6%, `other_problem` 7.2% |
    | churn | satisfied 59.5%, frustrated 38.5%, active_quit 1.5%, considering 0.5% |
    | competitor | none 96.3%, praises/moving 2.9%, prefers_this 0.8% |
    | unmet | none 92.2%, BNPL 2.3%, other 1.9%, limits/bills 1.8% |
    | escalation | SAMA 0.1% |
    | sharia | concern 0.5%, hidden fees 0.5% |

  - Caveat: these shares come from a model trained on an enriched sample (§9, item 4). Read rare-class shares as upper bounds until the human check.
- **Model:** `models\a6\20261223-071506\out\model\`
  - `model.safetensors`: fp16, 310 MB, sha256 `48238bd98e60…`;
  - `tokenizer\`;
  - `a6_config.json`: heads, temperatures (escalation 1.0), meta template.
- **Metrics:**
  - `out\metrics\summary.md` and `summary.json`;
  - `selection.json`;
  - `cv_thin.json`;
  - `zeroshot_test_silver_v13.json`;
  - `posthoc_finetuned_vs_zeroshot.json`;
  - per-run `runs\*\metrics.json` and `preds.npz`.
- **D4, test_human:** `models\a6\20261223-071506\test_human_local\a6_test_human_predictions.parquet`, plus its `.json`.
  - What was scored: 300 test_human rows + 8 near-dup siblings, on CPU in 16 s. Inference only: no human labels were read, and nothing was used for training, selection or calibration.
  - Overlap with the pod's corpus file: 0 rows.
  - CPU vs pod, re-scoring 64 test_silver rows: argmax agreement 1.000 on 5 heads; friction 0.984 (1 near-tie row: CPU fp32 vs GPU bf16).

### 11.9 Privacy checks on what came back

- No parquet (8 files) and no npz (7 files) has a text column. The columns are uids, splits, labels, logits and probabilities only.
- **Review-text leak scan:**
  - Method: 61 text files (logs, JSON, md, tsv) were checked against 451k 15-character chunks of all 142,911 masked review texts.
  - Result: **no review text found.** The only matches were:
    - a `---------------` separator in the transformers load report;
    - our own Arabic app-name constants in `a6_config.json`.
- **Secrets:** neither the RunPod key nor the HF token appears in any run folder. The one e-mail-like match was a byte pattern inside the compressed corpus parquet; none of its decoded cells contains `@`.
- **Never uploaded:** test_human (the 8 siblings too), usernames, unmasked text.
- Nothing was pushed to the HF Hub or published anywhere.

### 11.10 Open points for the orchestrator

1. **Escalation:**
   - There is no silver test signal (0 SAMA rows in test_silver, 1 in val). Its evidence is the CV only, on an enriched sample: F1 0.78, recall 0.80.
   - Its probabilities are uncalibrated (T = 1).
   - The human VERIFY round on test_human (scored in D4) is the real check.
2. **Sharia headline term:** it hinges on one test row. Report the CV hidden-fees F1 (0.29) beside the headline.
3. **Encoder:** MARBERTv2 was chosen by rule, but jeb is equivalent within noise on test. No re-selection on test was done, and none should be.
4. **Folders from the failed attempts** (logs and RUN_INFO only; no results):
   - `models\a6\20261223-064324_attempt0_FAILED_no_pod\`
   - `models\a6\20261223-064547_run1_FAILED_not_fetched\`
