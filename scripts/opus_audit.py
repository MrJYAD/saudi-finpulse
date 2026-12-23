"""AUDIT-D: Sonnet silver labels vs Opus on a 200-review stratified audit sample (reproducible numbers).

  python -I -X utf8 scripts/opus_audit.py design            # re-derive the sample from the seed, compare with the CSV
  python -I -X utf8 scripts/opus_audit.py compare [--labels silver/opus_audit_sample_blind.jsonl]

Files (data/processed/labeling/silver/, git-ignored, no review text):
  opus_audit_sample_blind.jsonl   Opus labels written before any Sonnet label was seen (rubric v1.1 class set)
  opus_audit_sample.jsonl         the same after review: 19 head corrections + 12 ambiguous flags (rubric v1.2)
  opus_audit_sample_design.csv    sample uids, stratum/cell, design weight N_cell / n_cell
  opus_audit_disagreements.csv    every passA-vs-Opus(blind) disagreement with its AUDIT-D category
Design: population = the 4,850 batch rows. Mutually exclusive cells built from the archived Sonnet passA/passB labels:
  RARE:<class>  either pass gave a rare class (item -> its rarest flagged class)
  AMB:<eval|train>, HMISS:<eval|train> (a rare-class regex heuristic fired), REST:<eval|train>
Simple random sampling within cells, seed 20261223. Population estimates use the stratified estimator with a
within-cell bootstrap (2,000 draws) for 95% intervals.
"""
import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import cohen_kappa_score

LAB = Path(__file__).resolve().parents[1] / "data/processed/labeling"
SIL = LAB / "silver"
HEADS = ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"]
RARE = {
    "friction": ["credit_decision_limit", "customer_service_unresolved"],
    "churn_intent": ["active_quit", "considering_switch"],
    "competitor": ["praises_or_moving_to_competitor", "prefers_this_over_competitor"],
    "unmet_need": ["instant_finance_bnpl", "cheaper_fx_international_transfer", "cards_cashback_rewards",
                   "limits_bills_autopay_controls", "sme_merchant_tools", "other_need"],
    "escalation": ["mentions_repeat_contact_or_tickets", "mentions_sama_or_formal_complaint"],
    "sharia_fee_transparency": ["sharia_compliance_concern", "hidden_or_unclear_fees"],
}
HMISS = {"sharia", "escalation", "churn_quit", "competitor", "fees"}
FIXED = {"AMB:eval": 20, "AMB:train": 25, "HMISS:eval": 6, "HMISS:train": 14, "REST:eval": 20, "REST:train": 25}
SEED = 20261223


