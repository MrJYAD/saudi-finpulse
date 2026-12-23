"""AUDIT-L: back up silver/final, apply clear-cut label fixes, log them. No review text is printed."""
import csv
import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r".")
FINAL = ROOT / "data/processed/labeling/silver/final"
BACKUP = ROOT / "data/processed/labeling/_backup_AUDIT-L_2026-12-23/silver_final"
CHANGES = ROOT / "work-logs/AUDIT-L-changes.csv"

A7 = ("v1.3 A7: a normal forced update that only blocks the app until it is downloaded is other_problem; "
      "no crash, loop or failed install is named")
FIXES = [
    # (uid prefix, batch, head, old, new, reason)
    ("242c7847ad", "train_020", "friction", "app_crash_slow_bug", "other_problem", A7),
    ("ab3bbc171d", "train_016", "friction", "app_crash_slow_bug", "other_problem", A7),
]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


# 1. backup (refuse to overwrite an existing backup)
assert not BACKUP.exists(), f"backup already exists: {BACKUP}"
BACKUP.mkdir(parents=True)
files = sorted(FINAL.glob("*.jsonl"))
assert len(files) == 25, len(files)
sums = []
for fp in files:
    shutil.copy2(fp, BACKUP / fp.name)
    h = sha(fp)
    assert sha(BACKUP / fp.name) == h
    sums.append(f"{h} *{fp.name}\n")
(BACKUP / "SHA256SUMS.txt").write_text("".join(sums), encoding="utf-8")
print("backup:", BACKUP, len(files), "files")

# 2. apply
rows = []
for pre, batch, head, old, new, reason in FIXES:
    fp = FINAL / f"{batch}.jsonl"
    raw = fp.read_bytes()
    assert b"\r\n" not in raw and raw.endswith(b"\n")
    lines = raw.decode("utf-8").split("\n")[:-1]
    hits = [i for i, l in enumerate(lines) if json.loads(l)["review_uid"].startswith(pre)]
    assert len(hits) == 1, (pre, hits)
    i = hits[0]
    d = json.loads(lines[i])
    assert json.dumps(d) == lines[i], "serialization would change"
    assert d[head] == old, (pre, head, d[head])
    d[head] = new
    new_lines = list(lines)
    new_lines[i] = json.dumps(d)
    changed = [k for k, (a, b) in enumerate(zip(lines, new_lines)) if a != b]
    assert changed == [i]
    fp.write_bytes(("\n".join(new_lines) + "\n").encode("utf-8"))
    rows.append({"review_uid": d["review_uid"], "batch": batch, "line": i + 1, "head": head,
                 "old": old, "new": new, "ambiguous_after": d["ambiguous"], "reason": reason})
    print("fixed", pre, batch, "line", i + 1, head, old, "->", new)

# 3. change log
with open(CHANGES, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print("log:", CHANGES, len(rows), "rows")

# 4. confirm only the intended files differ from the backup
diff = [fp.name for fp in files if sha(fp) != sha(BACKUP / fp.name)]
print("files changed:", diff)
assert sorted(diff) == sorted(f"{b}.jsonl" for _, b, *_ in FIXES)
