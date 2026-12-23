"""AUDIT-F step 4b: decompose the monthly spikes by app (composition vs genuine event vs model artefact). No text printed."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
pd.set_option("display.width", 250)
ROOT = Path(r".")
RUN = ROOT / "models/a6/20261223-071506"
SCR = Path(__file__).parent
M = pd.read_parquet(SCR / "f4_meta.parquet")
CP = pd.read_parquet(RUN / "out/predictions/a6_corpus_predictions.parquet",
                     columns=["review_uid", "friction", "churn_intent", "competitor", "unmet_need", "escalation",
                              "sharia_fee_transparency", "friction_conf", "unmet_need_conf"])
D = M.merge(CP, on="review_uid")
TP = D[D.split == "train_pool"]


def decompose(head, cls, months):
    sub = TP[TP.month.isin(months)]
    g = sub.groupby("app_key")
    t = pd.DataFrame({"n": g.size(), "pos": g[head].apply(lambda s: (s == cls).sum())})
    t["share%"] = 100 * t.pos / t.n
    base = TP[~TP.month.isin(months)].groupby("app_key")[head].apply(lambda s: 100 * (s == cls).mean())
    t["share%_other_months"] = base
    t = t.sort_values("pos", ascending=False).head(6)
    print(f"\n{cls} in {months}: total n={len(sub)} pos={int((sub[head] == cls).sum())}")
    print(t.round(2).to_string())


decompose("friction", "app_crash_slow_bug", ["2022-10", "2022-11"])
decompose("unmet_need", "cheaper_fx_international_transfer", ["2025-08", "2025-09"])
decompose("friction", "customer_service_unresolved", ["2025-08", "2025-09", "2025-12", "2026-03", "2026-04", "2026-07", "2026-12"])
decompose("unmet_need", "instant_finance_bnpl", ["2021-11", "2022-01", "2022-07"])
decompose("sharia_fee_transparency", "sharia_compliance_concern", ["2021-10", "2022-01", "2023-11"])
decompose("friction", "fees_charges_refund", ["2022-07"])
decompose("sharia_fee_transparency", "hidden_or_unclear_fees", ["2022-07"])
decompose("churn_intent", "considering_switch", ["2023-09", "2023-10"])
# app mix per year (composition effect)
TP2 = TP.assign(year=TP.month.str[:4])
print("\napp share of train_pool rows by year (%):")
print((100 * pd.crosstab(TP2.year, TP2.app_key, normalize="index")).round(1).to_string())
# volume per app per month around the 2022-10 spike
for app in ["snb", "al_rajhi"]:
    s = TP[(TP.app_key == app) & TP.month.between("2022-06", "2023-03")]
    print(app, s.groupby("month").size().to_dict())
    print(app, "crash share", s.groupby("month").friction.apply(lambda x: round(100 * (x == "app_crash_slow_bug").mean(), 1)).to_dict())
# uid lists for reading samples of the spikes (scratch only)
rng = np.random.default_rng(5)
samp = {}
for name, cond in {
    "crash_2022_10": (TP.month.isin(["2022-10", "2022-11"])) & (TP.friction == "app_crash_slow_bug"),
    "fx_2025_09": (TP.month.isin(["2025-08", "2025-09"])) & (TP.unmet_need == "cheaper_fx_international_transfer"),
    "cs_2025": (TP.month >= "2025-08") & (TP.friction == "customer_service_unresolved"),
}.items():
    u = TP.review_uid[cond].to_numpy()
    samp[name] = rng.choice(u, size=min(12, len(u)), replace=False)
pd.DataFrame([(k, u) for k, v in samp.items() for u in v], columns=["probe", "review_uid"]).to_csv(SCR / "f4b_probe_uids.csv", index=False)
