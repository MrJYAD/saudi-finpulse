# A12: public-release cleanup checklist

> **Applied by A13 on 2026-12-23, before the first git commit.** Steps 1–8 ran as written, and every expected count matched except Step 3's. Step 3 changed 64 files and 220 lines: the 62 files below, plus `work-logs/A5e-verify.md` and `work-logs/A5e-backup/HOW-TO-LABEL.md`, which A5e wrote later (`docs/HOW-TO-LABEL.md` now has 2 path lines). The rest of this file is A12's proposal, unchanged.

Proposed by A12 (Claude Opus) on 2026-12-23. **Nothing in this file has been applied.** Every fix below ran on scratch copies of the affected files, and the project files are unchanged. None of these items matters while the GitHub repo, the Space and the dataset stay private. Apply them before the repo turns public.

Scope: the six items in A10-QA, "Residual risks", item 2 (lines 123–129), plus one item A12 found while testing them (item 7).

## Summary

| # | A10 item | What A12 found | Proposed fix | Result on scratch copies |
|---|---|---|---|---|
| 1 | Local paths with the Windows user name ("about 70 files") | 58 files hold an absolute path under the Windows user folder, 3 more hold the session scratch path, and `work-logs/ORCHESTRATION.md` line 41 says where the RunPod key file sits | `fix_local_paths.py` (step 3) rewrites 217 lines in 62 files | 0 paths left; every changed `.py` file compiles; `bash -n` passes on both shell scripts |
| 2 | 102 MB and 21 MB cache files | `data/processed/macro/interim/series_stage1.pkl` (102,354,298 bytes) and `weekly_all_vintages.pkl` (21,079,961 bytes) are write-only debug dumps that no script reads | ignore `data/processed/macro/interim/*.pkl` | both leave the push list; the `weekly_parsed.parquet` cache stays |
| 3 | Short law phrases in the MCP logs | 8 `mcp_query` cells share a 7-word run with article text; `note`, `topic_en` and `scope_en` paraphrase articles, and the same paraphrase columns sit in 2 full marts and 4 backup copies of them | ignore those 8 files (6 lines in `.gitignore`) and commit slim copies of the 2 logs under `data/reference/law_attribution/public/` | 8 files leave the push list; the slim logs share no 7-word run with article text apart from one law title |
| 4 | Rubric examples equal to short real reviews | 3 quoted 6-word examples on lines 124, 300 and 397 of `docs/RUBRIC.md` equal 3 real reviews | swap in 3 new examples that carry the same labels | 3 lines change; no rubric example shares a 6-word run with any review |
| 5 | Review uids in AUDIT-A | 4 full 64-character `review_uid` values on lines 147–150 of `work-logs/AUDIT-A.md` | cut each to a 10-character prefix | 4 replacements, lines 147–150 only |
| 6 | Gmail-style test address | fixture addresses on lines 28–30 of `scripts/test_pii.py` | move them to `example.com`; 3 cases that test provider rules keep `gmail` with the user `test_user`, which Gmail does not allow | 67 unit cases, 0 failures |
| 7 | (A12) Masked review fragments in audit logs | 18 «…» fragments on 13 lines of AUDIT-C, AUDIT-D, AUDIT-F and AUDIT-L; none shares a 6-word run with any review | replace each with a placeholder (recommended, not required) | 18 replacements on those 13 lines |

## What A12 checked and found clean

