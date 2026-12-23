"""AUDIT-L: near-duplicate texts with different labels (char n-gram TF-IDF cosine on normalized text)."""
import sys
sys.path.insert(0, r"scratch\AUDIT-L")
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np, pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from load import load, norm, S, HEADS

f = load().reset_index(drop=True)
f["nt"] = f.text.map(norm)
vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=1, sublinear_tf=True)
X = vec.fit_transform(f.nt)
sim = (X @ X.T).tocoo()
pairs = [(i, j, v) for i, j, v in zip(sim.row, sim.col, sim.data) if i < j and v >= 0.80]
print("pairs >= 0.80:", len(pairs), " exact normalized dup pairs:",
      sum(1 for i, j, v in pairs if f.nt[i] == f.nt[j]))
rows = []
for i, j, v in pairs:
    diff = [h for h in HEADS + ["competitor_app_key"] if f.at[i, h] != f.at[j, h]
            and not (h == "competitor_app_key" and pd.isna(f.at[i, h]) and pd.isna(f.at[j, h]))]
    rows.append(dict(sim=round(float(v), 3), exact=f.nt[i] == f.nt[j], same_app=f.app_key[i] == f.app_key[j],
                     same_rating=f.rating[i] == f.rating[j], split_i=f.split[i], split_j=f.split[j],
                     uid_i=f.review_uid[i], uid_j=f.review_uid[j], diff=",".join(diff),
                     **{f"{h}_i": f.at[i, h] for h in HEADS}, **{f"{h}_j": f.at[j, h] for h in HEADS},
                     key_i=f.competitor_app_key[i], key_j=f.competitor_app_key[j],
                     amb_i=f.ambiguous[i], amb_j=f.ambiguous[j],
                     app_i=f.app_key[i], app_j=f.app_key[j], r_i=f.rating[i], r_j=f.rating[j],
                     len_i=len(f.text[i]), len_j=len(f.text[j]),
                     t_i=" ".join(f.text[i].split()), t_j=" ".join(f.text[j].split())))
d = pd.DataFrame(rows)
print("pairs with any label difference:", int((d["diff"] != "").sum()))
print("cross-split pairs:", int((d.split_i != d.split_j).sum()),
      "| cross-split with train vs val/test_silver:",
      int(((d.split_i != d.split_j) & ((d.split_i != "train") | (d.split_j != "train"))).sum()))
print(d[d["diff"] != ""]["diff"].str.split(",").explode().value_counts().to_string())
d.to_json(S / "neardup_pairs.jsonl", orient="records", lines=True, force_ascii=False)
with open(S / "neardup_read.txt", "w", encoding="utf-8") as fh:
    for k, r in d[d["diff"] != ""].sort_values("sim", ascending=False).iterrows():
        fh.write(f"## pair {k} sim={r.sim} exact={r.exact} diff={r['diff']} splits={r.split_i}/{r.split_j}\n")
        for s in ("i", "j"):
            lab = "|".join(str(r[f'{h}_{s}']) for h in HEADS)
            fh.write(f"  {s} {r[f'uid_{s}'][:10]} [{r[f'app_{s}']} {r[f'r_{s}']}*] {lab}|key={r[f'key_{s}']}|amb={r[f'amb_{s}']} :: {r[f't_{s}']}\n")
