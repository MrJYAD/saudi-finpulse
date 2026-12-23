"""Test scripts/score_verified.py on SYNTHETIC data only (A5e). Real outputs are never written.

  .venv\\Scripts\\python.exe -I -X utf8 scripts\\test_score_verified.py [--workdir DIR] [--keep]

Reads the real verify_set.jsonl, verify_prefill_opus.jsonl, label_schema.json and the A6 silver summary.json (all
read-only). FAKES, in --workdir (default: a new temp folder, deleted at the end unless --keep): a human_verified file
(the prefill with random edits, built like label_app.py VERIFY records), a predictions parquet with the exact A6
column layout (random, NOT the A6 model), and blind labels for 4 reviews with known patterns. Checks the numbers
against independent code (numpy/sklearn), the partial, invalid and missing-file paths, prediction auto-detection,
and that no review text, uid or note reaches the outputs. The real human_verified.jsonl and reports/human-verification.*
must be byte-identical before and after (or absent both times): the test never writes them.
"""
import argparse
import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LAB = ROOT / "data/processed/labeling"
sys.path.insert(0, str(HERE))
import score_verified as SV  # noqa: E402

C = SV.C
REAL_OUT = [ROOT / "reports/human-verification.md", ROOT / "reports/human-verification.json",
            LAB / "human_verified.jsonl"]
ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
FAKE_NOTE = "FAKE TEST NOTE"


def snap(path):
    """File bytes, or None when the file does not exist."""
    return path.read_bytes() if path.exists() else None