- **Review text.** Across all 512 push-list text files, the only lines that share a 6-word Arabic run with any of the 302,426 reviews are the 3 rubric lines in item 4. In the 150 push-list Parquet files, the only overlaps are law titles in the law tables, where a reviewer quoted a law's name.
- **Review IDs.** `work-logs/AUDIT-A.md` is the only file with full review uids (item 5). AUDIT-F and AUDIT-L show 10-character prefixes, which mean nothing without the private data and its salt.
- **Law text.** The pushable files in `data/processed/laws/` hold IDs, law titles and short screening reasons. `articles.parquet`, which holds the article text, is already ignored.
- **The Hugging Face side.** `space/` and `space/data/` contain none of items 1–7. The Space export already drops the paraphrase columns of item 3.
- **Left as they are.** Five files carry a path shape or the user name inside a detection regex: `scripts/export_space_data.py`, its copies in `work-logs/A10-backup/scripts/` and `work-logs/A12b-backup/`, and `work-logs/A10-artifacts/privacy_scan.py` and `push_scan.py`. This checklist joins them, because step 3 embeds the fix script. None of them names a real path. Five logs (A7v2, A8a, A8b, AUDIT-E, AUDIT-F) write the scratch folder as `%TEMP%\claude\…\scratchpad\<id>`, with no user name and no session id.

These two groups explain A10's "about 70": 62 files to fix, 5 regex files and 5 elided scratch references make 72.

## How A12 measured

The project folder has no `.git`, so A12 used a throwaway git dir outside it: `git --git-dir=<tmp> --work-tree=. ls-files --others --exclude-standard`. That list held 512 files on 2026-12-23, against A10's 466. A12b kept adding files during the check, so regenerate the list before applying anything. The scan scripts printed paths, line numbers and counts only, never review text, law text or full uids.

## Apply in this order

### Step 0. Start clean

- Run these steps after `git init` and before the first commit. If a commit with the old files exists anywhere, publish from a fresh history (a new repo, or one squashed first commit). A fix commit on top leaves the old content in the history.
- Keep the helper scripts out of the repo. Save them in `../finpulse-cleanup/` and run every command from the repo root in Git Bash.

```bash
mkdir -p ../finpulse-cleanup
git ls-files --others --exclude-standard > ../finpulse-cleanup/push_list_before.txt
```

### Step 1. Ignore the pickles and the full law logs (items 2 and 3)

