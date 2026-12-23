"""Smoke test for label_app.py (rubric v1.3).

    python -I -X utf8 scripts/test_label_app.py

Checks: the localhost guard (a non-loopback bind shows no review), render with 6 heads, an incomplete save is
blocked, a full FAKE label is saved and the app advances, the 'other' competitor format (key "other", name in
notes; a missing name is blocked), rubric_version = schema version, the saved file passes
validate_labels.py --human, a fresh session resumes at the first unlabeled item, Back pre-fills saved labels.
Writes to a temporary labels file (FINPULSE_LABELS_PATH), so the real human_labels.jsonl is never touched.
Sets server.address explicitly, so the result does not depend on the working folder.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

from streamlit import config
from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
LAB = HERE.parent / "data" / "processed" / "labeling"
APP = str(HERE / "label_app.py")
SCHEMA = json.loads((LAB / "label_schema.json").read_text(encoding="utf-8"))
REAL = LAB / "human_labels.jsonl"
sys.path.insert(0, str(HERE))
import validate_labels as VL  # noqa: E402


def btn(a, prefix):
    return next(b for b in a.button if b.label.startswith(prefix))


def radio(a, head_id):
    """Radios are laid out in 3 columns, so AppTest's order is not the head order: look them up by label."""
    name = next(h["name_en"] for h in SCHEMA["heads"] if h["id"] == head_id)
    return next(r for r in a.radio if name in r.label)


def lines(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


real_before = REAL.read_bytes() if REAL.exists() else None
tmp = Path(tempfile.mkdtemp()) / "human_labels_TEST.jsonl"
os.environ["FINPULSE_LABELS_PATH"] = str(tmp)

# 0. guard: when the server is not bound to a loopback address, no review may be rendered
config.set_option("server.address", "0.0.0.0")
g = AppTest.from_file(APP, default_timeout=60).run()
assert not g.exception, g.exception
assert g.error and "localhost" in g.error[0].value, [e.value for e in g.error]
assert len(g.radio) == 0 and not any("review-box" in m.value for m in g.markdown), "review shown without localhost bind"
config.set_option("server.address", "localhost")

# 1. render
at = AppTest.from_file(APP, default_timeout=60).run()
assert not at.exception, at.exception
assert len(at.radio) == 6, len(at.radio)
fr = radio(at, "friction")
assert len(fr.options) == 9 and any("Credit decision" in o for o in fr.options), fr.options
esc = radio(at, "escalation")  # v1.3 (decided by Jyad): only SAMA/outside authority vs none
assert len(esc.options) == 2 and not any("Repeat" in o for o in esc.options), esc.options
assert any("Review 1 /" in m.value for m in at.markdown), "expected to start at review 1"

# 2. incomplete submit must NOT save
btn(at, "💾").click().run()
assert lines(tmp) == [], "saved an incomplete label"
assert at.error, "expected a validation error"

# 3. full fake label -> save & next
for r in at.radio:
    r.set_value(r.options[0])  # formatted labels are accepted by AppTest
radio(at, "competitor").set_value("praises_or_moving_to_competitor")  # != none -> needs a key
radio(at, "friction").set_value("credit_decision_limit")
at.checkbox[0].check()
at.text_area[0].input("FAKE TEST LABEL - delete")
at.selectbox[0].set_value("unnamed")
btn(at, "💾").click().run()
assert not at.exception, at.exception
L = lines(tmp)
assert len(L) == 1, L
rec = L[0]
assert rec["ambiguous"] is True and rec["competitor_app_key"] == "unnamed", rec
assert rec["friction"] == "credit_decision_limit", rec
assert rec["rubric_version"] == str(SCHEMA["schema_version"]) == "1.3", rec["rubric_version"]
assert all(rec[h] for h in ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"])
assert any("Review 2 /" in m.value for m in at.markdown), "did not advance to review 2"

# 4. 'other' competitor on review 2: a missing name is blocked; with a name -> key "other" + name in notes
for r in at.radio:
    r.set_value(r.options[-1])
radio(at, "competitor").set_value("praises_or_moving_to_competitor")
at.selectbox[0].set_value("other")
btn(at, "💾").click().run()
assert len(lines(tmp)) == 1 and at.error, "saved 'other' without a name"
at.text_input[0].input("Wise")
at.text_area[0].input("FAKE 2")
btn(at, "💾").click().run()
assert not at.exception, at.exception
L = lines(tmp)
assert len(L) == 2, L
rec2 = L[1]
assert rec2["competitor_app_key"] == "other" and rec2["notes"] == "FAKE 2 | other: Wise", rec2
assert any("Review 3 /" in m.value for m in at.markdown), "did not advance to review 3"

# 5. what the app saved passes the v1.3 validator (human mode)
assert VL.main(["--human", str(LAB / "test_human.parquet"), str(tmp)]) == 0, "validate_labels --human failed"

# 6. resume: a fresh session opens at the first unlabeled item (#3); Back pre-fills #2 and #1
at2 = AppTest.from_file(APP, default_timeout=60).run()
assert any("Review 3 /" in m.value for m in at2.markdown), "resume did not start at review 3"
btn(at2, "⬅").click().run()
assert any("Review 2 /" in m.value for m in at2.markdown)
assert at2.selectbox[0].value == "other" and at2.text_input[0].value == "Wise", (at2.selectbox[0].value, at2.text_input[0].value)
assert at2.text_area[0].value == "FAKE 2", at2.text_area[0].value  # the 'other: …' suffix is not duplicated in the box
btn(at2, "⬅").click().run()  # #2 is complete and unchanged -> no new line
assert any("Review 1 /" in m.value for m in at2.markdown)
assert radio(at2, "friction").value == rec["friction"], (radio(at2, "friction").value, rec["friction"])
assert at2.checkbox[0].value is True
assert len(lines(tmp)) == 2, "Back on an unchanged item appended a duplicate line"

# cleanup the fake labels; the real file must be untouched
tmp.unlink()
tmp.parent.rmdir()
assert (REAL.read_bytes() if REAL.exists() else None) == real_before, "real human_labels.jsonl changed"
print("OK: guard, render (escalation 2 classes), validation, save, other-format, rubric 1.3, validator --human, resume, prefill;",
      "fake labels removed:", rec["review_uid"][:8], "…")
