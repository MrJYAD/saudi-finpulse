"""AUDIT-F step 4a: corpus prediction integrity + distribution sanity (per app, per month, templates, prior shift).
Prints no review text."""
import sys, json, hashlib
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
ROOT = Path(r".")
RUN = ROOT / "models/a6/20261223-071506"
SCR = Path(__file__).parent
sys.path.insert(0, str(ROOT / "scripts"))
import ar_text as AT  # noqa: E402

cfg = json.loads((RUN / "out/model/a6_config.json").read_text(encoding="utf-8"))
NATIVE = cfg["heads"]
pp = RUN / "out/predictions/a6_corpus_predictions.parquet"
side = json.loads((str(pp) + ".json") and Path(str(pp) + ".json").read_text(encoding="utf-8"))
h = hashlib.sha256(pp.read_bytes()).hexdigest()
print("sha256 matches sidecar:", h == side["output_sha256"])
CP = pd.read_parquet(pp)
# ---- integrity
for hd, cl in NATIVE.items():
    P = CP[[f"{hd}__{c}" for c in cl]].to_numpy(np.float64)
    s = P.sum(1)
    am = np.asarray(cl)[P.argmax(1)]
    print(f"{hd}: prob-sum range [{s.min():.5f}, {s.max():.5f}] | label==argmax {np.mean(am == CP[hd].to_numpy()):.6f} | "
          f"conf==max {np.allclose(P.max(1), CP[hd + '_conf'].to_numpy(), atol=1e-6)} | NaN {np.isnan(P).sum()}")
R = pd.read_parquet(ROOT / "data/processed/reviews/reviews.parquet",
                    columns=["review_uid", "app_key", "store", "review_date", "rating", "text"])
D = CP.merge(R, on="review_uid", how="left", validate="1:1")
assert D.text.notna().all()
D["month"] = pd.to_datetime(D.review_date).dt.to_period("M").astype(str)
D["key"] = D.text.map(AT.dedup_key)
D["nchar"] = D.text.str.len()
TP = D[D.split == "train_pool"].copy()
print("train_pool rows", len(TP), "| date range", D.review_date.min(), D.review_date.max())

KEY = [("friction", "transfer_payment_card_fail"), ("friction", "app_crash_slow_bug"), ("friction", "login_otp_nafath_lock"),
       ("friction", "fees_charges_refund"), ("friction", "credit_decision_limit"), ("friction", "customer_service_unresolved"),
       ("friction", "no_problem"),
       ("churn_intent", "active_quit"), ("churn_intent", "considering_switch"),
       ("competitor", "praises_or_moving_to_competitor"), ("competitor", "prefers_this_over_competitor"),
       ("unmet_need", "instant_finance_bnpl"), ("unmet_need", "cheaper_fx_international_transfer"),
       ("escalation", "mentions_sama_or_formal_complaint"),
       ("sharia_fee_transparency", "sharia_compliance_concern"), ("sharia_fee_transparency", "hidden_or_unclear_fees")]
short = {c: c[:10] for _, c in KEY}

# ---- argmax count vs expected count (sum of calibrated probabilities), train_pool
print("\n== train_pool: argmax share vs mean calibrated probability ==")
rows = []
for hd, c in KEY:
    rows.append({"class": c, "argmax_n": int((TP[hd] == c).sum()), "argmax_%": 100 * (TP[hd] == c).mean(),
                 "sum_p": TP[f"{hd}__{c}"].sum(), "meanp_%": 100 * TP[f"{hd}__{c}"].mean(),
                 "n_p>0.75": int((TP[f"{hd}__{c}"] > 0.75).sum()), "n_p>0.9": int((TP[f"{hd}__{c}"] > 0.9).sum())})
print(pd.DataFrame(rows).round(3).to_string(index=False))

# ---- per app
print("\n== per-app argmax share (%), train_pool ==")
tab = pd.DataFrame({short[c]: TP.groupby("app_key")[hd].apply(lambda s, c=c: 100 * (s == c).mean()) for hd, c in KEY})
tab.insert(0, "n", TP.groupby("app_key").size())
tab.insert(1, "stars", TP.groupby("app_key").rating.mean().round(2))
print(tab.round(1).to_string())
over = TP.groupby("app_key").size()
# any app with > 50% of a non-default class on any head
print("\n== app x class cells with share > 50% (excluding none/no_problem/satisfied/frustrated) ==")
for hd, cl in NATIVE.items():
    for c in cl:
        if c in ("none", "no_problem", "satisfied", "frustrated_staying"):
            continue
        s = TP.groupby("app_key")[hd].apply(lambda x, c=c: (x == c).mean())
        if (s > 0.5).any():
            print(hd, c, s[s > 0.5].round(3).to_dict())
