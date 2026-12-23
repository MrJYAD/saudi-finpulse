"""Zero-shot jeb baseline for the 6 review heads (historical baseline for the eval table).

    python -I -X utf8 scripts/zeroshot_baseline.py --split val [--limit 50] [--max-len 256]

Questions and options come from data/processed/labeling/label_schema.json (question_ar + jeb_option_ar).
Following A4, each head is ONE multi-way choice question, run in the original and the reversed option
order and averaged, which removes position bias. The probabilities are rank scores and are not calibrated.

Output: data/processed/labeling/predictions/zeroshot_jeb_<split>[_n<limit>].parquet
  review_uid, split, head, option_id, prob, is_pred, method   (one row per review x head x option)
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jeb_infer as J  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "data/processed/labeling"


def head_question(head, reverse=False):
    opts = [{"id": c["id"], "text_ar": c["jeb_option_ar"]} for c in head["classes"]]
    if reverse:
        opts = opts[::-1]
    return {"id": head["id"], "text_ar": head["question_ar"], "options": opts}


def run(split, limit=None, max_len=256, batch_size=32, seed=0):
    schema = json.loads((LAB / "label_schema.json").read_text(encoding="utf-8"))
    sp = pd.read_parquet(LAB / "splits.parquet", columns=["review_uid", "split"])
    sp = sp[sp.split == split]
    if sp.empty:
        raise SystemExit(f"no rows for split={split}")
    if limit:
        sp = sp.sample(min(limit, len(sp)), random_state=seed)
    rv = pd.read_parquet(ROOT / "data/processed/reviews/reviews.parquet", columns=["review_uid", "text"])
    df = sp.merge(rv, on="review_uid", how="left").reset_index(drop=True)
    texts = df.text.tolist()
    m = J.load_model()
    out = []
    for head in schema["heads"]:
        a = J.predict(texts, head_question(head), model=m, max_len=max_len, batch_size=batch_size)
        b = J.predict(texts, head_question(head, reverse=True), model=m, max_len=max_len, batch_size=batch_size)
        p = (a.set_index(["text_idx", "option_id"]).prob + b.set_index(["text_idx", "option_id"]).prob) / 2
        p = p.reset_index()
        p["head"] = head["id"]
        out.append(p)
    res = pd.concat(out, ignore_index=True)
    res["review_uid"] = df.review_uid.values[res.text_idx.values]
    res["split"] = split
    res["is_pred"] = res.prob == res.groupby(["text_idx", "head"]).prob.transform("max")
    res["method"] = "jeb_zeroshot_orderavg"
    res = res[["review_uid", "split", "head", "option_id", "prob", "is_pred", "method"]]
    outdir = LAB / "predictions"
    outdir.mkdir(exist_ok=True)
    fn = outdir / f"zeroshot_jeb_{split}{'_n' + str(limit) if limit else ''}.parquet"
    res.to_parquet(fn, index=False)
    return res, fn


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True, choices=["test_human", "test_silver", "val", "train_label_set", "train_pool"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--max-len", type=int, default=256)
    ap.add_argument("--batch-size", type=int, default=32)
    a = ap.parse_args()
    res, fn = run(a.split, a.limit, a.max_len, a.batch_size)
    print("wrote", fn, len(res), "rows")
    pred = res[res.is_pred]
    for h, g in pred.groupby("head", sort=False):
        print(f"{h}: " + ", ".join(f"{k}={v}" for k, v in g.option_id.value_counts().items()))
