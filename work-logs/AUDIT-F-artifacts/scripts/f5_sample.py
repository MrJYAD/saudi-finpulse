"""AUDIT-F step 5a: draw the spot-check sample (train_pool only = never-labeled population rows).
  * 60 simple-random rows;
  * per mart class (SAMA escalation, active_quit, praises_or_moving_to_competitor, transfer_payment_card_fail):
    15 from P>=0.75 (high) + 10 from argmax with P<0.75 (low);
  * 8 + 8 probe rows for the two largest monthly spikes (SNB crash 2022-10/11, barq/d360 FX 2025-08/09).
Writes the READ file (id, app, stars, text; NO predictions) and a separate KEY file (id -> uid, design, predictions).
Both live only in the scratchpad and are deleted after the audit."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r".")
RUN = ROOT / "models/a6/20261223-071506"
SCR = Path(__file__).parent
rng = np.random.default_rng(20261223 + 6)
CP = pd.read_parquet(RUN / "out/predictions/a6_corpus_predictions.parquet")
M = pd.read_parquet(SCR / "f4_meta.parquet")[["review_uid", "app_key", "rating", "month"]]
D = CP.merge(M, on="review_uid")
TP = D[D.split == "train_pool"].reset_index(drop=True)
rows = []
take = lambda idx, k: rng.choice(idx, size=min(k, len(idx)), replace=False)
for i in take(TP.index.to_numpy(), 60):
    rows.append((i, "random", "random"))
MART = [("escalation", "mentions_sama_or_formal_complaint", "SAMA"), ("churn_intent", "active_quit", "QUIT"),
        ("competitor", "praises_or_moving_to_competitor", "PRAISE"), ("friction", "transfer_payment_card_fail", "TRANSFER")]
strata_N = {}
for h, c, tag in MART:
    p = TP[f"{h}__{c}"]
    hi = TP.index[(TP[h] == c) & (p >= 0.75)].to_numpy()
    lo = TP.index[(TP[h] == c) & (p < 0.75)].to_numpy()
    strata_N[tag] = {"high_N": len(hi), "low_N": len(lo)}
    for i in take(hi, 15):
        rows.append((i, tag, "high"))
    for i in take(lo, 10):
        rows.append((i, tag, "low"))
pr1 = TP.index[(TP.app_key == "snb") & TP.month.isin(["2022-10", "2022-11"]) & (TP.friction == "app_crash_slow_bug")].to_numpy()
pr2 = TP.index[TP.app_key.isin(["barq", "d360"]) & TP.month.isin(["2025-08", "2025-09"]) &
               (TP.unmet_need == "cheaper_fx_international_transfer")].to_numpy()
strata_N["PROBE_CRASH"] = {"N": len(pr1)}
strata_N["PROBE_FX"] = {"N": len(pr2)}
for i in take(pr1, 8):
    rows.append((i, "PROBE_CRASH", "probe"))
for i in take(pr2, 8):
    rows.append((i, "PROBE_FX", "probe"))
K = pd.DataFrame(rows, columns=["tp_idx", "design", "stratum"])
# a row drawn twice keeps all its design memberships
K = K.groupby("tp_idx").agg(design=("design", "|".join), stratum=("stratum", "|".join)).reset_index()
K = K.sample(frac=1.0, random_state=7).reset_index(drop=True)
K["id"] = np.arange(1, len(K) + 1)
K = K.merge(TP, left_on="tp_idx", right_index=True)
R = pd.read_parquet(ROOT / "data/processed/reviews/reviews.parquet", columns=["review_uid", "text"])
K = K.merge(R, on="review_uid", how="left").sort_values("id")
print("items", len(K), K.design.value_counts().to_dict())
print("strata sizes", strata_N)
pd.Series(strata_N).to_json(SCR / "f5_strata_N.json")
heads = ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"]
keep = ["id", "review_uid", "design", "stratum", "app_key", "rating", "month"] + heads + \
       [c for c in K.columns if "__" in c or c.endswith("_conf")]
K[keep].to_parquet(SCR / "f5_KEY.parquet", index=False)
with open(SCR / "f5_READ.txt", "w", encoding="utf-8") as fh:
    for r in K.itertuples():
        t = " ".join(str(r.text).split())
        fh.write(f"#{r.id} | {r.app_key} | {r.rating}* | {t}\n")
print("written", SCR / "f5_READ.txt")
