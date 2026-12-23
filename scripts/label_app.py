"""FinPulse human labeling page (test_human, 300 reviews). LOCAL ONLY, nothing is uploaded.

Two modes:
* LABEL (default, blind labeling of all 300):
    .venv\\Scripts\\streamlit.exe run scripts\\label_app.py --server.address localhost
* VERIFY (A5e: Jyad checks Claude Opus prefilled labels on the 200 reviews of verify_set.jsonl):
    .venv\\Scripts\\streamlit.exe run scripts\\label_app.py --server.address localhost -- --verify
  (or set FINPULSE_MODE=verify). Shows the review big (RTL) and the 6 prefilled answers in plain words.
  "✓ All correct" (Ctrl+Enter) saves and moves on; "✎ change" opens one question's options, "Save" saves the review
  with the fix and moves on (several questions can be open before saving; while a question is open the big button
  reads "💾 Save changes" and Ctrl+Enter saves). Back = Alt+B, Skip = Alt+S.
  Each save rewrites data/processed/labeling/human_verified.jsonl atomically (temp file + os.replace; one line per
  review_uid with the final labels, a was_changed flag per question against the prefill, saved_at, mode="verify"),
  copies the previous file to human_verified.jsonl.bak and appends the record to human_verified.journal.jsonl.
  Inputs: verify_set.jsonl (order) and verify_prefill_opus.jsonl (prefill). Paths can be overridden with
  FINPULSE_VERIFY_SET, FINPULSE_PREFILL_PATH and FINPULSE_VERIFIED_PATH (the tests use temporary files).

LABEL mode: every "Save" appends one JSON line to data/processed/labeling/human_labels.jsonl (the last line per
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
data/processed/labeling/human_labels.jsonl   (VERIFY: the same command with human_verified.jsonl)
"""
import json
import os
import re
import shutil
import sys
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
VERIFY_SET = Path(os.environ.get("FINPULSE_VERIFY_SET", LAB / "verify_set.jsonl"))
PREFILL = Path(os.environ.get("FINPULSE_PREFILL_PATH", LAB / "verify_prefill_opus.jsonl"))
VOUT = Path(os.environ.get("FINPULSE_VERIFIED_PATH", LAB / "human_verified.jsonl"))
ANNOTATOR = "jyad"
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
OTHER_RX = re.compile(r"(?:^|\s*\|\s*)other:\s*(?P<name>[^|]+?)\s*$")
MODE = "verify" if ("--verify" in sys.argv[1:]
                    or os.environ.get("FINPULSE_MODE", "").strip().lower() == "verify") else "label"

