"""FinPulse human labeling page (test_human, 300 reviews). LOCAL ONLY, nothing is uploaded.

Start (from the finpulse folder):
    .venv\\Scripts\\streamlit.exe run scripts\\label_app.py

Every "Save" appends one JSON line to data/processed/labeling/human_labels.jsonl (the last line per
review_uid wins), so you can close the browser any time and resume later.
Keys: Tab / Shift+Tab move between questions, arrow keys pick an option, Ctrl+Enter = save and next,
Alt+B = back, Alt+S = skip without saving.

Localhost only: scripts/.streamlit/config.toml (next to this file, so it applies from any working folder) and
the project .streamlit/config.toml bind the server to localhost. As a second guard the page refuses to show any
review unless server.address is a loopback address.
Rubric v1.3: competitor_app_key is an app key, "other" (its name goes into notes as "other: <name>") or "unnamed";
escalation has two classes (SAMA / outside authority, or none): repeated contact and tickets are none since v1.3
(decided by Jyad). Saved labels that still hold a retired class are pre-filled with its replacement.
validate the file with  python -I scripts/validate_labels.py --human data/processed/labeling/test_human.parquet
data/processed/labeling/human_labels.jsonl
"""
import json
import os
import re
import time
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "data" / "processed" / "labeling"
TEST = LAB / "test_human.parquet"
SCHEMA = LAB / "label_schema.json"
APPS = ROOT / "data" / "processed" / "reviews" / "apps.csv"
RUBRIC = ROOT / "docs" / "RUBRIC.md"
OUT = Path(os.environ.get("FINPULSE_LABELS_PATH", LAB / "human_labels.jsonl"))
ANNOTATOR = "jyad"
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
OTHER_RX = re.compile(r"(?:^|\s*\|\s*)other:\s*(?P<name>[^|]+?)\s*$")

st.set_page_config(page_title="FinPulse labeling", page_icon="🏷️", layout="wide")

# ------------------------------------------------------------------ localhost guard (before any data is read)
if str(st.get_option("server.address") or "").strip().lower() not in LOOPBACK:
    st.error("Refusing to start: the server is not bound to localhost, so review text could be visible on your network. "
             "Stop it (Ctrl+C) and run from the finpulse folder:  "
             ".venv\\Scripts\\streamlit.exe run scripts\\label_app.py --server.address localhost")
    st.stop()

st.markdown("""
<style>
.review-box {direction: rtl; text-align: right; unicode-bidi: plaintext;
  font-family: "Sakkal Majalla", "Noto Naskh Arabic", "Segoe UI", "Tahoma", "Arial", sans-serif;
  font-size: 1.65rem; line-height: 2.1rem; padding: 1rem 1.4rem; border-radius: 10px;
  background: #f6f4ef; color: #1d1d1d; border-right: 6px solid #2f6f5e; margin-bottom: .6rem;}
.meta {direction: rtl; text-align: right; font-size: 1.05rem; color: #444; margin-bottom: .3rem;
  font-family: "Segoe UI", "Tahoma", sans-serif;}
div[role="radiogroup"] label p {font-size: 0.98rem;}
</style>
""", unsafe_allow_html=True)


@st.cache_data
def load_static(schema_mtime_ns):
    """schema_mtime_ns is only part of the cache key: an edited label_schema.json is picked up on the next page
    load without restarting the server."""
    df = pd.read_parquet(TEST).sort_values("order_idx").reset_index(drop=True)
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    apps = pd.read_csv(APPS)
    names = dict(zip(apps.app_key, apps.display_name))
    return df, schema, names


