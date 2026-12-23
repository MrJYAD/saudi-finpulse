"""AUDIT-F step 5b: unblind the spot check. Compares the auditor's blind labels with the model's predictions.
Prints ids, classes and probabilities only (no text)."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from statsmodels.stats.proportion import proportion_confint

sys.stdout.reconfigure(encoding="utf-8")
pd.set_option("display.width", 250); pd.set_option("display.max_rows", 300)
SCR = Path(__file__).parent
K = pd.read_parquet(SCR / "f5_KEY.parquet")
B = pd.read_csv(SCR / "f5_blind_labels.csv")
assert len(B) == len(K) == B.id.nunique()
FR = {"LOGIN": "login_otp_nafath_lock", "TRANSFER": "transfer_payment_card_fail", "CRASH": "app_crash_slow_bug",
      "FEES": "fees_charges_refund", "CREDIT": "credit_decision_limit", "CS": "customer_service_unresolved",
      "FEATURE": "feature_missing_request", "OTHER": "other_problem", "NO": "no_problem"}
CH = {"QUIT": "active_quit", "CONSIDER": "considering_switch", "FRUST": "frustrated_staying", "SAT": "satisfied"}
CO = {"PRAISE": "praises_or_moving_to_competitor", "PREFERS": "prefers_this_over_competitor", "NONE": "none"}
UN = {"BNPL": "instant_finance_bnpl", "FX": "cheaper_fx_international_transfer", "CARDS": "cards_cashback_rewards",
      "LIMITS": "limits_bills_autopay_controls", "OTHERNEED": "other_need", "NONE": "none"}
ES = {"SAMA": "mentions_sama_or_formal_complaint", "NONE": "none"}
SH = {"SHARIA": "sharia_compliance_concern", "HIDDEN": "hidden_or_unclear_fees", "NONE": "none"}
MAP = {"fr": ("friction", FR), "ch": ("churn_intent", CH), "co": ("competitor", CO), "un": ("unmet_need", UN),
       "es": ("escalation", ES), "sh": ("sharia_fee_transparency", SH)}
for c, (h, m) in MAP.items():
    bad = set(B[c]) - set(m)
    assert not bad, (c, bad)
    B["a_" + h] = B[c].map(m)
D = K.merge(B[["id", "amb"] + ["a_" + h for h, _ in MAP.values()]], on="id")
HEADS = [h for h, _ in MAP.values()]

# ---------------------------------------------------------------- random 60: per-head agreement
R = D[D.design == "random"]
print("== random sample (n=%d): auditor blind label vs model argmax ==" % len(R))
for h in HEADS:
    agree = (R[h] == R["a_" + h])
    lo, hi = proportion_confint(agree.sum(), len(R), method="wilson")
    print(f"{h:25s} agree {agree.sum()}/{len(R)} = {agree.mean():.3f} [{lo:.3f}, {hi:.3f}]")
allsix = np.all([R[h] == R["a_" + h] for h in HEADS], axis=0)
print("all six heads agree:", allsix.sum(), "/", len(R))
# eval-view (merged) agreement for churn and competitor
mch = lambda s: s.replace({"active_quit": "exit", "considering_switch": "exit"})
mco = lambda s: s.replace({"praises_or_moving_to_competitor": "cmp", "prefers_this_over_competitor": "cmp"})
print("churn eval-view agree", (mch(R.churn_intent) == mch(R.a_churn_intent)).mean().round(3),
      "| competitor eval-view agree", (mco(R.competitor) == mco(R.a_competitor)).mean().round(3))
print("auditor class counts in random 60:", {h: R["a_" + h].value_counts().to_dict() for h in ["friction", "churn_intent", "competitor", "escalation"]})
print("\nrandom-sample disagreements:")
for h in HEADS:
    d = R[R[h] != R["a_" + h]]
    for r in d.itertuples():
        print(f"  #{r.id} {h}: model={getattr(r, h)} ({getattr(r, h + '_conf'):.2f}) auditor={getattr(r, 'a_' + h)} amb={r.amb}")

# ---------------------------------------------------------------- rare-class precision (stratified)
import json
N = json.loads((SCR / "f5_strata_N.json").read_text())
CLS = {"SAMA": ("escalation", "mentions_sama_or_formal_complaint"), "QUIT": ("churn_intent", "active_quit"),
       "PRAISE": ("competitor", "praises_or_moving_to_competitor"), "TRANSFER": ("friction", "transfer_payment_card_fail")}
print("\n== rare-class precision (model argmax = class; auditor blind label) ==")
summary = {}
for tag, (h, c) in CLS.items():
    S = D[D.design == tag]
    out = {}
    for st in ["high", "low"]:
        s = S[S.stratum == st]
        k = int((s["a_" + h] == c).sum())
        out[st] = (k, len(s))
    Nh, Nl = N[tag]["high_N"], N[tag]["low_N"]
    wh, wl = Nh / (Nh + Nl), Nl / (Nh + Nl)
    ph, pl = out["high"][0] / out["high"][1], out["low"][0] / out["low"][1]
    p = wh * ph + wl * pl
    # stratified variance with finite-population correction
    var = sum(w ** 2 * q * (1 - q) / (n - 1) * (1 - n / Nn) for w, q, n, Nn in
              [(wh, ph, out["high"][1], Nh), (wl, pl, out["low"][1], Nl)])
    # Wilson on effective n (Kish-style: n_eff = p(1-p)/var), guard degenerate
    neff = p * (1 - p) / var if var > 0 else out["high"][1] + out["low"][1]
    lo, hi = proportion_confint(p * neff, neff, method="wilson")
    lo_h, hi_h = proportion_confint(*out["high"], method="wilson")
    lo_l, hi_l = proportion_confint(*out["low"], method="wilson")
    summary[tag] = dict(high=f"{out['high'][0]}/{out['high'][1]} [{lo_h:.2f}, {hi_h:.2f}]",
                        low=f"{out['low'][0]}/{out['low'][1]} [{lo_l:.2f}, {hi_l:.2f}]",
                        N_high=Nh, N_low=Nl, argmax_precision=f"{p:.3f} [{lo:.3f}, {hi:.3f}]")
    print(tag, summary[tag])
    for r in S[S["a_" + h] != c].itertuples():
        print(f"   miss #{r.id} ({r.stratum}) P={getattr(r, h + '__' + c):.2f} model={getattr(r, h)} auditor={getattr(r, 'a_' + h)} amb={r.amb}")
# also: of the rare-class sample rows, how do OTHER heads fare (e.g., SAMA rows' friction)?
print("\n== agreement on all heads across the 100 rare-class rows ==")
RR = D[D.design.isin(CLS)]
for h in HEADS:
    print(f"{h:25s} {(RR[h] == RR['a_' + h]).mean():.3f}")
# ---------------------------------------------------------------- spike probes
for tag, h, c in [("PROBE_CRASH", "friction", "app_crash_slow_bug"), ("PROBE_FX", "unmet_need", "cheaper_fx_international_transfer")]:
    S = D[D.design == tag]
    k = int((S["a_" + h] == c).sum())
    lo, hi = proportion_confint(k, len(S), method="wilson")
    print(f"\n{tag}: auditor agrees {k}/{len(S)} [{lo:.2f}, {hi:.2f}]; auditor labels {S['a_' + h].value_counts().to_dict()}")
# ---------------------------------------------------------------- every predicted-positive row in the whole sample
print("\n== all 176 rows: confusion for the 4 mart classes (model vs auditor) ==")
for tag, (h, c) in CLS.items():
    m = D[h] == c
    a = D["a_" + h] == c
    print(f"{c}: model+ auditor+ {int((m & a).sum())} | model+ auditor- {int((m & ~a).sum())} | model- auditor+ {int((~m & a).sum())}")
    for r in D[~m & a].itertuples():
        print(f"   model missed #{r.id} ({r.design}) P={getattr(r, h + '__' + c):.2f} model={getattr(r, h)}")
D.to_parquet(SCR / "f5_unblinded.parquet", index=False)
