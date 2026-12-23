"""Unit test for validate_labels.py (rubric v1.3), on synthetic data only (no review text).

    python -I -X utf8 scripts/test_validate_labels.py
"""
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import validate_labels as VL  # noqa: E402

tmp = Path(tempfile.mkdtemp())
batch = tmp / "b.jsonl"
rows = [{"review_uid": f"u{i}", "app_key": a, "rating": 1, "text": "x"} for i, a in enumerate(["tabby", "snb", "urpay"])]
batch.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
GOOD = {"friction": "no_problem", "churn_intent": "satisfied", "competitor": "none", "competitor_app_key": None,
        "unmet_need": "none", "escalation": "none", "sharia_fee_transparency": "none", "ambiguous": False, "notes": ""}


def run(recs, *flags, raw=None):
    p = tmp / "l.jsonl"
    p.write_text(raw if raw is not None else "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = VL.main([*flags, str(batch), str(p)])
    return rc, out.getvalue()


def lab(i, **kw):
    return {"review_uid": f"u{i}", **GOOD, **kw}


ok = [lab(0), lab(1), lab(2)]
assert run(ok)[0] == 0, run(ok)[1]
cases = {
    "missing uid coverage": [lab(0), lab(1)],
    "duplicate uid": ok + [lab(2)],
    "uid not in batch": ok + [{**lab(0), "review_uid": "zzz"}],
    "bad class id": [lab(0, friction="crash"), lab(1), lab(2)],
    "retired class (v1.3)": [lab(0, escalation="mentions_repeat_contact_or_tickets"), lab(1), lab(2)],
    "key set but competitor none": [lab(0, competitor_app_key="snb"), lab(1), lab(2)],
    "competitor without key": [lab(0, competitor="praises_or_moving_to_competitor"), lab(1), lab(2)],
    "retired other:<name> key": [lab(0, competitor="praises_or_moving_to_competitor", competitor_app_key="other:wise"), lab(1), lab(2)],
    "placeholder key": [lab(0, competitor="praises_or_moving_to_competitor", competitor_app_key="other:<name>"), lab(1), lab(2)],
    "own app as competitor": [lab(0, competitor="praises_or_moving_to_competitor", competitor_app_key="tabby"), lab(1), lab(2)],
    "ambiguous not bool": [lab(0, ambiguous="false"), lab(1), lab(2)],
    "notes not str": [lab(0, notes=None), lab(1), lab(2)],
    "notes too long": [lab(0, notes=" ".join(["w"] * 13)), lab(1), lab(2)],
    "arabic in notes": [lab(0, notes="نص المراجعة"), lab(1), lab(2)],
    "missing field": [{k: v for k, v in lab(0).items() if k != "notes"}, lab(1), lab(2)],
    "unknown field": [lab(0, batch="x"), lab(1), lab(2)],
    "empty uid": [{**lab(0), "review_uid": ""}, lab(1), lab(2)],
}
for name, recs in cases.items():
    rc, out = run(recs)
    assert rc == 1, f"{name}: expected failure\n{out}"
    if name == "retired class (v1.3)":
        assert "was retired" in out and "'none'" in out, out
assert run(None, raw='{"review_uid": "u0"\n')[0] == 1, "bad json accepted"
assert run(None, raw='["u0"]\n')[0] == 1, "non-object accepted"
# valid competitor keys
for key in ["snb", "other", "unnamed"]:
    recs = [lab(0, competitor="praises_or_moving_to_competitor", competitor_app_key=key, notes="other: wise" if key == "other" else ""), lab(1), lab(2)]
    assert run(recs)[0] == 0, (key, run(recs)[1])
# --partial: a subset is fine, an unknown uid still fails
assert run([lab(1)], "--partial")[0] == 0
assert run([{**lab(1), "review_uid": "zzz"}], "--partial")[0] == 1
# --human: append-only log (last wins), app metadata allowed, free/Arabic notes allowed, app_key must match
meta = {"app_key": "tabby", "rating": 1, "order_idx": 0, "annotator": "t", "rubric_version": "1.2", "saved_at": "x"}
assert run([lab(0, **meta), lab(0, **meta, notes="ملاحظة طويلة " * 10)], "--human")[0] == 0
assert run([lab(0, **{**meta, "app_key": "snb"})], "--human")[0] == 1, "human app_key mismatch accepted"
assert run([lab(0, **meta)])[0] == 1, "metadata fields accepted outside --human"
for f in tmp.iterdir():
    f.unlink()
tmp.rmdir()
print(f"OK: valid file passes; {len(cases) + 2} error cases fail; other/unnamed/app keys pass; --partial and --human modes")
