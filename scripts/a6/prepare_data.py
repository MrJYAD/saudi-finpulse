"""A6 upload bundle (LOCAL only): exactly what the pod needs, plus privacy assertions and a manifest.

    .venv\\Scripts\\python.exe -I -X utf8 scripts\\a6\\prepare_data.py --out <dir> [--smoke 64]

Files written to --out:
  labeled.parquet    review_uid, split, app_key, rating, text (masked), the 6 heads, ambiguous
                     (4,850 rows: train_label_set 4,000 / val 600 / test_silver 250; labels = silver/final, v1.3)
  infer.parquet      review_uid, split, app_key, rating, text (masked): every usable review EXCEPT test_human and the
                     eval_dup_excluded rows that are near-duplicates of a test_human review
  label_schema.json  copy of the schema (no text)
  manifest.json      counts, sha256 of every output file and of the 25 source label files, privacy-check results

Privacy rules enforced here (the run aborts on any violation):
  * text comes only from reviews.parquet `text`, which is already PII-masked (clean_reviews.mask);
  * column allowlist: no user names, dates, versions, notes or competitor keys leave the machine;
  * no test_human review_uid and no member of a test_human dup group is written;
  * clean_reviews.mask() is a no-op on every uploaded text (no residual phone/ID/card/IBAN/e-mail/handle).
Only counts and hashes are printed, never review text.
"""
import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402

ROOT = HERE.parents[1]
LAB = ROOT / "data/processed/labeling"
REVIEWS = ROOT / "data/processed/reviews/reviews.parquet"
LABELED_COLS = ["review_uid", "split", "app_key", "rating", "text", *C.HEADS, "ambiguous"]
INFER_COLS = ["review_uid", "split", "app_key", "rating", "text"]
PREFIX_SPLIT = {"train_": "train_label_set", "val_": "val", "test_silver_": "test_silver"}


