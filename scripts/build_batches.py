"""(Re)build LLM annotation batches and the human test set from the CURRENT reviews.parquet.

    python -I -X utf8 scripts/build_batches.py [--force]

splits.parquet is NOT changed. Text is always fetched fresh from reviews.parquet joined on review_uid, so
re-cleaning reviews (e.g. the Gate-1 PII fix) only needs this script, not a re-split. Row order follows
reviews.parquet, which reproduces make_splits' original shuffle (same seed), so file membership stays stable.
Guard (AUDIT-D): the new file membership and order are planned in memory first. If batch files or
test_human.parquet already exist and the plan differs from them (e.g. reviews.parquet was re-ordered), nothing
is written and the script stops, unless --force is given. Labels already produced for the batches stay valid.
Each batch file is then checked for PII (same rules as scripts/test_pii.py). Any hit is a hard failure.
"""
import json
import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "data/processed/labeling"
REV = ROOT / "data/processed/reviews/reviews.parquet"
SEED = 20261222
BATCH = 200

PII_CHECKS = {
    "email": r"[\w.+-]+@[\w-]+\.[\w.-]+",
    "iban": r"\bSA\s?\d{2}",
    "phone +966/00966/9665": r"(?<!\d)(?:\+\s?966|00966|9665)",
    "phone 05x (spaced)": r"(?<!\d)0\s?5(?:[\s.\-]?\d){8}",
    "phone 5xxxxxxxx": r"(?<!\d)5\d{8}(?!\d)",
}


def _norm(t):
    t = unicodedata.normalize("NFKC", t if isinstance(t, str) else "")
    t = "".join(str(d) if (d := unicodedata.digit(c, None)) is not None else c for c in t)
    return re.sub(r"\[[A-Z]+\]", " ", t)  # drop masks


def pii_hits(texts):
    """Same rules as test_pii.py: returns {check: n_hits}."""
    T = pd.Series([_norm(t) for t in texts], dtype=object)
    out = {k: int(T.str.contains(rx, regex=True, flags=re.I).sum()) for k, rx in PII_CHECKS.items()}
    runs = T.str.findall(r"\d{9,}").explode().dropna()
    out["digit runs >=9 (non-800)"] = int((~runs.str.fullmatch(r"800\d{7}")).sum())
    return out


def load_joined():
    sp = pd.read_parquet(LAB / "splits.parquet", columns=["review_uid", "split"])
    rv = pd.read_parquet(REV, columns=["review_uid", "app_key", "store", "rating", "text", "lang_flag", "is_low_content"])
    rv = rv[(rv.lang_flag == "ar") & (~rv.is_low_content)].reset_index(drop=True)  # make_splits row order
    df = rv.merge(sp, on="review_uid", how="inner", validate="1:1")
    if len(df) != len(sp):
        raise SystemExit(f"split rows {len(sp)} but only {len(df)} found in reviews.parquet: re-run make_splits")
    return df


def plan(df):
    """-> ({batch file name: DataFrame part in file order}, test_human DataFrame). Nothing is written."""
    parts = {}

    def split_files(name, sub, n_files=None):
        sub = sub.sample(frac=1.0, random_state=SEED)
        k = n_files or int(np.ceil(len(sub) / BATCH))
        for i, p in enumerate(np.array_split(np.arange(len(sub)), k), 1):
            parts[f"{name}_{i:03d}.jsonl"] = sub.iloc[p]

    split_files("train", df[df.split == "train_label_set"])
    split_files("val", df[df.split == "val"])
    split_files("test_silver", df[df.split == "test_silver"], n_files=2)
    th = df[df.split == "test_human"][["review_uid", "app_key", "store", "rating", "text"]]
    th = th.sample(frac=1.0, random_state=SEED).reset_index(drop=True)
    th["order_idx"] = range(len(th))
    return parts, th


def membership_changes(bdir, parts, th):
    """Compare the planned uid lists with the files on disk. Returns a list of differences (empty = same)."""
    diff = []
    old = {f.name: [json.loads(l)["review_uid"] for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
           for f in bdir.glob("*.jsonl")}
    if old:
        for name in sorted(set(old) | set(parts)):
            new = parts[name].review_uid.tolist() if name in parts else None
            if old.get(name) != new:
                diff.append(name)
    th_path = LAB / "test_human.parquet"
    if th_path.exists():
        cur = pd.read_parquet(th_path, columns=["review_uid", "order_idx"]).sort_values("order_idx").review_uid.tolist()
        if cur != th.review_uid.tolist():
            diff.append("test_human.parquet")
    return diff


def build(df=None, force=False):
    df = load_joined() if df is None else df
    bdir = LAB / "batches"
    bdir.mkdir(parents=True, exist_ok=True)
    parts, th = plan(df)
    changed = membership_changes(bdir, parts, th)
    if changed and not force:
        raise SystemExit(f"REFUSING to rewrite: batch membership/order would change in {len(changed)} file(s) "
                         f"({', '.join(changed[:5])}…). Existing labels are keyed to the current files. "
                         "Re-run with --force only if that is intended.")
    for f in bdir.glob("*.jsonl"):
        f.unlink()
    manifest, pii = {}, {}
    for name, part in parts.items():
        fn = bdir / name
        with open(fn, "w", encoding="utf-8") as fh:
            for r in part.itertuples():
                fh.write(json.dumps({"review_uid": r.review_uid, "app_key": r.app_key, "rating": int(r.rating),
                                     "text": r.text}, ensure_ascii=False) + "\n")
        # PII check on what was actually written
        texts = [json.loads(l)["text"] for l in fn.read_text(encoding="utf-8").splitlines() if l.strip()]
        manifest[fn.name] = len(texts)
        pii[fn.name] = pii_hits(texts)

    th.to_parquet(LAB / "test_human.parquet", index=False)
    pii["test_human.parquet"] = pii_hits(th.text)

    bad = {f: h for f, h in pii.items() if sum(h.values())}
    if bad:
        raise SystemExit(f"PII check FAILED: {bad}")
    return manifest, pii


if __name__ == "__main__":
    import sys
    manifest, pii = build(force="--force" in sys.argv[1:])
    print(f"wrote {len(manifest)} batch files ({sum(manifest.values())} rows) + test_human.parquet; PII checks PASS on all")
    print(json.dumps(manifest))
