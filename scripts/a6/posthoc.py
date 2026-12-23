"""A6 post-hoc (LOCAL, no model, no text): fine-tuned vs zero-shot jeb on test_silver, paired bootstrap.

  .venv\\Scripts\\python.exe -I -X utf8 scripts\\a6\\posthoc.py --run-dir models\\a6\\<timestamp>

Reads <run>/out/metrics/selection.json, the final run's preds.npz (test logits + labels) and
<run>/out/predictions/zeroshot_jeb_test_silver_v13.parquet (per-row zero-shot option probabilities).
Writes <run>/out/metrics/posthoc_finetuned_vs_zeroshot.json: per-head and headline macro-F1 for both, and the
paired-bootstrap difference (same 2,000 resamples of the 250 test_silver rows), on all rows and on non-ambiguous rows.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402
from aggregate import headline_from_idx, space_for  # noqa: E402
from zeroshot import to_native_probs  # noqa: E402

ROOT = HERE.parents[1]


def head_macro(space, y, pred, ii, h):
    k = len(space.eval_classes[h])
    ye, pe = space.native_to_eval[h][y[h][ii]], space.native_to_eval[h][pred[h][ii]]
    _, _, f1, _, _ = C.prf(C.confusion(ye, pe, k))
    return C.nanmean(f1[space.macro_eval_idx[h]])


def compare(space, y, pf, pz, rows, B, seed):
    rng = np.random.default_rng(seed)
    idx = rng.choice(rows, size=(B, len(rows)), replace=True)
    out = {"n": int(len(rows)), "B": B, "heads": {}}
    for h in space.headline_heads:
        d = np.array([head_macro(space, y, pf, ii, h) - head_macro(space, y, pz, ii, h) for ii in idx])
        out["heads"][h] = {"finetuned": head_macro(space, y, pf, rows, h), "zeroshot": head_macro(space, y, pz, rows, h),
                           "diff_ci95": C._ci(d[~np.isnan(d)])}
        out["heads"][h]["diff"] = out["heads"][h]["finetuned"] - out["heads"][h]["zeroshot"]
    d = np.array([headline_from_idx(space, y, pf, ii) - headline_from_idx(space, y, pz, ii) for ii in idx])
    out["headline"] = {"finetuned": headline_from_idx(space, y, pf, rows),
                       "zeroshot": headline_from_idx(space, y, pz, rows), "diff_ci95": C._ci(d),
                       "p_diff_gt_0": float((d > 0).mean())}
    out["headline"]["diff"] = out["headline"]["finetuned"] - out["headline"]["zeroshot"]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--bootstrap", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=31)
    a = ap.parse_args(argv)
    run = Path(a.run_dir)
    sel = json.loads((run / "out/metrics/selection.json").read_text(encoding="utf-8"))
    fr = json.loads((run / "runs" / sel["final_run"] / "metrics.json").read_text(encoding="utf-8"))
    schema = json.loads((ROOT / "data/processed/labeling/label_schema.json").read_text(encoding="utf-8"))
    space = space_for(schema, fr)  # the same label space and eval view as aggregate.py
    z = np.load(run / "runs" / sel["final_run"] / "preds.npz")
    uids = z["uid_test"].astype(str)
    y = {h: z[f"y_test__{h}"] for h in C.HEADS}
    pf = {h: z[f"logit_test__{h}"].argmax(1) for h in C.HEADS}  # temperature does not change the argmax
    amb = z["amb_test"].astype(bool)
    long = pd.read_parquet(run / "out/predictions/zeroshot_jeb_test_silver_v13.parquet")
    missing = sorted(set(uids) - set(long.review_uid.astype(str)))
    if missing:
        raise SystemExit(f"zero-shot file lacks {len(missing)} test rows")
    probs, notes = to_native_probs(space, long.assign(review_uid=long.review_uid.astype(str)), list(uids))
    pz = {h: probs[h].argmax(1) for h in C.HEADS}
    res = {"final_run": sel["final_run"], "zeroshot_file": "out/predictions/zeroshot_jeb_test_silver_v13.parquet",
           "zeroshot_option_notes": notes,
           "all_rows": compare(space, y, pf, pz, np.arange(len(uids)), a.bootstrap, a.seed),
           "non_ambiguous": compare(space, y, pf, pz, np.flatnonzero(~amb), a.bootstrap, a.seed),
           "zeroshot_predicted_share": {h: pd.Series(np.asarray(space.native[h])[pz[h]]).value_counts(normalize=True)
                                        .round(4).to_dict() for h in C.HEADS},
           "note": "paired bootstrap over test_silver rows (same resamples for both models); eval view as in summary"}
    # The shipped fp16 artifact, as used for the corpus file: its calibrated probabilities on the test_silver rows.
    cp = pd.read_parquet(run / "out/predictions/a6_corpus_predictions.parquet")
    cp["review_uid"] = cp["review_uid"].astype(str)
    cp = cp.set_index("review_uid")
    if not cp.index.is_unique:
        raise SystemExit("corpus predictions hold duplicate review_uid")
    cp = cp.loc[list(uids)]
    pa = {h: cp[[f"{h}__{c}" for c in space.native[h]]].to_numpy(np.float64) for h in C.HEADS}
    ev_a = C.evaluate(space, pa, y, n_boot=a.bootstrap, seed=a.seed)
    flips = {h: int((pa[h].argmax(1) != pf[h]).sum()) for h in C.HEADS}
    res["shipped_fp16_artifact_on_test_silver"] = {
        "headline": ev_a["headline"], "headline_ci": ev_a.get("headline_ci"),
        "heads": {h: {"macro_f1": ev_a["heads"][h]["macro_f1"], "ece": ev_a["heads"][h]["ece"]} for h in C.HEADS},
        "argmax_rows_differing_from_evaluated_fp32_model": flips,
        "note": "corpus file = fp16 weights on GPU (bf16 autocast); test metrics in summary = fp32 in-process model"}
    out = run / "out/metrics/posthoc_finetuned_vs_zeroshot.json"
    C.jdump(C.clean_nan(res), out)
    h = res["all_rows"]["headline"]
    print(f"fine-tuned {h['finetuned']:.3f} vs zero-shot {h['zeroshot']:.3f}: diff {h['diff']:.3f} "
          f"CI {h['diff_ci95']} -> {out}", flush=True)


if __name__ == "__main__":
    main()
