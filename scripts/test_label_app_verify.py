"""Smoke test for label_app.py VERIFY mode (A5e).

    .venv\\Scripts\\python.exe -I -X utf8 scripts\\test_label_app_verify.py

Uses the real verify_set.jsonl and verify_prefill_opus.jsonl (read only) and writes to a TEMPORARY verified file
(FINPULSE_VERIFIED_PATH), so the real human_verified.jsonl is never created or touched. Checks:
  0. localhost guard: a non-loopback bind shows no review and no buttons;
  1. render: "Review 1 / 200", big RTL review box, the 6 prefilled answers in plain words with their Arabic names,
     a change control per question, "✓ All correct" enabled, no editor open;
  2. "✓ All correct" saves the prefill unchanged (was_changed all false) and moves to review 2;
  3. change one question -> the big button turns into "Save changes" -> Save: only that head is flagged and the
     page moves on; the previous file is kept as .bak, every save is journaled, no .tmp file is left behind;
  4. several questions open at once; competitor != none without a key is blocked, "other" without a name is
     blocked, then key "other" + name (written into notes), the unsure flag and a note are saved;
  5. Back shows the saved answers ("changed by you"); All correct on it rewrites the same uid (no duplicate line);
  6. Cancel closes an editor without saving; Skip moves on without saving; the big button (Ctrl+Enter) saves an
     open change like the question's own Save;
  7. a fresh session resumes at the first unverified review; Go to # works; the last review clamps;
  8. an unreadable line in the verified file blocks saving (nothing is overwritten);
  9. the file passes validate_labels.py --human and holds one line per uid in verify order;
 10. LABEL mode (no --verify) still renders its 6-question form.
"""
import ast
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from streamlit import config
from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
LAB = HERE.parent / "data" / "processed" / "labeling"
APP = str(HERE / "label_app.py")
sys.path.insert(0, str(HERE))
import validate_labels as VL  # noqa: E402

SCHEMA = json.loads((LAB / "label_schema.json").read_text(encoding="utf-8"))
HEADS = [h["id"] for h in SCHEMA["heads"]]
CLASSES = {h["id"]: [c["id"] for c in h["classes"]] for h in SCHEMA["heads"]}
NAME_AR = {h["id"]: {c["id"]: c["name_ar"] for c in h["classes"]} for h in SCHEMA["heads"]}
REAL = [LAB / "human_verified.jsonl", LAB / "human_verified.jsonl.bak", LAB / "human_verified.journal.jsonl",
        LAB / "human_labels.jsonl"]


