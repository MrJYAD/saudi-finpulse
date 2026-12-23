"""A5e: choose the 200 test_human reviews for Jyad's VERIFY round and write their design weights.

    .venv\\Scripts\\python.exe -I scripts\\select_verify_set.py            # writes data/processed/labeling/verify_set.jsonl
    .venv\\Scripts\\python.exe -I scripts\\select_verify_set.py --dry-run  # prints the design only

Design (fixed seed, reproducible; reads text only to match keywords, prints no text):
* certainty strata (inclusion probability 1, weight 1):
  - "kw":   every test_human review that matches a rare-signal keyword family (rubric classes the silver test
            split barely contains): escalation (SAMA / outside body, or a complaint word), Sharia (riba, halal, haram,
            interest), fees or hidden fees, quitting or switching, competitor names (aliases.csv, other apps only) or
            generic competitor phrases;
  - "jyad": the reviews Jyad already labeled in human_labels.jsonl (only their uids are read, never their labels).
* the remaining slots: one stratum per app ("app:<key>"), proportional allocation (largest remainder, at least 1),
  simple random sampling without replacement inside each stratum; weight = N_h / n_h.
The weights sum to 300, so a weighted estimate describes the whole test_human set (app- and star-stratified like
test_silver), which makes it comparable with the silver test numbers. Keyword families are a sampling device only:
they are never used as labels.
Verification order = test_human order_idx (a random shuffle made by build_batches.py).
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import ar_text as AT  # noqa: E402

LAB = ROOT / "data" / "processed" / "labeling"
TEST = LAB / "test_human.parquet"
HUMAN = LAB / "human_labels.jsonl"
ALIAS = ROOT / "data" / "processed" / "aliases" / "aliases.csv"
OUT = LAB / "verify_set.jsonl"
N_SELECT = 200
SEED = 20261223
DESIGN = "a5e-v1"

# Keyword families, written in normalize() form (ة->ه, ى->ي, أإآ->ا). Arabic here is search keywords only.
FAMILIES = {
    "escalation": AT._rx(
        r"البنك المركزي", r"(?<![\w])[وبلف]?ساما(?![\w])", r"(?<![a-z])sama", r"مؤسسه النقد", r"حمايه المستهلك",
        r"وزاره التجاره", r"(?<![\w])[وبلف]?(?:ال)?شرطه", r"النيابه", r"محكمه", r"دعوي", r"(?<![\w])[وبلف]?قضيه",
        r"محامي", r"الجهات (?:المختصه|الرسميه|المعنيه)", r"سندك", r"الديوان",
        r"شكوي", r"شكاوي", r"اشتكي", r"بشتكي", r"اشتكيت", r"بلاغ"),
    "sharia": AT._rx(
        r"ربا(?![\w])", r"ربوي", r"حلال", r"حرام", r"شرعي", r"شرعا", r"الشريعه", r"فوائد", r"فوايد",
        r"(?<![\w])[وبلف]?(?:ال)?فائده", r"(?<![\w])[وبلف]?(?:ال)?فايده", r"اسلامي", r"تورق", r"مرابح", r"فتوي",
        r"قمار", r"ميسر"),
    "fees": AT._rx(
        r"رسوم", r"(?<![\w])رسم(?![\w])", r"عموله", r"عمولات", r"خصم", r"انخصم", r"ينخصم", r"خصمو", r"استقطاع",
        r"اقتطاع", r"مخصوم", r"ضريبه", r"استرجاع (?:ال)?مبلغ", r"استرداد", r"مبلغ مسحوب", r"سحبوا? مني", r"غرامه",
        r"غرامات", r"تكلفه", r"مخفي", r"بدون علم", r"من تحت لتحت", r"وش هالمبلغ"),
    "quit": AT._rx(
        r"حذفت", r"(?<![\w])[وبف]?احذف", r"بحذف", r"حذف(?:ت)? التطبيق", r"مسحت", r"بمسح", r"بسكر", r"سكرت",
        r"(?:اقفل|قفلت|اغلقت|اغلق|بقفل|بغلق) (?:ال)?حساب", r"اغلاق (?:ال)?حساب", r"انهيت", r"نقلت",
        r"(?<![\w])[وب]?انقل", r"بنقل", r"(?:سحبت|طلعت|بسحب) فلوسي", r"وداعا", r"باي باي", r"اخر مره", r"اول واخر",
        r"(?:ما راح|لن|مستحيل) (?:اتعامل|ارجع)", r"تركت", r"بترك", r"اترك", r"بديل", r"بغير (?:ال)?بنك",
        r"اغير (?:ال)?بنك", r"غيرت"),
    "competitor": AT._rx(
        r"بنك (?:ثاني|اخر|غيره)", r"بنوك (?:ثانيه|اخري)", r"تطبيق (?:ثاني|اخر)", r"البنوك (?:الثانيه|الاخري|كلها)",
        r"باقي (?:البنوك|التطبيقات|المحافظ)", r"بقيه (?:البنوك|التطبيقات)", r"كل البنوك", r"جميع البنوك",
        r"افضل منكم", r"احسن منكم", r"غيركم", r"غيرهم", r"المنافس"),
}


def keyword_flags(df):
    norm = df.text.map(AT.normalize)
    alias_rx, _ = AT.load_alias_patterns(ALIAS)
    flags = []
    for t, app in zip(norm, df.app_key):
        f = [k for k, rx in FAMILIES.items() if rx.search(t)]
        if AT.competitor_hits(t, app, alias_rx) and "competitor" not in f:
            f.append("competitor")
        flags.append(f)
    return flags


def allocate(sizes, total):
    """Proportional allocation with largest remainder; at least 1 per non-empty stratum; never above N_h."""
    keys = sorted(sizes)
    N = sum(sizes.values())
    raw = {k: total * sizes[k] / N for k in keys}
    n = {k: max(1, min(sizes[k], int(np.floor(raw[k])))) for k in keys}
    left = total - sum(n.values())
    order = sorted(keys, key=lambda k: (-(raw[k] - np.floor(raw[k])), k))
    while left > 0:
        for k in order:
            if left and n[k] < sizes[k]:
                n[k] += 1
                left -= 1
    while left < 0:  # only if the minimum of 1 overshot (not at these sizes)
        for k in sorted(keys, key=lambda k: (raw[k] - n[k], k)):
            if left and n[k] > 1:
                n[k] -= 1
                left += 1
    return n


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--n", type=int, default=N_SELECT)
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)

    df = pd.read_parquet(TEST).sort_values("order_idx").reset_index(drop=True)
    jyad = set()
    if HUMAN.exists():
        with open(HUMAN, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    jyad.add(json.loads(line)["review_uid"])  # uid only; Jyad's labels are not read
    df["kw_flags"] = keyword_flags(df)
    df["stratum"] = np.where(df.kw_flags.map(bool), "kw",
                             np.where(df.review_uid.isin(jyad), "jyad", "app:" + df.app_key))
    certain = df[df.stratum.isin(["kw", "jyad"])]
    rest = df[~df.stratum.isin(["kw", "jyad"])]
    n_rest = a.n - len(certain)
    if n_rest <= 0:
        raise SystemExit(f"certainty strata alone hold {len(certain)} rows (> {a.n})")
    sizes = rest.groupby("stratum").size().to_dict()
    alloc = allocate(sizes, n_rest)
    rng = np.random.default_rng(SEED)
    picks = [certain]
    for s in sorted(alloc):
        cand = rest[rest.stratum == s].sort_values("review_uid")
        idx = rng.choice(len(cand), size=alloc[s], replace=False)
        picks.append(cand.iloc[np.sort(idx)])
    sel = pd.concat(picks).sort_values("order_idx").reset_index(drop=True)
    N_h = df.stratum.value_counts().to_dict()
    n_h = sel.stratum.value_counts().to_dict()
    sel["N_h"] = sel.stratum.map(N_h)
    sel["n_h"] = sel.stratum.map(n_h)
    sel["weight"] = sel.N_h / sel.n_h
    sel["verify_idx"] = range(len(sel))
    assert len(sel) == a.n and sel.review_uid.is_unique, (len(sel), sel.review_uid.is_unique)
    assert jyad <= set(sel.review_uid), "a Jyad-labeled review was not selected"
    assert abs(sel.weight.sum() - len(df)) < 1e-9, sel.weight.sum()

    fam = Counter(f for fl in df.kw_flags for f in fl)
    fam_sel = Counter(f for fl in sel.kw_flags for f in fl)
    print(f"test_human {len(df)} -> selected {len(sel)} | certainty: kw {n_h.get('kw', 0)}, jyad {n_h.get('jyad', 0)}"
          f" (Jyad uids found {len(jyad)}) | app strata {len(alloc)}, {n_rest} rows")
    print("keyword families (rows can hit several):", dict(fam), "| selected:", dict(fam_sel))
    print("weights: min %.3f max %.3f sum %.1f | Kish n_eff %.1f" % (
        sel.weight.min(), sel.weight.max(), sel.weight.sum(), sel.weight.sum() ** 2 / (sel.weight ** 2).sum()))
    by_app = pd.DataFrame({"N": df.app_key.value_counts(), "n": sel.app_key.value_counts()}).fillna(0).astype(int)
    print("per app N -> n:", ", ".join(f"{k} {r.N}->{r.n}" for k, r in by_app.sort_index().iterrows()))
    stars = pd.DataFrame({"N": df.rating.value_counts(), "n": sel.rating.value_counts(),
                          "n_weighted": sel.groupby("rating").weight.sum()}).fillna(0)
    print("stars N / n / weighted n:", ", ".join(f"{k}★ {int(r.N)}/{int(r.n)}/{r.n_weighted:.1f}"
                                                for k, r in stars.sort_index().iterrows()))
    if a.dry_run:
        return 0
    out = Path(a.out)
    tmp = out.with_suffix(out.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        for r in sel.itertuples():
            fh.write(json.dumps({
                "review_uid": r.review_uid, "verify_idx": int(r.verify_idx), "order_idx": int(r.order_idx),
                "app_key": r.app_key, "rating": int(r.rating), "stratum": r.stratum, "kw_flags": list(r.kw_flags),
                "N_h": int(r.N_h), "n_h": int(r.n_h), "weight": float(r.weight), "design": DESIGN, "seed": SEED,
            }, ensure_ascii=False) + "\n")
    tmp.replace(out)
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
