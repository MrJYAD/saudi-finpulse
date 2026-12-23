"""AUDIT-F step 7: thresholds / aggregation evidence.
(a) CV out-of-fold precision/recall vs threshold (fold models' logits recovered as log p, the selected model's
    per-head temperature applied), for the mart classes and exit_intent;
(b) escalation temperature check on OOF (54 positives) vs the T=1 fallback;
(c) spot-check precision by probability band; adjudicated (lenient) estimates;
(d) named-body keyword gate for SAMA, tested on the spot sample and on all 54 silver positives (recall);
(e) PRAISE with/without an alias hit; migration-style conjunction.
Prints ids/counts only, never text."""
import sys, json, re
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from statsmodels.stats.proportion import proportion_confint

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r".")
RUN = ROOT / "models/a6/20261223-071506"
SCR = Path(__file__).parent
cfg = json.loads((RUN / "out/model/a6_config.json").read_text(encoding="utf-8"))
NAT, T = cfg["heads"], cfg["temperatures"]
oof = pd.read_parquet(SCR / "f3_oof_with_origin.parquet")


def cal(h, Tv=None):
    P = oof[[f"{h}__{c}" for c in NAT[h]]].to_numpy(np.float64)
    z = np.log(np.clip(P, 1e-12, 1)) / (T[h] if Tv is None else Tv)
    z -= z.max(1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def wil(k, n):
    return proportion_confint(k, n, method="wilson") if n else (np.nan, np.nan)


print("== (a) CV OOF (n=4600; enriched) precision / recall at thresholds, calibrated with the shipped T ==")
for h, c in [("churn_intent", "active_quit"), ("competitor", "praises_or_moving_to_competitor"),
             ("friction", "transfer_payment_card_fail"), ("escalation", "mentions_sama_or_formal_complaint"),
             ("sharia_fee_transparency", "sharia_compliance_concern")]:
    P = cal(h)
    j = NAT[h].index(c)
    y = oof[f"{h}__y"].to_numpy() == j
    am = P.argmax(1) == j
    rows = []
    for name, m in [("argmax", am)] + [(f"p>{t}", P[:, j] > t) for t in (0.5, 0.75, 0.9)]:
        tp, n = int((m & y).sum()), int(m.sum())
        rows.append(f"{name}: P {tp}/{n}={tp / max(n, 1):.2f} R {tp}/{y.sum()}={tp / y.sum():.2f}")
    # same on the population-like part only (random 1,600 of train + val 600)
    pop = oof.origin.isin(["train_random", "val"]).to_numpy()
    tp, n = int((am & y & pop).sum()), int((am & pop).sum())
    print(f"{c}: " + " | ".join(rows) + f" || pop-like rows argmax P {tp}/{n} R {tp}/{int((y & pop).sum())} | sum_p {P[:, j].sum():.0f} vs true {y.sum()}")
# exit intent = quit + considering (merged probability)
P = cal("churn_intent")
pe = P[:, 0] + P[:, 1]
y = np.isin(oof["churn_intent__y"].to_numpy(), [0, 1])
for t in (0.5, 0.75, 0.9):
    m = pe > t
    print(f"exit_intent P(quit)+P(cons) > {t}: P {int((m & y).sum())}/{int(m.sum())}={(m & y).sum() / m.sum():.2f} R {(m & y).sum() / y.sum():.2f}")

print("\n== (b) escalation temperature on OOF (54 positives) ==")
Pr = oof[[f"escalation__{c}" for c in NAT["escalation"]]].to_numpy(np.float64)
ye = oof["escalation__y"].to_numpy()
lz = np.log(np.clip(Pr, 1e-12, 1))


def nll_T(t):
    z = lz / t
    z -= z.max(1, keepdims=True)
    return float(-(z[np.arange(len(ye)), ye] - np.log(np.exp(z).sum(1))).mean())


r = minimize_scalar(nll_T, bounds=(0.05, 20), method="bounded")
print(f"OOF-optimal T_escalation = {r.x:.3f} (NLL {r.fun:.4f}; at T=1: {nll_T(1.0):.4f})")
for Tv in (1.0, r.x):
    p1 = cal("escalation", Tv)[:, 0]
    bins = np.digitize(p1, [0.1, 0.3, 0.5, 0.75, 0.9])
    out = []
    for b in range(6):
        m = bins == b
        if m.sum():
            out.append(f"bin{b} n={m.sum()} meanp={p1[m].mean():.3f} pos={(ye[m] == 0).mean():.3f}")
    print(f"T={Tv:.2f}: " + " | ".join(out))
# other heads: is the shipped T also close to the OOF optimum? (sanity)
for h in ["friction", "churn_intent", "competitor", "unmet_need", "sharia_fee_transparency"]:
    Ph = oof[[f"{h}__{c}" for c in NAT[h]]].to_numpy(np.float64)
    yh = oof[f"{h}__y"].to_numpy()
    lzh = np.log(np.clip(Ph, 1e-12, 1))
    f = lambda t: float(-((lzh / t)[np.arange(len(yh)), yh] - np.log(np.exp(lzh / t - (lzh / t).max(1, keepdims=True)).sum(1)) - (lzh / t).max(1)).mean())
    rr = minimize_scalar(f, bounds=(0.05, 20), method="bounded")
    print(f"{h}: shipped T {T[h]:.2f} | OOF-optimal T {rr.x:.2f}")

print("\n== (c) spot check: precision by calibrated-probability band (auditor blind labels) ==")
D = pd.read_parquet(SCR / "f5_unblinded.parquet")
AMB = {"SAMA": {65, 129}, "QUIT": {47, 82}, "PRAISE": {110, 135}, "TRANSFER": {75}}  # adjudicated as truly ambiguous
CONDITIONAL = {49, 172}  # native error (considering), correct as exit_intent
N = json.loads((SCR / "f5_strata_N.json").read_text())
CLS = {"SAMA": ("escalation", "mentions_sama_or_formal_complaint"), "QUIT": ("churn_intent", "active_quit"),
       "PRAISE": ("competitor", "praises_or_moving_to_competitor"), "TRANSFER": ("friction", "transfer_payment_card_fail")}
res = {}
for tag, (h, c) in CLS.items():
    S = D[D.design == tag].copy()
    S["p"] = S[f"{h}__{c}"]
    S["ok_strict"] = S["a_" + h] == c
    S["ok_len"] = S.ok_strict | S.id.isin(AMB[tag])
    if tag == "QUIT":
        S["ok_exit"] = S["a_" + h].isin(["active_quit", "considering_switch"])
        S["ok_exit_len"] = S.ok_exit | S.id.isin(AMB[tag])
    for col in [c_ for c_ in ["ok_strict", "ok_len", "ok_exit", "ok_exit_len"] if c_ in S]:
        kh, nh = int(S[S.stratum == "high"][col].sum()), int((S.stratum == "high").sum())
        kl, nl = int(S[S.stratum == "low"][col].sum()), int((S.stratum == "low").sum())
        Nh, Nl = N[tag]["high_N"], N[tag]["low_N"]
        wh, wl = Nh / (Nh + Nl), Nl / (Nh + Nl)
        ph, pl = kh / nh, kl / nl
        p = wh * ph + wl * pl
        var = wh ** 2 * ph * (1 - ph) / (nh - 1) * (1 - nh / Nh) + wl ** 2 * pl * (1 - pl) / (nl - 1) * (1 - nl / Nl)
        neff = p * (1 - p) / var if var > 0 else nh + nl
        lo, hi = proportion_confint(p * neff, neff, method="wilson")
        hl, hh = wil(kh, nh)
        res[(tag, col)] = dict(argmax=round(p, 3), ci=[round(lo, 3), round(hi, 3)], high=f"{kh}/{nh}", high_ci=[round(hl, 2), round(hh, 2)],
                               low=f"{kl}/{nl}")
        print(tag, col, res[(tag, col)])
    for t in (0.9, 0.95):
        s = S[S.p >= t]
        print(f"   {tag} P>={t}: strict {int(s.ok_strict.sum())}/{len(s)}  lenient {int(s.ok_len.sum())}/{len(s)}")

print("\n== (d) SAMA named-body keyword gate ==")
sys.path.insert(0, str(ROOT / "scripts"))
import ar_text as AT  # noqa: E402
BODY = re.compile(r"(ساما|(^|\s)[وبلف]?ل?سما(\s|$)|بنك (السعودي )?المركزي|المركزي السعودي|مؤسسه النقد|موسسه النقد|"
                  r"حمايه المستهلك|وزاره التجاره|وزاره الماليه|النيابه|الشرطه|محكمه|دعوي|دعوه قضائيه|قضيه|محامي|"
                  r"الجهات (المختصه|المعنيه|الرسميه)|sama|central bank)")
R = pd.read_parquet(ROOT / "data/processed/reviews/reviews.parquet", columns=["review_uid", "text"])
Dt = D.merge(R, on="review_uid")
Dt["gate"] = Dt.text.map(lambda t: bool(BODY.search(AT.normalize(t))))
Sx = Dt[Dt.escalation == "mentions_sama_or_formal_complaint"]
ok = Sx.a_escalation == "mentions_sama_or_formal_complaint"
print(f"spot sample rows predicted SAMA: {len(Sx)}; auditor-true {int(ok.sum())}")
print(f"  gate keeps {int(Sx.gate.sum())}: true {int((Sx.gate & ok).sum())}, false {int((Sx.gate & ~ok).sum())} | "
      f"gate drops {int((~Sx.gate).sum())}: true {int((~Sx.gate & ok).sum())} (ids {Sx.id[~Sx.gate & ok].tolist()}), false {int((~Sx.gate & ~ok).sum())}")
print("  remaining false positives after gate (ids):", Sx.id[Sx.gate & ~ok].tolist())
# recall of the gate on the 54 silver SAMA positives (train_label_set + val)
lab = pd.concat([pd.read_json(f, lines=True, dtype=False)[["review_uid", "escalation"]]
                 for f in sorted((ROOT / "data/processed/labeling/silver/final").glob("*.jsonl"))])
pos = lab[lab.escalation == "mentions_sama_or_formal_complaint"].merge(R, on="review_uid")
pos["gate"] = pos.text.map(lambda t: bool(BODY.search(AT.normalize(t))))
print(f"  silver SAMA positives: {len(pos)}; gate matches {int(pos.gate.sum())} ({pos.gate.mean():.3f})")
neg = lab[lab.escalation == "none"].merge(R, on="review_uid")
neg["gate"] = neg.text.map(lambda t: bool(BODY.search(AT.normalize(t))))
print(f"  silver negatives matching the gate: {int(neg.gate.sum())} of {len(neg)}")
# corpus effect
CP = pd.read_parquet(RUN / "out/predictions/a6_corpus_predictions.parquet",
                     columns=["review_uid", "split", "escalation", "escalation__mentions_sama_or_formal_complaint"])
CPt = CP[(CP.split == "train_pool") & (CP.escalation__mentions_sama_or_formal_complaint > 0.5)].merge(R, on="review_uid")
CPt["gate"] = CPt.text.map(lambda t: bool(BODY.search(AT.normalize(t))))
print(f"  corpus train_pool argmax SAMA: {len(CPt)}; with gate {int(CPt.gate.sum())}")

print("\n== (e) PRAISE: alias hit (splits.competitor_keys) and migration conjunction ==")
S2 = pd.read_parquet(ROOT / "data/processed/labeling/splits.parquet", columns=["review_uid", "competitor_keys"])
Dp = D.merge(S2, on="review_uid")
Px = Dp[Dp.competitor == "praises_or_moving_to_competitor"]
okp = (Px.a_competitor == "praises_or_moving_to_competitor") | Px.id.isin(AMB["PRAISE"])
hit = Px.competitor_keys.fillna("") != ""
print(f"predicted PRAISE rows in sample: {len(Px)} | with alias hit: {int(hit.sum())} (auditor-ok {int((hit & okp).sum())}) | "
      f"no alias hit: {int((~hit).sum())} (auditor-ok {int((~hit & okp).sum())})")
mig = Px.churn_intent.isin(["active_quit", "considering_switch"])
print(f"  PRAISE & churn in (quit, considering): {int(mig.sum())} (auditor-ok competitor {int((mig & okp).sum())}; "
      f"auditor also exit {int((mig & okp & Px.a_churn_intent.isin(['active_quit', 'considering_switch'])).sum())})")
print("  PRAISE false positives with an alias hit (ids):", Px.id[hit & ~okp].tolist())