print("(none if blank)")

# ---- per month: monthly share; flag months with share > 3x median and n >= 300
print("\n== monthly spikes (share > 3x the class median over months with n>=300) ==")
mon = TP.groupby("month").size()
okm = mon[mon >= 300].index
for hd, c in KEY:
    s = TP[TP.month.isin(okm)].groupby("month")[hd].apply(lambda x, c=c: (x == c).mean())
    med = s.median()
    spk = s[s > 3 * med]
    if len(spk):
        print(f"{c}: median {100 * med:.2f}% | spikes {(100 * spk).round(2).to_dict()} | n {mon[spk.index].to_dict()}")
print("months with n>=300:", len(okm), okm.min(), okm.max())
# per app x month extreme cells (n >= 100) for the four mart classes
print("\n== app x month cells (n>=100) with share > 5x the app's own median, mart classes ==")
for hd, c in [("friction", "transfer_payment_card_fail"), ("churn_intent", "active_quit"),
              ("competitor", "praises_or_moving_to_competitor"), ("escalation", "mentions_sama_or_formal_complaint")]:
    g = TP.groupby(["app_key", "month"])
    sh = g[hd].apply(lambda x, c=c: (x == c).mean())
    nn = g.size()
    df = pd.DataFrame({"share": sh, "n": nn}).reset_index()
    df = df[df.n >= 100]
    df["app_med"] = df.groupby("app_key").share.transform("median")
    hit = df[(df.share > 5 * df.app_med.clip(lower=0.002)) & (df.share > 0.02)]
    print(c, len(hit), hit.sort_values("share", ascending=False).head(8)[["app_key", "month", "n", "share", "app_med"]].round(3).to_dict("records"))

# ---- template concentration: share of each class's predicted rows coming from its 5 largest dedup keys
print("\n== template concentration (train_pool argmax rows) ==")
for hd, c in KEY:
    sub = TP[TP[hd] == c]
    if not len(sub):
        continue
    vc = sub.key.value_counts()
    print(f"{c}: n={len(sub)} | unique keys {len(vc)} | top-1 key share {vc.iloc[0] / len(sub):.3f} (n={vc.iloc[0]}, "
          f"{len(vc.index[0])} chars) | top-5 share {vc.iloc[:5].sum() / len(sub):.3f} | median chars {sub.nchar.median():.0f}")

# ---- rows identical in key but with different predictions (sanity: same text -> same prediction?)
g = TP.groupby(["key", "app_key", "rating"])
mixed = {hd: int((g[hd].nunique() > 1).sum()) for hd in NATIVE}
print("\nkey x app x rating groups with >1 predicted class (should be ~0: same input -> same output):", mixed,
      "of", g.ngroups, "groups")

# ---- calibration-in-the-large on silver eval splits
lab = []
for f in sorted((ROOT / "data/processed/labeling/silver/final").glob("*.jsonl")):
    if f.stem.startswith(("val_", "test_silver_")):
        lab.append(pd.read_json(f, lines=True, dtype=False))
L = pd.concat(lab, ignore_index=True)
E = L.merge(D, on="review_uid", suffixes=("_y", ""), how="left")
print("\n== eval splits (val+test_silver, n=%d): silver count vs argmax count vs sum of p ==" % len(E))
rows = []
for hd, c in KEY + [("churn_intent", "frustrated_staying")]:
    for sp_ in ["val", "test_silver"]:
        e = E[E.split == sp_]
        yt = e[hd + "_y"].map(lambda v: "other_need" if v == "sme_merchant_tools" else v)
        tp = int(((e[hd] == c) & (yt == c)).sum())
        rows.append({"class": c, "split": sp_, "silver_n": int((yt == c).sum()), "argmax_n": int((e[hd] == c).sum()),
                     "sum_p": round(float(e[f"{hd}__{c}"].sum()), 1), "tp": tp})
print(pd.DataFrame(rows).to_string(index=False))
D[["review_uid", "split", "app_key", "rating", "month", "key", "nchar"]].to_parquet(SCR / "f4_meta.parquet", index=False)
