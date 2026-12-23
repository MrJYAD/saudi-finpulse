"""A6 aggregation (runs on the pod after the grid; also in the CPU smoke test).

  python -I -u -X utf8 scripts/a6/aggregate.py select --root . --schema data/label_schema.json
      encoder chosen on the MEAN VAL headline over seeds (never on test); final run = its best-val seed;
      E* = median best epoch (used for the CV folds); paired bootstrap of the test headline difference between
      encoders (seed-averaged). Writes out/metrics/selection.json and out/metrics/selection.env.
  python ... aggregate.py cv --root . --schema data/label_schema.json
      out-of-fold predictions over train_label_set + val -> thin-class P/R/F1 with Wilson + bootstrap CIs,
      plus every class on the OOF set. Writes out/metrics/cv_thin.json.
  python ... aggregate.py final --root . --schema data/label_schema.json
      out/metrics/summary.json + summary.md (grid, selected model, thin classes, zero-shot, corpus predictions,
      artifact check: corpus predictions on test_silver rows vs the in-process test predictions).
"""
import argparse
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402

B_DEFAULT = 2000


def load_json(p):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def space_for(schema, run_meta=None):
    tm = None
    if run_meta and "label_space" in run_meta:
        tm = run_meta["label_space"]["train_merge"]
    return C.LabelSpace(schema, train_merge=tm)


def main_runs(root):
    runs = []
    for p in sorted((root / "runs").glob("*/metrics.json")):
        m = load_json(p)
        if m and m.get("mode") == "main" and "test" in m:
            runs.append(m)
    return runs


def headline_from_idx(space, y, pred, ii):
    vals = []
    for h in space.headline_heads:
        k = len(space.eval_classes[h])
        ye, pe = space.native_to_eval[h][y[h][ii]], space.native_to_eval[h][pred[h][ii]]
        _, _, f1, _, _ = C.prf(C.confusion(ye, pe, k))
        vals.append(C.nanmean(f1[space.macro_eval_idx[h]]))
    return C.nanmean(vals)


def paired_bootstrap(root, space, by_enc, sel, B, seed=99):
    preds, y, uids = {}, None, None
    for e, rs in by_enc.items():
        for r in rs:
            z = np.load(root / "runs" / r["run"] / "preds.npz")
            if uids is None:
                uids = z["uid_test"]
                y = {h: z[f"y_test__{h}"] for h in C.HEADS}
            elif not np.array_equal(uids, z["uid_test"]):
                raise RuntimeError("test rows differ between runs")
            preds[r["run"]] = {h: z[f"logit_test__{h}"].argmax(1) for h in C.HEADS}
    n = len(uids)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(B, n))
    other = [e for e in by_enc if e != sel][0]
    diffs = np.empty(B)
    for b in range(B):
        means = {e: np.mean([headline_from_idx(space, y, preds[r["run"]], idx[b]) for r in rs])
                 for e, rs in by_enc.items()}
        diffs[b] = means[sel] - means[other]
    point = {e: np.mean([headline_from_idx(space, y, preds[r["run"]], np.arange(n)) for r in rs])
             for e, rs in by_enc.items()}
    return {"selected": sel, "other": other, "B": B, "test_headline_seedmean": point,
            "diff_point": point[sel] - point[other], "diff_ci95": C._ci(diffs),
            "p_diff_gt_0": float((diffs > 0).mean()),
            "note": "paired bootstrap over test_silver rows; each encoder = mean headline of its seeds"}


