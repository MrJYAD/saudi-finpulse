"""A5e: score the human-verified test_human labels (VERIFY round). Run it AFTER Jyad has finished label_app.py --verify.

  .venv\\Scripts\\python.exe -I -X utf8 scripts\\score_verified.py
  .venv\\Scripts\\python.exe -I -X utf8 scripts\\score_verified.py --allow-partial    # progress report before 200/200

It reads labels and model predictions only. Review text is never loaded; notes are never printed or written.

1. AI prefill vs Jyad: how often he changed each answer of the Opus prefill (raw, and re-weighted to the 300
   test_human reviews), Cohen's kappa, the most common changes, the split by the AI-unsure flag, competitor_app_key
   changes, and his earlier BLIND labels on the same reviews (human_labels.jsonl) as a small anchoring probe.
2. The A6 model vs the human-verified labels in the A6 evaluation view (the merges and thin classes used for
   test_silver): per-head macro-F1, headline (mean of 5 heads), 4-head mean (no Sharia/fees), accuracy, per-class
   P/R/F1. Weighted numbers use w = N_h / m_h per stratum of verify_set.jsonl (m_h = verified reviews in the stratum),
   i.e. ratio (Hajek) estimators for the 300 test_human reviews. CIs: stratified bootstrap (rows resampled with
   replacement inside each stratum, --n-boot resamples, fixed --seed), percentile 95%. Unweighted numbers too.
3. Rare classes one-vs-rest (SAMA, Sharia, hidden fees, quit, considering, praises, prefers, credit, service,
   transfer, fees, any unmet need): counts with Wilson CIs and weighted P/R with bootstrap CIs; n/a without positives.
4. Comparison with the silver numbers in the A6 summary.json (test_silver n = 250; CV out-of-fold for rare classes),
   and the paired label effect on the same rows: F1(A6 vs human) - F1(A6 vs Opus prefill), same resamples.

Writes reports/human-verification.md and reports/human-verification.json (--out / --json to change).
Exit codes: 0 ok; 1 invalid input; 2 nothing to score yet or not finished (add --allow-partial for a progress report).
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
import re
import sys
import time
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LAB = ROOT / "data/processed/labeling"
for _p in (HERE / "a6", HERE):  # python -I does not put the script folder on sys.path
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import common as C  # noqa: E402  A6 label spaces + metric helpers (numpy only; torch is never imported here)
import validate_labels as VL  # noqa: E402

VERSION = "a5e-score-1"
SEED = 20261223
HEADS = C.HEADS
NAME = {"friction": "Main problem", "churn_intent": "Leaving?", "competitor": "Competitor comparison",
        "unmet_need": "Unmet need", "escalation": "Escalation (SAMA)", "sharia_fee_transparency": "Sharia / hidden fees"}
FOUR = ["friction", "churn_intent", "competitor", "unmet_need"]  # headline without Sharia/fees (AUDIT-F F4)
SILVER_FOUR_CI = [0.775, 0.874]  # AUDIT-F section 2, test_silver bootstrap; the point is recomputed from summary.json
OTHER_RX = re.compile(r"(?:^|\s*\|\s*)other:\s*(?P<name>[^|]+?)\s*$")  # the same pattern as label_app.py
RUN_RX = re.compile(r"^\d{8}-\d{6}$")
EPS = 1e-12
THIN_N = 5  # fewer human positives than this: descriptive only

# key, plain name, head, native classes counted as positive ("*" = every class except none),
# test_silver eval-view class (or None), CV reference in summary.json["cv_thin"] (or None)
RARE = [
    ("sama", "SAMA / outside-authority complaint", "escalation", ["mentions_sama_or_formal_complaint"],
     "mentions_sama_or_formal_complaint", ("thin", "escalation:mentions_sama_or_formal_complaint")),
    ("sharia", "Sharia-compliance concern", "sharia_fee_transparency", ["sharia_compliance_concern"],
     "sharia_compliance_concern", ("thin", "sharia_fee_transparency:sharia_compliance_concern")),
    ("hidden_fees", "Hidden / unclear fees", "sharia_fee_transparency", ["hidden_or_unclear_fees"],
     "hidden_or_unclear_fees", ("thin", "sharia_fee_transparency:hidden_or_unclear_fees")),
    ("sharia_any", "Sharia or hidden fees (either)", "sharia_fee_transparency",
     ["sharia_compliance_concern", "hidden_or_unclear_fees"], None, ("diag", "sharia:any_concern")),
    ("active_quit", "Active quit", "churn_intent", ["active_quit"], None, None),
    ("considering", "Considering a switch", "churn_intent", ["considering_switch"], None,
     ("thin", "churn_intent:considering_switch")),
    ("exit_intent", "Exit intent (quit or considering)", "churn_intent", ["active_quit", "considering_switch"],
     "exit_intent", ("diag", "churn:exit_intent")),
    ("praises", "Praises / moving to a competitor", "competitor", ["praises_or_moving_to_competitor"], None, None),
    ("prefers", "Prefers this app over a competitor", "competitor", ["prefers_this_over_competitor"], None,
     ("thin", "competitor:prefers_this_over_competitor")),
    ("any_comparison", "Any competitor comparison", "competitor",
     ["praises_or_moving_to_competitor", "prefers_this_over_competitor"], "any_comparison",
     ("diag", "competitor:any_comparison")),
    ("credit", "Credit decision / limit", "friction", ["credit_decision_limit"], "credit_decision_limit",
     ("oof", "friction:credit_decision_limit")),
    ("service", "Customer service unresolved", "friction", ["customer_service_unresolved"],
     "customer_service_unresolved", ("oof", "friction:customer_service_unresolved")),
    ("transfer", "Transfer / payment / card failed", "friction", ["transfer_payment_card_fail"],
     "transfer_payment_card_fail", ("oof", "friction:transfer_payment_card_fail")),
    ("fees", "Fees / charges / refund", "friction", ["fees_charges_refund"], "fees_charges_refund",
     ("oof", "friction:fees_charges_refund")),
    ("any_need", "Any unmet need (not none)", "unmet_need", ["*"], None, None),
]


# ------------------------------------------------------------------------------------------------ small helpers
def read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as fh:
        for i, line in enumerate(fh, 1):
            if line.strip():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError as e:
                    raise SystemExit(f"{Path(path).name} line {i}: bad JSON ({e.msg})")
    return out


def last_wins(rows):
    d = {}
    for r in rows:
        d[r["review_uid"]] = r
    return d


def other_name(notes):
    m = OTHER_RX.search(notes or "")
    return m.group("name").strip().casefold() if m else ""


def fnum(x):
    if x is None:
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def isnum(x):
    return isinstance(x, (int, float, np.integer, np.floating)) and math.isfinite(float(x))


def f3(x):
    if not isnum(x):
        return "n/a"
    s = f"{float(x):.3f}"
    return "0.000" if s == "-0.000" else s


def pc(x, d=1):
    return f"{100 * float(x):.{d}f}%" if isnum(x) else "n/a"


def ci3(c):
    return f" [{f3(c[0])}, {f3(c[1])}]" if c and isnum(c[0]) and isnum(c[1]) else ""


def cipc(c):
    return f" [{pc(c[0])}, {pc(c[1])}]" if c and isnum(c[0]) and isnum(c[1]) else ""


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    return out + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]


def shown_path(p) -> str:
    """How the JSON names an input (A13): repo-relative POSIX for files inside the repo, else the bare file name,
    so the committed report holds no local user folder."""
    p = Path(p).resolve()
    try:
        return p.relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return p.name


def write_atomic(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def find_predictions(models_dir):
    """Latest models/a6/<YYYYMMDD-HHMMSS>/test_human_local/a6_test_human_predictions.parquet."""
    d = Path(models_dir)
    runs = sorted(p for p in d.iterdir() if p.is_dir() and RUN_RX.match(p.name)
                  and (p / "test_human_local/a6_test_human_predictions.parquet").exists()) if d.is_dir() else []
    if not runs:
        raise SystemExit(f"no A6 run with test_human_local predictions under {d}")
    return runs[-1] / "test_human_local/a6_test_human_predictions.parquet"


def run_validator(args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = VL.main(args)
    lines = buf.getvalue().strip().splitlines()
    return rc, lines


# ------------------------------------------------------------------------------------------------ weighted metrics
def boot_counts(strata, n_boot, seed):
    """B x n multiplicities: each stratum is resampled with replacement to its own size (stratified bootstrap)."""
    rng = np.random.default_rng(seed)
    cnt = np.zeros((n_boot, len(strata)))
    for s in sorted(set(strata.tolist())):
        idx = np.flatnonzero(strata == s)
        cnt[:, idx] = rng.multinomial(len(idx), np.full(len(idx), 1.0 / len(idx)), size=n_boot)
    return cnt


def conf_stack(t, p, k, w, cnt):
    """Weighted confusion (rows = reference, columns = prediction): point k x k and bootstrap B x k x k."""
    n = len(t)
    m = np.zeros((n, k * k))
    m[np.arange(n), np.asarray(t, dtype=np.int64) * k + np.asarray(p, dtype=np.int64)] = w
    return m.sum(0).reshape(k, k), (cnt @ m).reshape(len(cnt), k, k)


def prf_stack(conf):
    """Per-class P/R/F1 over the last two axes; F1 = 2TP/(ref+pred), NaN only when a class is absent from both."""
    tp = np.diagonal(conf, axis1=-2, axis2=-1)
    ref, prd = conf.sum(-1), conf.sum(-2)
    with np.errstate(divide="ignore", invalid="ignore"):
        prec = np.where(prd > EPS, tp / prd, np.nan)
        rec = np.where(ref > EPS, tp / ref, np.nan)
        f1 = np.where(ref + prd > EPS, 2 * tp / (ref + prd), np.nan)
    return prec, rec, f1, ref, prd


def nanmean_last(x):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        return np.nanmean(x, axis=-1)


def macro_of(f1, idx):
    return nanmean_last(f1[..., idx]) if len(idx) >= 2 else np.full(f1.shape[:-1], np.nan)


def acc_stack(conf):
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.trace(conf, axis1=-2, axis2=-1) / conf.sum((-2, -1))


def kappa_stack(conf):
    tot = conf.sum((-2, -1))
    with np.errstate(divide="ignore", invalid="ignore"):
        po = np.trace(conf, axis1=-2, axis2=-1) / tot
        pe = (conf.sum(-1) * conf.sum(-2)).sum(-1) / tot ** 2
        return np.where(1 - pe > 1e-9, (po - pe) / (1 - pe), np.nan)


def ratio(num, den):
    num, den = np.asarray(num, dtype=np.float64), np.asarray(den, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(den > EPS, num / den, np.nan)


def head_scores(t, p, k, macro_idx, classes, thin, w, cnt):
    """Eval-view scores of p against the reference t, row weights w, bootstrap multiplicities cnt."""
    pt, bs = conf_stack(t, p, k, w, cnt)
    prec, rec, f1, ref, prd = prf_stack(pt)
    _, _, f1b, _, _ = prf_stack(bs)
    mac_b = macro_of(f1b, macro_idx)
    sel = np.asarray(w) > 0  # raw counts over the rows in scope (a zero weight marks a row outside the subset)
    raw = np.bincount(np.asarray(t)[sel] * k + np.asarray(p)[sel], minlength=k * k).reshape(k, k)
    in_macro = set(np.asarray(macro_idx).tolist())
    res = {"macro_f1": fnum(macro_of(f1, macro_idx)), "macro_f1_ci": C._ci(mac_b),
           "acc": fnum(acc_stack(pt)), "acc_ci": C._ci(acc_stack(bs)),
           "per_class": {c: {"precision": fnum(prec[i]), "recall": fnum(rec[i]), "f1": fnum(f1[i]),
                             "f1_ci": C._ci(f1b[:, i]), "support_w": fnum(ref[i]), "n_pred_w": fnum(prd[i]),
                             "support": int(raw[i].sum()), "n_pred": int(raw[:, i].sum()), "tp": int(raw[i, i]),
                             "in_macro": i in in_macro, "thin": c in thin}
                         for i, c in enumerate(classes)}}
    return res, mac_b


def binary_scores(t, p, w, cnt):
    t, p = np.asarray(t, bool), np.asarray(p, bool)
    a, b, c = w * (t & p), w * (~t & p), w * (t & ~p)
    tp, fp, fn = a.sum(), b.sum(), c.sum()
    tpb, fpb, fnb = cnt @ a, cnt @ b, cnt @ c
    return {"support_w": fnum(tp + fn), "n_pred_w": fnum(tp + fp),
            "precision_w": fnum(ratio(tp, tp + fp)), "precision_w_ci": C._ci(ratio(tpb, tpb + fpb)),
            "recall_w": fnum(ratio(tp, tp + fn)), "recall_w_ci": C._ci(ratio(tpb, tpb + fnb)),
            "f1_w": fnum(ratio(2 * tp, 2 * tp + fp + fn)), "f1_w_ci": C._ci(ratio(2 * tpb, 2 * tpb + fpb + fnb))}


def headline(boot_or_point, heads):
    return nanmean_last(np.stack([boot_or_point[h] for h in heads], axis=-1))


# ------------------------------------------------------------------------------------------------ main
def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--verify-set", default=str(LAB / "verify_set.jsonl"))
    ap.add_argument("--prefill", default=str(LAB / "verify_prefill_opus.jsonl"))
    ap.add_argument("--verified", default=str(LAB / "human_verified.jsonl"))
    ap.add_argument("--blind", default=str(LAB / "human_labels.jsonl"),
                    help="Jyad's earlier blind labels (label mode); optional")
    ap.add_argument("--models-dir", default=str(ROOT / "models/a6"))
    ap.add_argument("--pred", default=None,
                    help="default: the latest models/a6/<run>/test_human_local/a6_test_human_predictions.parquet")
    ap.add_argument("--summary", default=None, help="default: <run>/out/metrics/summary.json of the --pred run")
    ap.add_argument("--out", default=str(ROOT / "reports/human-verification.md"))
    ap.add_argument("--json", default=str(ROOT / "reports/human-verification.json"))
    ap.add_argument("--n-boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--allow-partial", action="store_true", help="score before all reviews are verified")
    a = ap.parse_args(argv)
    t0 = time.time()

    vs_path, pre_path, ver_path = Path(a.verify_set), Path(a.prefill), Path(a.verified)
    for p in (vs_path, pre_path):
        if not p.exists():
            print(f"missing input: {p}")
            return 1
    if not ver_path.exists():
        print(f"{ver_path} does not exist yet: verify first with\n  .venv\\Scripts\\streamlit.exe run "
              "scripts\\label_app.py --server.address localhost -- --verify")
        return 2

    # ---- validation (the same checks as validate_labels.py)
    rc_h, val_h = run_validator(["--human", str(vs_path), str(ver_path)])
    rc_p, val_p = run_validator([str(vs_path), str(pre_path)])
    if rc_h or rc_p:
        print("invalid input, nothing scored:")
        print("  verified: " + "\n  ".join(val_h[:20]))
        print("  prefill:  " + "\n  ".join(val_p[:20]))
        return 1

    schema = json.loads(VL.SCHEMA.read_text(encoding="utf-8"))
    space = C.LabelSpace(schema)
    retired = schema.get("retired_classes", {})
    vset = sorted(read_jsonl(vs_path), key=lambda r: r["verify_idx"])
    vrow = {r["review_uid"]: r for r in vset}
    pre = last_wins(read_jsonl(pre_path))
    ver = last_wins(read_jsonl(ver_path))
    uids_all = [r["review_uid"] for r in vset]
    done = [u for u in uids_all if u in ver]
    n_all, n = len(uids_all), len(done)
    if n == 0:
        print(f"0 / {n_all} reviews verified: nothing to score yet")
        return 2
    partial = n < n_all
    if partial and not a.allow_partial:
        print(f"{n} / {n_all} reviews verified. Finish the VERIFY round, or add --allow-partial for a progress report.")
        return 2

    # ---- design weights: w = N_h / m_h (m_h = verified reviews in stratum h)
    N_h = {}
    for r in vset:
        if N_h.setdefault(r["stratum"], r["N_h"]) != r["N_h"]:
            print(f"verify_set: inconsistent N_h in stratum {r['stratum']}")
            return 1
    strata = np.array([vrow[u]["stratum"] for u in done], dtype=object)
    m_h = Counter(strata.tolist())
    w = np.array([N_h[s] / m_h[s] for s in strata])
    if not partial and not np.allclose(w, [vrow[u]["weight"] for u in done]):
        print("verify_set: stored weights differ from N_h / n_h")
        return 1
    n_pop = int(sum(N_h.values()))
    covered = int(sum(N_h[s] for s in m_h))
    unrepresented = sorted(s for s in N_h if s not in m_h)
    n_eff = float(w.sum() ** 2 / (w ** 2).sum())
    ones = np.ones(n)
    cnt = boot_counts(strata, a.n_boot, a.seed)

    # ---- model predictions (test_human rows only; near-duplicate siblings are ignored)
    pred_path = Path(a.pred) if a.pred else find_predictions(a.models_dir)
    sum_path = Path(a.summary) if a.summary else pred_path.parents[1] / "out/metrics/summary.json"
    pr = pd.read_parquet(pred_path, columns=["review_uid", "split", *HEADS])
    pr = pr[pr["split"] == "test_human"]
    if pr["review_uid"].duplicated().any():
        print(f"{pred_path.name}: duplicate test_human uids")
        return 1
    pmap = {u: vals for u, *vals in pr[["review_uid", *HEADS]].itertuples(index=False, name=None)}
    lost = [u for u in done if u not in pmap]
    if lost:
        print(f"{len(lost)} verified reviews have no test_human prediction in {pred_path.name}")
        return 1
    summ = json.loads(sum_path.read_text(encoding="utf-8")) if sum_path.exists() else None

    def norm(h, v):
        return retired.get(h, {}).get(v, v)

    hum = {h: [norm(h, ver[u][h]) for u in done] for h in HEADS}
    ai = {h: [norm(h, pre[u][h]) for u in done] for h in HEADS}
    mod = {h: [str(pmap[u][j]) for u in done] for j, h in enumerate(HEADS)}

    def ev_codes(h, labels):
        idx = {c: i for i, c in enumerate(space.eval_classes[h])}
        out = []
        for v in labels:
            nat = space.to_native(h, v)
            out.append(idx[space.eval_merge.get(h, {}).get(nat, nat)])
        return np.array(out, dtype=np.int64)

    def sc_codes(h, labels):
        idx = {c: i for i, c in enumerate(space.schema_classes[h])}
        return np.array([idx[v] for v in labels], dtype=np.int64)

    # ================================================================ 1. AI prefill vs Jyad
    key_changed = []
    for u in done:
        hc, ac = norm("competitor", ver[u]["competitor"]), norm("competitor", pre[u]["competitor"])
        kc = False
        if hc != "none" and hc == ac:
            hk, ak = ver[u].get("competitor_app_key"), pre[u].get("competitor_app_key")
            kc = hk != ak or (hk == "other" and other_name(ver[u].get("notes")) != other_name(pre[u].get("notes")))
        key_changed.append(kc)
    key_changed = np.array(key_changed, bool)
    eff = {h: np.array([x != y for x, y in zip(hum[h], ai[h])], bool) for h in HEADS}
    eff["competitor"] = eff["competitor"] | key_changed
    flag_mismatch, no_flags = {h: 0 for h in HEADS}, 0
    for i, u in enumerate(done):
        wc = ver[u].get("was_changed")
        if not isinstance(wc, dict):
            no_flags += 1
            continue
        for h in HEADS:
            flag_mismatch[h] += int(bool(wc.get(h)) != bool(eff[h][i]))

    agreement = {}
    for h in HEADS:
        k = len(space.schema_classes[h])
        t, p = sc_codes(h, hum[h]), sc_codes(h, ai[h])
        same = (~eff[h]).astype(np.float64)
        cw, cwb = conf_stack(t, p, k, w, cnt)
        cu, _ = conf_stack(t, p, k, ones, cnt[:0])
        pairs = Counter((x, y) for x, y in zip(ai[h], hum[h]) if x != y).most_common(5)
        agreement[h] = {
            "changed": int(eff[h].sum()), "changed_class": int(sum(x != y for x, y in zip(hum[h], ai[h]))),
            "kept_raw": fnum(same.mean()), "kept_w": fnum((w * same).sum() / w.sum()),
            "kept_w_ci": C._ci(ratio(cnt @ (w * same), cnt @ w)),
            "kappa_raw": fnum(kappa_stack(cu)), "kappa_w": fnum(kappa_stack(cw)), "kappa_w_ci": C._ci(kappa_stack(cwb)),
            "top_changes": [{"ai": x, "jyad": y, "n": c} for (x, y), c in pairs],
            "flag_mismatch": flag_mismatch[h], "ai_single_class": len(set(ai[h])) == 1}
    agreement["competitor"]["target_app_changed_same_class"] = int(key_changed.sum())
    anych = np.any(np.stack([eff[h] for h in HEADS]), axis=0)
    allok = (~anych).astype(np.float64)
    review_level = {"all_kept_raw": fnum(allok.mean()), "all_kept_w": fnum((w * allok).sum() / w.sum()),
                    "all_kept_w_ci": C._ci(ratio(cnt @ (w * allok), cnt @ w)),
                    "n_reviews_changed": int(anych.sum()),
                    "n_answers_changed": int(sum(eff[h].sum() for h in HEADS)), "n_answers": 6 * n}
    ai_amb = np.array([bool(pre[u].get("ambiguous")) for u in done])
    hu_amb = np.array([bool(ver[u].get("ambiguous")) for u in done])
    by_ai_unsure = {}
    for name, msk in (("ai_unsure", ai_amb), ("ai_sure", ~ai_amb)):
        by_ai_unsure[name] = {"n": int(msk.sum()),
                              "reviews_changed": fnum(anych[msk].mean()) if msk.any() else None,
                              "changed_by_head": {h: int(eff[h][msk].sum()) for h in HEADS}}
    group = np.array([s.split(":")[0] for s in strata], dtype=object)
    by_group = {g: {"n": int((group == g).sum()), "reviews_changed": fnum(anych[group == g].mean())}
                for g in ("kw", "jyad", "app") if (group == g).any()}
    unsure = {"jyad_unsure_raw": fnum(hu_amb.mean()), "jyad_unsure_w": fnum((w * hu_amb).sum() / w.sum()),
              "crosstab": {"ai_unsure_and_jyad_unsure": int((ai_amb & hu_amb).sum()),
                           "ai_unsure_only": int((ai_amb & ~hu_amb).sum()),
                           "jyad_unsure_only": int((~ai_amb & hu_amb).sum()),
                           "neither": int((~ai_amb & ~hu_amb).sum())}}
    comp_flip = {"none_to_comparison": int(sum(x == "none" and y != "none"
                                               for x, y in zip(ai["competitor"], hum["competitor"]))),
                 "comparison_to_none": int(sum(x != "none" and y == "none"
                                               for x, y in zip(ai["competitor"], hum["competitor"])))}

    # ================================================================ 2. blind labels (anchoring probe)
    blind_path = Path(a.blind)
    blind = last_wins(read_jsonl(blind_path)) if blind_path.exists() else {}
    bl_uids = [u for u in done if u in blind]
    pat_names = ["all three agree", "AI differed from his blind answer, he kept his own",
                 "AI differed from his blind answer, he took the AI answer",
                 "AI matched his blind answer, he changed it", "three different answers"]
    patterns = {h: Counter() for h in HEADS}
    for u in bl_uids:
        for h in HEADS:
            if blind[u].get(h) is None:
                continue
            b, p_, v = norm(h, blind[u][h]), norm(h, pre[u][h]), norm(h, ver[u][h])
            if b == p_ == v:
                key = pat_names[0]
            elif b != p_ and v == b:
                key = pat_names[1]
            elif b != p_ and v == p_:
                key = pat_names[2]
            elif b == p_:
                key = pat_names[3]
            else:
                key = pat_names[4]
            patterns[h][key] += 1
    blind_res = {"n_reviews": len(bl_uids), "file": blind_path.name if blind_path.exists() else None,
                 "patterns_total": {k: int(sum(patterns[h][k] for h in HEADS)) for k in pat_names},
                 "patterns_by_head": {h: {k: int(patterns[h][k]) for k in pat_names} for h in HEADS}}

    # ================================================================ 3. A6 vs human (and the paired label effect)
    thin = {h: {c for (hh, c) in space.thin if hh == h} for h in HEADS}
    na_mask = (~hu_amb).astype(np.float64)
    comps = {"model_vs_human_w": ("hum", "mod", w), "model_vs_human_u": ("hum", "mod", ones),
             "model_vs_prefill_w": ("ai", "mod", w), "prefill_vs_human_w": ("hum", "ai", w),
             "model_vs_human_w_not_unsure": ("hum", "mod", w * na_mask)}
    labels = {"hum": hum, "ai": ai, "mod": mod}
    codes = {(src, h): ev_codes(h, labels[src][h]) for src in labels for h in HEADS}
    scores, boots, points = {}, {}, {}
    for cname, (ref, prd, ww) in comps.items():
        scores[cname], boots[cname], points[cname] = {}, {}, {}
        for h in HEADS:
            res, mac_b = head_scores(codes[(ref, h)], codes[(prd, h)], len(space.eval_classes[h]),
                                     space.macro_eval_idx[h], space.eval_classes[h], thin[h], ww, cnt)
            scores[cname][h], boots[cname][h] = res, mac_b
            points[cname][h] = np.nan if res["macro_f1"] is None else res["macro_f1"]
        for tag, hh in (("headline", space.headline_heads), ("four_head", FOUR)):
            scores[cname][tag] = {"value": fnum(headline(points[cname], hh)),
                                  "ci": C._ci(headline(boots[cname], hh)), "heads": list(hh)}
    effect = {}
    for h in HEADS + ["headline", "four_head"]:
        if h in HEADS:
            d_pt = points["model_vs_human_w"][h] - points["model_vs_prefill_w"][h]
            d_b = boots["model_vs_human_w"][h] - boots["model_vs_prefill_w"][h]
        else:
            hh = space.headline_heads if h == "headline" else FOUR
            d_pt = headline(points["model_vs_human_w"], hh) - headline(points["model_vs_prefill_w"], hh)
            d_b = headline(boots["model_vs_human_w"], hh) - headline(boots["model_vs_prefill_w"], hh)
        fin = d_b[np.isfinite(d_b)]
        effect[h] = {"diff": fnum(d_pt), "ci": C._ci(d_b), "p_gt_0": fnum((fin > 0).mean()) if len(fin) else None}

    silver = {}
    if summ:
        st_ = summ["final_run_metrics"]["test"]
        sna = summ["final_run_metrics"].get("test_non_ambiguous", {})
        silver = {"n": st_["n"], "headline": st_["headline"], "headline_ci": st_.get("headline_ci"),
                  "four_head": fnum(np.mean([st_["heads"][h]["macro_f1"] for h in FOUR])),
                  "four_head_ci": SILVER_FOUR_CI, "four_head_ci_source": "AUDIT-F section 2 (test_silver bootstrap)",
                  "non_ambiguous": {"n": sna.get("n"), "headline": sna.get("headline"), "ci": sna.get("headline_ci")},
                  "heads": {h: {"macro_f1": st_["heads"][h]["macro_f1"], "ci": st_["heads"][h].get("macro_f1_ci"),
                                "acc": st_["heads"][h].get("acc_eval")} for h in HEADS}}

    # ================================================================ 4. rare classes
    cv = (summ or {}).get("cv_thin", {})

    def cv_ref(spec):
        if not spec or not cv:
            return None
        kind, key = spec
        if kind == "thin":
            r = cv.get("thin_classes", {}).get(key)
        elif kind == "diag":
            r = cv.get("diagnostics_binary", {}).get(key)
        else:
            hh, c = key.split(":")
            r = cv.get("all_classes_oof", {}).get("heads", {}).get(hh, {}).get("per_class", {}).get(c)
        return None if r is None else {"precision": r.get("precision"), "recall": r.get("recall"),
                                       "support": r.get("support"), "n": cv.get("n_oof")}

    rare = []
    for key, label, h, pos, scls, cvspec in RARE:
        posset = (set(space.native[h]) - {"none"}) if pos == ["*"] else set(pos)
        t = np.array([space.to_native(h, v) in posset for v in hum[h]])
        p = np.array([space.to_native(h, v) in posset for v in mod[h]])
        q = np.array([space.to_native(h, v) in posset for v in ai[h]])
        rep = C.binary_report(t, p, n_boot=0)
        row = {"key": key, "name": label, "head": h, "classes": sorted(posset), "support": rep["support"],
               "ai_prefill_pos": int(q.sum()), "n_pred": rep["n_pred"], "tp": rep["tp"], "fp": rep["fp"],
               "fn": rep["fn"], "precision": fnum(rep["precision"]), "precision_ci": rep["precision_ci"],
               "recall": fnum(rep["recall"]), "recall_ci": rep["recall_ci"], "thin": rep["support"] < THIN_N,
               **binary_scores(t, p, w, cnt)}
        if summ and scls:
            sp = summ["final_run_metrics"]["test"]["heads"][h]["per_class"].get(scls)
            row["silver_test"] = None if sp is None else {"precision": sp.get("precision"), "recall": sp.get("recall"),
                                                          "support": sp.get("support")}
        row["cv_oof"] = cv_ref(cvspec)
        rare.append(row)

    # ================================================================ outputs
    saved = sorted(str(ver[u].get("saved_at", "")) for u in done if ver[u].get("saved_at"))
    annot = sorted({str(ver[u].get("annotator", "?")) for u in done})
    pref_names = sorted({str(ver[u].get("prefill")) for u in done if ver[u].get("prefill")})
    result = {
        "version": VERSION, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "status": {"verified": n, "of": n_all, "partial": partial, "annotators": annot,
                   "first_saved": saved[0] if saved else None, "last_saved": saved[-1] if saved else None,
                   "prefill_named_in_records": pref_names},
        "inputs": {"verify_set": shown_path(vs_path), "prefill": shown_path(pre_path), "verified": shown_path(ver_path),
                   "blind": shown_path(blind_path), "predictions": shown_path(pred_path), "summary": shown_path(sum_path),
                   "sha256": {k: C.sha256_file(p) for k, p in (("verify_set", vs_path), ("prefill", pre_path),
                                                               ("verified", ver_path), ("predictions", pred_path))}},
        "validation": {"verified": val_h, "prefill": val_p},
        "design": {"population": n_pop, "covered": covered, "unrepresented_strata": unrepresented,
                   "n_eff_kish": n_eff, "weight_min": fnum(w.min()), "weight_max": fnum(w.max()),
                   "n_boot": a.n_boot, "seed": a.seed,
                   "strata": {s: {"N": int(N_h[s]), "m": int(m_h.get(s, 0)),
                                  "weight": fnum(N_h[s] / m_h[s]) if m_h.get(s) else None} for s in sorted(N_h)}},
        "agreement": agreement, "review_level": review_level, "by_ai_unsure": by_ai_unsure, "by_group": by_group,
        "unsure": unsure, "competitor_flips": comp_flip, "flags_missing": no_flags, "blind_check": blind_res,
        "scores": scores, "label_effect": effect, "silver": silver, "rare": rare,
        "label_space": {"eval_merge": space.eval_merge, "thin": [list(t) for t in space.thin],
                        "headline_heads": space.headline_heads, "four_head": FOUR},
    }
    md = render(result, space, pred_path, sum_path)
    write_atomic(a.json, json.dumps(C.clean_nan(result), ensure_ascii=False, indent=1) + "\n")
    write_atomic(a.out, md)
    hl = scores["model_vs_human_w"]["headline"]
    print(f"VERIFY score{' (PARTIAL)' if partial else ''}: {n}/{n_all} verified | A6 headline (weighted) "
          f"{f3(hl['value'])}{ci3(hl['ci'])} vs test_silver {f3(silver.get('headline'))} | 4-head "
          f"{f3(scores['model_vs_human_w']['four_head']['value'])} | all 6 AI answers kept "
          f"{pc(review_level['all_kept_w'])} (weighted) | {time.time() - t0:.1f}s")
    print(f"-> {a.out}\n-> {a.json}")
    return 0


# ------------------------------------------------------------------------------------------------ report
def render(r, space, pred_path, sum_path):
    st_, d, sc, sil = r["status"], r["design"], r["scores"], r["silver"]
    mh, mu, mp, ph = (sc["model_vs_human_w"], sc["model_vs_human_u"], sc["model_vs_prefill_w"],
                      sc["prefill_vs_human_w"])
    L = ["# Human verification of the A6 test set (VERIFY round)", "",
         f"Generated {r['generated_at']} by `scripts/score_verified.py` ({r['version']}). The script reads labels "
         "and model predictions only: no review text and no notes.", ""]
    if st_["partial"]:
        L += [f"> **PARTIAL RESULT: {st_['verified']} / {st_['of']} reviews verified.** Weights are N_h / m_h over "
              f"the verified reviews; they cover {d['covered']} of the {d['population']} test_human reviews"
              + (f" (strata with no verified review yet: {', '.join(d['unrepresented_strata'])})"
                 if d["unrepresented_strata"] else "") + ". Do not quote these numbers as final.", ""]
    first = (st_["first_saved"] or "?")[:10]
    last = (st_["last_saved"] or "?")[:10]
    L += [f"- **Verified:** {st_['verified']} / {st_['of']} reviews by {', '.join(st_['annotators'])} "
          f"({first} to {last}).",
          f"- **AI prefill:** `{Path(r['inputs']['prefill']).name}` (Claude Opus, rubric v{space.schema_version}). "
          "Jyad saw these answers first and clicked ✓ All correct or fixed a question.",
          f"- **Model:** A6 predictions `{pred_path.name}` (run folder `{pred_path.parents[1].name}`), "
          "test_human rows only.",
          f"- **Silver numbers:** `out/metrics/{sum_path.name}` of run folder `{sum_path.parents[2].name}`"
          + (" (the same run)." if sum_path.parents[2] == pred_path.parents[1] else "."),
          f"- **Validation:** verified labels: {r['validation']['verified'][0] if r['validation']['verified'] else '?'}"
          f"; prefill: {r['validation']['prefill'][0] if r['validation']['prefill'] else '?'}."]
    named = st_["prefill_named_in_records"]
    if named and named != [Path(r["inputs"]["prefill"]).name]:
        L += [f"- **Warning:** the verified records name prefill file(s) {', '.join(named)}, but this report "
              f"compares with `{Path(r['inputs']['prefill']).name}`."]
    L += ["",
          "> **Human-verified, not blind gold.** Jyad judged each review with the AI answers on screen. People "
          "tend to accept an answer they are shown (anchoring), so these labels lean towards the Opus prefill. "
          "Read the agreement in section 2 as an upper bound. Scores against these labels may be a little "
          "optimistic for any model that makes the same mistakes as Opus, and the A6 model was trained on Opus "
          "labels. Section 3 has a small blind check.", ""]

    sv = sil or {}
    hl_rows = [
        ["A6 headline macro-F1 (5 heads)", f3(mh["headline"]["value"]) + ci3(mh["headline"]["ci"]),
         f3(mu["headline"]["value"]) + ci3(mu["headline"]["ci"]),
         f3(sv.get("headline")) + ci3(sv.get("headline_ci"))],
        ["A6 4-head mean (no Sharia/fees)", f3(mh["four_head"]["value"]) + ci3(mh["four_head"]["ci"]),
         f3(mu["four_head"]["value"]) + ci3(mu["four_head"]["ci"]),
         f3(sv.get("four_head")) + ci3(sv.get("four_head_ci"))],
        ["A6 headline, reviews Jyad did not mark Unsure",
         f3(sc["model_vs_human_w_not_unsure"]["headline"]["value"])
         + ci3(sc["model_vs_human_w_not_unsure"]["headline"]["ci"]), "",
         (f3(sv["non_ambiguous"]["headline"]) + ci3(sv["non_ambiguous"]["ci"])
          + f" (non-ambiguous, n = {sv['non_ambiguous']['n']})") if sv.get("non_ambiguous") else "n/a"],
        ["Reviews where Jyad kept all 6 AI answers",
         pc(r["review_level"]["all_kept_w"]) + cipc(r["review_level"]["all_kept_w_ci"]),
         pc(r["review_level"]["all_kept_raw"]), "—"],
    ]
    L += ["## Headline", ""]
    L += table(["Measure", f"Weighted to the {d['population']} test_human reviews [95% CI]",
                f"Unweighted, the {st_['verified']} verified [95% CI]",
                f"test_silver (n = {sv.get('n', '?')}, Opus labels) [95% CI]"], hl_rows)
    L += ["", f"The silver 4-head CI is quoted from {sv.get('four_head_ci_source', 'AUDIT-F')}." if sv else "", ""]

    # 1. design
    strata = d["strata"]
    grp = {"kw": [s for s in strata if s == "kw"], "jyad": [s for s in strata if s == "jyad"],
           "app": [s for s in strata if s.startswith("app:")]}
    rows = []
    for g, label in (("kw", "Keyword-flagged (SAMA/complaint, riba/halal, fees, quitting, competitors)"),
                     ("jyad", "Jyad's earlier blind reviews (not keyword-flagged)"),
                     ("app", f"App strata ({len(grp['app'])} apps, random within each app)")):
        ss = grp[g]
        if not ss:
            continue
        N = sum(strata[s]["N"] for s in ss)
        m = sum(strata[s]["m"] for s in ss)
        ws = [strata[s]["weight"] for s in ss if strata[s]["weight"]]
        wtxt = (f"{min(ws):.2f}" if ws and min(ws) == max(ws) else f"{min(ws):.2f} to {max(ws):.2f}") if ws else "n/a"
        rows.append([label, N, m, wtxt])
    L += ["## 1. What was verified", ""]
    L += table(["Stratum", f"Reviews in test_human (of {d['population']})", "Verified", "Weight N_h / m_h"], rows)
    L += ["",
          "- Weighted numbers estimate the score on all test_human reviews, which are stratified by app and stars "
          "like test_silver. Each verified review stands for N_h / m_h reviews of its stratum. Unweighted numbers "
          "describe the verified reviews as drawn; keyword-flagged reviews are over-represented there on purpose.",
          f"- Weights run from {f3(d['weight_min'])} to {f3(d['weight_max'])}; Kish effective sample size "
          f"{d['n_eff_kish']:.1f}.",
          f"- 95% CIs: stratified bootstrap, {d['n_boot']} resamples, seed {d['seed']}; rows are resampled inside "
          "each stratum, including the fully taken keyword and Jyad strata (the reviews are treated as a sample "
          "of all app reviews). Precision/recall counts use Wilson intervals.",
          "- Scores use the A6 evaluation view, as for test_silver: unmet SME tools → other need; praises + prefers "
          "→ any comparison; quit + considering → exit intent. Thin classes (SAMA, Sharia concern, considering, "
          "prefers) stay out of the macro averages and are reported in section 5. Escalation has no macro-F1 "
          "because only `none` is left.", ""]

    # 2. agreement
    ag = r["agreement"]
    rows = []
    for h in HEADS:
        x = ag[h]
        tops = "; ".join(f"{t['ai']} → {t['jyad']} ({t['n']})" for t in x["top_changes"][:3]) or "—"
        rows.append([NAME[h], f"{x['changed']} / {st_['verified']}", pc(x["kept_raw"]),
                     pc(x["kept_w"]) + cipc(x["kept_w_ci"]), f3(x["kappa_raw"]),
                     f3(x["kappa_w"]) + ci3(x["kappa_w_ci"]), tops])
    rl = r["review_level"]
    rows.append(["**All 6 answers kept**", f"{rl['n_reviews_changed']} / {st_['verified']} reviews changed",
                 pc(rl["all_kept_raw"]), pc(rl["all_kept_w"]) + cipc(rl["all_kept_w_ci"]), "", "", ""])
    L += ["## 2. How often Jyad changed the AI prefill", ""]
    L += table(["Question", "Changed", "Kept (unweighted)", "Kept (weighted) [95% CI]", "Cohen's κ",
                "κ weighted [95% CI]", "Most common changes (AI → Jyad)"], rows)
    bu, cf = r["by_ai_unsure"], r["competitor_flips"]
    fm = sum(ag[h]["flag_mismatch"] for h in HEADS)
    L += ["",
          f"- {rl['n_answers_changed']} of {rl['n_answers']} answers changed. Kappa is n/a or 0 when one side uses "
          "a single class" + ("; the AI prefill gave one answer to every review on: "
                              + ", ".join(NAME[h] for h in HEADS if ag[h]["ai_single_class"])
                              + ", so read those rows by their counts." if any(ag[h]["ai_single_class"] for h in HEADS)
                              else "."),
          f"- Competitor: {cf['none_to_comparison']} reviews went from none to a comparison, "
          f"{cf['comparison_to_none']} from a comparison to none, and in {ag['competitor']['target_app_changed_same_class']}"
          " the class stayed but the target app changed (counted as a change above).",
          f"- Reviews the AI marked unsure (n = {bu['ai_unsure']['n']}): Jyad changed at least one answer in "
          f"{pc(bu['ai_unsure']['reviews_changed'])}; other reviews (n = {bu['ai_sure']['n']}): "
          f"{pc(bu['ai_sure']['reviews_changed'])}. The app showed an 'AI found this hard to call' note on the "
          "unsure ones.",
          "- By stratum: " + "; ".join(f"{g} (n = {v['n']}) {pc(v['reviews_changed'])} of reviews changed"
                                       for g, v in r["by_group"].items()) + ".",
          f"- Jyad ticked Unsure on {pc(r['unsure']['jyad_unsure_raw'])} of reviews "
          f"({pc(r['unsure']['jyad_unsure_w'])} weighted); both he and the AI were unsure on "
          f"{r['unsure']['crosstab']['ai_unsure_and_jyad_unsure']}.",
          "- The stored was_changed flags agree with the label differences" + (
              "." if fm == 0 and not r["flags_missing"] else
              f": NO, {fm} head-level mismatches and {r['flags_missing']} records without flags (check the prefill "
              "file was not changed during the round)."), ""]

    # 3. blind check
    b = r["blind_check"]
    L += ["## 3. Blind check: Jyad's earlier labels on the same reviews", ""]
    if b["n_reviews"]:
        tot = 6 * b["n_reviews"]
        L += [f"Jyad labeled {b['n_reviews']} of these reviews blind (no AI answer shown) in `{b['file']}` before "
              "the VERIFY round. Comparing his blind answer, the AI answer and his verified answer per question "
              f"({b['n_reviews']} × 6 = {tot} answers):", ""]
        L += table(["Pattern", "Answers"], [[k, v] for k, v in b["patterns_total"].items()])
        L += ["", "'He took the AI answer' is where anchoring would show (or a second thought). The sample is tiny: "
              "descriptive only.", ""]
    else:
        L += ["No blind labels overlap the verified reviews, so there is no blind check.", ""]

    # 4. model vs human
    rows = []
    for h in HEADS:
        s_h = (sv.get("heads") or {}).get(h, {})
        dv = (mh[h]["macro_f1"] - s_h["macro_f1"]) if isnum(mh[h]["macro_f1"]) and isnum(s_h.get("macro_f1")) else None
        rows.append([NAME[h], f3(mh[h]["macro_f1"]) + ci3(mh[h]["macro_f1_ci"]),
                     f3(mu[h]["macro_f1"]) + ci3(mu[h]["macro_f1_ci"]), pc(mh[h]["acc"]),
                     f3(s_h.get("macro_f1")) + ci3(s_h.get("ci")), (f"{dv:+.3f}" if dv is not None else "n/a")])
    for tag, label in (("headline", "**Headline (5 heads)**"), ("four_head", "**4-head mean (no Sharia/fees)**")):
        sval = sv.get("headline") if tag == "headline" else sv.get("four_head")
        sci = sv.get("headline_ci") if tag == "headline" else sv.get("four_head_ci")
        dv = mh[tag]["value"] - sval if isnum(mh[tag]["value"]) and isnum(sval) else None
        rows.append([label, f3(mh[tag]["value"]) + ci3(mh[tag]["ci"]), f3(mu[tag]["value"]) + ci3(mu[tag]["ci"]),
                     "", f3(sval) + ci3(sci), (f"{dv:+.3f}" if dv is not None else "n/a")])
    L += ["## 4. A6 model vs the human-verified labels", ""]
    L += table(["Question", "Macro-F1 weighted [95% CI]", "Macro-F1 unweighted [95% CI]", "Accuracy (weighted)",
                f"test_silver macro-F1 (n = {sv.get('n', '?')}) [95% CI]", "Human-verified − silver"], rows)
    L += ["", "The silver and human-verified CIs come from different reviews, so compare them by overlap only. "
          "The table below removes that sampling difference: the same reviews scored against the Opus prefill and "
          "against Jyad's labels, with paired resamples.", ""]
    rows = []
    for h in HEADS + ["headline", "four_head"]:
        e = r["label_effect"][h]
        if h in HEADS:
            label, a_h, a_p, p_h = NAME[h], mh[h]["macro_f1"], mp[h]["macro_f1"], ph[h]["macro_f1"]
            p_ci = ph[h]["macro_f1_ci"]
        else:
            label = "**Headline (5 heads)**" if h == "headline" else "**4-head mean**"
            a_h, a_p, p_h, p_ci = mh[h]["value"], mp[h]["value"], ph[h]["value"], ph[h]["ci"]
        rows.append([label, f3(a_h), f3(a_p), (f"{e['diff']:+.3f}" if isnum(e["diff"]) else "n/a") + ci3(e["ci"]),
                     pc(e["p_gt_0"], 0) if isnum(e["p_gt_0"]) else "n/a", f3(p_h) + ci3(p_ci)])
    L += table(["Question", "A6 vs Jyad (weighted)", "A6 vs Opus prefill, same reviews", "Label effect [95% CI]",
                "Share of resamples > 0", "Opus prefill vs Jyad (weighted) [95% CI]"], rows)
    L += ["", "- Label effect = macro-F1 against Jyad minus macro-F1 against the Opus prefill on the same reviews. "
          "Negative: Jyad's fixes moved labels away from A6's answers, so Opus-style (silver) labels flatter the "
          "model. Positive: A6 agrees with Jyad more than with Opus.",
          "- 'Opus prefill vs Jyad' scores the AI annotator itself against the human; it is inflated by anchoring.",
          ""]

    # 5. rare classes
    rows = []
    for x in r["rare"]:
        nat = "none" if x["support"] == 0 else ""
        st_ref = x.get("silver_test")
        cvr = x.get("cv_oof")
        rows.append([
            x["name"] + (" ⚠ thin" if x["thin"] else ""),
            f"{x['support']} (≈{x['support_w']:.0f} of {d['population']})" if isnum(x["support_w"]) else str(x["support"]),
            x["ai_prefill_pos"], x["n_pred"], x["tp"],
            (f3(x["precision"]) + ci3(x["precision_ci"])) if x["n_pred"] else "n/a (never predicted)",
            (f3(x["recall"]) + ci3(x["recall_ci"])) if x["support"] else f"n/a ({nat} in the labels)",
            f3(x["precision_w"]) + ci3(x["precision_w_ci"]), f3(x["recall_w"]) + ci3(x["recall_w_ci"]),
            (f"{f3(st_ref['precision'])} / {f3(st_ref['recall'])} ({st_ref['support']})" if st_ref else "—"),
            (f"{f3(cvr['precision'])} / {f3(cvr['recall'])} ({cvr['support']})" if cvr else "—")])
    L += ["## 5. Rare classes (one-vs-rest, A6 vs Jyad)", ""]
    L += table(["Signal", "Jyad positives (≈ in test_human)", "AI prefill positives", "A6 predicted", "Both",
                "Precision [Wilson]", "Recall [Wilson]", "Precision weighted [CI]", "Recall weighted [CI]",
                f"test_silver P / R (support, n = {sv.get('n', '?')})", "CV out-of-fold P / R (support, n = 4,600)"],
                rows)
    L += ["", f"- ⚠ thin = fewer than {THIN_N} human positives: descriptive only; the CIs are very wide.",
          "- test_human was sampled by app and stars, not by signal, so it holds few rare positives. The A5e keyword "
          "scan found no test_human review naming SAMA or another outside authority, so SAMA will most likely have "
          "no positives (recall n/a).",
          "- CV out-of-fold numbers come from the training pool, which was enriched for rare classes: precision "
          "there is higher than in the population, and recall is the more transferable number.", ""]

    # 6. per-class detail
    L += ["## 6. Per-class detail (A6 vs Jyad, evaluation view, weighted)", ""]
    for h in HEADS:
        rows = []
        for c, x in mh[h]["per_class"].items():
            mark = "" if x["in_macro"] else (" (thin)" if x["thin"] else "")
            rows.append([c + mark, f"{x['support']} / {x['support_w']:.1f}" if isnum(x["support_w"]) else x["support"],
                         x["n_pred"], x["tp"], f3(x["precision"]), f3(x["recall"]), f3(x["f1"]) + ci3(x["f1_ci"])])
        L += [f"**{NAME[h]}** (`{h}`)", ""]
        L += table(["Class", "Jyad support (raw / weighted)", "A6 predicted", "Both", "Precision", "Recall",
                    "F1 [95% CI]"], rows)
        L += [""]

    # 7. reproducibility
    rows = [[k, f"`{Path(r['inputs'][k]).name}`", f"`{v[:16]}`"] for k, v in r["inputs"]["sha256"].items()]
    L += ["## 7. Inputs and reproducibility", ""]
    L += table(["Input", "File", "sha256 (first 16)"], rows)
    L += ["", "Re-run: `.venv\\Scripts\\python.exe -I -X utf8 scripts\\score_verified.py`"
          + (" --allow-partial" if st_["partial"] else "") + ". All numbers are also in `human-verification.json`.",
          ""]
    return "\n".join(L)


if __name__ == "__main__":
    sys.exit(main())
