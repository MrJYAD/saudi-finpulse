"""AUDIT-F step 3: selection replay (val only), paired bootstraps (MARBERTv2 vs jeb; fine-tuned vs zero-shot),
CV thin-class table recomputation. Independent code (sklearn F1, own mapping)."""
import sys, json, warnings
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r".")
RUN = ROOT / "models/a6/20261223-071506"
cfg = json.loads((RUN / "out/model/a6_config.json").read_text(encoding="utf-8"))
NATIVE = cfg["heads"]
HEADS = list(NATIVE)
MERGE = {"unmet_need": {"sme_merchant_tools": "other_need"},
         "competitor": {"praises_or_moving_to_competitor": "any_comparison", "prefers_this_over_competitor": "any_comparison"},
         "churn_intent": {"active_quit": "exit_intent", "considering_switch": "exit_intent"}}
MACRO = {"friction": NATIVE["friction"], "churn_intent": ["exit_intent", "frustrated_staying", "satisfied"],
         "competitor": ["any_comparison", "none"],
         "unmet_need": ["instant_finance_bnpl", "cheaper_fx_international_transfer", "cards_cashback_rewards",
                        "limits_bills_autopay_controls", "other_need", "none"],
         "sharia_fee_transparency": ["hidden_or_unclear_fees", "none"]}
HL = list(MACRO)


def ev(h, names):
    return np.array([MERGE.get(h, {}).get(c, c) for c in names], dtype=object)


def headline(yE, pE, ii=None):
    v = []
    for h in HL:
        a, b = (yE[h], pE[h]) if ii is None else (yE[h][ii], pE[h][ii])
        v.append(f1_score(a, b, labels=MACRO[h], average="macro", zero_division=np.nan))
    return float(np.nanmean(v)), v


runs = sorted(p.name for p in (RUN / "runs").iterdir())
P = {}
for r in runs:
    z = np.load(RUN / "runs" / r / "preds.npz")
    P[r] = z
y_test = {h: ev(h, np.asarray(NATIVE[h])[P[runs[0]][f"y_test__{h}"]]) for h in HL}
y_val = {h: ev(h, np.asarray(NATIVE[h])[P[runs[0]][f"y_val__{h}"]]) for h in HL}
pt, pv = {}, {}
for r in runs:
    pt[r] = {h: ev(h, np.asarray(NATIVE[h])[P[r][f"logit_test__{h}"].argmax(1)]) for h in HL}
    pv[r] = {h: ev(h, np.asarray(NATIVE[h])[P[r][f"logit_val__{h}"].argmax(1)]) for h in HL}
    m = json.loads((RUN / "runs" / r / "metrics.json").read_text(encoding="utf-8"))
    print(f"{r}: val {headline(y_val, pv[r])[0]:.4f} (A6 {m['val']['headline']:.4f}) test {headline(y_test, pt[r])[0]:.4f} "
          f"(A6 {m['test']['headline']:.4f}) best_ep {m['best_epoch']}")
enc = {"jeb": [r for r in runs if r.startswith("jeb")], "marbertv2": [r for r in runs if r.startswith("marbert")]}
vm = {e: np.mean([headline(y_val, pv[r])[0] for r in rs]) for e, rs in enc.items()}
print("mean val headline:", vm, "-> selected", max(vm, key=vm.get))
best = max(enc["marbertv2"], key=lambda r: headline(y_val, pv[r])[0])
print("best-val MARBERTv2 seed:", best)

# ---- paired bootstrap MARBERTv2 - jeb (seed means), own RNG
n = len(y_test["friction"])
B = 2000
rng = np.random.default_rng(4242)
idx = rng.integers(0, n, size=(B, n))
d = np.empty(B)
for b in range(B):
    ii = idx[b]
    d[b] = np.mean([headline(y_test, pt[r], ii)[0] for r in enc["marbertv2"]]) - \
        np.mean([headline(y_test, pt[r], ii)[0] for r in enc["jeb"]])
pd_ = np.mean([headline(y_test, pt[r])[0] for r in enc["marbertv2"]]) - np.mean([headline(y_test, pt[r])[0] for r in enc["jeb"]])
print(f"MARBERTv2 - jeb (test, seed means): {pd_:.4f} CI {np.percentile(d, [2.5, 97.5]).round(3)} P(>0) {(d > 0).mean():.3f}")
# same comparison on the 4 heads without sharia (sharia term is a single-row artefact)
def hl4(yE, pE, ii):
    return np.nanmean([f1_score(yE[h][ii], pE[h][ii], labels=MACRO[h], average="macro", zero_division=np.nan)
                       for h in HL if h != "sharia_fee_transparency"])
d4 = np.array([np.mean([hl4(y_test, pt[r], ii) for r in enc["marbertv2"]]) - np.mean([hl4(y_test, pt[r], ii) for r in enc["jeb"]]) for ii in idx])
p4 = np.mean([hl4(y_test, pt[r], np.arange(n)) for r in enc["marbertv2"]]) - np.mean([hl4(y_test, pt[r], np.arange(n)) for r in enc["jeb"]])
print(f"MARBERTv2 - jeb, 4 heads (no sharia): {p4:.4f} CI {np.percentile(d4, [2.5, 97.5]).round(3)} P(>0) {(d4 > 0).mean():.3f}")
# val-side comparison
vd = np.mean([headline(y_val, pv[r])[0] for r in enc["marbertv2"]]) - np.mean([headline(y_val, pv[r])[0] for r in enc["jeb"]])
print(f"val diff MARBERTv2 - jeb: {vd:.4f}")

