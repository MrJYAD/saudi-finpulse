"""AUDIT-F step 8: remaining A6 claims (labels used = frozen silver/final; val minority counts; zero-shot shares;
ablation diff; fp16 artifact on test_silver; per-head val composition). No text."""
import sys, json, hashlib, warnings
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r".")
RUN = ROOT / "models/a6/20261223-071506"
SCR = Path(__file__).parent
cfg = json.loads((RUN / "out/model/a6_config.json").read_text(encoding="utf-8"))
NAT = cfg["heads"]
man = json.loads((RUN / "logs/bundle_manifest.json").read_text(encoding="utf-8"))
FIN = ROOT / "data/processed/labeling/silver/final"
cur = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(FIN.glob("*.jsonl"))}
print("silver/final files == bundle manifest hashes:", cur == man["source_label_files_sha256"], len(cur))
fp = hashlib.sha256("".join(cur[k] for k in sorted(cur)).encode()).hexdigest()[:16]
fp2 = hashlib.sha256("\n".join(f"{cur[k]}  {k}" for k in sorted(cur)).encode()).hexdigest()[:16]
print("fingerprint candidates:", fp, fp2, "(A6 quotes 3e9e8da8fdc4879d)")
L = pd.concat([pd.read_json(f, lines=True, dtype=False) for f in sorted(FIN.glob("*.jsonl"))], ignore_index=True)
L["unmet_need"] = L.unmet_need.replace({"sme_merchant_tools": "other_need"})
L = L.set_index("review_uid")
# labels inside the run artefacts
oof = pd.read_parquet(SCR / "f3_oof_with_origin.parquet").set_index("review_uid")
z = np.load(RUN / "runs/marbertv2_s2026/preds.npz")
mm = 0
for h, cl in NAT.items():
    a = np.asarray(cl)[oof[f"{h}__y"].to_numpy()]
    mm += int((a != L.loc[oof.index, h].to_numpy()).sum())
    for part in ("val", "test"):
        u = z[f"uid_{part}"].astype(str)
        a = np.asarray(cl)[z[f"y_{part}__{h}"]]
        mm += int((a != L.loc[u, h].to_numpy()).sum())
print("label mismatches between run artefacts (OOF + val/test npz) and current silver/final:", mm)
for u in ["242c7847ad", "ab3bbc171d"]:
    full = [x for x in oof.index if x.startswith(u)]
    print("AUDIT-L fix", u, "-> OOF friction y:", [NAT["friction"][oof.loc[x, "friction__y"]] for x in full])
# val minority counts per head
print("val rows outside the majority class:", {h: int(600 - np.bincount(z[f"y_val__{h}"]).max()) for h in NAT})
# zero-shot shares on test_silver (escalation, sharia)
zs = pd.read_parquet(RUN / "out/predictions/zeroshot_jeb_test_silver_v13.parquet")
top = zs.loc[zs.groupby(["review_uid", "head"]).prob.idxmax()]
print("zero-shot argmax shares:", {h: top[top["head"] == h].option_id.value_counts(normalize=True).round(2).to_dict()
                                   for h in ["escalation", "sharia_fee_transparency", "churn_intent"]})
# ablation paired diff
MER = {"unmet_need": {"sme_merchant_tools": "other_need"},
       "competitor": {"praises_or_moving_to_competitor": "c", "prefers_this_over_competitor": "c"},
       "churn_intent": {"active_quit": "x", "considering_switch": "x"}}
MAC = {"friction": NAT["friction"], "churn_intent": ["x", "frustrated_staying", "satisfied"], "competitor": ["c", "none"],
       "unmet_need": NAT["unmet_need"], "sharia_fee_transparency": ["hidden_or_unclear_fees", "none"]}
ev = lambda h, idx: np.array([MER.get(h, {}).get(NAT[h][i], NAT[h][i]) for i in idx], dtype=object)
def hl(y, p, ii):
    return np.nanmean([f1_score(y[h][ii], p[h][ii], labels=MAC[h], average="macro", zero_division=np.nan) for h in MAC])
za = np.load(RUN / "ablation/marbertv2_s2026_textonly/preds.npz")
y = {h: ev(h, z[f"y_test__{h}"]) for h in MAC}
pm = {h: ev(h, z[f"logit_test__{h}"].argmax(1)) for h in MAC}
pa = {h: ev(h, za[f"logit_test__{h}"].argmax(1)) for h in MAC}
n = 250
idx = np.random.default_rng(5).integers(0, n, size=(1000, n))
d = np.array([hl(y, pm, ii) - hl(y, pa, ii) for ii in idx])
print(f"ablation prefix - text-only: {hl(y, pm, np.arange(n)) - hl(y, pa, np.arange(n)):.4f} CI {np.percentile(d, [2.5, 97.5]).round(3)} P>0 {(d > 0).mean():.2f}")
# shipped fp16 artefact on test_silver
CP = pd.read_parquet(RUN / "out/predictions/a6_corpus_predictions.parquet").set_index("review_uid")
u = z["uid_test"].astype(str)
pf = {h: ev(h, CP.loc[u, [f"{h}__{c}" for c in NAT[h]]].to_numpy().argmax(1)) for h in MAC}
print(f"fp16 artefact test_silver headline: {hl(y, pf, np.arange(n)):.4f}; per-head flips vs fp32:",
      {h: int((CP.loc[u, [f'{h}__{c}' for c in NAT[h]]].to_numpy().argmax(1) != z[f'logit_test__{h}'].argmax(1)).sum()) for h in NAT})
# headline without the single-row sharia term, and per head, for the fp32 model
print("4-head headline (no sharia):", round(np.nanmean([f1_score(y[h], pm[h], labels=MAC[h], average='macro', zero_division=np.nan) for h in MAC if h != 'sharia_fee_transparency']), 4))
