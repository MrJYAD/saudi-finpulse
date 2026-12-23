"""Per-head agreement between two label sets (raw % and Cohen's kappa) on their shared review_uids.

  python -I scripts/agreement.py                                   # archived Sonnet passA vs passB
  python -I scripts/agreement.py --a data/processed/labeling/silver/_archive_sonnet/passA \
                                 --b data/processed/labeling/silver/opus_audit_sample.jsonl
  python -I scripts/agreement.py test_silver val                   # only batches whose file name starts so

--a/--b: a folder of *.jsonl label files or a single .jsonl file. A uid labeled twice in one set is an error.
"""
import argparse
import json
from pathlib import Path

import pandas as pd
from sklearn.metrics import cohen_kappa_score

R = Path(__file__).resolve().parents[1] / "data/processed/labeling/silver"
HEADS = ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"]


def load(path, prefixes):
    path = Path(path)
    files = sorted(path.glob("*.jsonl")) if path.is_dir() else [path]
    if not files:
        raise SystemExit(f"no label files in {path}")
    rows = []
    for f in files:
        if prefixes and path.is_dir() and not any(f.stem.startswith(x) for x in prefixes):
            continue
        rows += [json.loads(line) | {"batch": f.stem} for line in open(f, encoding="utf-8") if line.strip()]
    df = pd.DataFrame(rows)
    dup = df.review_uid.duplicated()
    if dup.any():
        raise SystemExit(f"{path}: {int(dup.sum())} duplicate review_uid(s)")
    return df.set_index("review_uid")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("prefixes", nargs="*", help="batch-name prefixes to keep (folders only)")
    ap.add_argument("--a", default=str(R / "_archive_sonnet/passA"))
    ap.add_argument("--b", default=str(R / "_archive_sonnet/passB"))
    args = ap.parse_args()
    a, b = load(args.a, args.prefixes), load(args.b, args.prefixes)
    j = a.merge(b, left_index=True, right_index=True, how="inner", suffixes=("_a", "_b"))
    if j.empty:
        raise SystemExit("no shared review_uids")
    print(f"overlap {len(j)} reviews | A={Path(args.a).name} ({len(a)}) B={Path(args.b).name} ({len(b)})")
    for h in HEADS:
        agree = (j[h + "_a"] == j[h + "_b"]).mean()
        k = cohen_kappa_score(j[h + "_a"], j[h + "_b"])
        print(f"{h:26s} agree {agree:6.1%}  kappa {k:5.2f}")
    full = (sum((j[h + "_a"] == j[h + "_b"]) for h in HEADS) == len(HEADS)).mean()
    print(f"all 6 heads agree: {full:.1%}")


if __name__ == "__main__":
    main()