# ---- fine-tuned vs zero-shot
zs = pd.read_parquet(RUN / "out/predictions/zeroshot_jeb_test_silver_v13.parquet")
uids = P[best]["uid_test"].astype(str)
pos = {u: i for i, u in enumerate(uids)}
pz = {}
for h in HL:
    g = zs[zs["head"] == h].copy()
    g["c"] = g.option_id.map(lambda o: MERGE.get(h, {}).get(o, o) if h == "unmet_need" else o)  # sme -> other_need (train merge)
    agg = g.groupby(["review_uid", "c"]).prob.sum().reset_index()
    top = agg.loc[agg.groupby("review_uid").prob.idxmax()].set_index("review_uid").c
    pz[h] = ev(h, top.loc[uids].to_numpy())
zh, zv = headline(y_test, pz)
fh, fv = headline(y_test, pt[best])
print("zero-shot per head:", dict(zip(HL, np.round(zv, 3))), "headline", round(zh, 4))
print("fine-tuned per head:", dict(zip(HL, np.round(fv, 3))), "headline", round(fh, 4))
rng = np.random.default_rng(99)
idx = rng.integers(0, n, size=(B, n))
dd = np.array([headline(y_test, pt[best], ii)[0] - headline(y_test, pz, ii)[0] for ii in idx])
print(f"FT - ZS headline: {fh - zh:.4f} CI {np.percentile(dd, [2.5, 97.5]).round(3)} P(>0) {(dd > 0).mean():.3f}")
ph = json.loads((RUN / "out/metrics/posthoc_finetuned_vs_zeroshot.json").read_text(encoding="utf-8"))
print("A6 posthoc:", {k: ph["all_rows"]["headline"][k] for k in ("finetuned", "zeroshot", "diff", "diff_ci95", "p_diff_gt_0")})
print("A6 posthoc per head zs:", {h: round(v["zeroshot"], 3) for h, v in ph["all_rows"]["heads"].items()})
print("zero-shot predicted shares:", {h: pd.Series(pz[h]).value_counts(normalize=True).round(2).to_dict() for h in ["friction", "churn_intent", "competitor"]})
art = ph["shipped_fp16_artifact_on_test_silver"]
print("A6 fp16 artifact on test_silver:", art["headline"], art["argmax_rows_differing_from_evaluated_fp32_model"])

# ---- CV thin-class table
oof = pd.concat([pd.read_parquet(f) for f in sorted((RUN / "cv").glob("*/oof.parquet"))], ignore_index=True)
cv = json.loads((RUN / "out/metrics/cv_thin.json").read_text(encoding="utf-8"))
from statsmodels.stats.proportion import proportion_confint


def wil(k, n_):
    return [round(x, 3) for x in proportion_confint(k, n_, method="wilson")] if n_ else None


for h, c in [("escalation", "mentions_sama_or_formal_complaint"), ("sharia_fee_transparency", "sharia_compliance_concern"),
             ("churn_intent", "considering_switch"), ("competitor", "prefers_this_over_competitor"),
             ("sharia_fee_transparency", "hidden_or_unclear_fees"), ("churn_intent", "active_quit"),
             ("competitor", "praises_or_moving_to_competitor"), ("friction", "transfer_payment_card_fail")]:
    cols = [f"{h}__{k}" for k in NATIVE[h]]
    pr = np.asarray(NATIVE[h])[oof[cols].to_numpy().argmax(1)]
    yt = np.asarray(NATIVE[h])[oof[f"{h}__y"].to_numpy()]
    tp = int(((pr == c) & (yt == c)).sum()); fp = int(((pr == c) & (yt != c)).sum()); fn = int(((pr != c) & (yt == c)).sum())
    a6 = cv["thin_classes"].get(f"{h}:{c}")
    print(f"CV {c}: support {tp + fn} pred {tp + fp} P {tp / max(tp + fp, 1):.3f} {wil(tp, tp + fp)} R {tp / max(tp + fn, 1):.3f} "
          f"{wil(tp, tp + fn)} F1 {2 * tp / (2 * tp + fp + fn):.3f}" + (f" | A6 P {a6['precision']:.3f} R {a6['recall']:.3f} F1 {a6['f1']:.3f}" if a6 else ""))
    # by selection origin: random part of train vs heuristic part vs val (population-like)
S = pd.read_parquet(ROOT / "data/processed/labeling/splits.parquet", columns=["review_uid", "sel_reason"])
oof = oof.merge(S, on="review_uid", how="left")
oof["origin"] = np.where(oof.split == "val", "val", np.where(oof.sel_reason == "random", "train_random", "train_heur"))
print(oof.origin.value_counts().to_dict())
for h, c in [("escalation", "mentions_sama_or_formal_complaint"), ("churn_intent", "active_quit"),
             ("competitor", "praises_or_moving_to_competitor"), ("friction", "transfer_payment_card_fail"),
             ("sharia_fee_transparency", "sharia_compliance_concern"), ("sharia_fee_transparency", "hidden_or_unclear_fees")]:
    cols = [f"{h}__{k}" for k in NATIVE[h]]
    pr = np.asarray(NATIVE[h])[oof[cols].to_numpy().argmax(1)]
    yt = np.asarray(NATIVE[h])[oof[f"{h}__y"].to_numpy()]
    s = []
    for o in ["train_random", "val", "train_heur"]:
        m = (oof.origin == o).to_numpy()
        tp = int(((pr == c) & (yt == c) & m).sum()); fp = int(((pr == c) & (yt != c) & m).sum()); fn = int(((pr != c) & (yt == c) & m).sum())
        s.append(f"{o}: n={m.sum()} sup={tp + fn} pred={tp + fp} P={tp}/{tp + fp} R={tp}/{tp + fn}")
    print("CV by origin", c, " | ".join(s))
oof.to_parquet(Path(__file__).parent / "f3_oof_with_origin.parquet", index=False)
