"""A6 shared code: label spaces + evaluation views, tokenisation, model, metrics, save/load.

Imported by train.py, predict.py, aggregate.py, zeroshot.py and preflight.py, both on the RunPod pod and in the
local CPU smoke test. Nothing in this module prints review text.

Evaluation design (coordinator 2026-12-23, AUDIT-L section 8):
* evaluation-only merges (stored labels unchanged): unmet sme_merchant_tools -> other_need;
  competitor praises_or_moving + prefers_this -> any_comparison; churn active_quit + considering_switch -> exit_intent;
* thin classes (escalation SAMA, sharia_compliance_concern, considering_switch, prefers_this_over_competitor) are left
  out of the silver macro metrics and reported separately (stratified CV over train+val, with CIs);
* headline = mean over heads of eval-view macro-F1; escalation drops out because only `none` remains after removing
  its thin class.
Training-time merge: unmet sme_merchant_tools -> other_need (1 training example; A5d section 8, AUDIT-L D7).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import random
from pathlib import Path

import numpy as np

# transformers 5.x "hub kernels": from_pretrained() defaults to use_kernels=True, and model.train()/.eval() on CUDA
# then swaps GELU for compiled code fetched from the Hub repo kernels-community/activation. That fails under
# HF_HUB_OFFLINE=1 (A6 run 1: every MARBERTv2 grid run died in model.train()), it runs unpinned downloaded code, and
# it would give MARBERTv2 a different GELU than jeb (built with BertModel(config), never kernelized). Off everywhere.
os.environ.setdefault("USE_HUB_KERNELS", "NO")

A6_VERSION = "1.1"
HEADS = ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"]
SPLITS_LABELED = ("train_label_set", "val", "test_silver")

# Encoders, pinned (checked 2026-12-23: both public and ungated; vocab.txt identical, sha256 below).
MARBERT_ID = "UBC-NLP/MARBERTv2"
MARBERT_REV = "fe88db9db8ccdb0c4e1627495f405c44a5f89066"
JEB_ID = "IJyad/jeb"
JEB_REV = "dd3f2435ddc945d1cb6c8403501c54e3c3831149"
JEB_SHA256 = "73d284218244dafb09485dc1094b6befc294e0535383d769819802eb0ab687f0"  # == Hub ETag of model.safetensors
VOCAB_SHA256 = "4cbe17fdb035ba4afb5eb9889657b0f9895e2c6bd26574409cf9f8bdf75e2542"  # MARBERTv2 == jeb/tokenizer
ENCODER_PRIORITY = ["marbertv2", "jeb"]  # tie-break order for selection (MARBERTv2 is the primary)

TRAIN_MERGE = {"unmet_need": {"sme_merchant_tools": "other_need"}}
EVAL_MERGE = {
    "unmet_need": {"sme_merchant_tools": "other_need"},
    "competitor": {"praises_or_moving_to_competitor": "any_comparison",
                   "prefers_this_over_competitor": "any_comparison"},
    "churn_intent": {"active_quit": "exit_intent", "considering_switch": "exit_intent"},
}
THIN = [("escalation", "mentions_sama_or_formal_complaint"),
        ("sharia_fee_transparency", "sharia_compliance_concern"),
        ("churn_intent", "considering_switch"),
        ("competitor", "prefers_this_over_competitor")]
# Also in the CV table: inside the silver macro (not on the coordinator's list) but only 1 test_silver positive.
CV_EXTRA = [("sharia_fee_transparency", "hidden_or_unclear_fees")]

# Metadata prefix: the annotators saw app and stars, and the rubric depends on both (own-brand names are not
# competitors; stars decide content-free text). Official Arabic names come from data/processed/aliases/aliases.csv.
APP_AR = {
    "al_rajhi": "مصرف الراجحي", "snb": "البنك الأهلي السعودي", "riyad": "بنك الرياض", "alinma": "مصرف الإنماء",
    "sab": "البنك السعودي الأول ساب", "bsf": "البنك السعودي الفرنسي", "stc_bank": "اس تي سي بنك",
    "urpay": "يورباي", "d360": "بنك دي 360", "tabby": "تابي", "tamara": "تمارا", "barq": "برق", "tiqmo": "تيقمو",
    "anb": "البنك العربي الوطني", "albilad": "بنك البلاد", "aljazira": "بنك الجزيرة",
    "saib": "البنك السعودي للاستثمار", "vision_bank": "فيجن بنك",
}
META_TEMPLATE = "تطبيق {app} تقييم {rating} من 5"


def meta_text(app_key, rating):
    return META_TEMPLATE.format(app=APP_AR.get(str(app_key), str(app_key)), rating=int(rating))


def sha256_file(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def jdump(obj, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=_json_default), encoding="utf-8")


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.bool_,)):
        return bool(o)
    raise TypeError(type(o))


def clean_nan(o):
    """Recursively replace NaN/inf floats by None so json.dumps writes valid JSON."""
    if isinstance(o, dict):
        return {k: clean_nan(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean_nan(v) for v in o]
    if isinstance(o, (float, np.floating)):
        return None if not math.isfinite(float(o)) else float(o)
    if isinstance(o, np.integer):
        return int(o)
    return o


# ----------------------------------------------------------------------------------------------- label spaces
class LabelSpace:
    """native = training classes per head (schema order minus train-merged classes); eval = evaluation view."""

    def __init__(self, schema, train_merge=None, eval_merge=None, thin=None):
        train_merge = TRAIN_MERGE if train_merge is None else train_merge
        eval_merge = EVAL_MERGE if eval_merge is None else eval_merge
        thin = THIN if thin is None else thin
        self.schema_version = schema["schema_version"]
        self.schema_classes = {h["id"]: [c["id"] for c in h["classes"]] for h in schema["heads"]}
        if list(self.schema_classes) != HEADS:
            raise ValueError(f"schema heads {list(self.schema_classes)} != {HEADS}")
        self.retired = schema.get("retired_classes", {})
        self.train_merge = {h: dict(m) for h, m in train_merge.items()}
        self.eval_merge = {h: dict(m) for h, m in eval_merge.items()}
        self.thin = [tuple(t) for t in thin]
        self.native = {h: [c for c in cl if c not in self.train_merge.get(h, {})]
                       for h, cl in self.schema_classes.items()}
        self.native_idx = {h: {c: i for i, c in enumerate(cl)} for h, cl in self.native.items()}
        self.eval_classes = {}
        for h in HEADS:
            seen = []
            for c in self.schema_classes[h]:
                e = self.eval_merge.get(h, {}).get(c, c)
                if e not in seen:
                    seen.append(e)
            self.eval_classes[h] = seen
        self.native_to_eval = {h: np.array([self.eval_classes[h].index(self.eval_merge.get(h, {}).get(c, c))
                                            for c in self.native[h]], dtype=np.int64) for h in HEADS}
        thin_set = set(self.thin)
        self.macro_classes = {h: [c for c in self.eval_classes[h] if (h, c) not in thin_set] for h in HEADS}
        self.macro_eval_idx = {h: np.array([self.eval_classes[h].index(c) for c in self.macro_classes[h]],
                                           dtype=np.int64) for h in HEADS}
        self.headline_heads = [h for h in HEADS if len(self.macro_classes[h]) >= 2]

    def to_native(self, head, label):
        lab = self.retired.get(head, {}).get(label, label)
        lab = self.train_merge.get(head, {}).get(lab, lab)
        if lab not in self.native_idx[head]:
            raise ValueError(f"{head}: label {label!r} is not a class of schema {self.schema_version}")
        return lab

    def encode_labels(self, df):
        """{head: int64 array of native class indices} from a DataFrame holding stored labels."""
        return {h: np.array([self.native_idx[h][self.to_native(h, v)] for v in df[h]], dtype=np.int64)
                for h in HEADS}

    def native_label_of(self, head, eval_class):
        return [c for c in self.native[head] if self.eval_merge.get(head, {}).get(c, c) == eval_class]

    def describe(self):
        return {"schema_version": self.schema_version, "native": self.native, "eval_classes": self.eval_classes,
                "macro_classes": self.macro_classes, "headline_heads": self.headline_heads,
                "train_merge": self.train_merge, "eval_merge": self.eval_merge, "thin": [list(t) for t in self.thin]}


# ----------------------------------------------------------------------------------------------- metrics
def softmax(z, T=1.0):
    z = np.asarray(z, dtype=np.float64) / float(T)
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def confusion(y, p, k):
    return np.bincount(np.asarray(y) * k + np.asarray(p), minlength=k * k).reshape(k, k)


def prf(conf):
    """Per-class precision/recall/F1 with sklearn zero_division=nan semantics; F1 = 2TP/(2TP+FP+FN)."""
    tp = np.diag(conf).astype(np.float64)
    true_n = conf.sum(1).astype(np.float64)
    pred_n = conf.sum(0).astype(np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        prec = np.where(pred_n > 0, tp / np.maximum(pred_n, 1), np.nan)
        rec = np.where(true_n > 0, tp / np.maximum(true_n, 1), np.nan)
        f1 = np.where(true_n + pred_n > 0, 2 * tp / np.maximum(true_n + pred_n, 1), np.nan)
    return prec, rec, f1, true_n, pred_n


def nanmean(x):
    x = np.asarray(x, dtype=np.float64)
    return float(np.nanmean(x)) if np.isfinite(x).any() else float("nan")


def ece_score(probs, y, n_bins=15):
    """Top-label expected calibration error, equal-width bins."""
    probs = np.asarray(probs)
    conf = probs.max(1)
    acc = (probs.argmax(1) == np.asarray(y)).astype(np.float64)
    b = np.minimum((conf * n_bins).astype(np.int64), n_bins - 1)
    s_acc = np.bincount(b, weights=acc, minlength=n_bins)
    s_conf = np.bincount(b, weights=conf, minlength=n_bins)
    return float(np.abs(s_acc - s_conf).sum() / max(len(y), 1))


def nll_score(probs, y):
    p = np.clip(np.asarray(probs)[np.arange(len(y)), np.asarray(y)], 1e-12, 1.0)
    return float(-np.log(p).mean())


def fit_temperature(logits, y, lo=0.05, hi=20.0):
    """Scalar temperature minimising NLL (bounded 1-D search on log T)."""
    from scipy.optimize import minimize_scalar
    z = np.asarray(logits, dtype=np.float64)
    y = np.asarray(y)
    if len(y) == 0:
        return 1.0

    def nll(logT):
        s = z / math.exp(logT)
        s = s - s.max(1, keepdims=True)
        lse = np.log(np.exp(s).sum(1))
        return float(-(s[np.arange(len(y)), y] - lse).mean())

    r = minimize_scalar(nll, bounds=(math.log(lo), math.log(hi)), method="bounded", options={"xatol": 1e-4})
    return float(math.exp(r.x))


def wilson(k, n, z=1.959963984540054):
    if n <= 0:
        return [None, None]
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [max(0.0, centre - half), min(1.0, centre + half)]


def _ci(samples):
    s = np.asarray(samples, dtype=np.float64)
    s = s[np.isfinite(s)]
    if len(s) == 0:
        return [None, None]
    return [float(np.percentile(s, 2.5)), float(np.percentile(s, 97.5))]


def evaluate(space, probs, y, n_boot=0, seed=0, n_bins=15):
    """probs: {head: N x K_native}; y: {head: native idx}. Eval-view F1 (merges, thin excluded from macro),
    native-space accuracy/ECE/NLL. Optional paired bootstrap over rows (same resamples for every head)."""
    n = len(next(iter(y.values())))
    out = {"n": int(n), "heads": {}}
    per = {}
    for h in HEADS:
        P = np.asarray(probs[h])
        yt = np.asarray(y[h])
        pred = P.argmax(1)
        ye, pe = space.native_to_eval[h][yt], space.native_to_eval[h][pred]
        k = len(space.eval_classes[h])
        prec, rec, f1, sup, npred = prf(confusion(ye, pe, k))
        macro = nanmean(f1[space.macro_eval_idx[h]]) if len(space.macro_eval_idx[h]) >= 2 else float("nan")
        out["heads"][h] = {
            "macro_f1": macro,
            "macro_classes": space.macro_classes[h],
            "acc_eval": float((ye == pe).mean()) if n else float("nan"),
            "acc_native": float((yt == pred).mean()) if n else float("nan"),
            "ece": ece_score(P, yt, n_bins) if n else float("nan"),
            "nll": nll_score(P, yt) if n else float("nan"),
            "per_class": {c: {"precision": prec[i], "recall": rec[i], "f1": f1[i], "support": int(sup[i]),
                              "n_pred": int(npred[i]), "in_macro": c in space.macro_classes[h],
                              "thin": (h, c) in set(space.thin)}
                          for i, c in enumerate(space.eval_classes[h])},
        }
        per[h] = (ye, pe, k, P.max(1), (yt == pred).astype(np.float64))
    out["headline"] = nanmean([out["heads"][h]["macro_f1"] for h in space.headline_heads])
    out["headline_heads"] = space.headline_heads
    if n_boot and n:
        rng = np.random.default_rng(seed)
        idx = rng.integers(0, n, size=(n_boot, n))
        bs_head = {h: np.full(n_boot, np.nan) for h in HEADS}
        bs_cls = {h: np.full((n_boot, per[h][2]), np.nan) for h in HEADS}
        bs_ece = {h: np.full(n_boot, np.nan) for h in HEADS}
        for b in range(n_boot):
            ii = idx[b]
            for h in HEADS:
                ye, pe, k, conf, acc = per[h]
                _, _, f1, _, _ = prf(confusion(ye[ii], pe[ii], k))
                bs_cls[h][b] = f1
                if len(space.macro_eval_idx[h]) >= 2:
                    bs_head[h][b] = nanmean(f1[space.macro_eval_idx[h]])
                bins = np.minimum((conf[ii] * n_bins).astype(np.int64), n_bins - 1)
                bs_ece[h][b] = np.abs(np.bincount(bins, weights=acc[ii], minlength=n_bins)
                                      - np.bincount(bins, weights=conf[ii], minlength=n_bins)).sum() / n
        hl = np.nanmean(np.vstack([bs_head[h] for h in space.headline_heads]), axis=0) \
            if space.headline_heads else np.full(n_boot, np.nan)
        out["headline_ci"] = _ci(hl)
        for h in HEADS:
            out["heads"][h]["macro_f1_ci"] = _ci(bs_head[h])
            out["heads"][h]["ece_ci"] = _ci(bs_ece[h])
            for i, c in enumerate(space.eval_classes[h]):
                out["heads"][h]["per_class"][c]["f1_ci"] = _ci(bs_cls[h][:, i])
        out["n_boot"] = int(n_boot)
    return out


def binary_report(y_true, y_pred, n_boot=2000, seed=0):
    """One-vs-rest P/R/F1 with Wilson CIs (P, R) and a bootstrap CI for F1."""
    t = np.asarray(y_true, bool)
    p = np.asarray(y_pred, bool)
    tp, fp, fn = int((t & p).sum()), int((~t & p).sum()), int((t & ~p).sum())
    P = tp / (tp + fp) if tp + fp else float("nan")
    R = tp / (tp + fn) if tp + fn else float("nan")
    F = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else float("nan")
    rep = {"n": int(len(t)), "support": int(t.sum()), "n_pred": int(p.sum()), "tp": tp, "fp": fp, "fn": fn,
           "precision": P, "recall": R, "f1": F, "precision_ci": wilson(tp, tp + fp), "recall_ci": wilson(tp, tp + fn)}
    if n_boot and len(t):
        rng = np.random.default_rng(seed)
        idx = rng.integers(0, len(t), size=(n_boot, len(t)))
        tt, pp = t[idx], p[idx]
        tpb = (tt & pp).sum(1)
        den = 2 * tpb + (~tt & pp).sum(1) + (tt & ~pp).sum(1)
        with np.errstate(divide="ignore", invalid="ignore"):
            fb = np.where(den > 0, 2 * tpb / np.maximum(den, 1), np.nan)
        rep["f1_ci"] = _ci(fb)
    return rep


# ----------------------------------------------------------------------------------------------- CV folds
def cv_strata(df, space):
    """Priority stratification key: first thin/extra class the row has (THIN order, then CV_EXTRA), else 'other'."""
    key = np.array(["other"] * len(df), dtype=object)
    for h, c in reversed(space.thin + [t for t in CV_EXTRA if t not in space.thin]):
        nat = np.array([space.to_native(h, v) for v in df[h]], dtype=object)
        key[nat == c] = f"{h}:{c}"
    return key


def cv_assign(df_pool, space, k, seed):
    from sklearn.model_selection import KFold, StratifiedKFold
    key = cv_strata(df_pool, space)
    vals, counts = np.unique(key, return_counts=True)
    for v, c in zip(vals, counts):
        if c < k:
            key[key == v] = "other"
    fold = np.full(len(key), -1, dtype=np.int64)
    _, counts = np.unique(key, return_counts=True)
    if counts.min() >= k:
        splitter = StratifiedKFold(n_splits=k, shuffle=True, random_state=seed).split(np.zeros(len(key)), key)
    else:
        splitter = KFold(n_splits=k, shuffle=True, random_state=seed).split(np.zeros(len(key)))
    for i, (_, te) in enumerate(splitter):
        fold[te] = i
    assert (fold >= 0).all()
    return fold


# ----------------------------------------------------------------------------------------------- torch parts
def _torch():
    import torch
    return torch


def set_seed(seed):
    torch = _torch()
    random.seed(seed)
    np.random.seed(seed % (2 ** 32))
    torch.manual_seed(seed)
    if cuda_ok():
        torch.cuda.manual_seed_all(seed)


def cuda_ok():
    torch = _torch()
    return bool(torch.cuda.is_available() and torch.cuda.device_count() > 0)


def pick_device(name="auto"):
    torch = _torch()
    if name == "auto":
        name = "cuda" if cuda_ok() else "cpu"
    return torch.device(name)


def amp(device):
    """(autocast context, dtype or None). bf16 where supported, else fp16; fp32 on CPU."""
    torch = _torch()
    if device.type == "cuda":
        dt = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        return torch.autocast("cuda", dtype=dt), dt
    return contextlib.nullcontext(), None


def build_encoder(kind, jeb_dir=None, random_init=False):
    """Returns (tokenizer, BertModel without pooler, fp32, source string). random_init is for the CPU smoke test."""
    torch = _torch()
    from transformers import AutoTokenizer, BertConfig, BertModel
    if kind == "marbertv2":
        tok = AutoTokenizer.from_pretrained(MARBERT_ID, revision=MARBERT_REV)
        if random_init:
            enc = BertModel(BertConfig.from_pretrained(MARBERT_ID, revision=MARBERT_REV), add_pooling_layer=False)
            src = f"{MARBERT_ID}@{MARBERT_REV[:10]} (RANDOM INIT, smoke test only)"
        else:
            enc, info = BertModel.from_pretrained(MARBERT_ID, revision=MARBERT_REV, add_pooling_layer=False,
                                                  dtype=torch.float32, output_loading_info=True, use_kernels=False)
            if getattr(enc, "use_kernels", False):
                raise RuntimeError("MARBERTv2 was kernelized with Hub kernels; expected plain torch layers")
            missing = [m for m in info.get("missing_keys", []) if not m.endswith(("position_ids", "token_type_ids"))]
            if missing:
                raise RuntimeError(f"MARBERTv2: {len(missing)} encoder weights not in checkpoint, e.g. {missing[:3]}")
            src = f"{MARBERT_ID}@{MARBERT_REV[:10]}"
    elif kind == "jeb":
        if not jeb_dir:
            raise ValueError("--jeb-dir is required for encoder jeb")
        d = Path(jeb_dir)
        tok = AutoTokenizer.from_pretrained(str(d / "tokenizer"))
        enc = BertModel(BertConfig.from_pretrained(str(d / "encoder")), add_pooling_layer=False)
        if random_init:
            src = f"{JEB_ID} encoder (RANDOM INIT, smoke test only)"
        else:
            from safetensors.torch import load_file
            sd = load_file(str(d / "model.safetensors"))
            esd = {k[4:]: v for k, v in sd.items() if k.startswith("enc.") and not k.startswith("enc.pooler.")}
            res = enc.load_state_dict(esd, strict=False)
            missing = [m for m in res.missing_keys if not m.endswith(("position_ids", "token_type_ids"))]
            if missing or res.unexpected_keys:
                raise RuntimeError(f"jeb encoder load: missing={missing[:3]} unexpected={res.unexpected_keys[:3]}")
            src = f"{JEB_ID}@{JEB_REV[:10]} encoder ('enc.*' of ArabicDecisionModel; head/scorer dropped)"
    else:
        raise ValueError(kind)
    return tok, enc.float(), src


def encode(tok, texts, apps=None, ratings=None, max_len=192, meta=True):
    """Token ids per row: [CLS] meta [SEP] text [SEP] (single segment, token_type 0) or [CLS] text [SEP]."""
    texts = ["" if t is None else str(t) for t in texts]
    if meta:
        metas = [meta_text(a, r) for a, r in zip(apps, ratings)]
        enc = tok(metas, texts, truncation="only_second", max_length=max_len,
                  return_token_type_ids=False, return_attention_mask=False)
    else:
        enc = tok(texts, truncation=True, max_length=max_len, return_token_type_ids=False,
                  return_attention_mask=False)
    return [np.asarray(x, dtype=np.int64) for x in enc["input_ids"]]


def length_batches(lengths, batch_size, shuffle, rng=None, bucket_mult=50):
    """Length-grouped batches. shuffle: random chunks sorted by length, then batch order shuffled."""
    lengths = np.asarray(lengths)
    if not shuffle:
        order = np.argsort(lengths, kind="stable")
        return [order[i:i + batch_size] for i in range(0, len(order), batch_size)]
    perm = rng.permutation(len(lengths))
    chunk = batch_size * bucket_mult
    batches = []
    for s in range(0, len(perm), chunk):
        c = perm[s:s + chunk]
        c = c[np.argsort(lengths[c], kind="stable")]
        batches += [c[i:i + batch_size] for i in range(0, len(c), batch_size)]
    return [batches[i] for i in rng.permutation(len(batches))]


def collate(seqs, pad_id):
    torch = _torch()
    L = max(len(s) for s in seqs)
    ids = np.full((len(seqs), L), pad_id, dtype=np.int64)
    att = np.zeros((len(seqs), L), dtype=np.int64)
    for i, s in enumerate(seqs):
        ids[i, :len(s)] = s
        att[i, :len(s)] = 1
    return torch.from_numpy(ids), torch.from_numpy(att)


def make_model(encoder, head_classes, pool="mean", dropout=0.1):
    torch = _torch()
    nn = torch.nn

    class MultiHeadClassifier(nn.Module):
        """Shared encoder -> pooled vector -> dropout -> one linear softmax head per task."""

        def __init__(self):
            super().__init__()
            self.encoder = encoder
            self.pool = pool
            H = encoder.config.hidden_size
            self.dropout = nn.Dropout(dropout)
            self.heads = nn.ModuleDict({h: nn.Linear(H, len(c)) for h, c in head_classes.items()})
            for lin in self.heads.values():
                nn.init.normal_(lin.weight, std=0.02)
                nn.init.zeros_(lin.bias)

        def forward(self, input_ids, attention_mask):
            hs = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
            if self.pool == "cls":
                z = hs[:, 0]
            else:
                m = attention_mask.unsqueeze(-1).to(hs.dtype)
                z = (hs * m).sum(1) / m.sum(1).clamp_min(1.0)
            z = self.dropout(z)
            return {h: lin(z) for h, lin in self.heads.items()}

    return MultiHeadClassifier()


def predict_logits(model, seqs, device, pad_id, batch_size=128):
    """{head: N x K float32} for a list of token-id arrays (length-sorted batches, autocast on GPU)."""
    torch = _torch()
    model.eval()
    n = len(seqs)
    out = {h: np.zeros((n, lin.out_features), dtype=np.float32) for h, lin in model.heads.items()}
    lengths = np.array([len(s) for s in seqs])
    with torch.no_grad():
        for b in length_batches(lengths, batch_size, shuffle=False):
            x, a = collate([seqs[i] for i in b], pad_id)
            x, a = x.to(device, non_blocking=True), a.to(device, non_blocking=True)
            ctx, _ = amp(device)
            with ctx:
                lg = model(x, a)
            for h in out:
                out[h][b] = lg[h].float().cpu().numpy()
    return out


def save_model(model, tok, out_dir, cfg, dtype="float16"):
    torch = _torch()
    from safetensors.torch import save_file
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tdt = {"float16": torch.float16, "bfloat16": torch.bfloat16, "float32": torch.float32}[dtype]
    sd = {k: (v.detach().cpu().to(tdt) if v.is_floating_point() else v.detach().cpu()).contiguous()
          for k, v in model.state_dict().items()}
    save_file(sd, str(out / "model.safetensors"), metadata={"format": "pt", "a6_version": A6_VERSION})
    tok.save_pretrained(str(out / "tokenizer"))
    cfg = dict(cfg)
    cfg["weights_dtype"] = dtype
    cfg["weights_sha256"] = sha256_file(out / "model.safetensors")
    jdump(clean_nan(cfg), out / "a6_config.json")
    return cfg


def load_model(model_dir, device="cpu"):
    """-> (model fp32 on device, eval mode; tokenizer; a6_config dict)."""
    torch = _torch()
    from safetensors.torch import load_file
    from transformers import AutoTokenizer, BertConfig, BertModel
    d = Path(model_dir)
    cfg = json.loads((d / "a6_config.json").read_text(encoding="utf-8"))
    enc = BertModel(BertConfig.from_dict(cfg["encoder_config"]), add_pooling_layer=False)
    model = make_model(enc, cfg["heads"], pool=cfg["pool"], dropout=cfg["dropout"])
    sd = {k: (v.float() if v.is_floating_point() else v) for k, v in load_file(str(d / "model.safetensors")).items()}
    model.load_state_dict(sd, strict=True)
    tok = AutoTokenizer.from_pretrained(str(d / "tokenizer"))
    return model.to(torch.device(device) if isinstance(device, str) else device).eval(), tok, cfg
