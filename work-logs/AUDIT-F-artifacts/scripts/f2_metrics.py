"""AUDIT-F step 2: independent recomputation of A6 test_silver metrics from saved logits (no A6 code imported).

Uses sklearn for F1, an explicit per-bin loop for ECE, its own eval-view mapping built from label_schema.json and
its own bootstrap (different RNG seed), plus an exact replay of A6's bootstrap indices (seed 12345) for equality.
"""
import sys, json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import f1_score, precision_recall_fscore_support

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r".")
RUN = ROOT / "models/a6/20261223-071506"
SCR = Path(__file__).parent
schema = json.loads((ROOT / "data/processed/labeling/label_schema.json").read_text(encoding="utf-8"))
HEADS = [h["id"] for h in schema["heads"]]
cfg = json.loads((RUN / "out/model/a6_config.json").read_text(encoding="utf-8"))
NATIVE = cfg["heads"]  # native output order of the model (schema order minus sme)
# independent eval view (from the brief / AUDIT-L section 8)
MERGE = {"unmet_need": {"sme_merchant_tools": "other_need"},
         "competitor": {"praises_or_moving_to_competitor": "any_comparison", "prefers_this_over_competitor": "any_comparison"},
         "churn_intent": {"active_quit": "exit_intent", "considering_switch": "exit_intent"}}
EXCL = {"escalation": {"mentions_sama_or_formal_complaint"}, "sharia_fee_transparency": {"sharia_compliance_concern"}}


def ev_name(h, c):
    return MERGE.get(h, {}).get(c, c)


def macro_classes(h):
    cl = []
    for c in [c["id"] for c in next(x for x in schema["heads"] if x["id"] == h)["classes"]]:
        e = ev_name(h, c)
        if e not in cl and e not in EXCL.get(h, set()):
            cl.append(e)
    return cl


MACRO = {h: macro_classes(h) for h in HEADS}
HEADLINE = [h for h in HEADS if len(MACRO[h]) >= 2]
print("macro classes:", json.dumps(MACRO, ensure_ascii=False))
print("headline heads:", HEADLINE)


def to_eval(h, idx):
    return np.array([ev_name(h, NATIVE[h][i]) for i in idx], dtype=object)


def head_macro(h, yt, yp):
    labs = MACRO[h]
    return f1_score(yt, yp, labels=labs, average="macro", zero_division=np.nan)


