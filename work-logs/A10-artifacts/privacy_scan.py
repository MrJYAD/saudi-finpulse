"""A10 independent privacy sweep of space/ (everything that would be uploaded).

Run from the project root:  .venv\\Scripts\\python.exe -I <this file>
Prints counts and masked snippets only (never full review or law text).
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path.cwd()
SPACE = ROOT / "space"

# ---------------------------------------------------------------- collect everything in space/
cells: set[str] = set()
for f in sorted((SPACE / "data").glob("*.parquet")):
    t = pq.read_table(f)
    cells.update(t.column_names)
    md = t.schema.metadata or {}
    for k, v in md.items():
        cells.add(k.decode("utf-8", "replace"))
        cells.add(v.decode("utf-8", "replace"))
    for name in t.column_names:
        if str(t.schema.field(name).type) in ("string", "large_string"):
            cells.update(v for v in t.column(name).to_pylist() if isinstance(v, str) and v.strip())


def walk(x):
    if isinstance(x, dict):
        for k, v in x.items():
            cells.add(str(k))
            walk(v)
    elif isinstance(x, list):
        for v in x:
            walk(v)
    elif isinstance(x, str):
        cells.add(x)


walk(json.loads((SPACE / "data" / "manifest.json").read_text(encoding="utf-8")))
files = sorted(p for p in SPACE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".parquet")
texts = {str(p.relative_to(ROOT)).replace("\\", "/"): p.read_text(encoding="utf-8", errors="replace") for p in files}
parquet_meta = {f.name: bool(pq.read_schema(f).metadata) for f in (SPACE / "data").glob("*.parquet")}
print(f"space files: {len(files)} text + {len(parquet_meta)} parquet; distinct string cells (incl. names, manifest): {len(cells)}")
print("parquet files carrying schema metadata:", sum(parquet_meta.values()))


def mask(s: str, keep: int = 12) -> str:
    s = s.replace("\n", " ")
    return (s[:keep] + "…") if len(s) > keep else s


# ---------------------------------------------------------------- 1. pattern checks
PATTERNS = {
    "local_path": re.compile(r"[A-Za-z]:[\\/](?:Users|Windows|Program)|\\Users\\|/Users/|/home/|AppData|OneDrive", re.I),
    "owner_name": re.compile(r"\bjyad\b", re.I),
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}"),
    "hf_token": re.compile(r"\bhf_[A-Za-z0-9]{20,}"),
    "openai_like_key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "github_token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"),
    "aws_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "runpod_key": re.compile(r"\brpa_[A-Za-z0-9]{20,}"),
    "slack_token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    "bearer": re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}"),
    "secret_assignment": re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|access[_-]?token|auth[_-]?token)\b\s*[=:]\s*['\"]?[A-Za-z0-9._/+-]{8,}"),
    "ipv4_non_local": re.compile(r"\b(?!127\.0\.0\.1\b)(?!0\.0\.0\.0\b)\d{1,3}(?:\.\d{1,3}){3}\b"),
    "uuid": re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I),
    "long_hex_16plus": re.compile(r"\b[0-9a-fA-F]{16,}\b"),
    "long_b64_40plus": re.compile(r"[A-Za-z0-9+/_-]{40,}={0,2}"),
}
URL = re.compile(r"https?://\S+")
pat_hits: dict[str, list[str]] = {k: [] for k in PATTERNS}
for where, blob in [("cell", c) for c in cells] + [(f, t) for f, t in texts.items()]:
    for line in blob.splitlines() or [blob]:
        bare = URL.sub(" ", line)
        for k, rx in PATTERNS.items():
            for m in rx.finditer(bare):
                pat_hits[k].append(f"{where}: {mask(m.group(0), 24)}")
for k, v in pat_hits.items():
    print(f"[pattern] {k}: {len(v)}" + (f"  e.g. {v[:4]}" if v else ""))

# ---------------------------------------------------------------- 2. review IDs (processed uids + raw store IDs)
import pandas as pd  # noqa: E402

rv = pd.read_parquet(ROOT / "data/processed/reviews/reviews.parquet", columns=["review_uid", "text", "is_low_content"])
ids = set(rv.review_uid.astype(str))
for p in sorted((ROOT / "data/raw/reviews").glob("play_*.jsonl")):
    with open(p, encoding="utf-8") as fh:
        for line in fh:
            try:
                ids.add(str(json.loads(line).get("reviewId")))
            except json.JSONDecodeError:
                pass
for p in sorted((ROOT / "data/raw/reviews").glob("apple_*.json")):
    for page in json.load(open(p, encoding="utf-8")):
        for e in page if isinstance(page, list) else []:
            lab = (e.get("id") or {}).get("label") if isinstance(e.get("id"), dict) else e.get("id")
            if lab:
                ids.add(str(lab))
ids.discard("None")
TOK = re.compile(r"[A-Za-z0-9:_\-]{6,}")
id_hits = [mask(t, 8) for blob in list(cells) + list(texts.values()) for t in TOK.findall(blob) if t in ids]
# substring check for longer ids (store ids can contain ':' or '-')
long_ids = [i for i in ids if len(i) >= 12]
big = "\n".join(list(cells) + list(texts.values()))
sub_hits = sum(1 for i in long_ids if i in big)
print(f"[ids] review IDs known: {len(ids):,}; token hits in space: {len(id_hits)}; substring hits (ids >= 12 chars): {sub_hits}")

# ---------------------------------------------------------------- 3. review text overlap (5-word and 24-char windows)
TASHKEEL = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")


def norm(s: str) -> str:
    s = TASHKEEL.sub("", s)
    s = re.sub("[إأآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    s = re.sub(r"[^\w\s]", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def shingles(words: list[str], k: int) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + k]) for i in range(len(words) - k + 1)}


arts = pd.read_parquet(ROOT / "data/processed/laws/articles.parquet", columns=["law_title", "article_text"])
titles = {norm(t) for t in arts.law_title.dropna().unique()}
cell_norm = {c: norm(c) for c in cells}
# words that belong to a law title occurrence are dropped before shingling (titles are cited on purpose)
title_rx = re.compile("|".join(re.escape(t) for t in sorted(titles, key=len, reverse=True) if len(t) >= 8))


def strip_titles(s: str) -> str:
    return title_rx.sub(" ", s)


exp5 = set()
exp24 = set()
for c, n in cell_norm.items():
    n2 = strip_titles(n)
    w = n2.split()
    exp5 |= shingles(w, 5)
    flat = re.sub(r"\s+", " ", n2)
    exp24 |= {flat[i:i + 24] for i in range(max(0, len(flat) - 23))}
print(f"[review overlap] export 5-word shingles: {len(exp5):,}; 24-char windows: {len(exp24):,}")
hit5 = Counter()
hit24 = Counter()
rev_hit5 = rev_hit24 = 0
for txt in rv.text.dropna().astype(str):
    n = norm(txt)
    w = n.split()
    s5 = shingles(w, 5) & exp5
    if s5:
        rev_hit5 += 1
        hit5.update(s5)
    if len(n) >= 24:
        win = {n[i:i + 24] for i in range(len(n) - 23)} & exp24
        if win:
            rev_hit24 += 1
            hit24.update(win)
print(f"[review overlap] reviews sharing a 5-word run with space: {rev_hit5}; distinct runs: {len(hit5)}")
for s, k in hit5.most_common(8):
    print("   5w:", " ".join(s[:2]) + " …", f"(in {k} reviews)")
print(f"[review overlap] reviews sharing a 24-char window with space: {rev_hit24}; distinct windows: {len(hit24)}")
for s, k in hit24.most_common(8):
    print("   24c:", mask(s, 10), f"(in {k} reviews)")

# ---------------------------------------------------------------- 4. law text overlap (6-word, titles excluded)
exp6 = set()
for c, n in cell_norm.items():
    exp6 |= shingles(strip_titles(n).split(), 6)
law_hit = Counter()
n_art = 0
for txt in arts.article_text.dropna().astype(str):
    s6 = shingles(strip_titles(norm(txt)).split(), 6) & exp6
    if s6:
        n_art += 1
        law_hit.update(s6)
print(f"[law overlap] articles sharing a 6-word run with space (titles removed): {n_art}; distinct runs: {len(law_hit)}")
for s, k in law_hit.most_common(8):
    print("   6w:", " ".join(s[:2]) + " …", f"(in {k} articles)")