st.set_page_config(page_title="FinPulse verify" if MODE == "verify" else "FinPulse labeling",
                   page_icon="✅" if MODE == "verify" else "🏷️", layout="wide")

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
.review-box.xl {font-size: 2.05rem; line-height: 2.75rem; padding: 1.1rem 1.5rem;}
.ans {font-size: 1.12rem; margin: .1rem 0 .15rem 0;}
.ans .ar {direction: rtl; unicode-bidi: isolate; color: #2f6f5e;}
.st-key-v_allok button {min-height: 3.4rem;}
.st-key-v_allok button p {font-size: 1.25rem; font-weight: 600;}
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


# ================================================================== VERIFY mode (A5e)
# Answers in the plain words of docs/LABEL-DEFINITIONS-PLAIN.md: class id -> (short answer, what it means).
PLAIN = {
    "friction": {
        "login_otp_nafath_lock": ("Login / OTP / Nafath / lock", "Can't get in: login fails, code doesn't arrive, "
                                  "Nafath/fingerprint fails, account frozen, can't open a new account"),
        "transfer_payment_card_fail": ("Transfer / payment / card failed", "Money didn't move: transfer stuck or late, "
                                       "card declined, Apple Pay, ATM, bills"),
        "app_crash_slow_bug": ("App crash / slow / bug", "App crashes, freezes, won't open, errors, "
                               "\"bad since the update\""),
        "fees_charges_refund": ("Fees / charges / refund", "Arguing about money taken: fees, VAT, late fines, "
                                "double charge, fraud, refund not received"),
        "credit_decision_limit": ("Credit decision / limit", "Loan or BNPL rejected, limit too low, asking for a "
                                  "higher limit"),
        "customer_service_unresolved": ("Customer service", "Support itself is the problem: no answer, long wait, "
                                        "rude staff"),
        "feature_missing_request": ("Missing feature / request", "Something is missing or removed, or they ask for "
                                    "it; limits too low by design"),
        "other_problem": ("Other problem", "Vague \"bad app\", card not delivered, new design they dislike"),
        "no_problem": ("No problem", "Praise, thanks, prayers, neutral question"),
    },
    "churn_intent": {
        "active_quit": ("Quit", "Clearly left or decided (\"deleted it\", \"closing my account\", "
                        "\"moved my salary\")"),
        "considering_switch": ("Considering", "Maybe (\"if it continues I'll leave\", \"looking for another bank\")"),
        "frustrated_staying": ("Frustrated, staying", "Complaining with no talk of leaving (the default for "
                               "complaints)"),
        "satisfied": ("Satisfied", "Positive or neutral"),
    },
    "competitor": {
        "praises_or_moving_to_competitor": ("Competitor is better", "Another bank/app is better, \"other banks have "
                                            "this\", or they're moving there"),
        "prefers_this_over_competitor": ("This app is better", "Better than a named bank or \"other banks\", or they "
                                         "moved here"),
        "none": ("None", "No comparison. \"Best bank ever\" alone counts as none (no other bank mentioned)"),
    },
    "unmet_need": {
        "instant_finance_bnpl": ("BNPL / financing", "Instalments, financing, a higher BNPL limit, more months or "
                                 "stores"),
        "cheaper_fx_international_transfer": ("Cheaper international transfers / FX", "International transfers: "
                                              "cost, FX rate, more countries"),
        "cards_cashback_rewards": ("Cards / cashback / Apple Pay", "Cards, Apple Pay / mada Pay, cashback, points, "
                                   "offers"),
        "limits_bills_autopay_controls": ("Domestic limits / bills / top-ups", "Transfer limits, local transfer "
                                          "fees, bills, top-ups, alerts, statements"),
        "sme_merchant_tools": ("Business / merchant tools", "Business accounts, POS, invoices, payment links"),
        "other_need": ("Other need", "Other things they ask for: dark mode, Huawei version, savings, language…"),
        "none": ("None", "No request. \"Please fix it\" or \"bring back the old version\" = none (that's a bug, not "
                 "a need)"),
    },
    "escalation": {
        "mentions_sama_or_formal_complaint": ("Yes: SAMA / outside authority", "Filed, or says they will file, a "
                                              "complaint with SAMA or another outside authority (Ministry of "
                                              "Commerce, police, court)"),
        "none": ("None", "Calling the bank many times, tickets, or a complaint inside the bank = none"),
    },
    "sharia_fee_transparency": {
        "sharia_compliance_concern": ("Sharia concern", "Doubts it's halal, riba, late fees as riba"),
        "hidden_or_unclear_fees": ("Hidden fees", "A fee they didn't know about or wasn't explained (just \"too "
                                   "expensive\" isn't enough)"),
        "none": ("None", "Anything else. Expressions like «حرام عليكم» don't count"),
    },
}
Q_PLAIN = {"friction": "Main problem", "churn_intent": "Leaving?", "competitor": "Competitor comparison",
           "unmet_need": "Unmet need", "escalation": "Escalation (SAMA / outside authority)",
           "sharia_fee_transparency": "Sharia / hidden fees"}


def read_jsonl(path):
    """-> ({review_uid: last record}, number of unreadable lines)."""
    recs, bad = {}, 0
    if path.exists():
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        r = json.loads(line)
                        recs[r["review_uid"]] = r
                    except (json.JSONDecodeError, KeyError, TypeError):
                        bad += 1
    return recs, bad


def write_verified(rec):
    """Merge one record into VOUT and rewrite it atomically: one line per review_uid in verify order, written to a
    temp file (fsync) and moved over VOUT with os.replace, so a crash never leaves a half-written file. The previous
    file is kept as <name>.bak and every record is also appended to <stem>.journal.jsonl (full history)."""
    cur, bad = read_jsonl(VOUT)
    if bad:
        raise RuntimeError(f"{VOUT.name} has {bad} unreadable line(s); restore it from {VOUT.name}.bak first")
    cur[rec["review_uid"]] = rec
    body = "".join(json.dumps(r, ensure_ascii=False) + "\n"
                   for r in sorted(cur.values(), key=lambda r: (r.get("verify_idx", 10 ** 9), r["review_uid"])))
    VOUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = VOUT.with_name(VOUT.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)
        fh.flush()
        os.fsync(fh.fileno())
    if VOUT.exists():
        shutil.copy2(VOUT, VOUT.with_name(VOUT.name + ".bak"))
    for attempt in range(8):  # Windows: antivirus or an editor can hold the target for a moment
        try:
            os.replace(tmp, VOUT)
            break
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.25)
    with open(VOUT.with_name(VOUT.stem + ".journal.jsonl"), "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def verify_page():
    df_all, schema, app_names = load_static(SCHEMA.stat().st_mtime_ns)
    heads = schema["heads"]
    head_ids = [h["id"] for h in heads]
    retired = schema.get("retired_classes", {})
    rubric_version = str(schema["schema_version"])
    app_keys = [k for k in schema["competitor_app_key_values"] if k not in ("other", "unnamed")]
    name_ar = {h["id"]: {c["id"]: c["name_ar"] for c in h["classes"]} for h in heads}
    missing = [str(p) for p in (VERIFY_SET, PREFILL) if not p.exists()]
    if missing:
        st.error("VERIFY mode needs these files: " + ", ".join(missing))
        st.stop()
    vset = sorted((json.loads(x) for x in VERIFY_SET.read_text(encoding="utf-8").splitlines() if x.strip()),
                  key=lambda r: r["verify_idx"])
    prefill, bad_p = read_jsonl(PREFILL)
    verified, bad_v = read_jsonl(VOUT)
    rows = df_all.set_index("review_uid")
    uids = [r["review_uid"] for r in vset]
    lost = [u[:10] for u in uids if u not in prefill or u not in rows.index]
    if bad_p or lost:
        st.error(f"Prefill problem: {bad_p} unreadable line(s); {len(lost)} review(s) without prefill or text "
                 f"({', '.join(lost[:5])}). Nothing can be verified until this is fixed.")
        st.stop()
    if bad_v:
        st.warning(f"{bad_v} unreadable line(s) in {VOUT.name}; saving is blocked until it is restored from "
                   f"{VOUT.name}.bak or {VOUT.stem}.journal.jsonl.")
    N = len(uids)
    ss = st.session_state
    if "v_idx" not in ss:
        ss.v_idx = next((k for k, u in enumerate(uids) if u not in verified), N - 1)
    ss.v_idx = max(0, min(N - 1, ss.v_idx))
    i = ss.v_idx
    uid = uids[i]
    if ss.get("v_open_uid") != uid:
        ss.v_open_uid, ss.v_open = uid, []
    row = rows.loc[uid]
    pre = prefill[uid]
    saved = verified.get(uid)
    src = saved or pre

    def norm(h, v):
        return retired.get(h, {}).get(v, v)

    base = {h: norm(h, src[h]) for h in head_ids}
    pre_base = {h: norm(h, pre[h]) for h in head_ids}
    base_key = src.get("competitor_app_key")
    base_other = split_other(src.get("notes", ""))[1]
    pre_other = split_other(pre.get("notes", ""))[1]
    my_note = split_other(saved.get("notes", ""))[0] if saved else ""
    comp_opts = [""] + [k for k in app_keys if k != row.app_key] + ["unnamed", "other"]

    def comp_fmt(k):
        if k == "":
            return "— choose —"
        if k == "unnamed":
            return "unnamed (other banks, no name) · بنوك أخرى بدون اسم"
        if k == "other":
            return "other (type its name) · آخر"
        return f"{app_names.get(k, k)} ({k})"

    def comp_target(key, other):
        if key == "other":
            return f"other: {other or '?'}"
        return "unnamed (other banks)" if key == "unnamed" else app_names.get(key, key or "?")

    # -------------------------------------------------- callbacks (run before the next rerun)
    def go(j):
        ss.v_idx = max(0, min(N - 1, j))
        ss.v_open, ss.v_err = [], None

    def go_jump():
        go(int(ss.get(f"v_jump_{i}", i + 1)) - 1)

    def go_first():
        go(next((k for k, u in enumerate(uids) if u not in read_jsonl(VOUT)[0]), N - 1))

    def open_q(h):
        if h not in ss.v_open:
            ss.v_open = ss.v_open + [h]
        ss.v_err = None

    def close_q(h):
        ss.v_open = [x for x in ss.v_open if x != h]

    def save_review(kind):
        opened = list(ss.v_open) if kind == "changes" else []
        final = dict(base)
        for h in opened:
            v = ss.get(f"v_{h}_{uid}")
            if v is not None:
                final[h] = v
        key, other = base_key, base_other
        if final["competitor"] == "none":
            key, other = None, ""
        elif "competitor" in opened:
            key = ss.get(f"v_ck_{uid}") or None
            other = " ".join(str(ss.get(f"v_on_{uid}", base_other) or "").split()).replace("|", "/") \
                if key == "other" else ""
        if final["competitor"] != "none" and not key:
            ss.v_err = (uid, "Competitor is not 'None': choose the competitor app (or 'unnamed'), then Save.")
            return
        if key == "other" and not other:
            ss.v_err = (uid, "Competitor = other: type the app's name, then Save.")
            return
        note = " ".join(str(ss.get(f"v_note_{uid}", "") or "").split()).replace("|", "/")
        notes = ((f"{note} | other: {other}" if note else f"other: {other}") if key == "other" else note)
        changed = {h: final[h] != pre_base[h] for h in head_ids}
        if final["competitor"] != "none" and final["competitor"] == pre_base["competitor"]:
            changed["competitor"] = (key != pre.get("competitor_app_key")
                                     or (key == "other" and other.casefold() != pre_other.casefold()))
        rec = {"review_uid": uid, "app_key": row.app_key, "rating": int(row.rating), "order_idx": int(row.order_idx),
               "verify_idx": i, **{h: final[h] for h in head_ids}, "competitor_app_key": key,
               "ambiguous": bool(ss.get(f"v_unsure_{uid}", False)), "notes": notes,
               "was_changed": changed, "n_changed": int(sum(changed.values())), "mode": "verify",
               "prefill": PREFILL.name, "annotator": ANNOTATOR, "rubric_version": rubric_version,
               "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        try:
            write_verified(rec)
        except Exception as e:  # shown on the page; the review stays open, nothing is lost
            ss.v_err = (uid, f"Could not save ({type(e).__name__}: {e}). Try again.")
            return
        go(i + 1)

    # -------------------------------------------------- sidebar
    n_done = sum(1 for u in uids if u in verified)
    n_fixed = sum(1 for u in uids if u in verified and verified[u].get("n_changed"))
    with st.sidebar:
        st.header("FinPulse · VERIFY · تدقيق")
        st.progress(n_done / N, text=f"{n_done} / {N} verified · تم التدقيق")
        st.caption(f"{n_fixed} of them needed at least one fix")
        with st.expander("How it works · الطريقة", expanded=n_done == 0):
            st.markdown(
                "1. Read the review in the big box (app name and stars above it).\n"
                "2. Check **all 6 answers** below it: the AI filled them in and it can be wrong.\n"
                "3. All right → **✓ All correct** (`Ctrl+Enter`): saved, next review opens.\n"
                "4. One wrong → **✎ change** on that question → pick the right answer → **💾 Save** "
                "(or `Ctrl+Enter`; saves the review and moves on). Several wrong → open each one, then save once.\n"
                "5. Hard to call → tick **Unsure** before saving.\n\n"
                "Back = `Alt+B`, Skip = `Alt+S`. Every review is saved at once; close any time and you resume "
                "where you stopped.\n\n"
                "اقرأ المراجعة وتأكد من الإجابات الست. إذا كلها صحيحة اضغط «كلها صحيحة»، وإذا فيه خطأ اضغط «تعديل» "
                "على السؤال واختر الصحيح ثم «احفظ».")
        with st.expander("What the answers mean · معاني الإجابات"):
            for k, h in enumerate(heads):
                st.markdown(f"**{k + 1}. {Q_PLAIN[h['id']]}** · {h['name_ar']}\n\n" + "\n".join(
                    f"- **{PLAIN[h['id']][c['id']][0]}**: {PLAIN[h['id']][c['id']][1]}" for c in h["classes"]))
        with st.expander("Full rubric · الدليل كاملاً"):
            st.markdown(RUBRIC.read_text(encoding="utf-8"))
        st.number_input("Go to # · انتقل إلى", min_value=1, max_value=N, value=i + 1, step=1, key=f"v_jump_{i}")
        c1, c2 = st.columns(2)
        c1.button("Go", key="v_go", on_click=go_jump)
        c2.button("First unverified", key="v_first", on_click=go_first)
        st.caption(f"Saving to `{VOUT}`")

    # -------------------------------------------------- review
    st.markdown("<style>.stMainBlockContainer, .block-container {padding-top: 2.2rem;}</style>",
                unsafe_allow_html=True)  # VERIFY only: keeps "✓ All correct" above the fold on a laptop screen
    if n_done == N:
        st.success(f"All {N} reviews are verified. Thank you! · تم تدقيق جميع المراجعات، شكراً")
    if saved:
        status = "✅ verified · " + (f"{saved.get('n_changed', 0)} fixed" if saved.get("n_changed") else "all correct")
    else:
        status = "⬜ not verified yet"
    st.markdown(f"#### Review {i + 1} / {N}  ·  {status}")
    stars = "★" * int(row.rating) + "☆" * (5 - int(row.rating))
    st.markdown(f'<div class="meta">التطبيق: <b>{esc(app_names.get(row.app_key, row.app_key))}</b> '
                f'(<code>{esc(row.app_key)}</code>) · {esc(row.store)} · '
                f'<span style="color:#d49b00;font-size:1.4rem">{stars}</span></div>', unsafe_allow_html=True)
    st.markdown(f'<div class="review-box xl" dir="rtl">{esc(row.text).replace(chr(10), "<br>")}</div>',
                unsafe_allow_html=True)
    if pre.get("ambiguous"):
        why = split_other(pre.get("notes", ""))[0]
        st.info("⚠ The AI found this review hard to call" + (f" ({why})" if why else "")
                + ". Read it carefully. · مراجعة صعبة، اقرأها بتمعّن")
    err = ss.get("v_err")
    if err and err[0] == uid:
        st.error(err[1])

    # -------------------------------------------------- the 6 answers
    open_now = list(ss.v_open)
    cols = st.columns(3)
    for k, head in enumerate(heads):
        h = head["id"]
        with cols[k % 3]:
            with st.container(border=True):
                t1, t2 = st.columns([2.6, 1.15], vertical_alignment="center")
                t1.markdown(f"**{k + 1}. {Q_PLAIN[h]}** · {head['name_ar']}")
                if h not in open_now:
                    t2.button("✎ change", key=f"v_chg_{h}_{uid}", type="tertiary", on_click=open_q, args=(h,),
                              help="Change this answer · تعديل الإجابة")
                if h in open_now:
                    opts = [c["id"] for c in head["classes"]]
                    sel = st.radio(f"{k + 1}. {Q_PLAIN[h]}", opts, index=opts.index(base[h]) if base[h] in opts else 0,
                                   key=f"v_{h}_{uid}", format_func=lambda x, hh=h: f"{PLAIN[hh][x][0]} · {name_ar[hh][x]}",
                                   captions=[PLAIN[h][o][1] for o in opts], label_visibility="collapsed")
                    if h == "competitor" and sel != "none":
                        pk = base_key if base_key in comp_opts else ""
                        ck = st.selectbox("Which competitor? · المنافس", comp_opts, index=comp_opts.index(pk),
                                          format_func=comp_fmt, key=f"v_ck_{uid}")
                        if ck == "other":
                            st.text_input("Name of the other app · اسم التطبيق", value=base_other, key=f"v_on_{uid}")
                    s1, s2 = st.columns(2)
                    s1.button("💾 Save · احفظ", key=f"v_save_{h}_{uid}", type="primary", on_click=save_review,
                              args=("changes",))
                    s2.button("Cancel · إلغاء", key=f"v_cancel_{h}_{uid}", on_click=close_q, args=(h,))
                else:
                    cls = base[h]
                    short = PLAIN[h].get(cls, (cls, ""))[0]
                    target = (f" → <b>{esc(comp_target(base_key, base_other))}</b>"
                              if h == "competitor" and cls != "none" else "")
                    st.markdown(f'<div class="ans"><b>{esc(short)}</b>{target} · '
                                f'<span class="ar">{esc(name_ar[h].get(cls, cls))}</span></div>',
                                unsafe_allow_html=True)
                    st.caption(PLAIN[h].get(cls, ("", ""))[1])
                    if saved and saved.get("was_changed", {}).get(h):
                        st.caption(f"✎ changed by you (AI said: {PLAIN[h].get(pre_base[h], (pre_base[h],))[0]})")

    u1, u2 = st.columns([1, 3], vertical_alignment="center")
    u1.checkbox("Unsure · غير متأكد", value=bool(saved.get("ambiguous")) if saved else False, key=f"v_unsure_{uid}",
                help="Tick when a careful reader could reasonably answer a question differently.")
    u2.text_input("Note (optional) · ملاحظة", value=my_note, key=f"v_note_{uid}", label_visibility="collapsed",
                  placeholder="Note (optional) · ملاحظة اختيارية")
    b1, b2, b3 = st.columns([1, 1, 3.2], vertical_alignment="center")
    b1.button("⬅ Back · السابق", key="v_back", on_click=go, args=(i - 1,), shortcut="Alt+B", disabled=i == 0,
              width="stretch")
    b2.button("Skip · تخطَّ ➡", key="v_skip", on_click=go, args=(i + 1,), shortcut="Alt+S", disabled=i == N - 1,
              width="stretch")
    if open_now:  # an answer is being changed: the big button saves the review with the change(s)
        b3.button("💾 Save changes · احفظ التعديل", key="v_allok", type="primary", width="stretch",
                  on_click=save_review, args=("changes",), shortcut="Ctrl+Enter")
        st.caption("Pick the right answer above, then 💾 Save (or Ctrl+Enter); the next review opens. "
                   "Cancel closes a question without changing it.")
    else:
        b3.button("✓ All correct · كلها صحيحة", key="v_allok", type="primary", width="stretch", on_click=save_review,
                  args=("allok",), shortcut="Ctrl+Enter")


if MODE == "verify":
    verify_page()
    st.stop()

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
