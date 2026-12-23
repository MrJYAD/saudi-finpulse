"""AUDIT-F step 1: split / uid / leakage checks for A6 (no review text printed; no labels of test_human read)."""
import sys, json
from pathlib import Path
import numpy as np
import pandas as pd
import scipy.sparse as sp

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r".")
RUN = ROOT / "models/a6/20261223-071506"
LAB = ROOT / "data/processed/labeling"
sys.path.insert(0, str(ROOT / "scripts"))
import ar_text as AT  # noqa: E402

out = {}
S = pd.read_parquet(LAB / "splits.parquet")
print("splits cols", list(S.columns))
print("splits rows", len(S), "uid unique", S.review_uid.is_unique)
print(S.split.value_counts().to_dict())
out["split_counts"] = S.split.value_counts().to_dict()

# ---- dup groups spanning splits
def fam(s):
    return {"train_label_set": "train", "train_pool": "train"}.get(s, s)
S["fam"] = S.split.map(fam)
g = S.groupby("dup_group").fam.agg(lambda x: tuple(sorted(set(x))))
multi = g[g.map(len) > 1]
print("dup groups spanning >1 split family:", len(multi), pd.Series(multi.values).value_counts().to_dict())
core = g.map(lambda t: tuple(x for x in t if x != "eval_dup_excluded"))
bad = core[core.map(len) > 1]
print("groups spanning >1 of {test_human,test_silver,val,train}:", len(bad))
# every eval_dup_excluded row must share its group with exactly one eval representative
ede = S[S.split == "eval_dup_excluded"]
rep_of = S[S.split.isin(["test_human", "test_silver", "val"])].groupby("dup_group").split.agg(list)
ede_rep = ede.dup_group.map(rep_of)
print("eval_dup_excluded rows", len(ede), "with eval rep:", ede_rep.notna().sum(),
      "rep split counts", pd.Series([r[0] if isinstance(r, list) and len(r) == 1 else str(r) for r in ede_rep]).value_counts().to_dict())
th = S[S.split == "test_human"]
th_sib = S[(S.split == "eval_dup_excluded") & S.dup_group.isin(set(th.dup_group))]
print("test_human", len(th), "siblings", len(th_sib))
banned = set(th.review_uid) | set(th_sib.review_uid)

# ---- corpus predictions
CP = pd.read_parquet(RUN / "out/predictions/a6_corpus_predictions.parquet", columns=["review_uid", "split"])
print("corpus rows", len(CP), "unique", CP.review_uid.is_unique)
print("corpus split counts", CP.split.value_counts().to_dict())
m = CP.merge(S[["review_uid", "split"]], on="review_uid", how="left", suffixes=("", "_S"))
print("corpus uids missing from splits:", m.split_S.isna().sum(), "| split mismatches:", (m.split != m.split_S).sum())
print("corpus ∩ banned:", len(set(CP.review_uid) & banned))
expected = set(S.review_uid) - banned
print("corpus == all usable minus banned:", set(CP.review_uid) == expected, len(expected))

# ---- silver labels: uid sets per file prefix
lab_rows = []
for f in sorted((LAB / "silver/final").glob("*.jsonl")):
    d = pd.read_json(f, lines=True, dtype=False)[["review_uid"]]
    d["file"] = f.stem
    lab_rows.append(d)
L = pd.concat(lab_rows, ignore_index=True)
L["fsplit"] = np.where(L.file.str.startswith("train_"), "train_label_set",
                       np.where(L.file.str.startswith("val_"), "val", "test_silver"))
lm = L.merge(S[["review_uid", "split"]], on="review_uid", how="left")
print("silver/final rows", len(L), "unique", L.review_uid.is_unique, "file-split vs splits mismatches", (lm.fsplit != lm.split).sum())
print("silver ∩ banned:", len(set(L.review_uid) & banned))

# ---- run artefacts
for rd in sorted((RUN / "runs").iterdir()) + sorted((RUN / "ablation").iterdir()):
    z = np.load(rd / "preds.npz")
    uv, ut = set(z["uid_val"].astype(str)), set(z["uid_test"].astype(str))
    ok_v = uv == set(S.review_uid[S.split == "val"])
    ok_t = ut == set(S.review_uid[S.split == "test_silver"])
    print(f"{rd.name}: val {len(uv)} ok={ok_v} test {len(ut)} ok={ok_t} overlap={len(uv & ut)}")
oof = pd.concat([pd.read_parquet(f, columns=["review_uid", "split", "fold"]) for f in sorted((RUN / "cv").glob("*/oof.parquet"))])
print("oof rows", len(oof), "unique", oof.review_uid.is_unique, oof.split.value_counts().to_dict(),
      "folds", oof.fold.value_counts().sort_index().to_dict())
