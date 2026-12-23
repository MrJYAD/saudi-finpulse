"""AUDIT-L extra stats on the blind sample against PRE-FIX final (backup copy). No review text printed."""
import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
R = Path(r".")
S = Path(r"scratch\AUDIT-L")
PRE = R / "data/processed/labeling/_backup_AUDIT-L_2026-12-23/silver_final"

FR = {"LOG": "login_otp_nafath_lock", "TRF": "transfer_payment_card_fail", "CRA": "app_crash_slow_bug",
      "FEE": "fees_charges_refund", "CRD": "credit_decision_limit", "CS": "customer_service_unresolved",
      "FEAT": "feature_missing_request", "OTH": "other_problem", "NO": "no_problem"}
CH = {"Q": "active_quit", "C": "considering_switch", "F": "frustrated_staying", "S": "satisfied"}
UN = {"N": "none", "BNPL": "instant_finance_bnpl", "FX": "cheaper_fx_international_transfer",
      "CARD": "cards_cashback_rewards", "LIM": "limits_bills_autopay_controls", "SME": "sme_merchant_tools",
      "ON": "other_need"}
ES = {"N": "none", "E": "mentions_sama_or_formal_complaint"}
SH = {"N": "none", "SH": "sharia_compliance_concern", "HID": "hidden_or_unclear_fees"}
blind = {}
for line in open(S / "blind.jsonl", encoding="utf-8"):
    r = json.loads(line); blind[r["idx"]] = r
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
for p in sorted(PRE.glob("*.jsonl")):
    for l in open(p, encoding="utf-8"):
        if l.strip():
            d = json.loads(l); fin[d["review_uid"]] = d
design = pd.read_csv(S / "design.csv").set_index("review_uid")
HEADS = ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"]


def kappa(a, b):
    n = len(a); po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb.get(k, 0) for k in ca) / n / n
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


uids = list(mine)
print("Cohen kappa (unweighted sample, n=302), me vs pre-fix final:")
for h in HEADS:
    a = [mine[u][h] for u in uids]; b = [fin[u][h] for u in uids]
    print(f"  {h:26s} agree={sum(x == y for x, y in zip(a, b))}/302 kappa={kappa(a, b):.3f}")
a = [mine[u]["ambiguous"] for u in uids]; b = [fin[u]["ambiguous"] for u in uids]
print(f"  ambiguous flag             agree={sum(x == y for x, y in zip(a, b))}/302 kappa={kappa(a, b):.3f} "
      f"(me {sum(a)}, final {sum(b)})")

DEF = {"ESC": ("escalation", "mentions_sama_or_formal_complaint"),
       "SHARIA": ("sharia_fee_transparency", "sharia_compliance_concern"),
       "HIDDEN": ("sharia_fee_transparency", "hidden_or_unclear_fees"),
       "SME": ("unmet_need", "sme_merchant_tools"),
       "CHURN_CONS": ("churn_intent", "considering_switch"),
       "CHURN_QUIT": ("churn_intent", "active_quit"),
       "COMP_PREF": ("competitor", "prefers_this_over_competitor"),
       "COMP_PRAISE": ("competitor", "praises_or_moving_to_competitor")}
print("Rare-class precision in its own stratum (my blind label == final class):")
for st, (h, c) in DEF.items():
    us = [u for u in uids if design.loc[u, "stratum"] == st]
    k = sum(mine[u][h] == c for u in us)
    print(f"  {st:12s} {h}={c}: {k}/{len(us)}")
us = [u for u in uids if design.loc[u, "stratum"] == "FRIC_RARE"]
k = sum(mine[u]["friction"] == fin[u]["friction"] for u in us)
print(f"  FRIC_RARE    friction credit/CS: {k}/{len(us)}")
us = [u for u in uids if design.loc[u, "stratum"] == "UNMET"]
k = sum(mine[u]["unmet_need"] == fin[u]["unmet_need"] for u in us)
print(f"  UNMET        unmet_need exact: {k}/{len(us)}")
print("Rare classes I gave that final did not (possible misses), any stratum:")
for h, c in set(DEF.values()) | {("friction", "credit_decision_limit"), ("friction", "customer_service_unresolved")}:
    miss = [(design.loc[u, "stratum"], fin[u][h]) for u in uids if mine[u][h] == c and fin[u][h] != c]
    extra = [(design.loc[u, "stratum"], mine[u][h]) for u in uids if fin[u][h] == c and mine[u][h] != c]
    print(f"  {c:35s} mine-not-final={len(miss)} {miss[:6]} | final-not-mine={len(extra)} {extra[:6]}")
