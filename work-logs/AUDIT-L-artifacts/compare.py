"""AUDIT-L: compare blind labels (mylabels.txt) with silver/final. Writes disagreements.csv (no review text)."""
import sys, json
from pathlib import Path
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
R = Path(r".")
S = Path(r"scratch\AUDIT-L")

FR = {"LOG": "login_otp_nafath_lock", "TRF": "transfer_payment_card_fail", "CRA": "app_crash_slow_bug",
      "FEE": "fees_charges_refund", "CRD": "credit_decision_limit", "CS": "customer_service_unresolved",
      "FEAT": "feature_missing_request", "OTH": "other_problem", "NO": "no_problem"}
CH = {"Q": "active_quit", "C": "considering_switch", "F": "frustrated_staying", "S": "satisfied"}
UN = {"N": "none", "BNPL": "instant_finance_bnpl", "FX": "cheaper_fx_international_transfer",
      "CARD": "cards_cashback_rewards", "LIM": "limits_bills_autopay_controls", "SME": "sme_merchant_tools",
      "ON": "other_need"}
ES = {"N": "none", "E": "mentions_sama_or_formal_complaint"}
SH = {"N": "none", "SH": "sharia_compliance_concern", "HID": "hidden_or_unclear_fees"}

blind = {json.loads(l)["idx"]: json.loads(l) for l in open(S / "blind.jsonl", encoding="utf-8")}
mine = {}
for line in open(S / "mylabels.txt", encoding="utf-8"):
    if not line.strip():
        continue
    i, fr, ch, co, un, es, sh, amb = line.strip().split("|")
    i = int(i)
    if co == "N":
        comp, key = "none", None
    else:
        c, key = co.split(":")
        comp = {"P": "praises_or_moving_to_competitor", "T": "prefers_this_over_competitor"}[c]
    mine[blind[i]["uid"]] = dict(idx=i, friction=FR[fr], churn_intent=CH[ch], competitor=comp,
                                 competitor_app_key=key, unmet_need=UN[un], escalation=ES[es],
                                 sharia_fee_transparency=SH[sh], ambiguous=amb == "1")
assert len(mine) == 302

fin = {}
for p in sorted((R / "data/processed/labeling/silver/final").glob("*.jsonl")):
    for l in open(p, encoding="utf-8"):
        if l.strip():
            d = json.loads(l); d["batch"] = p.stem; fin[d["review_uid"]] = d
A, B = {}, {}
for tag, store in (("opusA", A), ("opusB", B)):
    for p in sorted((R / f"data/processed/labeling/silver/{tag}").glob("*.jsonl")):
        for l in open(p, encoding="utf-8"):
            if l.strip():
                d = json.loads(l); store[d["review_uid"]] = d
log = pd.read_parquet(R / "data/processed/labeling/silver/adjudication_log.parquet")
logd = {(r.review_uid, r["head"]): r for _, r in log.iterrows()}
design = pd.read_csv(S / "design.csv").set_index("review_uid")

HEADS = ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"]
rows = []
agree = {h: 0 for h in HEADS + ["competitor_app_key", "all6"]}
for u, m in mine.items():
    f = fin[u]
    all_ok = True
    for h in HEADS + ["competitor_app_key"]:
        ok = (m[h] == f[h])
        if h == "competitor_app_key":
            ok = ok or (m["competitor"] == "none" and f["competitor"] == "none")
        agree[h] += ok
        if h != "competitor_app_key":
            all_ok &= ok
        if not ok:
            lr = logd.get((u, h))
            rows.append(dict(idx=m["idx"], uid=u[:12], stratum=design.loc[u, "stratum"], app=blind[m["idx"]]["app_key"],
                             rating=blind[m["idx"]]["rating"], head=h, mine=m[h], final=f[h],
                             A=A[u].get(h), B=B[u].get(h), my_amb=m["ambiguous"], fin_amb=f["ambiguous"],
                             fin_notes=f.get("notes", ""),
                             log_reason=(lr.reason if lr is not None else "")))
    agree["all6"] += all_ok
n = len(mine)
print("raw agreement (unweighted, n=302):")
for h, k in agree.items():
    print(f"  {h:26s} {k:4d}/{n} = {k/n:.3f}")
df = pd.DataFrame(rows).sort_values(["idx", "head"])
df.to_csv(S / "disagreements.csv", index=False, encoding="utf-8")
print("disagreement rows:", len(df), "reviews:", df.idx.nunique())
print(df["head"].value_counts().to_string())