def stage_select(root, schema, B):
    runs = main_runs(root)
    if not runs:
        raise SystemExit("no finished main runs")
    space = space_for(schema, runs[0])
    by_enc = defaultdict(list)
    for r in runs:
        by_enc[r["encoder"]].append(r)
    stats = {}
    for e, rs in by_enc.items():
        v = [r["val"]["headline"] for r in rs]
        t = [r["test"]["headline"] for r in rs]
        stats[e] = {"runs": [r["run"] for r in rs], "seeds": [r["seed"] for r in rs],
                    "val_mean": float(np.mean(v)), "val_sd": float(np.std(v, ddof=1)) if len(v) > 1 else None,
                    "test_mean": float(np.mean(t)), "test_sd": float(np.std(t, ddof=1)) if len(t) > 1 else None,
                    "best_epochs": [r["best_epoch"] for r in rs],
                    "test_head_macro_mean": {h: C.nanmean([r["test"]["heads"][h]["macro_f1"] for r in rs])
                                             for h in C.HEADS},
                    "train_s_mean": float(np.mean([r["timing"]["total_s"] for r in rs]))}
    prio = {e: i for i, e in enumerate(C.ENCODER_PRIORITY)}
    sel = max(by_enc, key=lambda e: (round(stats[e]["val_mean"], 6), -prio.get(e, 99)))
    final = max(by_enc[sel], key=lambda r: r["val"]["headline"])
    e_star = max(1, int(round(statistics.median(stats[sel]["best_epochs"]))))
    res = {"rule": "encoder = highest mean val headline over seeds (tie -> MARBERTv2); final run = its best-val seed",
           "encoders": stats, "selected_encoder": sel, "final_run": final["run"], "final_seed": final["seed"],
           "e_star_for_cv": e_star, "headline_heads": space.headline_heads}
    if len(by_enc) == 2:
        res["paired_test_comparison"] = paired_bootstrap(root, space, by_enc, sel, B)
    C.jdump(C.clean_nan(res), root / "out/metrics/selection.json")
    (root / "out/metrics/selection.env").write_text(
        f"SEL_ENCODER={sel}\nSEL_RUN={final['run']}\nSEL_SEED={final['seed']}\nE_STAR={e_star}\n", encoding="utf-8")
    print(f"selected {sel} (run {final['run']}, val {final['val']['headline']:.4f}); E*={e_star}; " +
          "; ".join(f"{e}: val {s['val_mean']:.4f} test {s['test_mean']:.4f}" for e, s in stats.items()), flush=True)


def stage_cv(root, schema, B):
    files = sorted((root / "cv").glob("*/oof.parquet"))
    if not files:
        raise SystemExit("no CV out-of-fold files")
    oof = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    metas = [load_json(f.parent / "metrics.json") for f in files]
    space = space_for(schema, metas[0])
    if oof.review_uid.duplicated().any():
        raise SystemExit("a review appears in two CV folds")
    probs = {h: oof[[f"{h}__{c}" for c in space.native[h]]].to_numpy() for h in C.HEADS}
    y = {h: oof[f"{h}__y"].to_numpy() for h in C.HEADS}
    pred = {h: probs[h].argmax(1) for h in C.HEADS}
    thin = {}
    for h, c in space.thin + [t for t in C.CV_EXTRA if t not in space.thin]:
        j = space.native_idx[h][c]
        rep = C.binary_report(y[h] == j, pred[h] == j, n_boot=B, seed=11)
        rep["support_by_split"] = oof.loc[y[h] == j, "split"].value_counts().to_dict()
        rep["in_coordinator_thin_list"] = (h, c) in set(space.thin)
        thin[f"{h}:{c}"] = rep
    diag = {}
    for name, h, cls in [("sharia:any_concern", "sharia_fee_transparency",
                          ["sharia_compliance_concern", "hidden_or_unclear_fees"]),
                         ("churn:exit_intent", "churn_intent", ["active_quit", "considering_switch"]),
                         ("competitor:any_comparison", "competitor",
                          ["praises_or_moving_to_competitor", "prefers_this_over_competitor"])]:
        js = [space.native_idx[h][c] for c in cls]
        diag[name] = C.binary_report(np.isin(y[h], js), np.isin(pred[h], js), n_boot=B, seed=12)
    res = {"n_oof": int(len(oof)), "folds": int(oof.fold.nunique()), "split_counts": oof.split.value_counts().to_dict(),
           "encoder": metas[0]["encoder"], "seed": metas[0]["seed"], "epochs": metas[0]["args"]["epochs"],
           "thin_classes": thin, "diagnostics_binary": diag,
           "all_classes_oof": C.evaluate(space, probs, y, n_boot=B, seed=13),
           "caveats": ["train_label_set is 60% heuristic-enriched, so rare-class prevalence (and hence precision) "
                       "is higher than in the population; recall is the more transferable number",
                       "fixed epochs = E* from the main runs' early stopping on val (one integer, negligible leakage)",
                       "OOF probabilities are uncalibrated; the metrics use argmax only"]}
    C.jdump(C.clean_nan(res), root / "out/metrics/cv_thin.json")
    print(f"CV OOF n={len(oof)}: " + "; ".join(
        f"{k.split(':')[1][:18]} sup {v['support']} P {v['precision']:.2f} R {v['recall']:.2f} F1 {v['f1']:.2f}"
        for k, v in thin.items()), flush=True)


