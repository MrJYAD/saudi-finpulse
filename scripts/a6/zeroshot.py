"""A6 zero-shot jeb baseline, scored with the same evaluation view as the fine-tuned model.

Mode --existing (LOCAL): score an existing zero-shot prediction file against the final silver labels.
  python -I -X utf8 scripts/a6/zeroshot.py --existing data/processed/labeling/predictions/zeroshot_jeb_val_n50.parquet \
         --labeled data/processed/labeling/silver/final --schema data/processed/labeling/label_schema.json --out X.json
  The 50-review val file predates v1.1/v1.3: friction had 8 options (no credit_decision_limit) and escalation used
  the old 3-option prompt with the retired repeat-contact class. Probabilities of retired options are folded into
  `none`; classes with no option get probability 0. These heads are flagged STALE in the output.

Mode --run (POD, or a few rows on CPU): run jeb zero-shot with the CURRENT v1.3 question_ar/jeb_option_ar on one
split of labeled.parquet (default test_silver), original + reversed option order averaged (as A4/A5a), then score.
  python -I -u -X utf8 scripts/a6/zeroshot.py --run --labeled data/labeled.parquet --schema data/label_schema.json \
         --jeb-dir models/jeb --split test_silver --out out/metrics/zeroshot_test_silver_v13.json \
         --pred-out out/predictions/zeroshot_jeb_test_silver_v13.parquet
jeb probabilities are rank scores, not calibrated (A4), so ECE/NLL of this baseline are not meaningful.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent))
import common as C  # noqa: E402


def read_labels(path):
    p = Path(path)
    if p.is_dir():
        parts = []
        for f in sorted(p.glob("*.jsonl")):
            d = pd.read_json(f, lines=True, dtype=False)
            d["split"] = ("test_silver" if f.stem.startswith("test_silver_") else
                          "val" if f.stem.startswith("val_") else "train_label_set")
            parts.append(d)
        return pd.concat(parts, ignore_index=True)
    return pd.read_parquet(p)


def to_native_probs(space, long_df, uids):
    """long rows (review_uid, head, option_id, prob) -> {head: N x K_native}; notes on absent/unknown options."""
    pos = {u: i for i, u in enumerate(uids)}
    probs, notes = {}, {}
    for h in C.HEADS:
        g = long_df[long_df["head"] == h]
        P = np.zeros((len(uids), len(space.native[h])))
        opts = sorted(set(g.option_id))
        unknown, covered = [], set()
        for o in opts:
            lab = space.retired.get(h, {}).get(o, o)
            lab = space.train_merge.get(h, {}).get(lab, lab)
            if lab not in space.native_idx[h]:
                unknown.append(o)
                continue
            covered.add(lab)
            s = g[g.option_id == o]
            np.add.at(P[:, space.native_idx[h][lab]], [pos[u] for u in s.review_uid], s.prob.to_numpy())
        absent = [c for c in space.native[h] if c not in covered]
        retired_used = [o for o in opts if o in space.retired.get(h, {})]
        row_sum = P.sum(1, keepdims=True)
        P = np.where(row_sum > 0, P / np.maximum(row_sum, 1e-12), 1.0 / P.shape[1])
        probs[h] = P
        notes[h] = {"options_in_file": opts, "absent_classes": absent, "retired_options_folded": retired_used,
                    "unknown_options_dropped": unknown,
                    "stale": bool(absent or retired_used or unknown)}
    return probs, notes


def score(space, probs, labels_df, n_boot):
    y = space.encode_labels(labels_df)
    ev = C.evaluate(space, probs, y, n_boot=n_boot, seed=7)
    dist = {h: pd.Series(np.asarray(space.native[h])[probs[h].argmax(1)]).value_counts().to_dict() for h in C.HEADS}
    return ev, dist


def run_jeb(texts, schema, jeb_dir, device, max_len, batch_size):
    import torch
    import jeb_infer as J
    from zeroshot_baseline import head_question
    sys.path.insert(0, str(Path(jeb_dir).resolve()))
    import model as jeb_model  # models/jeb/model.py from the pinned IJyad/jeb snapshot (plain nn.Module)
    dev = C.pick_device(device)
    m = jeb_model.load(str(jeb_dir), device=str(dev))
    m.eval()
    out = []
    for head in schema["heads"]:
        res = None
        for rev in (False, True):
            r = J.predict(texts, head_question(head, reverse=rev), model=m, max_len=max_len, batch_size=batch_size,
                          fp16=dev.type == "cuda").set_index(["text_idx", "option_id"]).prob
            res = r if res is None else (res + r)
        p = (res / 2).reset_index()
        p["head"] = head["id"]
        out.append(p)
    del m
    if C.cuda_ok():
        torch.cuda.empty_cache()
    return pd.concat(out, ignore_index=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--existing")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--labeled", required=True, help="labeled.parquet, or the silver/final directory")
    ap.add_argument("--schema", required=True)
    ap.add_argument("--jeb-dir")
    ap.add_argument("--split", default="test_silver")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--device", default="auto")
    ap.add_argument("--max-len", type=int, default=256)
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--bootstrap", type=int, default=2000)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pred-out")
    a = ap.parse_args(argv)
    if bool(a.existing) == bool(a.run):
        raise SystemExit("choose exactly one of --existing PATH or --run")
    t0 = time.time()
    schema = json.loads(Path(a.schema).read_text(encoding="utf-8"))
    space = C.LabelSpace(schema)
    lab = read_labels(a.labeled)
    if a.existing:
        zs = pd.read_parquet(a.existing)
        uids = list(dict.fromkeys(zs.review_uid))
        sub = lab.set_index("review_uid").loc[uids].reset_index()
        probs, notes = to_native_probs(space, zs, uids)
        ev, dist = score(space, probs, sub, a.bootstrap)
        res = {"mode": "existing", "file": Path(a.existing).name, "method": sorted(set(zs.get("method", ["?"]))),
               "n": len(uids), "splits": sub["split"].value_counts().to_dict(), "head_notes": notes,
               "caveat": "50 val reviews only; option sets/wording predate v1.3 where flagged stale",
               "metrics": ev, "predicted": dist}
    else:
        if not a.jeb_dir:
            raise SystemExit("--run needs --jeb-dir")
        sub = lab[lab["split"] == a.split].reset_index(drop=True)
        if a.limit:
            sub = sub.head(a.limit)
        long = run_jeb(sub["text"].tolist(), schema, a.jeb_dir, a.device, a.max_len, a.batch_size)
        long["review_uid"] = sub["review_uid"].to_numpy()[long.text_idx.to_numpy()]
        uids = sub["review_uid"].tolist()
        probs, notes = to_native_probs(space, long, uids)
        ev, dist = score(space, probs, sub, a.bootstrap)
        res = {"mode": "run", "schema_version": schema["schema_version"], "split": a.split, "n": len(sub),
               "method": "jeb_zeroshot_orderavg (question_ar + jeb_option_ar, v1.3)", "head_notes": notes,
               "caveat": "jeb probabilities are rank scores (A4): ECE/NLL not meaningful", "metrics": ev,
               "predicted": dist}
        if a.pred_out:
            long["split"] = a.split
            long["is_pred"] = long.prob == long.groupby(["text_idx", "head"]).prob.transform("max")
            long["method"] = "jeb_zeroshot_orderavg_v13"
            Path(a.pred_out).parent.mkdir(parents=True, exist_ok=True)
            long[["review_uid", "split", "head", "option_id", "prob", "is_pred", "method"]].to_parquet(a.pred_out,
                                                                                                      index=False)
    res["seconds"] = time.time() - t0
    C.jdump(C.clean_nan(res), a.out)
    hl = res["metrics"]["headline"]
    print(f"zero-shot ({res['mode']}) n={res['n']} headline macro-F1 {hl:.4f} | " +
          " ".join(f"{h[:2]} {res['metrics']['heads'][h]['macro_f1']:.3f}" for h in space.headline_heads) +
          f" | stale heads: {[h for h, v in res['head_notes'].items() if v['stale']]}", flush=True)


if __name__ == "__main__":
    main()