Append to `.gitignore` (A12 tested these lines through a throwaway git dir's `info/exclude`; the `public/` copies of step 2 stay tracked):

```gitignore
# A12: write-only debug dumps from before AUDIT-B; nothing reads them
data/processed/macro/interim/*.pkl
# A12: MCP queries quote law wording; topic_en, scope_en and note paraphrase articles.
# The builders read the full logs locally; space/data already drops these columns; slim copies sit in public/.
data/reference/law_attribution/mcp_verification_a8a.csv
data/reference/law_attribution/mcp_verification_a8b.csv
data/processed/marts/mart_changepoint_law_attribution.parquet
data/processed/marts/mart_review_escalation_law_refs.parquet
work-logs/*-backup/marts/mart_changepoint_law_attribution.parquet
work-logs/*-backup/marts/mart_review_escalation_law_refs.parquet
```

- **Pickles.** AUDIT-B removed the code that wrote them (comment at `scripts/tidy_macro.py` line 556), and no script, test or app reads either file. Deleting both frees about 123 MB and is optional. Keep `weekly_parsed.parquet` (467,314 bytes): `tidy_macro.py` line 86 reads it as a cache.
- **MCP logs.** `mcp_verification_a8a.csv` has 19 rows × 12 columns and `mcp_verification_a8b.csv` has 34 × 14. Their `mcp_query` cells (up to 159 and 82 characters) hold 44 distinct Arabic search strings, and 8 of them share a 7-word run with the article text. `note` (up to 364 and 223 characters), `topic_en` (up to 256) and `scope_en` (up to 62) paraphrase articles. The same paraphrases flow into `mcp_note` of the full changepoint mart and into `topic_en`, `scope_en` and `note` of the full law-refs mart.
- **Builds keep working.** `build_marts_a8a.py` (lines 1539–1540) requires `mcp_query` and `note`, and `build_marts_a8b.py` (lines 1172–1175) asserts all 14 columns. The full logs stay at their paths on the local disk, so a local rebuild is unchanged. A fresh clone could not rebuild the law marts anyway, because the law text is gated.

### Step 2. Commit slim copies of the MCP logs (item 3)

Save as `../finpulse-cleanup/make_public_mcp_logs.py` and run `.venv/Scripts/python.exe -I ../finpulse-cleanup/make_public_mcp_logs.py`:

```python
"""Proposed by A12, not applied: slim public copies of the Saudi Laws MCP verification logs.
Run from the repo root: .venv\Scripts\python.exe -I make_public_mcp_logs.py [out_dir]"""
import sys
from pathlib import Path

import pandas as pd

SRC = Path("data/reference/law_attribution")
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else SRC / "public"
DROP = ["mcp_query", "note", "topic_en", "scope_en"]      # law wording and article paraphrases stay local
OUT.mkdir(parents=True, exist_ok=True)
for name in ("mcp_verification_a8a.csv", "mcp_verification_a8b.csv"):
    d = pd.read_csv(SRC / name, dtype=str, keep_default_na=False)
    d = d.drop(columns=[c for c in DROP if c in d.columns])
    d.to_csv(OUT / name, index=False, encoding="utf-8", lineterminator="\n")
    print(name, d.shape, "longest cell:", int(d.apply(lambda s: s.str.len()).max().max()))
```

Expected output: `(19, 10)` with a longest cell of 79 characters (a law title) and `(34, 10)` with 46. The slim files keep every verdict: the law, the event or article checked, the MCP tool, the check level, the check date, the verified title and Hijri date (a8a), and the law file name, served article heading and three relevance flags (a8b).

Two doc edits go with this step:

- `docs/SCHEMA.md`, a new bullet after line 162: "Public copies of both MCP logs, without `mcp_query`, `note`, `topic_en` and `scope_en`, sit in `data/reference/law_attribution/public/`. The full logs and the full `mart_changepoint_law_attribution` and `mart_review_escalation_law_refs` stay local; the copies in `space/data/` already drop those columns."
- `README.md`, the sentence under the repo map: "Git ignores `data/raw/`, `data/processed/reviews/`, `data/processed/labeling/`, `data/processed/laws/articles.parquet`, `models/`, every `*.duckdb*` file, `.venv/`, the full MCP logs, the two full law marts that paraphrase articles, and two stale debug pickles." Drop the pointer to this checklist once every step is done.

### Step 3. Strip local paths (item 1)

```bash
git ls-files --others --exclude-standard > ../finpulse-cleanup/push_list.txt
.venv/Scripts/python.exe -I ../finpulse-cleanup/fix_local_paths.py ../finpulse-cleanup/push_list.txt           # dry run
.venv/Scripts/python.exe -I ../finpulse-cleanup/fix_local_paths.py ../finpulse-cleanup/push_list.txt --apply
```

Expected: 62 files, 217 lines.

| Where | Files | Lines |
|---|---|---|
| `work-logs/AUDIT-E-artifacts/` | 20 | 22 |
| `work-logs/AUDIT-F-artifacts/` | 10 | 10 |
| `work-logs/AUDIT-L-artifacts/` | 10 | 14 |
| `work-logs/AUDIT-B-backup/` | 5 | 5 |
| `data/processed/forecast/_v1/` (stale v1 backtest logs) | 3 | 77 |
| `work-logs/AUDIT-E-backup/forecast_stale_v1_logs/` (copies of those logs) | 3 | 77 |
| `scripts/a6/pod_run.sh`, `scripts/a6/smoke_test.sh` | 2 | 3 |
| `docs/AUDIT-BRIEF.md`, `docs/HOW-TO-LABEL.md` | 2 | 2 |
| `work-logs/`: A5d-adjudication, A6-finetune, A10-QA, AUDIT-A, AUDIT-B, AUDIT-D, ORCHESTRATION | 7 | 7 |

The rules:

- The project root becomes `.` in `.py` and `.sh` files and `<repo-root>` in prose. A path into the venv's `site-packages` becomes `<venv>/site-packages`. The session scratch folder becomes `scratch` in code and `<scratch>` in prose. For example, `cd <project path>` in `docs/HOW-TO-LABEL.md` becomes `cd <repo-root>`, and an audit script's `P = r"<project path>\data\processed\forecast"` becomes `P = r".\data\processed\forecast"`.
- `scripts/a6/pod_run.sh` line 15 puts `${RUNPODCTL_DIR:-$HOME/bin}` on the PATH, and line 17 drops the default secrets path: `SECRETS="${A6_SECRETS:?set A6_SECRETS to the file that holds RUNPOD_API_KEY}"`.
- `scripts/a6/smoke_test.sh` line 16 defaults its scratch folder to `${TMPDIR:-/tmp}/finpulse-a6-smoke`.
- `work-logs/ORCHESTRATION.md` line 41 keeps the decision and drops the key file's location: "runpodctl is installed locally; the working RUNPOD_API_KEY sits in a local secrets file (location not recorded here; source it, never print it)."

After applying:

- The audit scripts in `work-logs/*-artifacts/` now read paths relative to the repo root, so run them from there.
- `pod_run.sh` stops with a message unless `A6_SECRETS` names the key file. Run `A6_SECRETS=<key file> DRY_RUN=1 bash scripts/a6/pod_run.sh` once to confirm, and change README step 6 to: "then `A6_SECRETS=<file with RUNPOD_API_KEY> bash scripts/a6/pod_run.sh` in Git Bash (RunPod; `DRY_RUN=1` stops before creating a pod)".

Save as `../finpulse-cleanup/fix_local_paths.py`:

```python
"""Proposed by A12, not applied: strip absolute local paths from the files a public push would include.
Dry run by default; --apply writes. Run from the repo root:
    .venv\Scripts\python.exe -I fix_local_paths.py <push_list.txt> [--apply]
"""
import re
import sys
from pathlib import Path

S = r"(?:\\\\|\\|/)"                       # separator as written: escaped \\, plain \ or /
U = r"[^\\/\s\"'`]+"                       # any user name
WIN = rf"[A-Za-z]:{S}Users{S}{U}{S}"       # C:\Users\<user>\
GIT = rf"/c/Users/{U}/"                    # /c/Users/<user>/ (Git Bash)
PROJ = rf"(?:{WIN}|{GIT})Desktop{S}saudi-laws-analytics{S}finpulse"
SCRATCH = rf"(?:(?:{WIN}|{GIT})AppData{S}Local{S}Temp|%TEMP%){S}claude{S}s{S}\d+{S}scratchpad"
CODE = {".py", ".sh"}
SKIP = {".parquet", ".png", ".jpg", ".pkl", ".npz", ".tar", ".safetensors"}

