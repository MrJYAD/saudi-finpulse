"""Validate annotator labels against label_schema.json and the source batch(es). Rubric v1.3.

  python -I scripts/validate_labels.py <batch.jsonl> <labels.jsonl>                      # one LLM batch (strict)
  python -I scripts/validate_labels.py --partial <batch.jsonl> [<batch> ...] <labels.jsonl>  # labels cover a subset
  python -I scripts/validate_labels.py --human data/processed/labeling/test_human.parquet data/processed/labeling/human_labels.jsonl
  python -I scripts/validate_labels.py --human data/processed/labeling/test_human.parquet data/processed/labeling/human_verified.jsonl

The LAST path is the labels file; all others are batches (.jsonl or .parquet; globs such as
"data/processed/labeling/batches/*.jsonl" are expanded here, so they also work in PowerShell).

Errors (exit 1):
  - a line that is not a JSON object; review_uid missing/empty or not in the batch(es); duplicate uid
    (--human: the label-app log is append-only, so the LAST line per uid wins, but every line is still checked)
  - a missing label field, or an unknown field (--human also allows the label-app metadata fields, and the VERIFY
    mode fields verify_idx, was_changed, n_changed, mode, prefill; was_changed must map each of the 6 heads to
    true/false, n_changed must equal its count, mode must be "verify")
  - a head value that is not a class id of the schema; a retired class (schema "retired_classes", e.g. escalation
    mentions_repeat_contact_or_tickets, removed in v1.3 by Jyad's decision) gets its own message naming the new value
  - competitor_app_key: must be null exactly when competitor == "none"; otherwise one of the 18 app keys,
    "other" or "unnamed", and never the reviewed app's own key
  - ambiguous not a bool; notes not a string; LLM mode: notes longer than --max-note-words (default 12) or
    containing Arabic letters (review text must never be copied into notes)
  - coverage: a batch uid without a label (unless --partial or --human)
Warnings (exit 0): labels not in batch order (full LLM batches only); --human records whose rubric_version differs
from the schema.
"""
import argparse
import glob
import json
import re
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
SCHEMA = R / "data/processed/labeling/label_schema.json"
APP_META = {"app_key", "rating", "order_idx", "annotator", "rubric_version", "saved_at"}  # written by label_app.py
VERIFY_META = {"verify_idx", "was_changed", "n_changed", "mode", "prefill"}  # label_app.py VERIFY mode (A5e)
ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")


