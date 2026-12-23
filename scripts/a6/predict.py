"""A6 batch inference (on the pod, or locally on CPU for small sets): calibrated per-head predictions.

  python -I -u -X utf8 scripts/a6/predict.py --model out/model --data data/infer.parquet \
         --out out/predictions/a6_corpus_predictions.parquet [--batch-size 256] [--limit N] [--device auto]

Input parquet columns: review_uid, text, app_key, rating (split passed through when present).
Output columns: review_uid, [split], and per head: <head> (predicted class id), <head>_conf (calibrated top
probability), <head>__<class> (calibrated probability, float32). The sidecar <out>.json holds the model id, row
count, predicted class shares and timings. Temperatures were fitted per head on val; they do not change the argmax.
Labels are native training classes (sme_merchant_tools is not modelled: it was merged into other_need).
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
import common as C  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--batch-size", type=int, default=256)
    ap.add_argument("--max-len", type=int, default=0, help="0 = the training max_len stored with the model")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--device", default="auto")
    a = ap.parse_args(argv)

    t0 = time.time()
    dev = C.pick_device(a.device)
    model, tok, cfg = C.load_model(a.model, dev)
    t_load = time.time() - t0
    df = pd.read_parquet(a.data)
    if a.limit:
        df = df.head(a.limit)
    res, stats = predict_frame(model, tok, cfg, df, dev, a.batch_size, a.max_len)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    res.to_parquet(out, index=False, compression="zstd")
    side = sidecar(a.model, cfg, dev, stats, len(df), t_load, t0)
    side["output_sha256"] = C.sha256_file(out)
    C.jdump(C.clean_nan(side), str(out) + ".json")
    print(f"predicted {len(df)} rows -> {out} | forward {stats['t_fwd']:.1f}s ({side['rows_per_s_forward']:.0f} rows/s)"
          f" | total {side['timing_s']['total']:.1f}s", flush=True)


def predict_frame(model, tok, cfg, df, dev, batch_size=256, max_len=0):
    """Shared by predict.py (pod, corpus) and score_test_human.py (local CPU): -> (result DataFrame, stats)."""
    import torch
    missing = [c for c in ("review_uid", "text", "app_key", "rating") if c not in df.columns]
    if missing:
        raise SystemExit(f"input lacks columns {missing}")
    max_len = max_len or int(cfg["max_len"])
    t1 = time.time()
    seqs = C.encode(tok, df["text"].tolist(), df["app_key"].tolist(), df["rating"].tolist(), max_len,
                    meta=bool(cfg["meta"]))
    t_tok = time.time() - t1
    t2 = time.time()
    logits = C.predict_logits(model, seqs, dev, tok.pad_token_id, batch_size)
    if dev.type == "cuda":
        torch.cuda.synchronize()
    t_fwd = time.time() - t2
    res = {"review_uid": df["review_uid"].to_numpy()}
    if "split" in df.columns:
        res["split"] = df["split"].to_numpy()
    shares = {}
    for h, classes in cfg["heads"].items():
        P = C.softmax(logits[h], cfg["temperatures"][h]).astype(np.float32)
        k = P.argmax(1)
        res[h] = np.asarray(classes, dtype=object)[k]
        res[f"{h}_conf"] = P.max(1)
        for j, c in enumerate(classes):
            res[f"{h}__{c}"] = P[:, j]
        vc = pd.Series(res[h]).value_counts(normalize=True)
        shares[h] = {c: round(float(vc.get(c, 0.0)), 5) for c in classes}
    return pd.DataFrame(res), {"max_len": max_len, "truncated_rows": int(sum(len(s) >= max_len for s in seqs)),
                               "t_tok": t_tok, "t_fwd": t_fwd, "predicted_share": shares}


def sidecar(model_dir, cfg, dev, stats, n, t_load, t0):
    import torch
    return {"a6_version": C.A6_VERSION, "model_dir": str(model_dir), "encoder": cfg["encoder"],
            "encoder_source": cfg["encoder_source"], "seed": cfg["seed"], "run": cfg.get("run"),
            "weights_sha256": cfg["weights_sha256"], "schema_version": cfg["schema_version"],
            "temperatures": cfg["temperatures"], "rows": int(n), "max_len": stats["max_len"],
            "truncated_rows": stats["truncated_rows"], "device": str(dev),
            "gpu": torch.cuda.get_device_name(0) if dev.type == "cuda" else None,
            "timing_s": {"load": t_load, "tokenize": stats["t_tok"], "forward": stats["t_fwd"],
                         "total": time.time() - t0},
            "rows_per_s_forward": n / max(stats["t_fwd"], 1e-9), "predicted_share": stats["predicted_share"]}


if __name__ == "__main__":
    main()