# Exact rewrites where a default path or a secrets location sits in code or prose (patterns, no literal paths).
SPECIAL = {
    "scripts/a6/pod_run.sh": [
        (re.compile(r'export PATH="/c/Users/[^/"]+/bin:\$PATH"'), 'export PATH="${RUNPODCTL_DIR:-$HOME/bin}:$PATH"'),
        (re.compile(r'SECRETS="\$\{A6_SECRETS:-[^}]*\}"'), 'SECRETS="${A6_SECRETS:?set A6_SECRETS to the file that holds RUNPOD_API_KEY}"'),
    ],
    "scripts/a6/smoke_test.sh": [
        (re.compile(r'SP="\$\{A6_SCRATCH:-[^}]*\}"'), 'SP="${A6_SCRATCH:-${TMPDIR:-/tmp}/finpulse-a6-smoke}"'),
    ],
    "work-logs/ORCHESTRATION.md": [
        (re.compile(r"runpodctl at ~/bin/runpodctl\.exe;.*?\(source it, never print\)\."),
         "runpodctl is installed locally; the working RUNPOD_API_KEY sits in a local secrets file "
         "(location not recorded here; source it, never print it)."),
    ],
}


def rules(suffix):
    root = "." if suffix in CODE else "<repo-root>"
    scratch = "scratch" if suffix in CODE else "<scratch>"
    return [
        (re.compile(PROJ + rf"{S}\.venv{S}Lib{S}site-packages", re.I), "<venv>/site-packages"),
        (re.compile(PROJ, re.I), root),
        (re.compile(SCRATCH, re.I), scratch),
    ]