def plain_from_app():
    """The PLAIN wording dict, read from label_app.py's source (the Streamlit script cannot be imported)."""
    tree = ast.parse(Path(APP).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "PLAIN" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("PLAIN not found in label_app.py")


PLAIN = plain_from_app()
assert set(PLAIN) == set(HEADS) and all(set(PLAIN[h]) == set(CLASSES[h]) for h in HEADS), "PLAIN != schema classes"


def snap(p):
    return p.read_bytes() if p.exists() else None


def lines(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def md(a):
    return "\n".join(m.value for m in a.markdown)


def caps(a):
    return "\n".join(c.value for c in a.caption)


def disabled(b):
    return bool(b.proto.disabled)


def new_app():
    return AppTest.from_file(APP, default_timeout=60).run()


def other_class(head, cur):
    return next(c for c in CLASSES[head] if c != cur)


real_before = {p: snap(p) for p in REAL}
vset = sorted((json.loads(x) for x in (LAB / "verify_set.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()),
              key=lambda r: r["verify_idx"])
PRE = {r["review_uid"]: r for r in lines(LAB / "verify_prefill_opus.jsonl")}
U = [r["review_uid"] for r in vset]
N = len(U)
assert N == 200 and set(U) == set(PRE), (N, len(PRE))

tmpdir = Path(tempfile.mkdtemp(prefix="finpulse_verify_test_"))
OUT = tmpdir / "human_verified_TEST.jsonl"
BAK = tmpdir / "human_verified_TEST.jsonl.bak"
JOURNAL = tmpdir / "human_verified_TEST.journal.jsonl"
env_keys = ("FINPULSE_MODE", "FINPULSE_VERIFIED_PATH", "FINPULSE_LABELS_PATH")
env_before = {k: os.environ.get(k) for k in env_keys}
os.environ["FINPULSE_MODE"] = "verify"
os.environ["FINPULSE_VERIFIED_PATH"] = str(OUT)
try:
    # 0. guard
    config.set_option("server.address", "0.0.0.0")
    g = new_app()
    assert not g.exception, g.exception
    assert g.error and "localhost" in g.error[0].value, [e.value for e in g.error]
    assert not any("review-box" in m.value for m in g.markdown) and len(g.button) == 0, "review shown without localhost"
    config.set_option("server.address", "localhost")

    # 1. render
    at = new_app()
    assert not at.exception, at.exception
    page = md(at)
    assert "Review 1 / 200" in page and "not verified yet" in page, page[:200]
    assert any('review-box xl" dir="rtl"' in m.value for m in at.markdown), "no big RTL review box"
    assert len(at.radio) == 0, "an editor is open on a fresh review"
    p0 = PRE[U[0]]
    for h in HEADS:
        assert PLAIN[h][p0[h]][0] in page and NAME_AR[h][p0[h]] in page, (h, p0[h])
        at.button(key=f"v_chg_{h}_{U[0]}")  # raises if the change control is missing
    assert not disabled(at.button(key="v_allok")), "All correct disabled on a fresh review"
    assert "0 / 200 verified" in md(at) or any("0 / 200" in str(p.proto) for p in at.get("progress")), "progress"

    # 2. All correct -> prefill saved unchanged, next review
    at.button(key="v_allok").click().run()
    assert not at.exception, at.exception
    L = lines(OUT)
    assert len(L) == 1, L
    r = L[0]
    assert r["review_uid"] == U[0] and r["verify_idx"] == 0 and r["mode"] == "verify", r
    assert all(r[h] == p0[h] for h in HEADS) and r["competitor_app_key"] == p0["competitor_app_key"], r
    assert r["was_changed"] == {h: False for h in HEADS} and r["n_changed"] == 0, r
    assert r["ambiguous"] is False and r["rubric_version"] == str(SCHEMA["schema_version"]) and r["saved_at"], r
    assert "Review 2 / 200" in md(at), "did not move to review 2"
    assert not BAK.exists() and len(lines(JOURNAL)) == 1, "first save: no .bak, one journal line"

    # 3. change one question on review 2 -> Save
    u = U[1]
    at.button(key=f"v_chg_friction_{u}").click().run()
    big = at.button(key="v_allok")
    assert len(at.radio) == 1 and "Save changes" in big.label and not disabled(big), "editor / big Save button"
    new_fr = other_class("friction", PRE[u]["friction"])
    at.radio(key=f"v_friction_{u}").set_value(new_fr).run()
    at.button(key=f"v_save_friction_{u}").click().run()
    assert not at.exception, at.exception
    L = lines(OUT)
    assert len(L) == 2, L
    r2 = L[1]
    assert r2["review_uid"] == u and r2["friction"] == new_fr, r2
    assert r2["was_changed"] == {h: h == "friction" for h in HEADS} and r2["n_changed"] == 1, r2
    assert all(r2[h] == PRE[u][h] for h in HEADS if h != "friction"), r2
    assert "Review 3 / 200" in md(at), "did not move to review 3"
    assert len(lines(BAK)) == 1 and len(lines(JOURNAL)) == 2, "backup / journal"
    assert not list(tmpdir.glob("*.tmp")), "temp file left behind"

    # 4. review 3: two editors open; competitor validation; other + name; unsure + note
    u = U[2]
    p3 = PRE[u]
    at.button(key=f"v_chg_competitor_{u}").click().run()
    at.button(key=f"v_chg_unmet_need_{u}").click().run()
    assert len(at.radio) == 2, "two editors should be open"
    new_comp = "praises_or_moving_to_competitor" if p3["competitor"] != "praises_or_moving_to_competitor" \
        else "prefers_this_over_competitor"
    at.radio(key=f"v_competitor_{u}").set_value(new_comp).run()
    at.selectbox(key=f"v_ck_{u}").set_value("").run()
    at.button(key=f"v_save_competitor_{u}").click().run()
    assert len(lines(OUT)) == 2 and at.error and "Review 3 / 200" in md(at), "saved competitor without a key"
    at.selectbox(key=f"v_ck_{u}").set_value("other").run()
    at.text_input(key=f"v_on_{u}").set_value("").run()
    at.button(key=f"v_save_unmet_need_{u}").click().run()
    assert len(lines(OUT)) == 2 and at.error, "saved 'other' without a name"
    at.text_input(key=f"v_on_{u}").input("Wise").run()
    new_un = other_class("unmet_need", p3["unmet_need"])
    at.radio(key=f"v_unmet_need_{u}").set_value(new_un).run()
    at.checkbox(key=f"v_unsure_{u}").check().run()
    at.text_input(key=f"v_note_{u}").input("FAKE TEST NOTE").run()
    at.button(key=f"v_save_competitor_{u}").click().run()
    assert not at.exception, at.exception
    L = lines(OUT)
    assert len(L) == 3, L
    r3 = L[2]
    assert r3["review_uid"] == u and r3["competitor"] == new_comp and r3["competitor_app_key"] == "other", r3
    assert r3["notes"] == "FAKE TEST NOTE | other: Wise" and r3["ambiguous"] is True, r3
    assert r3["unmet_need"] == new_un and r3["was_changed"]["unmet_need"] and r3["was_changed"]["competitor"], r3
    assert r3["n_changed"] == sum(r3["was_changed"].values()) == 2, r3
    assert "Review 4 / 200" in md(at)

    # 5. Back -> saved answers shown; All correct keeps them; one line per uid
    at.button(key="v_back").click().run()
    page = md(at)
    assert "Review 3 / 200" in page and "✅ verified" in page and "other: Wise" in page, page[:300]
    assert "changed by you" in caps(at), "no 'changed by you' marker"
    assert at.text_input(key=f"v_note_{u}").value == "FAKE TEST NOTE" and at.checkbox(key=f"v_unsure_{u}").value
    at.button(key="v_allok").click().run()
    L = lines(OUT)
    assert len(L) == 3 and len(lines(JOURNAL)) == 4, (len(L), len(lines(JOURNAL)))
    r3b = L[2]
    assert {k: v for k, v in r3b.items() if k != "saved_at"} == {k: v for k, v in r3.items() if k != "saved_at"}, r3b

    # 6. Cancel and Skip save nothing
    u = U[3]
    assert "Review 4 / 200" in md(at)
    at.button(key=f"v_chg_friction_{u}").click().run()
    at.button(key=f"v_cancel_friction_{u}").click().run()
    assert len(at.radio) == 0 and "All correct" in at.button(key="v_allok").label, "Cancel did not close the editor"
    at.button(key="v_skip").click().run()
    assert "Review 5 / 200" in md(at) and len(lines(OUT)) == 3, "Skip saved something"

    # 6b. the big button while a question is open (Ctrl+Enter path) saves the change, like the question's Save
    u = U[4]
    at.button(key=f"v_chg_escalation_{u}").click().run()
    new_es = other_class("escalation", PRE[u]["escalation"])
    at.radio(key=f"v_escalation_{u}").set_value(new_es).run()
    at.button(key="v_allok").click().run()
    L = lines(OUT)
    assert len(L) == 4 and L[3]["review_uid"] == u and L[3]["escalation"] == new_es, L[-1]
    assert L[3]["was_changed"] == {h: h == "escalation" for h in HEADS} and "Review 6 / 200" in md(at), L[3]

    # 7. resume, Go to #, last review clamps
    at2 = new_app()
    assert "Review 4 / 200" in md(at2), "resume did not open the first unverified review (#4)"
    at2.number_input(key="v_jump_3").set_value(200).run()
    at2.button(key="v_go").click().run()
    assert "Review 200 / 200" in md(at2) and disabled(at2.button(key="v_skip")), "Go to # / last review"
    at2.button(key="v_allok").click().run()
    assert "Review 200 / 200" in md(at2) and len(lines(OUT)) == 5, "last review should save and stay"
    at2.button(key="v_first").click().run()
    assert "Review 4 / 200" in md(at2), "First unverified"

    # 8. an unreadable line blocks saving
    good = OUT.read_bytes()
    assert b"\r\n" not in good, "verified file should use LF line endings"
    with open(OUT, "ab") as fh:
        fh.write(b"this is not json\n")
    at3 = new_app()
    assert at3.warning and "unreadable" in at3.warning[0].value, [w.value for w in at3.warning]
    at3.button(key="v_allok").click().run()
    assert at3.error and "Could not save" in at3.error[0].value, [e.value for e in at3.error]
    assert OUT.read_bytes() == good + b"this is not json\n", "file changed despite the bad line"
    OUT.write_bytes(good)

    # 9. validator + file shape
    assert VL.main(["--human", str(LAB / "test_human.parquet"), str(OUT)]) == 0, "validate_labels --human failed"
    L = lines(OUT)
    idx = [x["verify_idx"] for x in L]
    assert idx == sorted(idx) and len({x["review_uid"] for x in L}) == len(L) == 5, idx

    # 10. LABEL mode still works (no --verify): 6-question form on a temporary labels file
    os.environ.pop("FINPULSE_MODE")
    os.environ["FINPULSE_LABELS_PATH"] = str(tmpdir / "human_labels_TEST.jsonl")
    lab = new_app()
    assert not lab.exception, lab.exception
    assert len(lab.radio) == 6 and "Review 1 / 300" in md(lab), (len(lab.radio), md(lab)[:200])
finally:
    for k, v in env_before.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    shutil.rmtree(tmpdir, ignore_errors=True)

assert not tmpdir.exists(), "temp folder not removed"
assert {p: snap(p) for p in REAL} == real_before, "a real labels file changed"
print("OK: guard, render (plain words + Arabic), all-correct, change+save, .bak/journal/atomic, multi-edit, "
      "competitor checks, other+name, unsure+note, back+resave, cancel, skip, big-button save, resume, go-to, "
      "last clamp, bad-line block, validator --human, label mode; temp files removed, real files untouched")
