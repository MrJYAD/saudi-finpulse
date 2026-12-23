"""A6, orchestrator decision D4 (LOCAL, CPU only, inference only).

Scores test_human (300) and its 8 near-duplicate eval_dup_excluded siblings with the downloaded A6 model. These
predictions are stored separately and are NEVER used for training, model selection or calibration; test_human was
never uploaded to the pod.

  .venv\\Scripts\\python.exe -I -X utf8 scripts\\a6\\score_test_human.py --run-dir models\\a6\\<timestamp>

Writes <run-dir>\\test_human_local\\a6_test_human_predictions.parquet and a .json sidecar. Review text is read
from reviews.parquet in memory only and is never written. Also re-scores 64 test_silver rows on CPU and compares them
with the pod's corpus predictions from the same model file (cross-device consistency check).
"""
import os

os.environ["CUDA_VISIBLE_DEVICES"] = "-1"  # hide this PC's GPU before torch is imported anywhere

import argparse  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402
from predict import predict_frame, sidecar  # noqa: E402

ROOT = HERE.parents[1]
LAB = ROOT / "data/processed/labeling"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--check-rows", type=int, default=64)
    a = ap.parse_args(argv)
    import torch
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    t0 = time.time()
    run = Path(a.run_dir)
    mdir = run / "out/model"
    cfg_disk = __import__("json").loads((mdir / "a6_config.json").read_text(encoding="utf-8"))
    if C.sha256_file(mdir / "model.safetensors") != cfg_disk["weights_sha256"]:
        raise SystemExit("model weights do not match a6_config.json")
    dev = C.pick_device("cpu")
    model, tok, cfg = C.load_model(mdir, dev)
    t_load = time.time() - t0

    sp = pd.read_parquet(LAB / "splits.parquet", columns=["review_uid", "split", "dup_group", "app_key", "rating"])
    th = sp[sp.split == "test_human"].assign(split="test_human")
    sib = sp[(sp.split == "eval_dup_excluded") & sp.dup_group.isin(set(th.dup_group))].assign(
        split="test_human_dup_sibling")
    df = pd.concat([th, sib], ignore_index=True).drop(columns="dup_group")
    rv = pd.read_parquet(ROOT / "data/processed/reviews/reviews.parquet", columns=["review_uid", "text"])
    df = df.merge(rv, on="review_uid", how="left", validate="1:1")
    if df.text.isna().any():
        raise SystemExit("missing text for some test_human rows")

    res, stats = predict_frame(model, tok, cfg, df, dev, batch_size=64)
    corpus_p = run / "out/predictions/a6_corpus_predictions.parquet"
    corpus = pd.read_parquet(corpus_p, columns=["review_uid", "split", *C.HEADS]) if corpus_p.exists() else None
    overlap = int(len(set(res.review_uid) & set(corpus.review_uid))) if corpus is not None else None

    check = None
    if corpus is not None and a.check_rows:
        ts = corpus[corpus.split == "test_silver"].sort_values("review_uid").head(a.check_rows)
        sub = ts[["review_uid"]].merge(sp, on="review_uid").merge(rv, on="review_uid")
        loc, _ = predict_frame(model, tok, cfg, sub, dev, batch_size=64)
        loc = loc.set_index("review_uid").loc[ts.review_uid]
        pod = ts.set_index("review_uid")
        check = {"rows": int(len(ts)),
                 "argmax_agreement_cpu_vs_pod": {h: float((loc[h].to_numpy() == pod[h].to_numpy()).mean())
                                                 for h in C.HEADS},
                 "note": "same fp16 model file; local CPU fp32 vs pod GPU bf16 autocast"}

    out_dir = run / "test_human_local"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "a6_test_human_predictions.parquet"
    res.to_parquet(out, index=False, compression="zstd")
    side = sidecar(mdir, cfg, dev, stats, len(df), t_load, t0)
    side.update(output_sha256=C.sha256_file(out), split_counts=res.split.value_counts().to_dict(),
                overlap_with_pod_corpus_predictions=overlap, consistency_check=check,
                usage="D4: local CPU inference only; NEVER used for training, model selection or calibration. "
                      "test_human was never uploaded.")
    C.jdump(C.clean_nan(side), str(out) + ".json")
    print(f"test_human scored on CPU: {side['split_counts']} -> {out} ({side['timing_s']['total']:.1f}s); "
          f"overlap with pod corpus predictions: {overlap}; CPU-vs-pod agreement: "
          + (", ".join(f"{h[:5]} {v:.3f}" for h, v in check["argmax_agreement_cpu_vs_pod"].items()) if check else "n/a"),
          flush=True)


if __name__ == "__main__":
    main()
