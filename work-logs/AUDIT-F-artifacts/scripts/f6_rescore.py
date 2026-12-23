"""AUDIT-F step 6: re-score 500 random corpus rows (+100 rare-class rows) on CPU with the saved fp16 model.
Two paths: (a) an INDEPENDENT re-implementation of the inference from a6_config.json (transformers + safetensors only,
no A6 code), (b) A6's own predict_frame. Both compared with the pod's corpus predictions. GPU hidden. No text printed."""
import os
os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
os.environ["USE_HUB_KERNELS"] = "NO"
os.environ["HF_HUB_OFFLINE"] = "1"
import sys, json, time, hashlib
from pathlib import Path
import numpy as np
import pandas as pd
import torch

sys.stdout.reconfigure(encoding="utf-8")
assert not (torch.cuda.is_available() and torch.cuda.device_count() > 0), "GPU visible"
torch.set_num_threads(max(1, (os.cpu_count() or 2) - 1))
ROOT = Path(r".")
RUN = ROOT / "models/a6/20261223-071506"
MD = RUN / "out/model"
SCR = Path(__file__).parent
cfg = json.loads((MD / "a6_config.json").read_text(encoding="utf-8"))
assert hashlib.sha256((MD / "model.safetensors").read_bytes()).hexdigest() == cfg["weights_sha256"]

CP = pd.read_parquet(RUN / "out/predictions/a6_corpus_predictions.parquet")
rng = np.random.default_rng(20261223)
rand_idx = rng.choice(len(CP), size=500, replace=False)
rare = CP.index[(CP.escalation == "mentions_sama_or_formal_complaint") | (CP.churn_intent == "active_quit") |
                (CP.competitor == "praises_or_moving_to_competitor") | (CP.friction == "transfer_payment_card_fail")]
rare_idx = rng.choice(np.setdiff1d(rare, rand_idx), size=100, replace=False)
sel = CP.iloc[np.concatenate([rand_idx, rare_idx])].copy()
sel["sample"] = ["random"] * 500 + ["rare"] * 100
S = pd.read_parquet(ROOT / "data/processed/labeling/splits.parquet", columns=["review_uid", "app_key", "rating"])
R = pd.read_parquet(ROOT / "data/processed/reviews/reviews.parquet", columns=["review_uid", "text"])
X = sel[["review_uid"]].merge(S, on="review_uid").merge(R, on="review_uid")
X = X.set_index("review_uid").loc[sel.review_uid].reset_index()
print("rows", len(X), "| random", (sel["sample"] == "random").sum(), "rare", (sel["sample"] == "rare").sum())

# ------------------------------------------------------------- (a) independent implementation
from transformers import AutoTokenizer, BertConfig, BertModel
from safetensors.torch import load_file
tok = AutoTokenizer.from_pretrained(str(MD / "tokenizer"))
sd = load_file(str(MD / "model.safetensors"))
enc = BertModel(BertConfig.from_dict(cfg["encoder_config"]), add_pooling_layer=False)
esd = {k[len("encoder."):]: v.float() for k, v in sd.items() if k.startswith("encoder.")}
res = enc.load_state_dict(esd, strict=False)
miss = [m for m in res.missing_keys if not m.endswith(("position_ids", "token_type_ids"))]
assert not miss and not res.unexpected_keys, (miss[:3], res.unexpected_keys[:3])
enc.eval()
W = {h: (sd[f"heads.{h}.weight"].float(), sd[f"heads.{h}.bias"].float()) for h in cfg["heads"]}
meta = [cfg["meta_template"].format(app=cfg["app_ar"][a], rating=int(r)) for a, r in zip(X.app_key, X.rating)]
t0 = time.time()
probs_a = {h: [] for h in cfg["heads"]}
logits_a = {h: [] for h in cfg["heads"]}
with torch.no_grad():
    for s in range(0, len(X), 32):
        b = tok(meta[s:s + 32], X.text.tolist()[s:s + 32], truncation="only_second", max_length=cfg["max_len"],
                padding=True, return_tensors="pt", return_token_type_ids=False)
        hs = enc(input_ids=b["input_ids"], attention_mask=b["attention_mask"]).last_hidden_state
        m = b["attention_mask"].unsqueeze(-1).float()
        z = (hs * m).sum(1) / m.sum(1).clamp_min(1.0)
        for h, (w, bb) in W.items():
            lg = z @ w.T + bb
            logits_a[h].append(lg.numpy())
            probs_a[h].append(torch.softmax(lg.double() / cfg["temperatures"][h], -1).numpy())
print(f"independent CPU inference: {time.time() - t0:.1f}s")

# ------------------------------------------------------------- (b) A6's own code path
sys.path.insert(0, str(ROOT / "scripts/a6"))
import common as C  # noqa: E402
from predict import predict_frame  # noqa: E402
model, tok2, cfg2 = C.load_model(MD, "cpu")
t0 = time.time()
res_b, _ = predict_frame(model, tok2, cfg2, X, torch.device("cpu"), batch_size=64)
print(f"A6 predict_frame CPU: {time.time() - t0:.1f}s")

# ------------------------------------------------------------- compare with the pod corpus file
out = []
for sname in ["random", "rare"]:
    m = (sel["sample"] == sname).to_numpy()
    for h, cl in cfg["heads"].items():
        Pa = np.concatenate(probs_a[h])[m]
        Pp = sel.loc[:, [f"{h}__{c}" for c in cl]].to_numpy(np.float64)[m]
        Pb = res_b[[f"{h}__{c}" for c in cl]].to_numpy(np.float64)[m]
        out.append({"sample": sname, "head": h,
                    "argmax_agree_indep_vs_pod": float((Pa.argmax(1) == Pp.argmax(1)).mean()),
                    "argmax_agree_a6cpu_vs_pod": float((Pb.argmax(1) == Pp.argmax(1)).mean()),
                    "argmax_agree_indep_vs_a6cpu": float((Pa.argmax(1) == Pb.argmax(1)).mean()),
                    "max_abs_dp_indep_vs_pod": float(np.abs(Pa - Pp).max()),
                    "p99_abs_dp_indep_vs_pod": float(np.percentile(np.abs(Pa - Pp).max(1), 99)),
                    "max_abs_dp_indep_vs_a6cpu": float(np.abs(Pa - Pb).max()),
                    "n_flips": int((Pa.argmax(1) != Pp.argmax(1)).sum())})
T = pd.DataFrame(out)
print(T.round(5).to_string(index=False))
# flips: how close to a tie were they on the pod?
for h, cl in cfg["heads"].items():
    Pa = np.concatenate(probs_a[h])
    Pp = sel[[f"{h}__{c}" for c in cl]].to_numpy(np.float64)
    fl = np.flatnonzero(Pa.argmax(1) != Pp.argmax(1))
    for i in fl:
        top2 = np.sort(Pp[i])[-2:]
        print(f"flip {h} row {i} ({sel['sample'].iloc[i]}): pod top-2 margin {top2[1] - top2[0]:.4f}; "
              f"pod {cl[Pp[i].argmax()]} vs cpu {cl[Pa[i].argmax()]}")
T.to_csv(SCR / "f6_rescore.csv", index=False)
