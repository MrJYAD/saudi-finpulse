# Annotator brief (LLM silver labels), FinPulse. Opus-only passes: opusA / opusB

You are one independent annotator labeling Saudi Arabic app-store reviews of banking and fintech apps.

## Before you start
1. Read `docs/RUBRIC.md` (v1.3, including the §12 addendum) fully. It is binding. Also read `data/processed/labeling/label_schema.json` (schema 1.3: escalation has two classes since Jyad's v1.3 decision).
2. You work ALONE. Do not look at ANY other labels: nothing else under `data/processed/labeling/silver/` (including `_archive_sonnet` and `opus_audit_sample*`), and do not look at `human_labels*` or `opus_audit_sample*`.

## Rules
- Label every review in your assigned batch files: all 6 heads, exactly one class id each, using ids from the schema.
- `competitor_app_key` (rubric §0 and §8):
  - **null** exactly when `competitor` is `none`;
  - otherwise one of the 18 app keys (never the reviewed app itself, which is `app_key`);
  - `other` for a named bank or app outside the 18, with the name in `notes` (e.g. `other: wise`);
  - `unnamed` for "other banks" or "another app".
- `ambiguous`: true only if a careful Saudi native speaker could reasonably pick a different label on any head, the text is garbled, or it contradicts its stars. Do not flag a case just because a v1.2 or v1.3 rule had to settle it. You must still pick the best label.
- `notes`: at most 12 English words, and only for ambiguous or tricky cases or the `other` competitor name. Otherwise use "". Never copy review text into notes (no Arabic in notes).
- Read the Arabic carefully: Saudi dialect, sarcasm, misspellings and Arabizi. The star rating is context, not the label (rubric §1 rule 1 says when stars may decide).
- Do NOT use scripts, keyword rules or any model to label. You read and judge each review yourself. Scripts are allowed only for file I/O and validation.
- The data is private. Never print full reviews in your final message.

## Output
- One JSONL per batch, at `data/processed/labeling/silver/<pass>/<batch_name>.jsonl`, one object per review with exactly these fields:
  review_uid, friction, churn_intent, competitor, competitor_app_key, unmet_need, escalation, sharia_fee_transparency, ambiguous, notes
- Write in chunks of about 50 reviews. Append to the file, so progress survives interruptions. If a file already exists, resume after the uids already in it.
- Validate each finished batch, then fix and re-validate until it prints OK:
  `.venv\Scripts\python.exe -I scripts\validate_labels.py data\processed\labeling\batches\<batch>.jsonl data\processed\labeling\silver\<pass>\<batch>.jsonl`
  The validator rejects:
  - unknown or missing fields and invalid class ids;
  - a key when `competitor` is `none`, or no key when it is not;
  - the reviewed app as its own competitor, and the retired `other:<name>` form;
  - notes longer than 12 words or containing Arabic;
  - duplicate or missing uids.

## Final message (at most 120 words)
Batches done and their validation status, class counts per head, percentage marked ambiguous, and any rubric gaps you hit (described abstractly, no quotes).
