# A13: human-check integration, public cleanup and first commit

Date: 2026-12-23. Agent: A13 (Claude Opus). No non-Claude model ran. Nothing was uploaded or pushed, and the repo has no remote.

## Result

- **Commit** `878f0871ac41dcaa05b8bdb404372d670a37a4c7` on `main`, message "Saudi FinPulse: initial private release" with the `Co-Authored-By: Claude Opus 5.5` line. It holds **524 files** (41.0 MB; the largest is 2.4 MB). The author comes from the global git config.
- The human VERIFY results replace every "pending" in the app and the docs.
- A12's public-cleanup checklist ran in full before the commit, so the history starts clean.
- Every test suite passes after the cleanup, and the marts and the Space export rebuild byte for byte.
- This log was written after the commit, so it is untracked, like the 9 files of the parallel agents listed under "Left out of the commit".

## 1. Human check in the app and the docs (task 1)

Source: `reports/human-verification.md` and `.json` (200 of the 300 test_human reviews, weighted, stratified bootstrap with 2000 resamples).

| Number | Human-verified | test_silver (Claude labels) |
|---|---|---|
| Headline macro-F1 (5 questions) | 0.753 [0.695, 0.805] | 0.767 [0.720, 0.879] |
| 4-question mean | 0.784 [0.730, 0.828] | 0.834 [0.775, 0.874] |
| Unmet need | 0.545 [0.399, 0.699] | 0.712 [0.550, 0.837] |
| Escalation | not measured: no SAMA case among the 200 | n/a (5-fold CV F1 0.775) |
| Label effect on the headline (Jyad minus Opus prefill, same reviews) | −0.001 [−0.002, 0.000] | |
| Answers changed | 2 of 1,200; 198 of 200 reviews kept whole | |
| Blind check (4 reviews, 24 answers) | 22 agree; in both disagreements the checker took the AI answer | |

What changed:

- `scripts/export_space_data.py` builds a new table, `space_human_verification` (9 rows × 44 columns), from the JSON report. It asserts that the run folder is `20261223-071506`, that the silver numbers equal `summary.json`, that the 4-head silver CI equals the mart caveat, that the headline and 4-head values equal the means of their questions, and that the blind-check counts add up. Its notes avoid the owner's name, so the export's local-path check stays at 0.
- `space/fp/tab_method.py` (Tab 4) gains a "Human check" card: the anchoring warning, a dumbbell chart of silver against human-verified macro-F1 with both CIs, the agreement table and the comparison table with the label effect. The fourth model-quality tile now shows the human-verified headline. The limits section names unmet need as weak and escalation as unmeasured. Every number on screen comes from the table.
- `space/fp/tab_churn.py` (Tab 1) puts a caveat under the unmet-needs chart (0.545 against 0.712), and the `space/app.py` footer drops "pending".
- `space/tests/test_app.py` checks the new table and the screens, including that no tab says "pending": 18 tests.
- `scripts/build_marts_a8b.py`: the model caveat quotes the human-verified numbers, and a new check, `human_check_caveat`, stops the build if they differ from the JSON. The rebuild changed the `caveat` column of 10 review marts and nothing else.
- `scripts/score_verified.py` writes repo-relative input paths into the JSON. The re-run reproduced every number; the Markdown changed only in its "Generated" line.
- `scripts/test_score_verified.py` now compares the real outputs' bytes before and after the test, since the real round exists (77 checks).
- Docs: `README.md`, `space/README.md`, `reports/exec-memo.md`, `reports/x-drafts.md` (posts 5 and 7 in both threads; the longest post weighs 275 of 276 characters), `docs/DATASET-CARD.md`, `docs/SCHEMA.md`, `reports/calibration.md` and `decisions/02-review-labeling-design.md` ("human-verified ~200 (verify mode, anchoring caveat)").
- `work-logs/A12-numbers.csv`: 309 rows (A12 had 271), 0 errors. The registry dropped 3 stale entries (two "about 200", one X-post "0.767"). A copy of the checker and its registry sits in `../finpulse-A13-backup/numbers/`.

## 2. Public cleanup (task 2, `work-logs/A12-public-cleanup.md`)

| Step | Result |
|---|---|
| 0 | `git init -b main`; the push list held 531 files |
| 1 | `.gitignore` lines added; 10 files left the push list (2 pickles, 2 full MCP logs, 2 full law marts, 4 backup copies of those marts) |
| 2 | slim logs in `data/reference/law_attribution/public/`: (19, 10), longest cell 79; (34, 10), longest cell 46. SCHEMA sub-bullet under the A8b MCP-log input; README git-ignore sentence; checklist pointer dropped |
| 3 | 64 files, 220 lines: A12's 62 plus `work-logs/A5e-verify.md` and `work-logs/A5e-backup/HOW-TO-LABEL.md` (`docs/HOW-TO-LABEL.md` had 2 lines). 44 changed `.py` files parse; `bash -n` passes on both shell scripts. ORCHESTRATION line 41 no longer names the key file. README step 6 names `A6_SECRETS` |
| 4 | `docs/RUBRIC.md` lines 124, 300 and 397 swapped; 464 lines, LF. Quoted examples sharing a 6-word run with a review: 3 before, 0 after |
| 5 | 4 uids in AUDIT-A cut to 10-character prefixes |
| 6 | `scripts/test_pii.py` lines 28–30 replaced: 67 cases, 0 failures; data scan PASS |
| 7 | fragments replaced: AUDIT-C 2, AUDIT-D 2, AUDIT-F 6, AUDIT-L 8 |
| 8 | fixer dry run: 0 files to change. `push_scan.py` on the 524 committed files: 0 secrets or tokens, 0 review uids, 0 store review IDs, 0 reviews sharing a 6-word run. Local-path shapes appear only inside the regexes of `privacy_scan.py`, `push_scan.py` and the checklist |

