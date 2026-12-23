"""A10: recompute the label-derived sections of silver/adjudication_stats.json from the FINAL labels (AUDIT-L D9).

Labels are read, never written. The script first rebuilds the pre-AUDIT-L state (the 2 AUDIT-L edits reverted in
memory) and checks that it reproduces the stored file exactly; only then does it recompute from the current final
labels. Run from the project root:  .venv\\Scripts\\python.exe -I <this file> [--stored PATH] [--write]
To re-check after A10, pass --stored data/processed/labeling/_backup_A10_2026-12-23/adjudication_stats.json
(the pre-A10 file); the recomputed sections must then equal the live file.
Prints counts only (no review text).
"""
from __future__ import annotations

import copy
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
LAB = Path("data/processed/labeling")
STATS = LAB / "silver" / "adjudication_stats.json"
CHANGES = Path("work-logs/AUDIT-L-changes.csv")
HEADS = ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"]
SPLITS = ["train", "val", "test_silver"]


def load(sub: str) -> dict[str, dict]:
    out = {}
    for p in sorted((LAB / "silver" / sub).glob("*.jsonl")):
        split = p.stem.rsplit("_", 1)[0]
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                r["_split"] = split
                out[r["review_uid"]] = r
    return out


F, A, B = load("final"), load("opusA"), load("opusB")
assert len(F) == len(A) == len(B) == 4850 and set(F) == set(A) == set(B)
order = list(F)  # batch order (files sorted, lines in order)


def key(v):
    return "None" if v is None else v


def compute(final: dict[str, dict], stored: dict) -> dict:
    """Recompute the label-derived sections, keeping the stored key order where a key already exists."""
    new = copy.deepcopy(stored)
    # final_distribution: per head (and competitor_app_key) per split, most-common order
    for h in HEADS + ["competitor_app_key"]:
        for s in SPLITS:
            c = Counter(key(final[u][h]) for u in order if final[u]["_split"] == s)
            new["final_distribution"][h][s] = dict(c.most_common())
    # distribution_all: A, B, final over all reviews (stored order kept, new classes appended)
    for h in HEADS:
        for who, src in (("A", A), ("B", B), ("final", final)):
            c = Counter(key(src[u][h]) for u in order)
            old = stored["distribution_all"][h][who]
            new["distribution_all"][h][who] = {k: c.get(k, 0) for k in old} | {k: v for k, v in c.items() if k not in old}
    # match_final: share of reviews where A (B) equals the final label
    for h in HEADS:
        for who, src in (("A", A), ("B", B)):
            new["match_final"][h][who] = round(sum(src[u][h] == final[u][h] for u in order) / len(order), 4)
    # ambiguous flag shares
    for s in SPLITS + ["all"]:
        us = [u for u in order if s == "all" or final[u]["_split"] == s]
        n = len(us)
        fa = sum(bool(final[u]["ambiguous"]) for u in us)
        new["ambiguous"][s] = {"n": n, "final": round(fa / n, 4), "A": round(sum(bool(A[u]["ambiguous"]) for u in us) / n, 4),
                               "B": round(sum(bool(B[u]["ambiguous"]) for u in us) / n, 4),
                               "A_or_B": round(sum(bool(A[u]["ambiguous"]) or bool(B[u]["ambiguous"]) for u in us) / n, 4),
                               "final_count": fa}
    # top disagreement pairs: final labels of the reviews where A and B disagreed on exactly that pair
    for h in HEADS:
        for item in new["top_disagreement_pairs"][h]:
            pair = set(item["pair"])
            us = [u for u in order if A[u][h] != B[u][h] and {A[u][h], B[u][h]} == pair]
            c = Counter(key(final[u][h]) for u in us)
            item["n"] = len(us)
            item["final"] = {k: c.get(k, 0) for k in item["final"] if c.get(k, 0)} | {k: v for k, v in c.most_common() if k not in item["final"]}
    # rare classes (< 30 train examples), from the final labels
    rare = []
    for h in HEADS:
        tr = Counter(final[u][h] for u in order if final[u]["_split"] == "train")
        classes = set(tr) | {k for s in SPLITS for k in new["final_distribution"][h][s]}
        for cl in sorted(classes):
            if tr.get(cl, 0) < 30:
                rare.append({"head": h, "class": cl, "train": tr.get(cl, 0),
                             "val": new["final_distribution"][h]["val"].get(cl, 0),
                             "test_silver": new["final_distribution"][h]["test_silver"].get(cl, 0)})
    new["rare_classes_lt30_train"] = rare
    return new


src = Path(sys.argv[sys.argv.index("--stored") + 1]) if "--stored" in sys.argv else STATS
stored = json.loads(src.read_text(encoding="utf-8"))
with open(CHANGES, encoding="utf-8", newline="") as fh:
    changes = list(csv.DictReader(fh))
# 1) validate: revert the AUDIT-L edits in memory and reproduce the stored file
pre = copy.deepcopy(F)
for ch in changes:
    u, h = ch["review_uid"], ch["head"]
    assert F[u][h] == ch["new"], f"final label for {u[:8]}… {h} is not the AUDIT-L 'new' value"
    pre[u][h] = ch["old"]
    pre[u]["ambiguous"] = F[u]["ambiguous"]  # ambiguous_after == False; flag unchanged by the edit
rebuilt = compute(pre, stored)
sections = ["final_distribution", "distribution_all", "match_final", "ambiguous", "top_disagreement_pairs",
            "rare_classes_lt30_train"]
bad = [s for s in sections if json.dumps(rebuilt[s], sort_keys=True) != json.dumps(stored[s], sort_keys=True)]
print("pre-AUDIT-L rebuild reproduces stored sections:", "ALL" if not bad else f"MISMATCH in {bad}")
assert not bad
# 2) recompute from the current final labels
new = compute(F, stored)
diffs = []


def walk(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            walk(a.get(k), b.get(k), f"{path}.{k}" if path else str(k))
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            walk(x, y, f"{path}[{i}]")
    elif a != b:
        diffs.append((path, a, b))


for s in sections:
    walk(stored[s], new[s], s)
print(f"{len(diffs)} values change:")
for p, a, b in diffs:
    print(f"  {p}: {a} -> {b}")
new["recomputed_after_adjudication"] = {
    "by": "A10 final QA, 2026-12-23 (AUDIT-L D9)",
    "why": ("AUDIT-L fixed 2 friction labels after A5d (app_crash_slow_bug -> other_problem; train_016 line 36, "
            "train_020 line 70; see work-logs/AUDIT-L-changes.csv). The label-derived sections were stale."),
    "sections_recomputed_from_final_labels": sections,
    "sections_unchanged_a5d_process_record": ["n_reviews", "disagreements", "v13_corrections",
                                              "escalation_remap_mechanical", "ambiguous_policy", "ambiguous_cleared"],
    "labels_changed": False,
    "check": "the same code, run on the final labels with the 2 AUDIT-L edits reverted, reproduces the A5d file exactly",
}
if "--write" in sys.argv:
    STATS.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("written:", STATS)