def load_batches(paths):
    """-> (ordered list of uids, {uid: app_key}, errors)"""
    order, app, errs = [], {}, []
    for p in paths:
        p = Path(p)
        if p.suffix == ".parquet":
            import pandas as pd  # only needed for the human test set
            df = pd.read_parquet(p)
            if "order_idx" in df.columns:
                df = df.sort_values("order_idx")
            rows = list(df[["review_uid", "app_key"]].itertuples(index=False, name=None))
        else:
            rows = []
            with open(p, encoding="utf-8") as fh:
                for i, line in enumerate(fh, 1):
                    if line.strip():
                        d = json.loads(line)
                        rows.append((d.get("review_uid"), d.get("app_key")))
        for u, a in rows:
            if u in app:
                errs.append(f"batch {p.name}: uid {str(u)[:12]}… appears in more than one batch row")
                continue
            order.append(u)
            app[u] = a
    return order, app, errs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="batch file(s) or globs, then the labels file LAST")
    ap.add_argument("--partial", action="store_true", help="labels may cover only a subset of the batch uids")
    ap.add_argument("--human", action="store_true",
                    help="label-app log: last line per uid wins, app metadata fields allowed, partial coverage, free notes")
    ap.add_argument("--max-note-words", type=int, default=12, help="LLM mode only; 0 disables (default 12)")
    a = ap.parse_args(argv)
    if len(a.paths) < 2:
        ap.error("need at least one batch and the labels file")
    labels_path = Path(a.paths[-1])
    batch_paths = []
    for p in a.paths[:-1]:
        hits = sorted(glob.glob(p)) if any(ch in p for ch in "*?[") else [p]
        if not hits:
            ap.error(f"no batch file matches {p}")
        batch_paths += hits

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    fields = schema["label_record_fields"]
    heads = {h["id"]: {c["id"] for c in h["classes"]} for h in schema["heads"]}
    retired = schema.get("retired_classes", {})  # {head: {old class id: new class id}}
    key_values = set(schema["competitor_app_key_values"])
    assert {"other", "unnamed"} <= key_values and not any(":" in k for k in key_values), "schema key list is stale"
    allowed = set(fields) | (APP_META | VERIFY_META if a.human else set())

    want, app_of, errs = load_batches(batch_paths)
    want_set = set(want)
    warns = []
    got = {}
    seen_order = []
    n_lines = 0
    with open(labels_path, encoding="utf-8") as fh:
        for i, line in enumerate(fh, 1):
            if not line.strip():
                continue
            n_lines += 1
            try:
                d = json.loads(line)
            except json.JSONDecodeError as e:
                errs.append(f"line {i}: bad json ({e.msg})")
                continue
            if not isinstance(d, dict):
                errs.append(f"line {i}: not a JSON object")
                continue
            u = d.get("review_uid")
            if not isinstance(u, str) or not u:
                errs.append(f"line {i}: review_uid missing or empty")
                continue
            if u not in want_set:
                errs.append(f"line {i}: uid {u[:12]}… is not in the batch")
            if u in got and not a.human:
                errs.append(f"line {i}: duplicate uid {u[:12]}…")
            missing = [f for f in fields if f not in d]
            if missing:
                errs.append(f"line {i}: missing field(s) {missing}")
            unknown = sorted(set(d) - allowed)
            if unknown:
                errs.append(f"line {i}: unknown field(s) {unknown}")
            for h, cls in heads.items():
                if h in d and d[h] not in cls:
                    old = retired.get(h, {})
                    if isinstance(d[h], str) and d[h] in old:
                        errs.append(f"line {i}: {h}={d[h]!r} was retired in schema {schema['schema_version']}; "
                                    f"use {old[d[h]]!r}")
                    else:
                        errs.append(f"line {i}: {h}={d[h]!r} is not a class id")
            comp, key = d.get("competitor"), d.get("competitor_app_key")
            if comp == "none":
                if key is not None:
                    errs.append(f"line {i}: competitor=none but competitor_app_key={key!r} (must be null)")
            elif comp in heads["competitor"]:
                if key is None:
                    errs.append(f"line {i}: competitor={comp} needs competitor_app_key (app key, 'other' or 'unnamed')")
                elif key not in key_values:
                    errs.append(f"line {i}: competitor_app_key={key!r} not allowed (app key, 'other', 'unnamed' or null)")
                elif key == app_of.get(u):
                    errs.append(f"line {i}: competitor_app_key={key!r} is the reviewed app itself")
            if not isinstance(d.get("ambiguous"), bool):
                errs.append(f"line {i}: ambiguous must be true/false")
            notes = d.get("notes")
            if not isinstance(notes, str):
                errs.append(f"line {i}: notes must be a string (use \"\")")
            elif not a.human:
                if a.max_note_words and len(notes.split()) > a.max_note_words:
                    errs.append(f"line {i}: notes longer than {a.max_note_words} words")
                if ARABIC.search(notes):
                    errs.append(f"line {i}: notes contain Arabic text (never copy review text into notes)")
            if a.human:
                if "app_key" in d and d["app_key"] != app_of.get(u):
                    errs.append(f"line {i}: app_key {d['app_key']!r} does not match the batch")
                rv = d.get("rubric_version")
                if rv is not None and str(rv) != str(schema["schema_version"]):
                    warns.append(f"line {i}: rubric_version {rv} != schema {schema['schema_version']}")
                if "was_changed" in d:
                    wc = d["was_changed"]
                    if not (isinstance(wc, dict) and set(wc) == set(heads)
                            and all(isinstance(v, bool) for v in wc.values())):
                        errs.append(f"line {i}: was_changed must map each of the 6 heads to true/false")
                    elif "n_changed" in d and d["n_changed"] != sum(wc.values()):
                        errs.append(f"line {i}: n_changed {d['n_changed']!r} != number of changed heads")
                if "mode" in d and d["mode"] != "verify":
                    errs.append(f"line {i}: mode {d['mode']!r} is not 'verify'")
            got[u] = d
            seen_order.append(u)

    if not (a.partial or a.human):
        miss = [u for u in want if u not in got]
        if miss:
            errs.append(f"{len(miss)} batch uids have no label")
    pos = {u: k for k, u in enumerate(want)}
    idx = [pos[u] for u in dict.fromkeys(seen_order) if u in pos]
    if any(x > y for x, y in zip(idx, idx[1:])) and not (a.human or a.partial):
        warns.append("labels are not in batch order (allowed, but the rubric asks for batch order)")

    status = "OK" if not errs else f"FAILED ({len(errs)} errors)"
    print(status, f"| {len(got)}/{len(want)} labeled | {n_lines} lines" + (f" | {len(warns)} warnings" if warns else ""))
    for e in errs[:50]:
        print("  ERROR", e)
    if len(errs) > 50:
        print(f"  … {len(errs) - 50} more errors")
    for w in warns[:10]:
        print("  warn ", w)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
