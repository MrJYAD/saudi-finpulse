"""A5a: near-duplicate grouping + leakage-safe splits + LLM-annotation batches.

    python -I -X utf8 scripts/make_splits.py [--force]

GUARD (AUDIT-D): splits.parquet is the frozen source of truth. Labels are keyed to it, and this script can no
longer reproduce the same draw, because the Gate-1 PII re-clean changed review text after the split. The script
therefore refuses to run when splits.parquet exists, unless --force is given. To refresh batch text after
re-cleaning, run scripts/build_batches.py instead.

Outputs (data/processed/labeling/):
  splits.parquet   review_uid, split, dup_group, sel_reason, group_size, app_key, store, rating, heur_hits
  batches/*.jsonl  {"review_uid","app_key","rating","text"} x 200 (train_label_set, val, test_silver)
  test_human.parquet  review_uid, app_key, store, rating, text, order_idx (input of label_app.py; LOCAL ONLY)
  split_stats.json    numbers copied into the work log

split values:
  test_human | test_silver | val            evaluation samples (one representative per dup group)
  eval_dup_excluded                         other members of a dup group whose representative is in an eval split
                                            (kept out of train AND eval -> no leakage, eval sizes exact)
  train_label_set                           ~4,000 training reviews sent to LLM annotators (subset of the train pool)
  train_pool                                remaining training reviews (unlabeled)
"""
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from datasketch import MinHash, MinHashLSH

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ar_text as AT  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REV = ROOT / "data/processed/reviews/reviews.parquet"
ALIAS = ROOT / "data/processed/aliases/aliases.csv"
OUT = ROOT / "data/processed/labeling"
SEED = 20261222
NUM_PERM = 128
JACC = 0.8
SHINGLE = 5

SIZES = {"test_human": 300, "test_silver": 250, "val": 600}
MIN_PER_APP = 10
RATING_MIX = {"neg": 0.50, "mid": 0.25, "pos": 0.25}  # 1-2, 3, 4-5 stars
LABEL_SET_N = 4000
RANDOM_SHARE = 0.40
BATCH = 200


def rbucket(r):
    return "neg" if r <= 2 else ("mid" if r == 3 else "pos")


# ---------------------------------------------------------------- dedup
class UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.p[max(a, b)] = min(a, b)


def shingles(s):
    if len(s) <= SHINGLE:
        return {s}
    return {s[i:i + SHINGLE] for i in range(len(s) - SHINGLE + 1)}


def dedup_groups(keys):
    """keys: list of dedup_key strings (one per row). Returns group id per row + stats."""
    uniq = sorted(set(keys))
    idx = {k: i for i, k in enumerate(uniq)}
    sh = [shingles(k) for k in uniq]
    mhs = MinHash.bulk([[x.encode("utf8") for x in s] for s in sh], num_perm=NUM_PERM, seed=1)
    lsh = MinHashLSH(threshold=JACC, num_perm=NUM_PERM)
    for i, m in enumerate(mhs):
        lsh.insert(i, m)
    uf = UF(len(uniq))
    n_cand = n_ver = 0
    for i, m in enumerate(mhs):
        for j in lsh.query(m):
            if j <= i:
                continue
            n_cand += 1
            a, b = sh[i], sh[j]
            if len(a & b) / len(a | b) >= JACC:  # verify with exact Jaccard (LSH is approximate)
                n_ver += 1
                uf.union(i, j)
    root = [uf.find(i) for i in range(len(uniq))]
    g_of_key = np.array(root)[[idx[k] for k in keys]]
    return g_of_key, {"n_unique_keys": len(uniq), "lsh_candidate_pairs": n_cand, "verified_pairs": n_ver}


# ---------------------------------------------------------------- allocation helpers
def largest_remainder(weights, total):
    w = np.asarray(weights, float)
    raw = w / w.sum() * total
    base = np.floor(raw).astype(int)
    rem = total - base.sum()
    for i in np.argsort(-(raw - base))[:rem]:
        base[i] += 1
    return base