def main():
    apply = "--apply" in sys.argv
    rels = [l.strip().replace("\\", "/") for l in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if l.strip()]
    changed = 0
    for rel in rels:
        p = Path(rel)
        if not p.is_file() or p.suffix.lower() in SKIP:
            continue
        try:
            text = p.read_bytes().decode("utf-8")   # bytes keep CRLF line ends as they are
        except UnicodeDecodeError:
            continue
        new = text
        for rx, rep in SPECIAL.get(rel, []):
            new = rx.sub(rep, new)
        for rx, rep in rules(p.suffix.lower()):
            new = rx.sub(lambda m, r=rep: r, new)
        if new != text:
            changed += 1
            n = sum(a != b for a, b in zip(text.splitlines(), new.splitlines()))
            print(f"{'fixed' if apply else 'would fix'}: {rel} ({n} lines)")
            if apply:
                p.write_bytes(new.encode("utf-8"))
    print(f"files {'changed' if apply else 'to change'}: {changed}")


if __name__ == "__main__":
    main()
```

### Step 4. Swap the three rubric examples (item 4)

Save as `../finpulse-cleanup/swap_rubric_examples.py` and run `.venv/Scripts/python.exe -I ../finpulse-cleanup/swap_rubric_examples.py`:

```python
"""Proposed by A12, not applied: replace 3 docs/RUBRIC.md examples that equal real reviews word for word.
Run from the repo root: .venv\Scripts\python.exe -I swap_rubric_examples.py [docs/RUBRIC.md]"""
import re
import sys
from pathlib import Path

p = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/RUBRIC.md")
lines = p.read_bytes().decode("utf-8").split("\n")      # keeps the file's line ends as they are

def swap(line_no, idx, new):
    line = lines[line_no - 1]
    m = list(re.finditer(r'"([^"]+)"', line))[idx]       # idx counts straight-quoted examples on the line, from 0
    lines[line_no - 1] = line[:m.start(1)] + new + line[m.end(1):]

ACCOUNT = "رفضوا يفتحون لي حساب لأني مقيم، ياليت تسمحون للمقيمين"
swap(124, 4, ACCOUNT)                                    # login_otp_nafath_lock example list, 5th example
swap(300, 0, ACCOUNT)                                    # worked-example row: login_otp_nafath_lock + other_need
swap(397, 4, "من أحسن البنوك اللي مرت علي بصراحة")       # §12 A3, 4th superlative example
p.write_bytes("\n".join(lines).encode("utf-8"))
```

- **Result.** Lines 124, 300 and 397 change; the file keeps 464 lines and LF line ends. Before the swap, 3 quoted examples shared a 6-word run with the corpus; after it, none does. Each new example equals 0 reviews and shares no 5-word run with any review.
- **Labels stay valid.** Lines 124 and 300 quote one example, a refused account opening with a request to open accounts to residents. Rubric rule 15 (account opening, line 114) makes that `login_otp_nafath_lock` with unmet need `other_need`, the labels in the line-300 row. Line 397 stays a superlative with an experience clause (§12 A3). No script or manifest records the rubric's hash, and no label changes.
- **Left as they are.** 67 shorter examples (1 to 4 words) still equal at least one review, and 17 of them equal exactly one. They are stock phrases such as one-word verdicts, so A12 proposes keeping them.

### Step 5. Shorten the AUDIT-A uids (item 5)

```python
import re
from pathlib import Path
p = Path("work-logs/AUDIT-A.md")
t = p.read_bytes().decode("utf-8")
new, n = re.subn(r"(?<![0-9a-f])([0-9a-f]{10})[0-9a-f]{54}(?![0-9a-f])", r"\1…", t)
p.write_bytes(new.encode("utf-8"))
print("replacements:", n)                                # expect 4, on lines 147–150
```

The 10-character form matches the prefixes AUDIT-F and AUDIT-L already use. The uids in the data stay as they are.

### Step 6. Replace the fixture addresses (item 6)

In `scripts/test_pii.py`, replace lines 28–30 with:

```python
    ("ahmed.salem@example.com", "ahmed.salem"), ("محمد.سالم@example.com", "محمد.سالم"), ("ahmed @ example . com", "ahmed"),
    ("test_user at gmail dot com", "test_user"), ("ahmed(at)example.com", "ahmed"), ("ahmed[at]example[dot]com", "ahmed"),
    ("ahmed＠example.com", "ahmed"), ("test_user@gmail", "test_user"), ("test_user%40gmail.com", "test_user"), ("ahmed@ example.com", "ahmed"),
