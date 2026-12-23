"""A10: what would a (private) GitHub push of finpulse/ contain? Scan every non-ignored file.

Run from the project root:  .venv\\Scripts\\python.exe -I <this file> <push_list.txt>
Prints counts, file names and masked snippets only (never full review or law text).
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path.cwd()
files = [ROOT / l.strip() for l in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if l.strip()]
TEXT_EXT = {".md", ".py", ".txt", ".json", ".jsonl", ".log", ".csv", ".yml", ".yaml", ".toml", ".cfg", ".ini", ".sql",
            ".html", ".tsv", ""}
strings: dict[str, list[str]] = defaultdict(list)  # file -> strings
binary_other: list[str] = []
text_cols: dict[str, list[str]] = {}
for p in files:
    rel = str(p.relative_to(ROOT)).replace("\\", "/")
    if p.suffix == ".parquet":
        try:
            t = pq.read_table(p)
        except Exception as e:  # noqa: BLE001
            binary_other.append(f"{rel} (unreadable parquet: {e})")
            continue
        for name in t.column_names:
            if str(t.schema.field(name).type) in ("string", "large_string"):
                vals = [v for v in t.column(name).to_pylist() if isinstance(v, str)]
                strings[rel] += vals
                if vals and max(len(v) for v in vals) > 200:
                    text_cols.setdefault(rel, []).append(f"{name} (max {max(len(v) for v in vals)} chars)")
        md = t.schema.metadata or {}
        strings[rel] += [v.decode("utf-8", "replace") for v in md.values()]
    elif p.suffix.lower() in TEXT_EXT or p.name in ("Dockerfile", ".gitignore", ".dockerignore"):
        strings[rel].append(p.read_text(encoding="utf-8", errors="replace"))
    elif p.suffix.lower() in (".png", ".jpg", ".jpeg", ".svg", ".pdf"):
        if p.suffix.lower() == ".svg":
            strings[rel].append(p.read_text(encoding="utf-8", errors="replace"))
    else:
        binary_other.append(rel)
print(f"pushable files: {len(files)}; scanned for strings: {len(strings)}")
print("binary / other files (not text-scanned):", binary_other)
print("parquet string columns with values > 200 chars:")
for k, v in sorted(text_cols.items()):
    print("  ", k, v)

# ---------------------------------------------------------------- patterns
PAT = {
    "abs_local_path": re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+|/c/Users/|\\\\Users\\\\|AppData[\\/]", re.I),
    "owner_name": re.compile(r"\bjyad\b", re.I),
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}"),
    "hf_token": re.compile(r"\bhf_[A-Za-z0-9]{20,}"),
    "sk_key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "github_token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"),
    "aws_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "runpod_key": re.compile(r"\brpa_[A-Za-z0-9]{20,}"),
    "bearer": re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}"),
    "secret_assignment": re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|access[_-]?token|auth[_-]?token|HF_TOKEN|RUNPOD_API_KEY)\b\s*[=:]\s*['\"]?[A-Za-z0-9._/+-]{12,}"),
}
hits = defaultdict(Counter)
for rel, vals in strings.items():
    for v in vals:
        for k, rx in PAT.items():
            n = len(rx.findall(v))
            if n:
                hits[k][rel] += n
for k in PAT:
    tot = sum(hits[k].values())
    print(f"[pattern] {k}: {tot} in {len(hits[k])} files" + (f" e.g. {list(hits[k].items())[:6]}" if tot else ""))

# ---------------------------------------------------------------- naming rule (I1, Jyad's decision 2026-12-23)
# Public text names no vendor, model or compute provider: the Space (minus its tests, which hold this pattern),
# every string cell and the manifest of space/data, the HF article and the X drafts. The root README, the technical
# reports and the work logs may stay technical. IBM Plex is the app's typeface, not a source.
PUBLIC_BANNED = re.compile(r"(?i)claude|opus|anthropic|marbert|runpod|\bsonnet\b|\bhaiku\b|\bjeb\b|\bibm\b(?![\s+]+plex)")


def is_public(rel: str) -> bool:
    return (rel.startswith("space/") and not rel.startswith("space/tests/")) or rel in (
        "reports/hf-article.md", "reports/x-drafts.md")


naming = Counter()
for rel, vals in strings.items():
    if is_public(rel):
        for v in vals:
            naming.update({rel: len(PUBLIC_BANNED.findall(v))})
naming = +naming
print(f"[naming] vendor / model / compute names in public text: {sum(naming.values())} in {len(naming)} files"
      + (f" e.g. {naming.most_common(8)}" if naming else "")
      + f" (public files scanned: {sum(1 for r in strings if is_public(r))})")

# ---------------------------------------------------------------- review ids
rv = pd.read_parquet(ROOT / "data/processed/reviews/reviews.parquet", columns=["review_uid", "text"])
uids = set(rv.review_uid.astype(str))
raw_ids = set()
for p in sorted((ROOT / "data/raw/reviews").glob("play_*.jsonl")):
    with open(p, encoding="utf-8") as fh:
        for line in fh:
            try:
                raw_ids.add(str(json.loads(line).get("reviewId")))
            except json.JSONDecodeError:
                pass
TOK = re.compile(r"[A-Za-z0-9:_\-]{8,}")
uid_files, raw_files = Counter(), Counter()
for rel, vals in strings.items():
    for v in vals:
        for t in TOK.findall(v):
            if t in uids:
                uid_files[rel] += 1
            if t in raw_ids:
                raw_files[rel] += 1
print(f"[ids] review_uid tokens: {sum(uid_files.values())} in {len(uid_files)} files: {uid_files.most_common(12)}")
print(f"[ids] raw store review IDs: {sum(raw_files.values())} in {len(raw_files)} files: {raw_files.most_common(12)}")

# ---------------------------------------------------------------- review / law text overlap
TASHKEEL = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
AR = re.compile(r"[\u0600-\u06FF]")


def norm(s: str) -> str:
    s = TASHKEEL.sub("", s)
    s = re.sub("[إأآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    s = re.sub(r"[^\w\s]", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def sh(words, k):
    return {tuple(words[i:i + k]) for i in range(len(words) - k + 1)}


arts = pd.read_parquet(ROOT / "data/processed/laws/articles.parquet", columns=["law_title", "article_text"])
titles = sorted({norm(t) for t in arts.law_title.dropna().unique() if len(norm(t)) >= 8}, key=len, reverse=True)
title_rx = re.compile("|".join(re.escape(t) for t in titles))
push6: dict[tuple, set] = defaultdict(set)
push7: dict[tuple, set] = defaultdict(set)
for rel, vals in strings.items():
    for v in vals:
        if not AR.search(v):
            continue
        w = title_rx.sub(" ", norm(v)).split()
        w = [x for x in w if AR.search(x) or x.isdigit()]  # Arabic runs only (English prose is ours)
        for s in sh(w, 6):
            if sum(1 for x in s if AR.search(x)) >= 5:
                push6[s].add(rel)
        for s in sh(w, 7):
            if sum(1 for x in s if AR.search(x)) >= 6:
                push7[s].add(rel)
print(f"[overlap] Arabic 6-word runs in pushable files: {len(push6):,}; 7-word runs: {len(push7):,}")
rev_files = Counter()
rev_n = 0
for txt in rv.text.dropna().astype(str):
    w = norm(txt).split()
    common = sh(w, 6) & push6.keys()
    if common:
        rev_n += 1
        for s in common:
            for f in push6[s]:
                rev_files[f] += 1
print(f"[overlap] reviews sharing a 6-word Arabic run with pushable files: {rev_n}; by file: {rev_files.most_common(15)}")
law_files = Counter()
law_n = 0
for txt in arts.article_text.dropna().astype(str):
    w = title_rx.sub(" ", norm(txt)).split()
    common = sh(w, 7) & push7.keys()
    if common:
        law_n += 1
        for s in common:
            for f in push7[s]:
                law_files[f] += 1
print(f"[overlap] law articles sharing a 7-word run with pushable files (titles removed): {law_n}; by file: {law_files.most_common(15)}")
if naming:
    sys.exit("FAIL: public text names a vendor, model or compute provider")
