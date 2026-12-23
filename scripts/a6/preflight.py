"""A6 preflight (first step on the pod; also run by the CPU smoke test).

GPU info -> pinned downloads (optional) -> sha256 checks (jeb weights == Hub ETag, vocab identical) -> for each
encoder: load, tokenise sample rows, one forward pass. The last stdout line is `ENCODERS_OK=<list>` for run_pod.sh.

  python -I -u -X utf8 scripts/a6/preflight.py --labeled data/labeled.parquet --jeb-dir models/jeb \
         --out out/logs/preflight.json --download [--require-cuda] [--random-init-marbert]
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402

JEB_FILES = ["model.py", "model.safetensors", "config.json", "jeb_config.json", "encoder/*", "tokenizer/*"]
MARBERT_FILES = ["config.json", "pytorch_model.bin", "vocab.txt", "tokenizer_config.json", "special_tokens_map.json"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--labeled", required=True)
    ap.add_argument("--jeb-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--encoders", default="marbertv2 jeb")
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--require-cuda", action="store_true")
    ap.add_argument("--random-init-marbert", action="store_true", help="smoke test: MARBERTv2 config/tokenizer only")
    ap.add_argument("--device", default="auto")
    a = ap.parse_args(argv)
    import torch
    import transformers

    rep = {"a6_version": C.A6_VERSION, "torch": torch.__version__, "transformers": transformers.__version__,
           "cuda_available": C.cuda_ok(), "python": sys.version.split()[0]}
    if C.cuda_ok():
        p = torch.cuda.get_device_properties(0)
        rep.update(gpu=p.name, gpu_mem_gb=round(p.total_memory / 2 ** 30, 1), bf16=torch.cuda.is_bf16_supported(),
                   cuda=torch.version.cuda)
    if a.require_cuda and not C.cuda_ok():
        C.jdump(rep, a.out)
        print("ERROR: CUDA not available on the pod", flush=True)
        print("ENCODERS_OK=", flush=True)
        sys.exit(2)
    jeb_dir = Path(a.jeb_dir)
    t0 = time.time()
    if a.download:
        from huggingface_hub import snapshot_download
        snapshot_download(C.JEB_ID, revision=C.JEB_REV, local_dir=str(jeb_dir), allow_patterns=JEB_FILES)
        if "marbertv2" in a.encoders.split() and not a.random_init_marbert:
            snapshot_download(C.MARBERT_ID, revision=C.MARBERT_REV, allow_patterns=MARBERT_FILES)
    rep["download_s"] = round(time.time() - t0, 1)
    checks = {}
    if (jeb_dir / "model.safetensors").exists():
        checks["jeb_weights_sha256_ok"] = C.sha256_file(jeb_dir / "model.safetensors") == C.JEB_SHA256
    checks["jeb_vocab_sha256_ok"] = C.sha256_file(jeb_dir / "tokenizer/vocab.txt") == C.VOCAB_SHA256
    if "marbertv2" in a.encoders.split():
        from huggingface_hub import hf_hub_download
        vp = hf_hub_download(C.MARBERT_ID, "vocab.txt", revision=C.MARBERT_REV)
        checks["marbert_vocab_sha256_ok"] = C.sha256_file(vp) == C.VOCAB_SHA256
    rep["checks"] = checks

    df = pd.read_parquet(a.labeled).head(256)
    dev = C.pick_device(a.device)
    ok, ids_by_enc, rep["encoders"] = [], {}, {}
    for enc_name in a.encoders.split():
        r = {}
        try:
            t1 = time.time()
            tok, enc, src = C.build_encoder(enc_name, str(jeb_dir),
                                            random_init=(enc_name == "marbertv2" and a.random_init_marbert))
            r.update(source=src, params_m=round(sum(p.numel() for p in enc.parameters()) / 1e6, 1),
                     load_s=round(time.time() - t1, 1))
            seqs = C.encode(tok, df.text.tolist(), df.app_key.tolist(), df.rating.tolist(), 192, meta=True)
            ids_by_enc[enc_name] = [s.tolist() for s in seqs]
            enc = enc.to(dev).eval()
            x, att = C.collate(seqs[:8], tok.pad_token_id)
            with torch.no_grad():
                ctx, _ = C.amp(dev)
                with ctx:
                    hs = enc(input_ids=x.to(dev), attention_mask=att.to(dev)).last_hidden_state
            r.update(forward_shape=list(hs.shape), forward_finite=bool(torch.isfinite(hs.float()).all()),
                     mean_tokens=float(np.mean([len(s) for s in seqs])))
            if r["forward_finite"] and hs.shape[-1] == 768:
                ok.append(enc_name)
            del enc, hs
            if C.cuda_ok():
                torch.cuda.empty_cache()
        except Exception as e:  # report and continue with the other encoder
            r["error"] = f"{type(e).__name__}: {str(e)[:300]}"
        rep["encoders"][enc_name] = r
    if len(ids_by_enc) == 2:
        a_ids, b_ids = ids_by_enc.values()
        rep["tokenizers_identical_on_sample"] = a_ids == b_ids
    hard_fail = [k for k, v in checks.items() if v is False]
    if hard_fail:
        rep["hard_fail"] = hard_fail
        ok = []
    rep["encoders_ok"] = ok
    C.jdump(C.clean_nan(rep), a.out)
    print(f"preflight: gpu={rep.get('gpu')} checks={checks} encoders_ok={ok} "
          f"tokenizers_identical={rep.get('tokenizers_identical_on_sample')}", flush=True)
    print("ENCODERS_OK=" + " ".join(ok), flush=True)
    sys.exit(0 if ok else 3)


if __name__ == "__main__":
    main()