```

- Seven cases test the general address forms, so they move to `example.com`, a domain reserved for examples.
- Three cases test the provider rules in `scripts/clean_reviews.py` lines 40–41 (`at gmail dot com`, `@gmail` with no domain, `%40gmail`), so they keep `gmail`. Their user, `test_user`, contains an underscore, which a Gmail username cannot, so no real inbox matches.
- Leave line 65: it is a detection regex that lists providers, not an address.
- Run `.venv/Scripts/python.exe -I scripts/test_pii.py`. On the scratch copy, the unit part reported 67 cases and 0 failures; the data scan does not change.

### Step 7. Remove the masked review fragments (item 7, recommended)

```python
import re
from pathlib import Path
for rel in ["work-logs/AUDIT-C.md", "work-logs/AUDIT-D.md", "work-logs/AUDIT-F.md", "work-logs/AUDIT-L.md"]:
    p = Path(rel)
    new, n = re.subn(r"«…[^»]+»", "«[review fragment removed]»", p.read_bytes().decode("utf-8"))
    p.write_bytes(new.encode("utf-8"))
    print(rel, n)                                        # expect 2, 2, 6 and 8
```

Lines touched: AUDIT-C 113; AUDIT-D 113 and 119; AUDIT-F 203, 228, 230 and 234; AUDIT-L 223, 276–279 and 281. The audit brief allows short masked snippets in logs, and none of these passes the 6-word test. The project's rule for anything public is still aggregates only, and this step leaves the public repo with no review wording at all. The logs keep every label decision.

### Step 8. Re-scan before the first commit

```bash
git ls-files --others --exclude-standard > ../finpulse-cleanup/push_list_after.txt
.venv/Scripts/python.exe -I ../finpulse-cleanup/fix_local_paths.py ../finpulse-cleanup/push_list_after.txt   # expect: files to change: 0
.venv/Scripts/python.exe -I work-logs/A10-artifacts/push_scan.py ../finpulse-cleanup/push_list_after.txt
.venv/Scripts/python.exe -I scripts/test_pii.py
```

Expect no review uids, no review or law text, and path shapes only in the regex files listed under "Left as they are". Then delete `../finpulse-cleanup/`.

## Not privacy, but worth doing before release

- **License.** The repo has no `LICENSE` file; the README and the dataset card say "not chosen yet".
- **Lock file.** The repo has no root lock file, and the library versions sit in the mart manifests. Running `pip freeze > requirements-lock.txt` in the project venv would pin them; review the list before committing it.
- **`series_v2` builder.** It lives at `work-logs/AUDIT-B-backup/build_series_v2.py`, and the README points there. A copy in `scripts/` with a note naming AUDIT-B would make the pipeline easier to follow.