Findings from the step 8 scan, checked one by one:

- 13 law articles share a 7-word run with committed files. Every run sits in a law name (the `law_title` and `filename` columns of `mart_law_calendar` and its two backups, max 161 characters), in the Arabic letter list of `scripts/parse_laws.py` line 345, or in the amendment-note formulas of the `test_parse_laws.py` fixtures. No article text.
- The name "Jyad" appears in 34 files, in prose (the README credits the human check) and in the export's privacy regex, by design. Emails: only the `example.com` fixtures in `test_pii.py` and the checklist.
- The scan skips tar archives and unusual extensions, so I scanned them too: the 90 files inside `space.pre-A10.tar` and `space.pre-A12b.tar`, and 15 files with other extensions (`.sh`, `.orig`, `.pre-*`, `gitignore.root`). Every check came back 0.

`pod_run.sh` with `A6_SECRETS`:
- Without the variable it stops at line 17 with "set A6_SECRETS to the file that holds RUNPOD_API_KEY" (exit 1) and creates nothing.
- With `A6_SECRETS` and `DRY_RUN=1` it exits 0: it read the balance, found 0 pods, built and privacy-checked the bundle (4,850 labelled and 142,603 inference rows) and stopped before pod creation. No pod and no spend. The script's trap removed the bundle, and I deleted the run folder `models/a6/20261223-192925`. Neither the log nor this file records the key file's location.

Two additions beyond the checklist:
- `.gitattributes` with `* -text`. Windows tools wrote 136 committed text files with CRLF line ends (7 more mix both), and the build manifests and audit logs record the exact-byte SHA-256 of 63 of them. With the system's `core.autocrlf=true`, git would have stored those files with LF and broken the recorded hashes in every clone. The commit stores every file byte for byte.
- My Step 1 append left CRLF lines in `.gitignore`; I converted the file back to LF.

`../finpulse-cleanup/` is deleted. Its lists and scan outputs are in the A13 scratch folder.

## 3. Tests and determinism after the cleanup

| Check | Result |
|---|---|
| `space/tests/test_app.py` | 18 passed, 0 failed |
| `test_label_app.py`, `test_label_app_verify.py` | OK |
| `test_validate_labels.py` | OK; 19 error cases fail as they should |
| `test_score_verified.py` | OK, 77 checks; the real report files are unchanged |
| `test_pii.py` | 67 unit cases, 0 failures; data scan PASS |
| `test_aliases.py`, `test_calendar.py`, `test_parse_laws.py` | pass |
| A8a rebuild to scratch | 12 of 12 Parquet files and `_manifest_a8a.json` byte-identical to the live ones |
| A8b rebuild to scratch | 12 of 12 and `_manifest_a8b.json` byte-identical |
| Space export to scratch | 28 of 28 and `manifest.json` byte-identical (manifest sha256 `3d0330da14cb97ab`); privacy checks 0 over 302,426 reviews and 16,259 law articles |

## 4. Left out of the commit

C1, C2 and A14 ran in parallel and wrote these files after A13 started. The orchestrator plans to integrate them after this commit, and C1 was still writing, so a local exclude held them out during `git add -A`. I removed that exclude after the commit, and they show as untracked:

- C2: `scripts/build_marts_churn_alerts.py`, `data/processed/marts/mart_churn_alert_{weekly,events,validation}.parquet`, `work-logs/C2-churn-alerts.md`
- C1 (in progress): `scripts/build_marts_churn_drivers.py`
- A14: `reports/hf-article.md`, `work-logs/A14-numbers.csv`, `work-logs/A14-xdrafts-naming.md`

The path fixer and my secrets and path checks find nothing in them today. Run `push_scan.py` on them before they are committed.

## 5. Open

- **Naming rule.** `reports/x-drafts.md` still names Claude Opus (posts 5 and 7, both threads) and MARBERTv2 (post 7), as A14's naming check lists, and the Tab 4 card says "the Claude Opus answers". Jyad has not yet said whether the no-vendor rule covers the X drafts, the app and the README.
- **Space and dataset.** The Hugging Face Space and dataset need the new `space/` code and the 28 tables in `space/data/`, including `space_human_verification`.
- From A12: license, a lock file, and a `scripts/` copy of the `series_v2` builder.
- **Backup.** `../finpulse-A13-backup/pre/` holds the pre-A13 copies of all 528 push-list files plus `finpulse.duckdb`. Those copies include the old ORCHESTRATION line 41 and the old `pod_run.sh` default, which name the key file's location. Keep the folder local and delete it once the release settles.