def fmt(x, d=3):
    return "n/a" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:.{d}f}"


def fci(ci, d=3):
    return "" if not ci or ci[0] is None else f" [{ci[0]:.{d}f}, {ci[1]:.{d}f}]"


def artifact_check(root, sel_run):
    p = root / "out/predictions/a6_corpus_predictions.parquet"
    z = root / "runs" / sel_run / "preds.npz"
    if not (p.exists() and z.exists()):
        return None
    meta = load_json(root / "runs" / sel_run / "metrics.json")
    space_native = meta["label_space"]["native"]
    npz = np.load(z)
    uids = npz["uid_test"]
    pr = pd.read_parquet(p, columns=["review_uid", *C.HEADS]).set_index("review_uid")
    if not set(uids) <= set(pr.index):
        return {"error": "test_silver rows missing from corpus predictions"}
    pr = pr.loc[uids]
    agree = {}
    for h in C.HEADS:
        mine = np.asarray(space_native[h], dtype=object)[npz[f"logit_test__{h}"].argmax(1)]
        agree[h] = float((pr[h].to_numpy() == mine).mean())
    return {"n": int(len(uids)), "argmax_agreement": agree,
            "note": "saved fp16 artifact re-scored by predict.py vs in-process fp32 test logits"}


def ablation_report(root, space, sel_run, B=B_DEFAULT, seed=21):
    """Text-only ablation: same encoder and seed as the final run, without the app/stars prefix (not selectable)."""
    files = sorted((root / "ablation").glob("*/metrics.json"))
    if not files:
        return None
    a = load_json(files[0])
    m = load_json(root / "runs" / sel_run / "metrics.json")
    za, zm = np.load(files[0].parent / "preds.npz"), np.load(root / "runs" / sel_run / "preds.npz")
    if not np.array_equal(za["uid_test"], zm["uid_test"]):
        return {"error": "test rows differ"}
    y = {h: zm[f"y_test__{h}"] for h in C.HEADS}
    pa = {h: za[f"logit_test__{h}"].argmax(1) for h in C.HEADS}
    pm = {h: zm[f"logit_test__{h}"].argmax(1) for h in C.HEADS}
    n = len(zm["uid_test"])
    idx = np.random.default_rng(seed).integers(0, n, size=(B, n))
    diffs = np.array([headline_from_idx(space, y, pm, ii) - headline_from_idx(space, y, pa, ii) for ii in idx])
    return {"meta_run": sel_run, "text_only_run": a["run"], "encoder": a["encoder"], "seed": a["seed"],
            "best_epoch": {"meta": m["best_epoch"], "text_only": a["best_epoch"]},
            "val_headline": {"meta": m["val"]["headline"], "text_only": a["val"]["headline"]},
            "test_headline": {"meta": m["test"]["headline"], "text_only": a["test"]["headline"]},
            "test_headline_ci": {"meta": m["test"].get("headline_ci"), "text_only": a["test"].get("headline_ci")},
            "test_macro_by_head": {h: {"meta": m["test"]["heads"][h]["macro_f1"],
                                       "text_only": a["test"]["heads"][h]["macro_f1"]} for h in C.HEADS},
            "test_diff_meta_minus_text": headline_from_idx(space, y, pm, np.arange(n))
            - headline_from_idx(space, y, pa, np.arange(n)),
            "test_diff_ci95": C._ci(diffs), "p_diff_gt_0": float((diffs > 0).mean()), "B": B,
            "note": "one seed only; diagnostic, never used for selection"}


