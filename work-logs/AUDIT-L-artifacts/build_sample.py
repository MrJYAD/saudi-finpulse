"""AUDIT-L: build a stratified blind re-label sample from silver/final.
Strata are mutually exclusive (first match wins) so a weighted (stratified) noise estimate is possible.
Writes:
  design.csv  : uid, stratum, N_h, n_h  (do NOT read before labeling is done)
  blind.jsonl : idx, uid, app_key, rating, text  (shuffled; no labels)
Prints only aggregate stratum sizes.
"""
import sys, json, glob, random
from pathlib import Path
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
R = Path(r".")
OUT = Path(r"scratch\AUDIT-L")

rows = []
for p in sorted((R / "data/processed/labeling/silver/final").glob("*.jsonl")):
    for l in open(p, encoding="utf-8"):
        if l.strip():
            d = json.loads(l); d["batch"] = p.stem; rows.append(d)
fin = pd.DataFrame(rows)
txt = {}
for p in sorted((R / "data/processed/labeling/batches").glob("*.jsonl")):
    for l in open(p, encoding="utf-8"):
        if l.strip():
            d = json.loads(l); txt[d["review_uid"]] = d
fin["app_key"] = fin.review_uid.map(lambda u: txt[u]["app_key"])
fin["rating"] = fin.review_uid.map(lambda u: txt[u]["rating"])

log = pd.read_parquet(R / "data/processed/labeling/silver/adjudication_log.parquet")
disputed = set(log[(log.label_a != log.label_b) & (log["head"] != "competitor_app_key")].review_uid)
v13 = set(log[(log.label_a == log.label_b) & (~log.reason.fillna("").str.startswith("retired"))].review_uid)

def stratum(r):
    if r.escalation == "mentions_sama_or_formal_complaint": return "ESC"
    if r.sharia_fee_transparency == "sharia_compliance_concern": return "SHARIA"
    if r.sharia_fee_transparency == "hidden_or_unclear_fees": return "HIDDEN"
    if r.unmet_need == "sme_merchant_tools": return "SME"
    if r.churn_intent == "considering_switch": return "CHURN_CONS"
    if r.churn_intent == "active_quit": return "CHURN_QUIT"
    if r.competitor == "prefers_this_over_competitor": return "COMP_PREF"
    if r.competitor == "praises_or_moving_to_competitor": return "COMP_PRAISE"
    if r.review_uid in disputed: return "ADJ"
    if r.review_uid in v13: return "V13"
    if r.friction in ("credit_decision_limit", "customer_service_unresolved"): return "FRIC_RARE"
    if r.unmet_need != "none": return "UNMET"
    if r.ambiguous: return "AMB"
    return "REST"

fin["stratum"] = fin.apply(stratum, axis=1)
alloc = {"ESC": 20, "SHARIA": 18, "HIDDEN": 14, "SME": 1, "CHURN_CONS": 14, "CHURN_QUIT": 16,
         "COMP_PREF": 12, "COMP_PRAISE": 14, "ADJ": 30, "V13": 22, "FRIC_RARE": 16, "UNMET": 20,
         "AMB": 30, "REST": 75}
rng = random.Random(20261223)
picked = []
print(f"{'stratum':12s} {'N_h':>6s} {'n_h':>4s}")
for s, n in alloc.items():
    pool = sorted(fin.loc[fin.stratum == s, "review_uid"])
    n = min(n, len(pool))
    take = rng.sample(pool, n)
    print(f"{s:12s} {len(pool):6d} {n:4d}")
    for u in take:
        picked.append((u, s, len(pool), n))
print("total N", len(fin), "sample", len(picked))
design = pd.DataFrame(picked, columns=["review_uid", "stratum", "N_h", "n_h"])
design.to_csv(OUT / "design.csv", index=False)
order = [u for u, *_ in picked]
rng.shuffle(order)
with open(OUT / "blind.jsonl", "w", encoding="utf-8") as fh:
    for i, u in enumerate(order, 1):
        t = txt[u]
        fh.write(json.dumps({"idx": i, "uid": u, "app_key": t["app_key"], "rating": t["rating"], "text": t["text"]},
                            ensure_ascii=False) + "\n")
# whole-population stratum sizes for later weighting
fin[["review_uid", "stratum"]].to_csv(OUT / "population_strata.csv", index=False)
print("blind chars:", sum(len(txt[u]["text"]) for u in order))