def load_pass(p):
    out = {}
    for f in sorted((SIL / "_archive_sonnet" / p).glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                out[d["review_uid"]] = d
    return out


def design():
    rows = []
    for f in sorted((LAB / "batches").glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                rows.append((d["review_uid"], f.stem))
    U = pd.DataFrame(rows, columns=["review_uid", "batch"]).set_index("review_uid")
    sp = pd.read_parquet(LAB / "splits.parquet").set_index("review_uid")
    U["split"] = sp.split.reindex(U.index)
    U["heur"] = sp.heur_hits.reindex(U.index)
    U["sg"] = U.split.map(lambda s: "eval" if s in ("val", "test_silver") else "train")
    A, B = load_pass("passA"), load_pass("passB")
    freq = Counter(d[h] for d in A.values() for h in HEADS)
    order = sorted([c for cs in RARE.values() for c in cs], key=lambda c: freq[c])
    cell = {}
    for u in U.index:
        labs = [x for x in (A.get(u), B.get(u)) if x]
        flagged = {d[h] for d in labs for h in HEADS if d[h] in RARE[h]}
        sg = U.at[u, "sg"]
        if flagged:
            cell[u] = "RARE:" + next(c for c in order if c in flagged)
        elif any(d["ambiguous"] for d in labs):
            cell[u] = f"AMB:{sg}"
        elif set(str(U.at[u, "heur"]).split("|")) & HMISS:
            cell[u] = f"HMISS:{sg}"
        else:
            cell[u] = f"REST:{sg}"
    U["cell"] = pd.Series(cell)
    N = U.cell.value_counts()
    alloc = dict(FIXED)
    budget = 200 - sum(alloc.values())
    rc = sorted([c for c in N.index if c.startswith("RARE:")], key=lambda c: N[c])
    for i, c in enumerate(rc):
        alloc[c] = int(min(-(-budget // (len(rc) - i)), N[c]))
        budget -= alloc[c]
    rng = random.Random(SEED)
    picks = []
    for c, n in sorted(alloc.items()):
        picks += [(u, c) for u in rng.sample(sorted(U.index[U.cell == c]), n)]
    rng.shuffle(picks)
    got = pd.DataFrame([{"seq": i, "review_uid": u, "cell": c, "N_cell": int(N[c]), "n_cell": alloc[c]}
                        for i, (u, c) in enumerate(picks, 1)])
    saved = pd.read_csv(SIL / "opus_audit_sample_design.csv")
    same = got[["seq", "review_uid", "cell", "N_cell", "n_cell"]].equals(saved[["seq", "review_uid", "cell", "N_cell", "n_cell"]])
    print("design reproduces the saved sample:", same, "| cells", len(alloc), "| population", int(N.sum()))
    return 0 if same else 1


def compare(labels_path):
    O = pd.DataFrame([json.loads(l) for l in open(labels_path, encoding="utf-8") if l.strip()]).set_index("review_uid")
    D = pd.read_csv(SIL / "opus_audit_sample_design.csv").set_index("review_uid")
    A = pd.DataFrame(load_pass("passA").values()).set_index("review_uid")
    B = pd.DataFrame(load_pass("passB").values()).set_index("review_uid")
    A, B = A.loc[A.index.intersection(O.index)], B.loc[B.index.intersection(O.index)]
    rng = np.random.default_rng(7)

    def wmean(x, w):
        return float(np.sum(x * w) / np.sum(w))

    def ci(x, w, cells):
        groups = [np.where(cells == c)[0] for c in np.unique(cells)]
        v = [wmean(x[ii], w[ii]) for ii in (np.concatenate([rng.choice(g, len(g)) for g in groups]) for _ in range(2000))]
        return [round(float(q), 3) for q in np.percentile(v, [2.5, 97.5])]

    out = {"labels": Path(labels_path).name, "n": len(O), "n_passB": len(B), "heads": {}}
    print(f"{'head':26s} {'pass':6s}   n  agree  kappa  pop-weighted [95% CI]   | A-vs-B agree kappa")
    for h in HEADS:
        out["heads"][h] = {}
        for name, S in (("passA", A), ("passB", B)):
            u = S.index
            x = (O.loc[u, h].values == S.loc[u, h].values).astype(float)
            w = D.loc[u, "weight"].values
            r = {"n": len(u), "agree": round(float(x.mean()), 3), "kappa": round(cohen_kappa_score(O.loc[u, h], S.loc[u, h]), 3),
                 "agree_pop": round(wmean(x, w), 3), "ci95_pop": ci(x, w, D.loc[u, "cell"].values)}
            out["heads"][h][name] = r
        ub = B.index
        ab = {"agree": round(float((A.loc[ub, h] == B.loc[ub, h]).mean()), 3),
              "kappa": round(cohen_kappa_score(A.loc[ub, h], B.loc[ub, h]), 3)}
        out["heads"][h]["A_vs_B"] = ab
        for name in ("passA", "passB"):
            r = out["heads"][h][name]
            tail = f"| {ab['agree']:.3f} {ab['kappa']:.2f}" if name == "passA" else ""
            print(f"{h:26s} {name:6s} {r['n']:3d}  {r['agree']:.3f}  {r['kappa']:.2f}   {r['agree_pop']:.3f} {r['ci95_pop']}  {tail}")
    for name, S in (("passA", A), ("passB", B)):
        u = S.index
        allm = np.all([(O.loc[u, h].values == S.loc[u, h].values) for h in HEADS], axis=0).astype(float)
        out[f"all6_{name}"] = {"agree": round(float(allm.mean()), 3), "agree_pop": round(wmean(allm, D.loc[u, "weight"].values), 3)}
        out[f"ambiguous_{name}"] = {"opus_rate": round(float(O.loc[u, "ambiguous"].mean()), 3),
                                    "sonnet_rate": round(float(S.loc[u, "ambiguous"].mean()), 3),
                                    "kappa": round(cohen_kappa_score(O.loc[u, "ambiguous"], S.loc[u, "ambiguous"]), 3)}
    print("all 6 heads:", out["all6_passA"], out["all6_passB"])
    print("ambiguous flag:", out["ambiguous_passA"], out["ambiguous_passB"])
    pc = []
    for h in HEADS:
        o, s = O.loc[A.index, h], A[h]
        for c in sorted(set(o) | set(s)):
            tp = int(((o == c) & (s == c)).sum())
            pc.append({"head": h, "class": c, "opus_n": int((o == c).sum()), "sonnetA_n": int((s == c).sum()),
                       "precision": round(tp / max((s == c).sum(), 1), 2), "recall": round(tp / max((o == c).sum(), 1), 2)})
    out["per_class_passA"] = pc
    dest = SIL / f"opus_audit_compare_{Path(labels_path).stem}.json"
    dest.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("wrote", dest.name)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["design", "compare"])
    ap.add_argument("--labels", default=str(SIL / "opus_audit_sample_blind.jsonl"))
    a = ap.parse_args()
    sys.exit(design() if a.cmd == "design" else compare(a.labels))