def stage_final(root, schema):
    sel = load_json(root / "out/metrics/selection.json")
    if not sel:
        raise SystemExit("selection.json missing")
    fr = load_json(root / "runs" / sel["final_run"] / "metrics.json")
    space = space_for(schema, fr)
    cv = load_json(root / "out/metrics/cv_thin.json")
    zs = load_json(root / "out/metrics/zeroshot_test_silver_v13.json")
    side = load_json(root / "out/predictions/a6_corpus_predictions.parquet.json")
    pre = load_json(root / "out/logs/preflight.json")
    runs = main_runs(root)
    art = artifact_check(root, sel["final_run"])
    try:
        abl = ablation_report(root, space, sel["final_run"])
    except Exception as e:  # diagnostic only: never let it break the summary
        abl = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    summary = {"selection": sel, "final_run_metrics": fr, "cv_thin": cv, "zeroshot_v13_test_silver": zs,
               "corpus_predictions": side, "artifact_check": art, "preflight": pre, "ablation_text_only": abl,
               "grid": [{"run": r["run"], "encoder": r["encoder"], "seed": r["seed"], "best_epoch": r["best_epoch"],
                         "val_headline": r["val"]["headline"], "test_headline": r["test"]["headline"],
                         "test_headline_ci": r["test"].get("headline_ci"), "total_s": r["timing"]["total_s"]}
                        for r in runs]}
    C.jdump(C.clean_nan(summary), root / "out/metrics/summary.json")

    L = [f"# A6 fine-tune results ({C.A6_VERSION})", ""]
    if pre:
        L += [f"GPU {pre.get('gpu')} | torch {pre.get('torch')} | transformers {pre.get('transformers')}", ""]
    L += ["Headline = mean over heads " + ", ".join(space.headline_heads) + " of eval-view macro-F1 "
          "(sme->other_need, competitor positives -> any_comparison, quit+considering -> exit_intent; thin classes "
          "SAMA escalation and sharia_compliance_concern left out of the macro; escalation has no macro).", "",
          "## Grid (selection uses val only)", "", "| run | encoder | seed | best ep | val headline | test headline [95% CI] | s |",
          "|---|---|---|---|---|---|---|"]
    for g in summary["grid"]:
        L.append(f"| {g['run']} | {g['encoder']} | {g['seed']} | {g['best_epoch']} | {fmt(g['val_headline'])} | "
                 f"{fmt(g['test_headline'])}{fci(g['test_headline_ci'])} | {g['total_s']:.0f} |")
    L += ["", "| encoder | val mean (sd) | test mean (sd) |", "|---|---|---|"]
    for e, s in sel["encoders"].items():
        L.append(f"| {e} | {fmt(s['val_mean'])} ({fmt(s['val_sd'])}) | {fmt(s['test_mean'])} ({fmt(s['test_sd'])}) |")
    pc = sel.get("paired_test_comparison")
    if pc:
        L += ["", f"Paired bootstrap on test_silver, {pc['selected']} minus {pc['other']} (seed means): "
                  f"{fmt(pc['diff_point'])}{fci(pc['diff_ci95'])}, P(diff>0) = {fmt(pc['p_diff_gt_0'], 2)}."]
    L += ["", f"**Selected: {sel['selected_encoder']}, run {sel['final_run']}**", "",
          "## Selected model on test_silver", "",
          "| head | macro-F1 all [95% CI] | macro-F1 non-ambiguous [95% CI] | acc (eval view) | ECE before -> after | T |",
          "|---|---|---|---|---|---|"]
    t, tn, tu = fr["test"], fr["test_non_ambiguous"], fr["test_uncalibrated"]
    fb = fr.get("temperature_fallback_T1") or {}
    for h in C.HEADS:
        a, b, u = t["heads"][h], tn["heads"][h], tu["heads"][h]
        tcell = fmt(fr["temperatures"][h], 2) + (" (fallback: not fitted)" if h in fb else "")
        L.append(f"| {h} | {fmt(a['macro_f1'])}{fci(a.get('macro_f1_ci'))} | {fmt(b['macro_f1'])}"
                 f"{fci(b.get('macro_f1_ci'))} | {fmt(a['acc_eval'])} | {fmt(u['ece'])} -> {fmt(a['ece'])} | "
                 f"{tcell} |")
    L.append(f"| **headline** | **{fmt(t['headline'])}**{fci(t.get('headline_ci'))} | {fmt(tn['headline'])}"
             f"{fci(tn.get('headline_ci'))} (n={tn['n']}) | | | |")
    if fb:
        L += [""] + [f"- T = 1 (uncalibrated) for {h}: {why}; fitted value {fmt(fr['temperatures_fitted'][h], 3)} "
                     f"not used." for h, why in fb.items()]
    L += ["", "### Per class (eval view, test_silver)", "", "| head | class | support | P | R | F1 [95% CI] | in macro |",
          "|---|---|---|---|---|---|---|"]
    for h in C.HEADS:
        for c, v in t["heads"][h]["per_class"].items():
            L.append(f"| {h} | {c}{' (thin)' if v['thin'] else ''} | {v['support']} | {fmt(v['precision'])} | "
                     f"{fmt(v['recall'])} | {fmt(v['f1'])}{fci(v.get('f1_ci'))} | {'yes' if v['in_macro'] else 'no'} |")
    if cv:
        L += ["", f"## Thin classes: stratified {cv['folds']}-fold CV over train+val (n={cv['n_oof']}, "
                  f"{cv['encoder']}, {cv['epochs']} epochs)", "",
              "| class | support | predicted | precision [Wilson 95%] | recall [Wilson 95%] | F1 [bootstrap 95%] |",
              "|---|---|---|---|---|---|"]
        for k, v in cv["thin_classes"].items():
            L.append(f"| {k} | {v['support']} | {v['n_pred']} | {fmt(v['precision'])}{fci(v['precision_ci'])} | "
                     f"{fmt(v['recall'])}{fci(v['recall_ci'])} | {fmt(v['f1'])}{fci(v.get('f1_ci'))} |")
        for k, v in cv["diagnostics_binary"].items():
            L.append(f"| {k} (diagnostic) | {v['support']} | {v['n_pred']} | {fmt(v['precision'])}"
                     f"{fci(v['precision_ci'])} | {fmt(v['recall'])}{fci(v['recall_ci'])} | {fmt(v['f1'])}"
                     f"{fci(v.get('f1_ci'))} |")
        L += [""] + [f"- {c}" for c in cv["caveats"]]
    if zs:
        L += ["", "## Zero-shot jeb (v1.3 options) vs fine-tuned, test_silver, same eval view", "",
              "| head | zero-shot macro-F1 | fine-tuned macro-F1 |", "|---|---|---|"]
        for h in space.headline_heads:
            L.append(f"| {h} | {fmt(zs['metrics']['heads'][h]['macro_f1'])} | {fmt(t['heads'][h]['macro_f1'])} |")
        L.append(f"| **headline** | {fmt(zs['metrics']['headline'])} | {fmt(t['headline'])} |")
    if abl and "error" not in abl:
        L += ["", f"## Text-only ablation ({abl['encoder']}, seed {abl['seed']}; diagnostic, not selectable)", "",
              "| | val headline | test headline [95% CI] |", "|---|---|---|",
              f"| with app + stars prefix | {fmt(abl['val_headline']['meta'])} | {fmt(abl['test_headline']['meta'])}"
              f"{fci(abl['test_headline_ci']['meta'])} |",
              f"| text only | {fmt(abl['val_headline']['text_only'])} | {fmt(abl['test_headline']['text_only'])}"
              f"{fci(abl['test_headline_ci']['text_only'])} |", "",
              f"Paired bootstrap, prefix minus text-only: {fmt(abl['test_diff_meta_minus_text'])}"
              f"{fci(abl['test_diff_ci95'])}, P(diff>0) = {fmt(abl['p_diff_gt_0'], 2)}."]
    elif abl:
        L += ["", f"Text-only ablation failed: {abl['error']}"]
    if side:
        L += ["", f"## Corpus predictions: {side['rows']} rows, forward {side['rows_per_s_forward']:.0f} rows/s",
              "", "| head | predicted share (top 4) |", "|---|---|"]
        for h, sh in side["predicted_share"].items():
            top = sorted(sh.items(), key=lambda kv: -kv[1])[:4]
            L.append(f"| {h} | " + ", ".join(f"{c} {v:.1%}" for c, v in top) + " |")
    if art:
        L += ["", f"Artifact check (fp16 model re-scored on test_silver): argmax agreement "
                  + ", ".join(f"{h[:5]} {v:.3f}" for h, v in art.get("argmax_agreement", {}).items())]
    (root / "out/metrics/summary.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"summary written: headline test {fmt(t['headline'])} ({sel['selected_encoder']})", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["select", "cv", "final"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--schema", required=True)
    ap.add_argument("--bootstrap", type=int, default=B_DEFAULT)
    a = ap.parse_args(argv)
    root = Path(a.root)
    schema = json.loads(Path(a.schema).read_text(encoding="utf-8"))
    (root / "out/metrics").mkdir(parents=True, exist_ok=True)
    {"select": lambda: stage_select(root, schema, a.bootstrap), "cv": lambda: stage_cv(root, schema, a.bootstrap),
     "final": lambda: stage_final(root, schema)}[a.stage]()


if __name__ == "__main__":
    main()