pool = set(S.review_uid[S.split.isin(["train_label_set", "val"])])
print("oof == train_label_set ∪ val:", set(oof.review_uid) == pool, "| oof ∩ test_silver:",
      len(set(oof.review_uid) & set(S.review_uid[S.split == "test_silver"])), "| oof ∩ banned:", len(set(oof.review_uid) & banned))
TH = pd.read_parquet(RUN / "test_human_local/a6_test_human_predictions.parquet", columns=["review_uid", "split"])
print("test_human_local rows", len(TH), TH.split.value_counts().to_dict(), "== banned:", set(TH.review_uid) == banned,
      "overlap with corpus:", len(set(TH.review_uid) & set(CP.review_uid)))

# ---- near-duplicate recomputation on CURRENT text (5-gram shingles of dedup_key, exact Jaccard)
R = pd.read_parquet(ROOT / "data/processed/reviews/reviews.parquet", columns=["review_uid", "text"])
D = S[["review_uid", "split", "dup_group"]].merge(R, on="review_uid", how="left", validate="1:1")
assert D.text.notna().all()
D["key"] = D.text.map(AT.dedup_key)
uniq = pd.Index(sorted(set(D.key)))
D["kid"] = uniq.get_indexer(D.key)
print("unique dedup keys (current text):", len(uniq))
voc = {}
rows, cols = [], []
sizes = np.zeros(len(uniq), dtype=np.int64)
for i, k in enumerate(uniq):
    sh = {k} if len(k) <= 5 else {k[j:j + 5] for j in range(len(k) - 4)}
    sizes[i] = len(sh)
    for s in sh:
        cols.append(voc.setdefault(s, len(voc)))
        rows.append(i)
X = sp.csr_matrix((np.ones(len(rows), dtype=np.float32), (rows, cols)), shape=(len(uniq), len(voc)))
print("shingle matrix", X.shape, X.nnz)

def max_jacc(query_kids, target_kids, thr=(0.7, 0.8)):
    """for each query key id: max Jaccard against target key ids (excluding identical key id only if not in target)."""
    q = X[query_kids]
    t = X[target_kids]
    inter = (q @ t.T).tocoo()
    jac = inter.data / (sizes[query_kids][inter.row] + sizes[target_kids][inter.col] - inter.data)
    best = np.zeros(len(query_kids))
    np.maximum.at(best, inter.row, jac)
    return best

res = {}
key_of = D.set_index("review_uid").kid
for qs in ["test_human", "test_silver", "val"]:
    qk = D.kid[D.split == qs].to_numpy()
    for ts in ["train_label_set", "train_pool", "val", "test_silver", "test_human", "eval_dup_excluded_nonsib", "corpus_file"]:
        if ts == qs:
            continue
        if ts == "eval_dup_excluded_nonsib":
            tmask = (D.split == "eval_dup_excluded") & ~D.review_uid.isin(th_sib.review_uid)
        elif ts == "corpus_file":
            tmask = D.review_uid.isin(set(CP.review_uid)) & (D.split != qs)
        else:
            tmask = D.split == ts
        tk = np.unique(D.kid[tmask].to_numpy())
        if len(tk) == 0:
            continue
        b = max_jacc(qk, tk)
        res[(qs, ts)] = {"n_q": int(len(qk)), "ge_1.0": int((b >= 0.999).sum()), "ge_0.8": int((b >= 0.8).sum()),
                         "ge_0.7": int((b >= 0.7).sum())}
        print(qs, "vs", ts, res[(qs, ts)])

# which test_silver rows have a >=0.7 twin in train_label_set? (for sensitivity of the headline)
qk = D[D.split == "test_silver"]
tk = np.unique(D.kid[D.split == "train_label_set"].to_numpy())
b = max_jacc(qk.kid.to_numpy(), tk)
flag = qk.review_uid[b >= 0.7].tolist()
lens = qk.text.str.len()[b >= 0.7].tolist()
print("test_silver rows with >=0.7 Jaccard twin in train_label_set:", len(flag), "text lengths", lens)
pd.DataFrame({"review_uid": qk.review_uid, "max_jacc_train_label_set": b}).to_csv(
    Path(__file__).parent / "f1_test_silver_twins.csv", index=False)
qk = D[D.split == "val"]
b = max_jacc(qk.kid.to_numpy(), tk)
print("val rows with >=0.7 twin in train_label_set:", int((b >= 0.7).sum()), ">=0.8:", int((b >= 0.8).sum()))
