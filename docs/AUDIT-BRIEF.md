# Opus audit brief (applies to every audit agent)

Jyad has ruled that only Opus agents at max effort do the work from now on. Earlier phases were partly built by Sonnet agents, so your job is to independently verify that work before anything else builds on it.

## Principles
- Be a skeptical senior reviewer. Re-derive the important numbers yourself from the code and raw data. Do NOT trust the work logs' claims; verify them.
- Read the relevant scripts line by line, looking for logic bugs, silent failures, off-by-one errors, leakage, wrong joins, wrong units, swallowed exceptions and hard-coded assumptions.
- Re-run scripts or tests when that's cheap. Never re-scrape or re-download from external sites unless the audit truly requires it; prefer the local raw files.
- You MAY fix defects that are clear-cut. When you do:
  - keep a backup;
  - keep `review_uid` values stable;
  - never change `data/processed/labeling/splits.parquet` or batch membership;
  - re-run the affected tests;
  - record exactly what changed, before and after.
  For anything judgment-heavy, report it instead of changing it.
- Privacy rules:
  - Never print full review text. Use short masked snippets only.
  - Never print secrets or tokens.
  - Never publish or upload anything.
  - Run Python as `.venv\Scripts\python.exe -I`, with scratch files in `<scratch>\<your-audit-id>\`.
- Do not use any non-Claude model or external LLM service.

## Output
- Write your report to `work-logs/AUDIT-<id>.md` with these sections:
  - Verdict (PASS / PASS-WITH-FIXES / FAIL)
  - Verified claims (claim → how verified → result)
  - Defects (severity blocker/major/minor, evidence, fix applied or recommended)
  - Changes made
  - Residual risks
- Final message under 250 words: the verdict, the defects, and what you fixed.