def softmax(z, T=1.0):
    z = np.asarray(z, np.float64) / T
    z = z - z.max(1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def ece_loop(P, y, nb=15):
    conf = P.max(1)
    pred = P.argmax(1)
    tot = 0.0
    for b in range(nb):
        lo, hi = b / nb, (b + 1) / nb
        m = (conf >= lo) & ((conf < hi) if b < nb - 1 else (conf <= 1.0))
        if m.sum():
            tot += m.sum() / len(y) * abs((pred[m] == y[m]).mean() - conf[m].mean())
    return tot


def nll(P, y):
    return float(-np.log(np.clip(P[np.arange(len(y)), y], 1e-12, 1)).mean())


def fit_T(z, y):
    from scipy.optimize import minimize_scalar
    z = np.asarray(z, np.float64)
    f = lambda T: nll(softmax(z, T), y)
    grid = np.exp(np.linspace(np.log(0.05), np.log(20), 400))
    vals = np.array([f(t) for t in grid])
    t0 = grid[vals.argmin()]
    r = minimize_scalar(f, bounds=(max(0.05, t0 / 1.1), min(20, t0 * 1.1)), method="bounded")
    return float(r.x)


def load_run(name):
    z = np.load(RUN / "runs" / name / "preds.npz")
    return z


# ------------------------------------------------------------------ selected run
sel = json.loads((RUN / "out/metrics/selection.json").read_text(encoding="utf-8"))
fr = json.loads((RUN / "runs" / sel["final_run"] / "metrics.json").read_text(encoding="utf-8"))
z = load_run(sel["final_run"])
temps = cfg["temperatures"]
res = {"heads": {}}
yE, pE = {}, {}
for h in HEADS:
    lt, yt = z[f"logit_test__{h}"], z[f"y_test__{h}"]
    lv, yv = z[f"logit_val__{h}"], z[f"y_val__{h}"]
    P0, P1 = softmax(lt, 1.0), softmax(lt, temps[h])
    pred = lt.argmax(1)
    yE[h], pE[h] = to_eval(h, yt), to_eval(h, pred)
    mac = head_macro(h, yE[h], pE[h]) if h in HEADLINE else float("nan")
    Tm = fit_T(lv, yv)
    r = {"macro": mac, "A6_macro": fr["test"]["heads"][h]["macro_f1"],
         "acc_eval": float((yE[h] == pE[h]).mean()), "A6_acc_eval": fr["test"]["heads"][h]["acc_eval"],
         "ece_before": ece_loop(P0, yt), "A6_ece_before": fr["test_uncalibrated"]["heads"][h]["ece"],
         "ece_after": ece_loop(P1, yt), "A6_ece_after": fr["test"]["heads"][h]["ece"],
         "nll_before": nll(P0, yt), "A6_nll_before": fr["test_uncalibrated"]["heads"][h]["nll"],
         "nll_after": nll(P1, yt), "A6_nll_after": fr["test"]["heads"][h]["nll"],
         "T_A6": temps[h], "T_fitted_A6": fr["temperatures_fitted"][h], "T_refit_audit": Tm,
         "val_nll_T1": nll(softmax(lv, 1), yv), "val_nll_Tfit": nll(softmax(lv, Tm), yv)}
    res["heads"][h] = r
    print(h, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
hl = np.nanmean([res["heads"][h]["macro"] for h in HEADLINE])
print("headline audit", round(hl, 6), "A6", round(fr["test"]["headline"], 6))
amb = z["amb_test"].astype(bool)
hl_na = np.nanmean([head_macro(h, yE[h][~amb], pE[h][~amb]) for h in HEADLINE])
print("non-ambiguous headline audit", round(hl_na, 6), "A6", round(fr["test_non_ambiguous"]["headline"], 6), "n", (~amb).sum())
print("per-head non-amb:", {h: round(head_macro(h, yE[h][~amb], pE[h][~amb]), 4) for h in HEADLINE},
      "A6:", {h: round(fr["test_non_ambiguous"]["heads"][h]["macro_f1"], 4) for h in HEADLINE})

# per-class P/R/F1 (eval view) vs A6
mism = 0
for h in HEADS:
    labs = list(dict.fromkeys([ev_name(h, c) for c in NATIVE[h]] + [ev_name(h, "sme_merchant_tools")] if h == "unmet_need" else [ev_name(h, c) for c in NATIVE[h]]))
    p, r_, f, s = precision_recall_fscore_support(yE[h], pE[h], labels=labs, zero_division=np.nan)
    for i, c in enumerate(labs):
        a6 = fr["test"]["heads"][h]["per_class"].get(c)
        if a6 is None:
            continue
        for k, v in (("precision", p[i]), ("recall", r_[i]), ("f1", f[i])):
            av = a6[k]
            if not ((av is None and not np.isfinite(v)) or (av is not None and np.isfinite(v) and abs(av - v) < 1e-9)):
                mism += 1
                print("per-class mismatch", h, c, k, av, v)
        if a6["support"] != s[i]:
            mism += 1
            print("support mismatch", h, c, a6["support"], s[i])
print("per-class mismatches vs A6:", mism)

# ------------------------------------------------------------------ bootstrap: exact replay + independent
n = len(z["uid_test"])
def boot(seed, B=2000, rows=None):
    rows = np.arange(n) if rows is None else rows
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(rows), size=(B, len(rows)))
    hs = {h: np.full(B, np.nan) for h in HEADLINE}
    for b in range(B):
        ii = rows[idx[b]]
        for h in HEADLINE:
            hs[h][b] = head_macro(h, yE[h][ii], pE[h][ii])
    hlb = np.nanmean(np.vstack([hs[h] for h in HEADLINE]), axis=0)
    ci = lambda x: [float(np.percentile(x[np.isfinite(x)], 2.5)), float(np.percentile(x[np.isfinite(x)], 97.5))]
    return {h: ci(hs[h]) for h in HEADLINE} | {"headline": ci(hlb)}, hs, hlb
import warnings
warnings.filterwarnings("ignore")
rep, _, _ = boot(12345)
print("REPLAY seed 12345:", {k: [round(x, 3) for x in v] for k, v in rep.items()})
print("A6 reported      :", {h: [round(x, 3) for x in fr["test"]["heads"][h]["macro_f1_ci"]] for h in HEADLINE},
      "headline", [round(x, 3) for x in fr["test"]["headline_ci"]])
ind, hs, hlb = boot(777)
print("INDEPENDENT seed 777:", {k: [round(x, 3) for x in v] for k, v in ind.items()})
# sharia term: share of resamples without the single hidden-fee row
hid_row = np.flatnonzero(yE["sharia_fee_transparency"] == "hidden_or_unclear_fees")
print("sharia hidden-fee test rows:", len(hid_row), "pred for it:", pE["sharia_fee_transparency"][hid_row])
rng = np.random.default_rng(777)
idx = rng.integers(0, n, size=(2000, n))
absent = np.array([not np.isin(hid_row, ii).any() for ii in idx])
print("resamples without the hidden-fee row:", absent.mean().round(3), "(theory e^-1 = 0.368)")
# headline over 4 heads (excluding sharia) with CI
hl4 = np.nanmean(np.vstack([hs[h] for h in HEADLINE if h != "sharia_fee_transparency"]), axis=0)
pt4 = np.nanmean([res["heads"][h]["macro"] for h in HEADLINE if h != "sharia_fee_transparency"])
print("4-head mean (no sharia):", round(pt4, 4), "CI", np.percentile(hl4, [2.5, 97.5]).round(3))
# BCa-free alternative: CI of the headline conditional on resamples that contain the hidden-fee row
print("headline CI | resamples containing hidden row:", np.percentile(hlb[~absent], [2.5, 97.5]).round(3),
      "| not containing:", np.percentile(hlb[absent], [2.5, 97.5]).round(3))

# ------------------------------------------------------------------ near-dup sensitivity (AUDIT-D D6 asked for it)
flags = pd.read_csv(ROOT / "data/processed/labeling/eval_neardup_flags.csv")
ts_flag = set(flags.review_uid[flags.split == "test_silver"])
keep = np.array([u not in ts_flag for u in z["uid_test"].astype(str)])
hl_k = np.nanmean([head_macro(h, yE[h][keep], pE[h][keep]) for h in HEADLINE])
print("test_silver rows flagged in eval_neardup_flags.csv:", (~keep).sum(), "| headline without them:", round(hl_k, 4))
json.dump({k: v for k, v in res.items()}, open(SCR / "f2_metrics.json", "w"), indent=1, default=float)
