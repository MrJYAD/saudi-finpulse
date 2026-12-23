"""A12 numbers trace. (1) every registered number appears in its output file; (2) its source token appears on the
cited line of the audit log; (3) every digit run in the output files is covered by a registered number or by a
whitelisted non-data pattern. Writes work-logs/A12-numbers.csv. Run from the repo root."""
import csv, re, sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from numbers_registry import FILES, REG, WHITELIST

ROOT = Path.cwd()
docs = {k: (ROOT / v).read_text(encoding="utf-8") for k, v in FILES.items()}
logs = {}
def logline(log, n):
    if log not in logs:
        logs[log] = (ROOT / log).read_text(encoding="utf-8").splitlines()
    return logs[log][n - 1]

rows, errors = [], []
covered = {k: [] for k in FILES}
for files, tok, what, log, line, src in REG:
    src_line = logline(log, line)
    if src not in src_line:
        errors.append(f"SOURCE MISS: {log}:{line} lacks {src!r} (for {tok!r})")
    for k in files.split("|"):
        spans = [(m.start(), m.end()) for m in re.finditer(re.escape(tok), docs[k])]
        if not spans:
            errors.append(f"DOC MISS: {FILES[k]} lacks {tok!r}")
            continue
        covered[k] += spans
        i = src_line.find(src)
        lo, hi = max(0, i - 60), min(len(src_line), i + len(src) + 60)
        while lo > 0 and src_line[lo - 1] != " ":
            lo -= 1
        while hi < len(src_line) and src_line[hi] != " ":
            hi += 1
        excerpt = src_line[lo:hi].strip()
        assert "«" not in excerpt, (log, line)
        rows.append([tok, FILES[k], what, log, line, excerpt])

NUM = re.compile(r"(?<![A-Za-z0-9_.\-])\d+(?:,\d{3})*(?:\.\d+)?")
for k, text in docs.items():
    wl = [(m.start(), m.end()) for rx in WHITELIST.get(k, []) + WHITELIST.get("*", []) for m in re.finditer(rx, text, re.M)]
    for m in NUM.finditer(text):
        a, b = m.span()
        if any(s <= a and b <= e for s, e in covered[k] + wl):
            continue
        ln = text.count("\n", 0, a) + 1
        errors.append(f"UNTRACED: {FILES[k]}:{ln}: {m.group()!r} in …{text[max(0, a - 30):b + 20]!r}…")

print(f"registry entries: {len(REG)}; csv rows: {len(rows)}")
for e in errors:
    print(e)
print("errors:", len(errors))
if "--write" in sys.argv and not errors:
    out = ROOT / "work-logs" / "A12-numbers.csv"
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["number", "appears_in", "what_it_is", "source_log", "source_line", "source_excerpt"])
        w.writerows(rows)
    print("wrote", out.relative_to(ROOT), len(rows), "rows")