def jl_write(path, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def run(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = SV.main(argv)
    return rc, buf.getvalue()


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  ok  " + msg)


def make_verified(vset, pre, schema, rng):
    """Prefill + random edits, as label_app.py VERIFY would save them."""
    heads = {h["id"]: [c["id"] for c in h["classes"]] for h in schema["heads"]}
    app_keys = [k for k in schema["competitor_app_key_values"] if k not in ("other", "unnamed")]
    recs = []
    for i, v in enumerate(vset):
        u = v["review_uid"]
        p = pre[u]
        final = {h: p[h] for h in heads}
        key = p.get("competitor_app_key")
        pre_other = SV.other_name(p.get("notes"))
        other = pre_other if key == "other" else ""
        if rng.random() < 0.3:
            for h in rng.choice(list(heads), size=int(rng.integers(1, 3)), replace=False):
                final[h] = str(rng.choice([c for c in heads[h] if c != final[h]]))
        if final["competitor"] == "none":
            key, other = None, ""
        elif p["competitor"] == "none" or (final["competitor"] == p["competitor"] and rng.random() < 0.3):
            key = str(rng.choice([k for k in app_keys if k != v["app_key"]] + ["unnamed", "other"]))
            other = "fakebank" if key == "other" else ""
        note = FAKE_NOTE if rng.random() < 0.1 else ""
        notes = ((f"{note} | other: {other}" if note else f"other: {other}") if key == "other" else note)
        changed = {h: final[h] != p[h] for h in heads}
        if final["competitor"] != "none" and final["competitor"] == p["competitor"]:
            changed["competitor"] = key != p.get("competitor_app_key") or (
                key == "other" and other.casefold() != pre_other.casefold())
        recs.append({"review_uid": u, "app_key": v["app_key"], "rating": v["rating"], "order_idx": v["order_idx"],
                     "verify_idx": v["verify_idx"], **final, "competitor_app_key": key,
                     "ambiguous": bool(rng.random() < 0.12), "notes": notes, "was_changed": changed,
                     "n_changed": int(sum(changed.values())), "mode": "verify", "prefill": "verify_prefill_opus.jsonl",
                     "annotator": "jyad-test", "rubric_version": schema["schema_version"],
                     "saved_at": f"2026-12-24T10:{i // 60:02d}:{i % 60:02d}+0300"})
    return recs


def force(rec, pre_rec, changes):
    """Set rec's heads to the prefill except `changes`; recompute was_changed (no competitor edits here)."""
    for h in SV.HEADS:
        rec[h] = changes.get(h, pre_rec[h])
    rec["competitor_app_key"] = pre_rec.get("competitor_app_key")
    rec["notes"] = (f"other: {SV.other_name(pre_rec.get('notes'))}" if rec["competitor_app_key"] == "other" else "")
    rec["was_changed"] = {h: rec[h] != pre_rec[h] for h in SV.HEADS}
    rec["n_changed"] = int(sum(rec["was_changed"].values()))


def make_preds(uids_main, hum, space, rng, perfect=False, extra=100, siblings=8):
    rows = []
    all_u = [(u, "test_human") for u in uids_main] + [(f"fake{i:04d}", "test_human") for i in range(extra)] + \
            [(f"sib{i:04d}", "test_human_dup_sibling") for i in range(siblings)]
    for u, split in all_u:
        r = {"review_uid": u, "split": split}
        for h in SV.HEADS:
            classes = space.native[h]
            truth = space.to_native(h, hum[u][h]) if u in hum else str(rng.choice(classes))
            lab = truth if (perfect or rng.random() < 0.8) else str(rng.choice(classes))
            pr = rng.dirichlet(np.ones(len(classes))).astype(np.float32) * 0.5
            pr[classes.index(lab)] += 0.5
            r[h] = lab
            r[f"{h}_conf"] = np.float32(pr.max())
            for j, c in enumerate(classes):
                r[f"{h}__{c}"] = np.float32(pr[j])
        rows.append(r)
    return pd.DataFrame(rows)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default=None)
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    # A13: the real VERIFY round has run, so the real files now exist; the guard checks that the test leaves them as
    # they were (the A5e version required them to be absent).
    real_before = {p: snap(p) for p in REAL_OUT}
    wd = Path(a.workdir) if a.workdir else Path(tempfile.mkdtemp(prefix="score_verified_test_"))
    wd.mkdir(parents=True, exist_ok=True)
    try:
        body(wd)
    finally:
        if not a.keep:
            shutil.rmtree(wd, ignore_errors=True)
    for p in REAL_OUT:
        check(snap(p) == real_before[p], f"real file unchanged by the test: {p.name} "
                                         f"({'present' if real_before[p] is not None else 'absent'})")
    print("OK: score_verified passes on synthetic data")


def body(wd):
    rng = np.random.default_rng(7)
    schema = json.loads((LAB / "label_schema.json").read_text(encoding="utf-8"))
    space = C.LabelSpace(schema)
    vs_path, pre_path = LAB / "verify_set.jsonl", LAB / "verify_prefill_opus.jsonl"
    summary = sorted(p for p in (ROOT / "models/a6").iterdir() if SV.RUN_RX.match(p.name)
                     and (p / "out/metrics/summary.json").exists())[-1] / "out/metrics/summary.json"
    vset = sorted(SV.read_jsonl(vs_path), key=lambda r: r["verify_idx"])
    pre = SV.last_wins(SV.read_jsonl(pre_path))
    uids = [v["review_uid"] for v in vset]

    # ---- fakes
    recs = make_verified(vset, pre, schema, rng)
    by_u = {r["review_uid"]: r for r in recs}
    b4 = uids[:4]  # Jyad's 4 blind reviews come first in verify order
    p0 = {u: pre[u] for u in b4}
    alt = {h: (lambda cur, cl=[c["id"] for c in hh["classes"]]: next(c for c in cl if c != cur))
           for h, hh in zip(SV.HEADS, schema["heads"])}
    blind = []
    force(by_u[b4[0]], p0[b4[0]], {})  # all agree
    blind.append({**{h: p0[b4[0]][h] for h in SV.HEADS}, "review_uid": b4[0]})
    x = alt["friction"](p0[b4[1]]["friction"])
    force(by_u[b4[1]], p0[b4[1]], {"friction": x})  # kept own
    blind.append({**{h: p0[b4[1]][h] for h in SV.HEADS}, "friction": x, "review_uid": b4[1]})
    y = alt["churn_intent"](p0[b4[2]]["churn_intent"])
    force(by_u[b4[2]], p0[b4[2]], {})  # took the AI answer
    blind.append({**{h: p0[b4[2]][h] for h in SV.HEADS}, "churn_intent": y, "review_uid": b4[2]})
    z = alt["unmet_need"](p0[b4[3]]["unmet_need"])
    force(by_u[b4[3]], p0[b4[3]], {"unmet_need": z})  # AI matched, he changed
    blind.append({**{h: p0[b4[3]][h] for h in SV.HEADS}, "review_uid": b4[3]})
    for b in blind:
        b["competitor_app_key"], b["ambiguous"], b["notes"] = p0[b["review_uid"]].get("competitor_app_key"), False, ""
    sama_u = uids[10]  # one SAMA positive, so the rare-class path has support
    r = by_u[sama_u]
    r["escalation"] = "mentions_sama_or_formal_complaint"
    r["was_changed"]["escalation"] = r["escalation"] != pre[sama_u]["escalation"]
    r["n_changed"] = int(sum(r["was_changed"].values()))

    ver_path, blind_path = wd / "human_verified_FAKE.jsonl", wd / "human_labels_FAKE.jsonl"
    jl_write(ver_path, recs)
    jl_write(blind_path, blind)
    hum = {r["review_uid"]: r for r in recs}
    pred_path = wd / "a6_test_human_predictions_FAKE.parquet"
    preds = make_preds(uids, hum, space, rng)
    preds.to_parquet(pred_path, index=False)
    cfg_cols = ["review_uid", "split"] + [c for h in SV.HEADS for c in
                                         [h, f"{h}_conf"] + [f"{h}__{k}" for k in space.native[h]]]
    check(list(preds.columns) == cfg_cols and len(cfg_cols) == 41, "fake predictions have the 41-column A6 layout")
    rc, _ = SV.run_validator(["--human", str(vs_path), str(ver_path)])
    check(rc == 0, "fake human_verified passes validate_labels.py --human")

    base = ["--verify-set", str(vs_path), "--prefill", str(pre_path), "--blind", str(blind_path),
            "--summary", str(summary), "--n-boot", "400"]
    out_md, out_js = wd / "hv.md", wd / "hv.json"
    rc, log = run(base + ["--verified", str(ver_path), "--pred", str(pred_path), "--out", str(out_md),
                          "--json", str(out_js)])
    check(rc == 0 and out_md.exists() and out_js.exists(), f"full run writes md + json ({log.strip().splitlines()[0][:90]})")
    R = json.loads(out_js.read_text(encoding="utf-8"))
    md = out_md.read_text(encoding="utf-8")

    # ---- independent recomputation
    w = np.array([v["weight"] for v in vset])
    rows = [hum[u] for u in uids]
    pmap = preds.set_index("review_uid")
    from sklearn.metrics import cohen_kappa_score, f1_score
    for h in SV.HEADS:
        ec = space.eval_classes[h]
        to_e = lambda v, h=h: ec.index(space.eval_merge.get(h, {}).get(space.to_native(h, v), space.to_native(h, v)))
        t = np.array([to_e(r_[h]) for r_ in rows])
        p = np.array([to_e(pmap.loc[u, h]) for u in uids])
        k = len(ec)
        mi = space.macro_eval_idx[h]
        _, _, f1, _, _ = C.prf(C.confusion(t, p, k))
        exp_u = C.nanmean(f1[mi]) if len(mi) >= 2 else float("nan")
        got_u = R["scores"]["model_vs_human_u"][h]["macro_f1"]
        check((got_u is None and np.isnan(exp_u)) or abs(got_u - exp_u) < 1e-9,
              f"{h}: unweighted macro-F1 = A6 common.prf ({exp_u:.4f})")
        f1w = f1_score(t, p, labels=list(range(k)), average=None, sample_weight=w, zero_division=np.nan)
        exp_w = float(np.nanmean(f1w[mi])) if len(mi) >= 2 and np.isfinite(f1w[mi]).any() else float("nan")
        got_w = R["scores"]["model_vs_human_w"][h]["macro_f1"]
        check((got_w is None and np.isnan(exp_w)) or abs(got_w - exp_w) < 1e-9,
              f"{h}: weighted macro-F1 = sklearn f1_score(sample_weight) ({exp_w:.4f})")
        sc = [c["id"] for c in next(hh for hh in schema["heads"] if hh["id"] == h)["classes"]]
        a_h = [sc.index(r_[h]) for r_ in rows]
        a_p = [sc.index(pre[u][h]) for u in uids]
        if len(set(a_h) | set(a_p)) > 1:
            kw_ = cohen_kappa_score(a_h, a_p, sample_weight=w)
            ku_ = cohen_kappa_score(a_h, a_p)
            check(abs(R["agreement"][h]["kappa_w"] - kw_) < 1e-9 and abs(R["agreement"][h]["kappa_raw"] - ku_) < 1e-9,
                  f"{h}: kappa (weighted {kw_:.3f}, raw {ku_:.3f}) = sklearn")
        flags = np.array([r_["was_changed"][h] for r_ in rows])
        check(R["agreement"][h]["changed"] == int(flags.sum()) and R["agreement"][h]["flag_mismatch"] == 0,
              f"{h}: changed count = was_changed flags ({int(flags.sum())})")
        exp_keep = float((w * ~flags).sum() / w.sum())
        check(abs(R["agreement"][h]["kept_w"] - exp_keep) < 1e-12, f"{h}: weighted kept share {exp_keep:.3f}")
    hh = space.headline_heads
    exp_hl = float(np.mean([R["scores"]["model_vs_human_w"][h]["macro_f1"] for h in hh]))
    hl = R["scores"]["model_vs_human_w"]["headline"]
    check(abs(hl["value"] - exp_hl) < 1e-12 and hl["ci"][0] <= hl["ci"][1], f"headline = mean of {len(hh)} heads, CI ordered")
    check(abs(R["scores"]["model_vs_human_w"]["four_head"]["value"]
              - np.mean([R["scores"]["model_vs_human_w"][h]["macro_f1"] for h in SV.FOUR])) < 1e-12, "4-head mean")
    check(abs(R["silver"]["headline"] - 0.7666) < 1e-3 and abs(R["silver"]["four_head"] - 0.834) < 1e-3,
          "silver numbers read from summary.json (0.767 / 0.834)")
    for x in R["rare"]:
        h = x["head"]
        pos = set(x["classes"])
        t = np.array([space.to_native(h, r_[h]) in pos for r_ in rows])
        p = np.array([space.to_native(h, pmap.loc[u, h]) in pos for u in uids])
        tp = float((w * (t & p)).sum())
        ok = x["support"] == int(t.sum()) and x["n_pred"] == int(p.sum()) and x["tp"] == int((t & p).sum())
        if t.any():
            ok &= abs(x["recall_w"] - tp / float((w * t).sum())) < 1e-12
        if p.any():
            ok &= abs(x["precision_w"] - tp / float((w * p).sum())) < 1e-12
        check(ok, f"rare {x['key']}: counts and weighted P/R (support {x['support']})")
    sama = next(x for x in R["rare"] if x["key"] == "sama")
    check(sama["support"] >= 1, "rare SAMA has the injected positive")
    pt = R["blind_check"]["patterns_total"]
    check(R["blind_check"]["n_reviews"] == 4 and list(pt.values()) == [21, 1, 1, 1, 0],
          f"blind check patterns {list(pt.values())} == [21, 1, 1, 1, 0]")
    check(abs(sum(R["design"]["strata"][s]["N"] for s in R["design"]["strata"]) - 300) == 0
          and R["design"]["covered"] == 300, "design covers all 300 test_human reviews")

    # ---- privacy: no review text, no uid, no note in the outputs
    blob = md + out_js.read_text(encoding="utf-8")
    check(not ARABIC.search(blob), "outputs contain no Arabic text")
    check(not any(u in blob or u[:12] in blob for u in uids), "outputs contain no review uid")
    check(FAKE_NOTE not in blob and "fakebank" not in blob, "outputs contain no note text")
    for sec in ("## Headline", "## 2. How often Jyad changed", "## 3. Blind check", "## 4. A6 model vs",
                "## 5. Rare classes", "## 6. Per-class detail", "## 7. Inputs", "Human-verified, not blind gold"):
        check(sec in md, f"report has section '{sec}'")

    # ---- perfect model: every score is 1
    pp = wd / "pred_perfect.parquet"
    make_preds(uids, hum, space, rng, perfect=True).to_parquet(pp, index=False)
    rc, _ = run(base + ["--verified", str(ver_path), "--pred", str(pp), "--out", str(wd / "p.md"),
                        "--json", str(wd / "p.json")])
    P = json.loads((wd / "p.json").read_text(encoding="utf-8"))
    check(rc == 0 and abs(P["scores"]["model_vs_human_w"]["headline"]["value"] - 1) < 1e-12
          and all(abs(P["scores"]["model_vs_human_w"][h]["macro_f1"] - 1) < 1e-12 for h in space.headline_heads),
          "perfect predictions score 1.000 on every head")
    check(all((x["recall_w"] == 1.0) for x in P["rare"] if x["support"]), "perfect predictions: rare recall 1.0")
    e = P["label_effect"]["headline"]
    check(abs(e["diff"] - (1 - P["scores"]["model_vs_prefill_w"]["headline"]["value"])) < 1e-12,
          "label effect = F1(vs human) - F1(vs prefill)")

    # ---- partial, invalid, missing
    part = wd / "hv_partial.jsonl"
    jl_write(part, recs[:60])
    rc, log = run(base + ["--verified", str(part), "--pred", str(pred_path), "--out", str(wd / "q.md"),
                          "--json", str(wd / "q.json")])
    check(rc == 2 and not (wd / "q.md").exists() and "--allow-partial" in log, "partial without flag: exit 2, no output")
    rc, _ = run(base + ["--verified", str(part), "--pred", str(pred_path), "--out", str(wd / "q.md"),
                        "--json", str(wd / "q.json"), "--allow-partial"])
    Q = json.loads((wd / "q.json").read_text(encoding="utf-8"))
    qm = (wd / "q.md").read_text(encoding="utf-8")
    cov = sum(v["N"] for v in Q["design"]["strata"].values() if v["m"])
    check(rc == 0 and "PARTIAL RESULT" in qm and Q["status"]["verified"] == 60 and Q["design"]["covered"] == cov,
          f"partial with flag: banner, 60 verified, covers {cov} of 300")
    bad = wd / "hv_bad.jsonl"
    jl_write(bad, recs[:-1] + [{**recs[-1], "friction": "bogus_class"}])
    rc, log = run(base + ["--verified", str(bad), "--pred", str(pred_path), "--out", str(wd / "b.md"),
                          "--json", str(wd / "b.json")])
    check(rc == 1 and not (wd / "b.md").exists() and "not a class id" in log, "invalid label: exit 1, no output")
    rc, log = run(base + ["--verified", str(wd / "nope.jsonl"), "--pred", str(pred_path), "--out", str(wd / "c.md"),
                          "--json", str(wd / "c.json")])
    check(rc == 2 and not (wd / "c.md").exists() and "label_app.py" in log, "missing verified file: exit 2 + launch hint")
    short = wd / "pred_short.parquet"
    preds[preds.review_uid != uids[5]].to_parquet(short, index=False)
    rc, log = run(base + ["--verified", str(ver_path), "--pred", str(short), "--out", str(wd / "d.md"),
                          "--json", str(wd / "d.json")])
    check(rc == 1 and "no test_human prediction" in log, "a verified review without a prediction: exit 1")

    # ---- prediction auto-detection (fake models folder)
    md_dir = wd / "models_a6"
    for name, has in (("20261223-071506", True), ("20261224-090000", True), ("20261225-000000", False),
                      ("_dryrun_20261226-000000", True)):
        d = md_dir / name / "test_human_local"
        d.mkdir(parents=True)
        if has:
            (d / "a6_test_human_predictions.parquet").write_bytes(b"x")
    got = SV.find_predictions(md_dir)
    check(got.parents[1].name == "20261224-090000", "auto-detect picks the latest timestamped run with predictions")


if __name__ == "__main__":
    main()
