"""A6 smoke-test checks (LOCAL, CPU). Called by scripts/a6/smoke_test.sh.

  unit             metric code vs sklearn, ECE vs a naive loop, Wilson interval, temperature recovery, label
                   spaces (merges, thin classes, headline heads), the MARBERTv2-style loading call
                   (BertModel.from_pretrained on a BertForMaskedLM-layout pytorch_model.bin, tiny random config)
  outputs --root R checks everything run_pod.sh wrote in smoke mode, and that no review text leaked into
                   metrics/logs/summary files
Prints PASS/FAIL lines only; never review text.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402

ROOT = HERE.parents[1]
FAILS = []


def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}  {name}{('  ' + detail) if detail else ''}", flush=True)
    if not cond:
        FAILS.append(name)


def unit():
    from sklearn.metrics import f1_score, precision_recall_fscore_support
    rng = np.random.default_rng(0)
    ok = True
    for trial in range(200):
        k = int(rng.integers(2, 9))
        n = int(rng.integers(1, 60))
        y = rng.integers(0, k, n)
        p = rng.integers(0, k, n)
        if trial % 3 == 0:
            y[y == 0] = 1 % k  # make class 0 absent from truth
        prec, rec, f1, sup, _ = C.prf(C.confusion(y, p, k))
        sp, sr, sf, ss = precision_recall_fscore_support(y, p, labels=list(range(k)), zero_division=np.nan)
        labs = list(rng.choice(k, size=int(rng.integers(2, k + 1)), replace=False))
        mine = C.nanmean(f1[labs])
        theirs = f1_score(y, p, labels=labs, average="macro", zero_division=np.nan)
        ok &= np.allclose(prec, sp, equal_nan=True) and np.allclose(rec, sr, equal_nan=True) \
            and np.allclose(f1, sf, equal_nan=True) and np.array_equal(sup, ss) \
            and (np.isclose(mine, theirs) or (np.isnan(mine) and np.isnan(theirs)))
    check("prf/macro-F1 == sklearn (zero_division=nan), 200 random cases", ok)

    P = rng.dirichlet(np.ones(5), 300)
    y = rng.integers(0, 5, 300)
    conf, acc = P.max(1), (P.argmax(1) == y)
    naive = 0.0
    for b in range(15):
        m = (np.minimum((conf * 15).astype(int), 14) == b)
        if m.any():
            naive += m.mean() * abs(acc[m].mean() - conf[m].mean())
    check("ECE == naive loop", np.isclose(C.ece_score(P, y), naive))
    lo, hi = C.wilson(5, 10)
    check("Wilson(5/10) = [0.2366, 0.7634]", abs(lo - 0.2366) < 1e-3 and abs(hi - 0.7634) < 1e-3)

    z = rng.normal(size=(4000, 4)) * 2.0
    yy = np.array([rng.choice(4, p=C.softmax(z[i:i + 1])[0]) for i in range(len(z))])
    T = C.fit_temperature(z * 3.0, yy)
    check("temperature recovers T=3 on synthetic logits", abs(T - 3.0) < 0.25, f"T={T:.3f}")
    import os
    import inspect
    check("transformers hub kernels off (USE_HUB_KERNELS=NO; from_pretrained use_kernels=False)",
          os.environ.get("USE_HUB_KERNELS") == "NO" and "use_kernels=False" in inspect.getsource(C.build_encoder))

    schema = json.loads((ROOT / "data/processed/labeling/label_schema.json").read_text(encoding="utf-8"))
    sp_ = C.LabelSpace(schema)
    check("unmet native classes = 6 (sme merged for training)",
          sp_.native["unmet_need"] == ["instant_finance_bnpl", "cheaper_fx_international_transfer",
                                       "cards_cashback_rewards", "limits_bills_autopay_controls", "other_need", "none"])
    check("eval view churn = exit_intent/frustrated/satisfied",
          sp_.eval_classes["churn_intent"] == ["exit_intent", "frustrated_staying", "satisfied"])
    check("eval view competitor = any_comparison/none", sp_.eval_classes["competitor"] == ["any_comparison", "none"])
    check("sharia macro excludes sharia_compliance_concern",
          sp_.macro_classes["sharia_fee_transparency"] == ["hidden_or_unclear_fees", "none"])
    check("escalation not in headline (only `none` left)", "escalation" not in sp_.headline_heads
          and sp_.headline_heads == ["friction", "churn_intent", "competitor", "unmet_need", "sharia_fee_transparency"])
    check("friction macro = all 9 classes", len(sp_.macro_classes["friction"]) == 9)
    check("retired escalation class maps to none",
          sp_.to_native("escalation", "mentions_repeat_contact_or_tickets") == "none")

    import gc
    import torch
    from transformers import BertConfig, BertModel
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:  # Windows: the loaded .bin is mmapped
        cfg = BertConfig(vocab_size=120, hidden_size=32, num_hidden_layers=2, num_attention_heads=2,
                         intermediate_size=64, max_position_embeddings=64, architectures=["BertForMaskedLM"])
        src = BertModel(cfg, add_pooling_layer=True)
        sd = {f"bert.{k}": v.clone() for k, v in src.state_dict().items()}
        sd["cls.predictions.bias"] = torch.zeros(120)
        sd["cls.predictions.transform.dense.weight"] = torch.zeros(32, 32)
        cfg.save_pretrained(td)
        # Deliberate: UBC-NLP/MARBERTv2 is published only as a pickle pytorch_model.bin, so this writes a tiny
        # synthetic checkpoint of our own (temp dir, no external data) to exercise transformers' weights_only=True
        # restricted unpickler, i.e. the exact load path the pod will use.
        torch.save(sd, Path(td) / "pytorch_model.bin")  # nosemgrep
        m, info = BertModel.from_pretrained(td, add_pooling_layer=False, dtype=torch.float32, output_loading_info=True)
        missing = [k for k in info.get("missing_keys", []) if not k.endswith(("position_ids", "token_type_ids"))]
        same = torch.equal(m.state_dict()["encoder.layer.1.output.dense.weight"],
                           src.state_dict()["encoder.layer.1.output.dense.weight"])
        check("MARBERTv2-style .bin load (bert.* prefix, cls.* + pooler ignored, weights_only)",
              (not missing) and same and getattr(m, "pooler", None) is None,
              f"missing={missing[:2]} same={same}")
        del m, info, src, sd
        gc.collect()


def outputs(root):
    root = Path(root)
    status = (root / "out/STATUS").read_text().strip() if (root / "out/STATUS").exists() else "missing"
    check("run_pod.sh finished with EXIT:0 (no partial stage)", status == "EXIT:0", status)
    t = (root / "out/logs/timings.tsv").read_text() if (root / "out/logs/timings.tsv").exists() else ""
    check("all stages timed", all(s in t for s in ["preflight", "grid", "select", "cv", "package_model", "predict",
                                                    "zeroshot", "ablation", "final"]), t.replace("\n", " | ")[:300])
    sel = json.loads((root / "out/metrics/selection.json").read_text(encoding="utf-8"))
    check("selection.json: both encoders present", set(sel["encoders"]) == {"marbertv2", "jeb"},
          f"selected {sel['selected_encoder']} / {sel['final_run']}")
    check("paired test comparison computed", "paired_test_comparison" in sel)
    for r in ["marbertv2_s13", "jeb_s13"]:
        m = json.loads((root / f"runs/{r}/metrics.json").read_text(encoding="utf-8"))
        check(f"{r}: 1 step, test metrics + CIs + non-ambiguous + temperatures",
              m["steps"] == 1 and "headline_ci" in m["test"] and "test_non_ambiguous" in m and
              set(m["temperatures"]) == set(C.HEADS), f"val {m['val']['headline']} test {m['test']['headline']}")
        fb = m.get("temperature_fallback_T1")
        check(f"{r}: temperature fallback recorded, fallback heads use T=1",
              isinstance(fb, dict) and set(m.get("temperatures_fitted", {})) == set(C.HEADS)
              and all(m["temperatures"][h] == 1.0 for h in fb), f"fallback heads: {sorted(fb or {})}")
    cv = json.loads((root / "out/metrics/cv_thin.json").read_text(encoding="utf-8"))
    check("CV out-of-fold covers train+val pool exactly once", cv["n_oof"] == 48 and cv["folds"] == 2,
          f"n_oof={cv['n_oof']} folds={cv['folds']}")
    check("CV thin-class table has the 4 coordinator classes + hidden fees",
          sum(v["in_coordinator_thin_list"] for v in cv["thin_classes"].values()) == 4 and len(cv["thin_classes"]) == 5)
    mdir = root / "out/model"
    cfg = json.loads((mdir / "a6_config.json").read_text(encoding="utf-8"))
    check("model artifact: sha256 matches a6_config", C.sha256_file(mdir / "model.safetensors") == cfg["weights_sha256"])
    pr = pd.read_parquet(root / "out/predictions/a6_corpus_predictions.parquet")
    inp = pd.read_parquet(root / "data/infer.parquet", columns=["review_uid"])
    ok_prob = True
    for h, classes in cfg["heads"].items():
        P = pr[[f"{h}__{c}" for c in classes]].to_numpy()
        ok_prob &= np.allclose(P.sum(1), 1, atol=1e-4) and (np.asarray(classes)[P.argmax(1)] == pr[h].to_numpy()).all()
    check("corpus predictions: one row per input, probabilities sum to 1, label == argmax",
          len(pr) == len(inp) and list(pr.review_uid) == list(inp.review_uid) and ok_prob, f"rows {len(pr)}")
    zs = json.loads((root / "out/metrics/zeroshot_test_silver_v13.json").read_text(encoding="utf-8"))
    check("zero-shot (v1.3 options) ran and is not stale", zs["n"] == 4 and not any(
        v["stale"] for v in zs["head_notes"].values()), f"headline {zs['metrics']['headline']}")
    summ = json.loads((root / "out/metrics/summary.json").read_text(encoding="utf-8"))
    art = summ.get("artifact_check") or {}
    agree = art.get("argmax_agreement", {})
    check("artifact check: fp16 artifact reproduces in-process test argmax (>= 0.9 per head)",
          bool(agree) and min(agree.values()) >= 0.9, str({k[:5]: round(v, 3) for k, v in agree.items()}))
    abl = summ.get("ablation_text_only") or {}
    check("text-only ablation ran and was compared (paired bootstrap)", "test_diff_ci95" in abl and
          abl.get("text_only_run", "").endswith("_textonly"), str(abl.get("error", ""))[:120])
    check("ablation run is not selectable (outside runs/)", not any("textonly" in r for r in sel["encoders"][
        sel["selected_encoder"]]["runs"]))
    check("summary.md written", (root / "out/metrics/summary.md").exists())
    sha = (root / "out/SHA256SUMS").read_text().splitlines() if (root / "out/SHA256SUMS").exists() else []
    check("out/SHA256SUMS lists the outputs", len(sha) > 10, f"{len(sha)} files")
    texts = [t for t in pd.read_parquet(root / "data/labeled.parquet", columns=["text"]).text.tolist() +
             pd.read_parquet(root / "data/infer.parquet", columns=["text"]).text.tolist() if len(t) >= 15]
    leaks = []
    for f in list((root / "out").rglob("*")) + list((root / "runs").rglob("*.json")) + list((root / "cv").rglob("*.json")):
        if f.is_file() and f.suffix.lower() in {".json", ".md", ".log", ".tsv", ".txt", ".env", ""}:
            s = f.read_text(encoding="utf-8", errors="ignore")
            if any(t in s for t in texts):
                leaks.append(str(f.relative_to(root)))
    check("no review text in any metrics/log/summary file", not leaks, f"{len(leaks)} files" if leaks else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["unit", "outputs"])
    ap.add_argument("--root")
    a = ap.parse_args()
    unit() if a.what == "unit" else outputs(a.root)
    print(f"{'ALL PASS' if not FAILS else 'FAILED: ' + ', '.join(FAILS)}", flush=True)
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
