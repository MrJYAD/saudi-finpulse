"""AUDIT-L: head-consistency checks over all 4,850 final labels. Prints counts; writes candidates (with text) for reading."""
import sys, json
sys.path.insert(0, r"scratch\AUDIT-L")
sys.stdout.reconfigure(encoding="utf-8")
import pandas as pd
from load import load, S

f = load()
fr, ch, co, un, es, sh = (f[c] for c in ["friction", "churn_intent", "competitor", "unmet_need", "escalation",
                                         "sharia_fee_transparency"])
key = f.competitor_app_key
rules = {
    "C01 no_problem + active_quit/considering": (fr == "no_problem") & ch.isin(["active_quit", "considering_switch"]),
    "C02 no_problem + frustrated_staying": (fr == "no_problem") & (ch == "frustrated_staying"),
    "C03 no_problem + SAMA escalation": (fr == "no_problem") & (es != "none"),
    "C04 no_problem + hidden_or_unclear_fees": (fr == "no_problem") & (sh == "hidden_or_unclear_fees"),
    "C05 feature_missing_request + unmet none": (fr == "feature_missing_request") & (un == "none"),
    "C06 hidden_fees + friction not fees": (sh == "hidden_or_unclear_fees") & (fr != "fees_charges_refund"),
    "C07 prefers_this + quit/considering": (co == "prefers_this_over_competitor") & ch.isin(["active_quit", "considering_switch"]),
    "C08 key == reviewed app": key.notna() & (key == f.app_key),
    "C09 competitor none but key set / not none but key null": ((co == "none") & key.notna()) | ((co != "none") & key.isna()),
    "C10 key 'other' without name in notes": (key == "other") & ~f.notes.fillna("").str.lower().str.contains("other"),
    "C11 credit_decision_limit in a bank app": (fr == "credit_decision_limit") & ~f.app_key.isin(["tabby", "tamara"]),
    "C12 unmet bnpl + friction crash/login/transfer": (un == "instant_finance_bnpl") & fr.isin(["app_crash_slow_bug", "login_otp_nafath_lock", "transfer_payment_card_fail"]),
    "C13 unmet set + friction no_problem": (un != "none") & (fr == "no_problem"),
    "C14 satisfied + friction customer_service/credit/transfer/login": (ch == "satisfied") & fr.isin(["customer_service_unresolved", "credit_decision_limit", "transfer_payment_card_fail", "login_otp_nafath_lock"]),
    "C15 active_quit at 5 stars": (ch == "active_quit") & (f.rating == 5),
    "C16 1-2 star satisfied not ambiguous": (ch == "satisfied") & (f.rating <= 2) & ~f.ambiguous,
    "C17 4-5 star frustrated not ambiguous": (ch == "frustrated_staying") & (f.rating >= 4) & ~f.ambiguous,
    "C18 sharia concern in non-BNPL app": (sh == "sharia_compliance_concern") & ~f.app_key.isin(["tabby", "tamara"]),
    "C19 unmet set + friction unrelated (crash/login/transfer/CS)": (un != "none") & fr.isin(["app_crash_slow_bug", "login_otp_nafath_lock", "transfer_payment_card_fail", "customer_service_unresolved"]),
    "C20 praises_or_moving + satisfied + no_problem": (co == "praises_or_moving_to_competitor") & (ch == "satisfied") & (fr == "no_problem"),
    "C21 active_quit + competitor none + text mentions another bank move": (ch == "active_quit") & (co == "none") & f.text.str.contains("بنك ثاني|بنك اخر|بنك آخر|لبنك|للراجحي|على الراجحي|للأهلي|stc|برق|بنك ثاني", regex=True),
}
print(f"{'rule':70s} {'n':>5s}")
cand = []
for name, mask in rules.items():
    n = int(mask.sum())
    print(f"{name:70s} {n:5d}")
    for _, r in f[mask].iterrows():
        cand.append(dict(rule=name.split()[0], uid=r.review_uid, batch=r.batch, app=r.app_key, rating=r.rating,
                         fr=r.friction, ch=r.churn_intent, co=r.competitor, key=r.competitor_app_key,
                         un=r.unmet_need, es=r.escalation, sh=r.sharia_fee_transparency, amb=r.ambiguous,
                         notes=r.notes, text=" ".join(r.text.split())))
pd.DataFrame(cand).to_json(S / "consistency_candidates.jsonl", orient="records", lines=True, force_ascii=False)
print("\n(friction x unmet) pairs where unmet != none:")
print(pd.crosstab(fr[un != "none"], un[un != "none"]).to_string())