def load_labels():
    """Last line per review_uid wins. Unreadable lines are counted (shown as a warning), not silently dropped."""
    labels, bad = {}, 0
    if OUT.exists():
        with open(OUT, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        r = json.loads(line)
                        labels[r["review_uid"]] = r
                    except (json.JSONDecodeError, KeyError, TypeError):
                        bad += 1
    return labels, bad


def save_label(rec):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def split_other(notes):
    """'free text | other: wise' -> ('free text', 'wise')"""
    notes = notes or ""
    m = OTHER_RX.search(notes)
    return (notes[:m.start()].strip(), m.group("name").strip()) if m else (notes.strip(), "")


df, schema, app_names = load_static(SCHEMA.stat().st_mtime_ns)
N = len(df)
HEADS = schema["heads"]
RETIRED = schema.get("retired_classes", {})  # {head: {retired class id: replacement}}
RUBRIC_VERSION = str(schema["schema_version"])
APP_KEYS = [k for k in schema["competitor_app_key_values"] if k not in ("other", "unnamed")]
labels, n_bad_lines = load_labels()
if n_bad_lines:
    st.warning(f"{n_bad_lines} unreadable line(s) in {OUT.name} were skipped; those reviews show as not labeled.")

if "idx" not in st.session_state:
    first_open = next((i for i, u in enumerate(df.review_uid) if u not in labels), N - 1)
    st.session_state.idx = first_open
st.session_state.idx = max(0, min(N - 1, st.session_state.idx))
i = st.session_state.idx
row = df.iloc[i]
prev = labels.get(row.review_uid, {})

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.header("FinPulse · وسم المراجعات")
    n_done = sum(1 for u in df.review_uid if u in labels)
    st.progress(n_done / N, text=f"{n_done} / {N} labeled · تم وسم")
    st.markdown(f"**Rubric / الدليل:** [`docs/RUBRIC.md`]({RUBRIC.as_uri()})  \n(open the file if the link is blocked: `{RUBRIC}`)")
    with st.expander("Top rules · أهم القواعد", expanded=False):
        st.markdown(
            "1. **Text over stars** · النص أهم من النجوم (a polite 5★ bug report is still a complaint)\n"
            "2. Crash during transfer → *transfer fail* only if the money/transfer failed\n"
            "3. Another bank as transfer destination is **not** a competitor; «أفضل بنك» alone is not a comparison\n"
            "4. «حرام عليكم» is not Sharia; high-but-disclosed fees → sharia_fee = none\n"
            "5. Freezes at login → *app crash*; code/Nafath/session/logout loop → *login*\n"
            "6. Account opening refused → *login*; card not delivered → *other problem*\n"
            "7. Escalation = a complaint to **SAMA or another outside authority** (filed or announced) only; "
            "repeated calls, tickets, «رفعت شكوى» → *none* (v1.3)\n"
            "8. Unsure? choose the best label **and** tick *ambiguous*")
    with st.expander("Full rubric · الدليل كاملاً"):
        st.markdown(RUBRIC.read_text(encoding="utf-8"))
    jump = st.number_input("Go to # · انتقل إلى", min_value=1, max_value=N, value=i + 1, step=1)
    c1, c2 = st.columns(2)
    if c1.button("Go"):
        st.session_state.idx = int(jump) - 1
        st.rerun()
    if c2.button("First unlabeled"):
        st.session_state.idx = next((k for k, u in enumerate(df.review_uid) if u not in labels), N - 1)
        st.rerun()
    st.caption(f"Saving to `{OUT}`")

# ------------------------------------------------------------------ review
stars = "★" * int(row.rating) + "☆" * (5 - int(row.rating))
status = "✅ labeled" if prev else "⬜ not labeled yet"
if n_done == N:
    st.success("All 300 reviews are labeled. Thank you! · تم وسم جميع المراجعات، شكراً")
st.markdown(f"#### Review {i + 1} / {N}  ·  {status}")
st.markdown(f'<div class="meta">التطبيق: <b>{app_names.get(row.app_key, row.app_key)}</b> '
            f'(<code>{row.app_key}</code>) · {row.store} · <span style="color:#d49b00;font-size:1.3rem">{stars}</span></div>',
            unsafe_allow_html=True)
safe_text = (str(row.text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>"))
st.markdown(f'<div class="review-box" dir="rtl">{safe_text}</div>', unsafe_allow_html=True)

uid = row.review_uid
comp_options = [""] + [k for k in APP_KEYS if k != row.app_key] + ["unnamed", "other"]


def comp_fmt(k):
    if k == "":
        return "— none —"
    if k == "unnamed":
        return "unnamed / بنوك أخرى بدون اسم"
    if k == "other":
        return "other (type name) / آخر"
    return f"{app_names.get(k, k)} ({k})"


with st.form(key=f"form_{uid}", border=False):
    cols = st.columns(3)
    choice = {}
    for h_i, head in enumerate(HEADS):
        opts = [c["id"] for c in head["classes"]]
        names = {c["id"]: f'{c["name_ar"]} — {c["name_en"]}' for c in head["classes"]}
        pv = prev.get(head["id"])
        pv = RETIRED.get(head["id"], {}).get(pv, pv)  # e.g. a v1.2 repeat-contact label pre-fills as none
        default = opts.index(pv) if pv in opts else None
        with cols[h_i % 3]:
            choice[head["id"]] = st.radio(f'**{h_i + 1}. {head["name_ar"]} · {head["name_en"]}**', opts, index=default,
                                          format_func=lambda x, n=names: n[x], key=f"{head['id']}_{uid}",
                                          help=head["question_en"])
    c1, c2, c3 = st.columns([2, 1, 3])
    pk = prev.get("competitor_app_key") or ""
    prev_notes, prev_other = split_other(prev.get("notes", ""))
    if pk.startswith("other:"):  # v1.1 records stored the name in the key
        pk, prev_other = "other", prev_other or pk[6:].replace("_", " ")
    pk_sel = pk if pk in comp_options else ""
    comp_key = c1.selectbox("Competitor app · التطبيق المنافس", comp_options, index=comp_options.index(pk_sel),
                            format_func=comp_fmt, key=f"ck_{uid}")
    other_name = c1.text_input("Other app name · اسم آخر", value=prev_other, key=f"on_{uid}")
    ambiguous = c2.checkbox("Ambiguous · غامض", value=bool(prev.get("ambiguous", False)), key=f"amb_{uid}")
    notes = c3.text_area("Notes · ملاحظات", value=prev_notes, height=80, key=f"notes_{uid}")

    b1, b2, b3 = st.columns([1, 1, 2])
    back = b1.form_submit_button("⬅ Back · السابق", shortcut="Alt+B")
    skip = b2.form_submit_button("Skip · تخطَّ", shortcut="Alt+S")
    nxt = b3.form_submit_button("💾 Save & Next · احفظ والتالي", type="primary", shortcut="Ctrl+Enter")


def build_record():
    missing = [h["name_en"] for h in HEADS if choice[h["id"]] is None]
    ck = comp_key or None
    oname = " ".join(other_name.split()).replace("|", "/")
    base_notes = notes.strip()
    errs = []
    if missing:
        errs.append("Choose a label for: " + ", ".join(missing))
    if choice.get("competitor") not in (None, "none"):
        if not ck:
            errs.append("Competitor ≠ none: pick the competitor app (or 'unnamed').")
        elif ck == "other" and not oname:
            errs.append("Competitor = other: type the app's name.")
    if choice.get("competitor") == "none":
        ck = None
    if ck == "other" and oname:
        base_notes = f"{base_notes} | other: {oname}" if base_notes else f"other: {oname}"
    rec = {"review_uid": uid, "app_key": row.app_key, "rating": int(row.rating), "order_idx": int(row.order_idx),
           **{h["id"]: choice[h["id"]] for h in HEADS}, "competitor_app_key": ck, "ambiguous": bool(ambiguous),
           "notes": base_notes, "annotator": ANNOTATOR, "rubric_version": RUBRIC_VERSION,
           "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    return rec, errs


if nxt or back:
    rec, errs = build_record()
    complete = not errs
    if nxt and not complete:
        for e in errs:
            st.error(e)
    else:
        if complete and rec != {**prev, "saved_at": rec["saved_at"]}:
            save_label(rec)  # autosave (Back also saves when the item is complete)
        st.session_state.idx = i + 1 if nxt else i - 1  # clamped to [0, N-1] at the top
        st.rerun()
if skip:
    st.session_state.idx = i + 1
    st.rerun()