def load_mask():
    spec = importlib.util.spec_from_file_location("clean_reviews", ROOT / "scripts/clean_reviews.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # import-safe: the pipeline only runs under __main__
    return mod


def load_final_labels(schema):
    space = C.LabelSpace(schema)
    files = sorted((LAB / "silver/final").glob("*.jsonl"))
    if len(files) != 25:
        raise SystemExit(f"expected 25 final label files, found {len(files)}")
    parts, src_hash = [], {}
    for f in files:
        split = next(s for p, s in PREFIX_SPLIT.items() if f.stem.startswith(p))
        d = pd.read_json(f, lines=True, dtype=False)
        d["_file_split"] = split
        parts.append(d)
        src_hash[f.name] = C.sha256_file(f)
    lab = pd.concat(parts, ignore_index=True)
    if lab.review_uid.duplicated().any():
        raise SystemExit("duplicate review_uid in silver/final")
    retired = {h: int(lab[h].isin(list(space.retired.get(h, {}))).sum()) for h in C.HEADS}
    space.encode_labels(lab)  # raises on any label outside schema v1.3
    if lab.ambiguous.isna().any():
        raise SystemExit("ambiguous flag missing")
    lab["ambiguous"] = lab.ambiguous.astype(bool)
    return lab, src_hash, retired


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--smoke", type=int, default=0, help="also cut a tiny CPU smoke subset of N labeled + N infer rows")
    ap.add_argument("--seed", type=int, default=20261223)
    a = ap.parse_args()
    t0 = time.time()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    schema = json.loads((LAB / "label_schema.json").read_text(encoding="utf-8"))
    lab, src_hash, retired = load_final_labels(schema)

    sp = pd.read_parquet(LAB / "splits.parquet", columns=["review_uid", "split", "dup_group", "app_key", "rating"])
    rv = pd.read_parquet(REVIEWS, columns=["review_uid", "text"])
    th = sp[sp.split == "test_human"]
    th_groups = set(th.dup_group)
    th_siblings = sp[(sp.split == "eval_dup_excluded") & sp.dup_group.isin(th_groups)]
    banned = set(th.review_uid) | set(th_siblings.review_uid)

    labeled = lab.merge(sp, on="review_uid", how="left", validate="1:1").merge(rv, on="review_uid", how="left",
                                                                            validate="1:1")
    if labeled.split.isna().any() or labeled.text.isna().any():
        raise SystemExit("labeled rows missing from splits.parquet or reviews.parquet")
    if (labeled.split != labeled._file_split).any():
        raise SystemExit("batch file prefix disagrees with splits.parquet")
    if not labeled.split.isin(C.SPLITS_LABELED).all():
        raise SystemExit("labeled rows outside train_label_set/val/test_silver")
    labeled = labeled[LABELED_COLS].copy()

    infer = sp[~sp.review_uid.isin(banned)].merge(rv, on="review_uid", how="left", validate="1:1")
    if infer.text.isna().any():
        raise SystemExit("usable rows missing text")
    infer = infer[INFER_COLS].copy()

    # ---- privacy assertions -----------------------------------------------------------------------------------
    checks = {}
    checks["labeled_columns"] = list(labeled.columns) == LABELED_COLS
    checks["infer_columns"] = list(infer.columns) == INFER_COLS
    checks["no_test_human_uid"] = not (set(labeled.review_uid) | set(infer.review_uid)) & banned
    checks["no_test_human_split_value"] = "test_human" not in set(labeled.split) | set(infer.split)
    checks["labeled_subset_of_infer"] = set(labeled.review_uid) <= set(infer.review_uid)
    checks["ratings_1_to_5"] = bool(infer.rating.between(1, 5).all())
    checks["known_app_keys"] = bool(infer.app_key.isin(list(C.APP_AR)).all())
    cr = load_mask()
    texts = infer.text.astype(str).tolist()
    changed = [i for i, t in enumerate(texts) if cr.mask(t) != t]
    checks["mask_is_noop_on_all_texts"] = len(changed) == 0
    fired = {}
    for i in changed[:200]:  # name the PII rule types that would still fire; never the text
        t = cr.norm_digits(texts[i])
        if t != texts[i]:
            fired["NFKC/digits"] = fired.get("NFKC/digits", 0) + 1
        for tok, rx, _fn in cr.PII:
            if rx.search(t):
                fired[tok] = fired.get(tok, 0) + 1
    bad = [k for k, v in checks.items() if not v]
    print(f"labeled rows {len(labeled)} {labeled.split.value_counts().to_dict()}")
    print(f"infer rows {len(infer)} {infer.split.value_counts().to_dict()}")
    print(f"excluded: test_human {len(th)}, test_human dup siblings {len(th_siblings)}")
    print(f"privacy checks: {checks}; mask would change {len(changed)} texts; rule types {fired}")
    if bad:
        raise SystemExit(f"PRIVACY CHECK FAILED: {bad} -- nothing written")

    files = {}
    if a.smoke:
        rng = np.random.default_rng(a.seed)
        n = a.smoke
        quota = {"train_label_set": n // 2, "val": n // 4, "test_silver": n - n // 2 - n // 4}
        parts = [labeled[labeled.split == s].sample(q, random_state=int(rng.integers(1 << 30)))
                 for s, q in quota.items()]
        labeled = pd.concat(parts, ignore_index=True)
        # like the real bundle, the labeled rows are also in infer (the artifact check re-scores test_silver rows)
        extra = infer[~infer.review_uid.isin(labeled.review_uid)].sample(n, random_state=int(rng.integers(1 << 30)))
        infer = pd.concat([infer[infer.review_uid.isin(labeled.review_uid)], extra], ignore_index=True)
    for name, df in [("labeled.parquet", labeled), ("infer.parquet", infer)]:
        df.to_parquet(out / name, index=False, compression="zstd")
        files[name] = {"rows": int(len(df)), "bytes": (out / name).stat().st_size, "sha256": C.sha256_file(out / name)}
    (out / "label_schema.json").write_text(json.dumps(schema, ensure_ascii=False, indent=1), encoding="utf-8")
    files["label_schema.json"] = {"sha256": C.sha256_file(out / "label_schema.json")}
    manifest = {
        "a6_version": C.A6_VERSION, "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "smoke": bool(a.smoke),
        "schema_version": schema["schema_version"], "files": files,
        "labeled_split_counts": labeled.split.value_counts().to_dict(),
        "infer_split_counts": infer.split.value_counts().to_dict(),
        "excluded": {"test_human": int(len(th)), "test_human_dup_siblings": int(len(th_siblings))},
        "retired_labels_found": retired, "privacy_checks": checks, "mask_changed_texts": len(changed),
        "source_label_files_sha256": src_hash,
        "columns": {"labeled": LABELED_COLS, "infer": INFER_COLS},
    }
    C.jdump(manifest, out / "manifest.json")
    print(f"wrote {out}: labeled {files['labeled.parquet']['rows']} rows "
          f"({files['labeled.parquet']['bytes'] / 1e6:.1f} MB), infer {files['infer.parquet']['rows']} rows "
          f"({files['infer.parquet']['bytes'] / 1e6:.1f} MB), {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