def alloc_app(avail_by_app, n, rng_apps):
    apps = sorted(avail_by_app)
    extra = n - MIN_PER_APP * len(apps)
    add = largest_remainder([np.sqrt(avail_by_app[a]) for a in apps], extra)
    return {a: MIN_PER_APP + int(x) for a, x in zip(apps, add)}


def alloc_app_bucket(n_app):
    """2-D allocation: rows = apps (totals fixed), cols = rating buckets (global targets ~ RATING_MIX)."""
    apps = sorted(n_app)
    total = sum(n_app.values())
    col_t = dict(zip(RATING_MIX, largest_remainder(list(RATING_MIX.values()), total)))
    cell = {}
    frac = []
    for a in apps:
        for b, p in RATING_MIX.items():
            raw = n_app[a] * p
            cell[(a, b)] = int(np.floor(raw))
            frac.append((raw - np.floor(raw), a, b))
    row_def = {a: n_app[a] - sum(cell[(a, b)] for b in RATING_MIX) for a in apps}
    col_def = {b: col_t[b] - sum(cell[(a, b)] for a in apps) for b in RATING_MIX}
    for f, a, b in sorted(frac, reverse=True):
        if row_def[a] > 0 and col_def[b] > 0:
            cell[(a, b)] += 1
            row_def[a] -= 1
            col_def[b] -= 1
    for a in apps:  # any leftover (rare): give to the bucket with most global deficit, else neg
        while row_def[a] > 0:
            b = max(col_def, key=col_def.get)
            cell[(a, b)] += 1
            row_def[a] -= 1
            col_def[b] -= 1
    return cell


def sample_eval(cand, n, rng):
    """cand: DataFrame of eligible representatives (one per group). Stratified by app, rating bucket, store."""
    avail = cand.groupby("app_key").size().to_dict()
    n_app = alloc_app(avail, n, rng)
    cells = alloc_app_bucket(n_app)
    picks = []
    shortfall = 0
    for a in sorted(n_app):
        ca = cand[cand.app_key == a]
        apple_share = (ca.store == "apple").mean()
        apple_target = max(1 if apple_share > 0 else 0, int(round(n_app[a] * apple_share)))
        # distribute Apple picks over buckets, biggest cells first, limited by availability
        apple_cell = {}
        for b in sorted(RATING_MIX, key=lambda b: -cells[(a, b)]):
            k = cells[(a, b)]
            av = int(((ca.rb == b) & (ca.store == "apple")).sum())
            take = min(k, av, apple_target - sum(apple_cell.values()))
            apple_cell[b] = max(0, take)
        for b in RATING_MIX:
            k = cells[(a, b)]
            cab = ca[ca.rb == b]
            na = apple_cell.get(b, 0)
            pa = cab[cab.store == "apple"]
            pp = cab[cab.store == "play"]
            npl = k - na
            if len(pp) < npl:  # not enough Play rows in this cell -> top up from Apple
                na = min(len(pa), na + npl - len(pp))
                npl = len(pp)
            got = []
            if na:
                got.append(pa.sample(na, random_state=rng.randint(0, 2**31)))
            if npl:
                got.append(pp.sample(npl, random_state=rng.randint(0, 2**31)))
            got = pd.concat(got) if got else cab.iloc[:0]
            shortfall += k - len(got)
            picks.append(got)
    out = pd.concat(picks)
    if shortfall:  # top up within app if a cell was too thin (should not happen at these sizes)
        rest = cand.drop(out.index)
        out = pd.concat([out, rest.sample(shortfall, random_state=rng.randint(0, 2**31))])
    return out


# ---------------------------------------------------------------- main
def main(force=False):
    if (OUT / "splits.parquet").exists() and not force:
        raise SystemExit("REFUSING to overwrite data/processed/labeling/splits.parquet (frozen; labels depend on it). "
                         "Use scripts/build_batches.py to refresh text, or --force if a new split is really intended.")
    rng = random.Random(SEED)
    df = pd.read_parquet(REV, columns=["review_uid", "app_key", "store", "rating", "text", "lang_flag", "is_low_content"])
    df = df[(df.lang_flag == "ar") & (~df.is_low_content)].reset_index(drop=True)
    df["norm"] = df.text.map(AT.normalize)
    df["dkey"] = df.text.map(AT.dedup_key)
    df["rb"] = df.rating.map(rbucket)
    print("usable rows", len(df), flush=True)

    # ---- dedup
    groups, dstats = dedup_groups(df.dkey.tolist())
    # relabel groups: 0..G-1 by size desc
    gs = pd.Series(groups).value_counts()
    remap = {g: i for i, g in enumerate(gs.index)}
    df["dup_group"] = pd.Series(groups).map(remap).astype(int).values
    df["group_size"] = df.dup_group.map(df.dup_group.value_counts())
    n_exact_groups = df.dkey.nunique()
    gsz = df.drop_duplicates("dup_group").group_size
    dstats.update({
        "n_rows": int(len(df)), "n_groups": int(df.dup_group.nunique()), "n_exact_key_groups": int(n_exact_groups),
        "n_singletons": int((gsz == 1).sum()), "rows_in_multi_groups": int((df.group_size > 1).sum()),
        "n_groups_size_ge_10": int((gsz >= 10).sum()), "n_groups_size_ge_100": int((gsz >= 100).sum()),
    })
    top = df[df.group_size >= 1].drop_duplicates("dup_group").nlargest(12, "group_size")
    largest = []
    for r in top.itertuples():
        members = df[df.dup_group == r.dup_group]
        largest.append({"dup_group": int(r.dup_group), "size": int(r.group_size),
                        "n_apps": int(members.app_key.nunique()),
                        "example_key": members.dkey.value_counts().index[0][:40],
                        "mean_rating": round(float(members.rating.mean()), 2)})
    dstats["largest_groups"] = largest
    print("dedup", {k: v for k, v in dstats.items() if k != "largest_groups"}, flush=True)

    # ---- heuristics (computed on all usable rows, reported on full corpus and train pool)
    alias_rx, alias_terms = AT.load_alias_patterns(ALIAS)
    hits = {h: df.norm.map(lambda t, rx=rx: bool(rx.search(t))) for h, rx in AT.HEURISTICS.items()}
    comp = [AT.competitor_hits(t, a, alias_rx) for t, a in zip(df.norm, df.app_key)]
    df["competitor_keys"] = ["|".join(c) for c in comp]
    hits["competitor"] = pd.Series([bool(c) for c in comp]) | hits.pop("competitor_generic")
    for h in AT.HEUR_ORDER:
        df["h_" + h] = hits[h].values
    df["heur_hits"] = df[["h_" + h for h in AT.HEUR_ORDER]].apply(
        lambda r: "|".join(h for h in AT.HEUR_ORDER if r["h_" + h]), axis=1)
    # alias frequency check (A4 asked for it)
    alias_freq = Counter()
    for app, ts in alias_terms.items():
        for t in ts:
            rx = AT.re.compile(r"(?<![\w])(?:[وبلفك]{0,2})" + AT.re.escape(t) + r"(?![a-z])")
            alias_freq[(app, t)] = int(df.norm.str.contains(rx).sum())

    # ---- eval splits: sample group representatives
    reps = df.sample(frac=1.0, random_state=SEED).drop_duplicates("dup_group")  # one random member per group
    df["split"] = ""
    used_groups = set()
    for name in ["test_human", "test_silver", "val"]:
        cand = reps[~reps.dup_group.isin(used_groups)]
        s = sample_eval(cand, SIZES[name], rng)
        df.loc[s.index, "split"] = name
        used_groups |= set(s.dup_group)
    in_eval_group = df.dup_group.isin(used_groups) & (df.split == "")
    df.loc[in_eval_group, "split"] = "eval_dup_excluded"
    df.loc[df.split == "", "split"] = "train_pool"

    # ---- train_label_set
    df["sel_reason"] = ""
    pool = df[df.split == "train_pool"]
    n_rand = int(round(LABEL_SET_N * RANDOM_SHARE))
    n_heur = LABEL_SET_N - n_rand
    taken_groups = set()

    def take(cands, k, reason):
        cands = cands[~cands.dup_group.isin(taken_groups)]
        cands = cands.sample(frac=1.0, random_state=rng.randint(0, 2**31)).drop_duplicates("dup_group")
        got = cands.iloc[:k]
        df.loc[got.index, "sel_reason"] = reason
        taken_groups.update(got.dup_group)
        return len(got)

    # random part first (uniform over ROWS of the train pool, at most one per dup group)
    got_r = take(pool, n_rand, "random")
    # heuristic part: rarest first, equal quotas, leftover rolls forward
    hstat = {}
    remaining = n_heur
    order = AT.HEUR_ORDER
    for i, h in enumerate(order):
        quota = int(np.ceil(remaining / (len(order) - i)))
        avail = pool[pool["h_" + h] & (df.loc[pool.index, "sel_reason"] == "")]
        got = take(avail, quota, "heur_" + h)
        hstat[h] = {"quota": quota, "selected": got,
                    "hits_all_usable": int(df["h_" + h].sum()),
                    "hits_train_pool": int(pool["h_" + h].sum()),
                    "hits_train_pool_groups": int(pool[pool["h_" + h]].dup_group.nunique())}
        remaining -= got
    df.loc[df.sel_reason != "", "split"] = "train_label_set"
    ls = df[df.split == "train_label_set"]
    for h in order:
        hstat[h]["in_label_set_any_reason"] = int(ls["h_" + h].sum())
        hstat[h]["in_random_part"] = int(ls[ls.sel_reason == "random"]["h_" + h].sum())

    # ---- save splits
    OUT.mkdir(parents=True, exist_ok=True)
    cols = ["review_uid", "split", "dup_group", "sel_reason", "group_size", "app_key", "store", "rating",
            "heur_hits", "competitor_keys"]
    df[cols].to_parquet(OUT / "splits.parquet", index=False)

    # ---- batches + human test set: built by build_batches.py from the CURRENT reviews.parquet (joined on uid)
    import build_batches as BB
    manifest, _ = BB.build(force=force)  # a forced re-split may change batch membership

    # ---- stats
    def strat(name):
        s = df[df.split == name]
        return {"n": int(len(s)), "by_bucket": s.rb.value_counts().to_dict(), "by_store": s.store.value_counts().to_dict(),
                "min_per_app": int(s.app_key.value_counts().min()), "max_per_app": int(s.app_key.value_counts().max()),
                "by_app": s.app_key.value_counts().to_dict()}

    stats = {
        "dedup": dstats,
        "split_counts": df.split.value_counts().to_dict(),
        "eval": {n: strat(n) for n in SIZES},
        "label_set": {"n": int(len(ls)), "sel_reason": ls.sel_reason.value_counts().to_dict(),
                      "by_bucket": ls.rb.value_counts().to_dict(), "by_app": ls.app_key.value_counts().to_dict()},
        "heuristics": hstat,
        "competitor_alias_hits_top": [{"app": a, "alias": t, "hits": n} for (a, t), n in alias_freq.most_common(30)],
        "alias_zero_hits": sum(1 for v in alias_freq.values() if v == 0),
        "alias_total_terms": len(alias_freq),
        "competitor_named_rows": int((df.competitor_keys != "").sum()),
        "competitor_named_by_key": Counter(k for ks in df.competitor_keys for k in ks.split("|") if k).most_common(),
        "batches": manifest,
    }
    with open(OUT / "split_stats.json", "w", encoding="utf-8") as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1, default=int)
    print(json.dumps({k: stats[k] for k in ["split_counts", "label_set"]}, ensure_ascii=False, default=int))
    print("heuristics", json.dumps(hstat, default=int))


if __name__ == "__main__":
    main(force="--force" in sys.argv[1:])
