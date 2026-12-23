"""Shared Arabic normalisation + heuristic patterns for FinPulse review labeling (A5a).

normalize(text)      -> matching form: tashkeel/tatweel stripped, alef/ya/ta-marbuta unified,
                        Latin lower-cased, runs of >=3 identical chars collapsed to 1.
dedup_key(text)      -> normalize + punctuation/emoji removed + consecutive repeated words collapsed.
HEURISTICS           -> name -> compiled regex over normalize(text) (cheap rare-class signals).
load_alias_patterns  -> per app_key a compiled regex of its auto-matchable aliases (match_policy), for competitor hits.
"""
import re
from pathlib import Path

import pandas as pd

TASHKEEL = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
TATWEEL = "\u0640"
ALEF = re.compile(r"[\u0622\u0623\u0625\u0671]")  # آ أ إ ٱ -> ا
RUNS = re.compile(r"(.)\1{2,}")
NON_WORD = re.compile(r"[^\w\s]|_", re.UNICODE)
WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    t = str(text or "")
    t = TASHKEEL.sub("", t).replace(TATWEEL, "")
    t = ALEF.sub("\u0627", t).replace("\u0649", "\u064A").replace("\u0629", "\u0647")  # ى->ي, ة->ه
    t = t.lower()
    t = RUNS.sub(r"\1", t)
    return WS.sub(" ", t).strip()


def dedup_key(text: str) -> str:
    t = NON_WORD.sub(" ", normalize(text))
    words = t.split()
    out = []
    for w in words:
        if not out or out[-1] != w:
            out.append(w)
    return " ".join(out)


# word-ish boundary for Arabic: allow common proclitics (و ب ل ف ك) before the term
def _w(term):
    return rf"(?<![\w])(?:[وبلفك]{{0,2}}){term}"


def _rx(*terms):
    return re.compile("|".join(terms))


# All patterns are written in NORMALISED form (ة->ه, ى->ي, أإآ->ا).
HEURISTICS = {
    "sharia": _rx(r"ربا(?![\w])", r"ربوي", r"شرعي", r"الشرعيه", r"حلال", r"حرام", r"مرابح", r"تورق",
                  r"اسلامي", r"فوائد ربويه", r"فتوي", r"الهيئه الشرعيه"),
    "escalation": _rx(r"البنك المركزي", r"(?<![\w])ساما(?![\w])", r"(?<![a-z])sama(?![a-z])", r"مؤسسه النقد",
                      r"شكوي", r"شكاوي", r"اشتكيت", r"بشتكي", r"بلاغ", r"تذكره", r"رقم الطلب", r"رقم البلاغ",
                      r"رفعت (?:طلب|شكوي|بلاغ)", r"(?:اتصلت|تواصلت|كلمت)[^.\n]{0,40}(?:مرات|مره|اكثر من)",
                      r"حمايه المستهلك", r"وزاره التجاره"),
    "churn_quit": _rx(r"حذفت", r"(?<![\w])[وبف]?احذف", r"بحذف", r"حذف التطبيق", r"بسكر", r"سكرت حساب",
                      r"(?:اقفل|قفلت|اغلقت|اغلق|بقفل|بغلق|سكرت) حساب", r"اغلاق (?:ال)?حساب", r"انهيت تعامل",
                      r"نقلت (?:فلوسي|حسابي|راتبي)", r"(?:سحبت|طلعت) فلوسي", r"(?:بنقل|انقل) (?:فلوسي|حسابي|راتبي)",
                      r"وداعا", r"باي باي", r"اخر مره اتعامل"),
    "competitor_generic": _rx(r"بنك (?:ثاني|اخر|غيره)", r"تطبيق (?:ثاني|اخر)", r"البنوك (?:الثانيه|الاخري)",
                              r"باقي البنوك", r"بقيه البنوك", r"افضل منكم", r"احسن منكم", r"غيرت (?:البنك|على)"),
    "unmet_need": _rx(r"تقسيط", r"اقساط", r"تمويل فوري", r"سلفه", r"تحويل دولي", r"تحويل خارجي", r"حواله دوليه",
                      r"حوالات دوليه", r"تحويل (?:للخارج|خارج)", r"سعر الصرف", r"كاش ?باك", r"cash ?back",
                      r"استرداد نقدي", r"(?<![\w])نقاط", r"مكافا", r"سقف", r"حد التحويل", r"الحد اليومي",
                      r"سداد تلقائي", r"دفع تلقائي", r"تحويل تلقائي", r"نقاط البيع", r"اتمني", r"نتمني",
                      r"ياليت", r"(?<![\w])ليت", r"يا ريت", r"ياريت", r"اقترح", r"نبي خاصيه", r"اضافه خاصيه",
                      r"apple ?pay", r"ابل باي"),
    "fees": _rx(r"رسوم", r"(?<![\w])رسم(?![\w])", r"عموله", r"عمولات", r"خصم", r"انخصم", r"ينخصم", r"خصمو",
                r"استقطاع", r"اقتطاع", r"مخصوم", r"ضريبه", r"استرجاع (?:ال)?مبلغ", r"استرداد", r"مبلغ مسحوب",
                r"سحبوا? مني", r"غرامه", r"غرامات", r"تكلفه"),
    "otp_nafath": _rx(r"رمز", r"التحقق", r"تحقق", r"نفاذ", r"(?<![a-z])otp(?![a-z])", r"كود", r"ابشر",
                      r"توثيق", r"موثق", r"بصمه", r"كلمه (?:المرور|السر)", r"الرقم السري", r"تسجيل (?:ال)?دخول",
                      r"ما (?:يدخل|دخل|اقدر ادخل)", r"مايدخل", r"مقفل", r"انقفل", r"ايقاف (?:ال)?حساب",
                      r"تحديث (?:البيانات|الهويه)"),
}
# order = rarest first (selection priority); "competitor" is alias-based and handled separately
HEUR_ORDER = ["sharia", "escalation", "churn_quit", "competitor", "unmet_need", "fees", "otp_nafath"]


def _clean_pattern_piece(p):
    p = p.split("(")[0]
    return p.strip()


def alias_regex(terms):
    """Word-bounded alternation over normalised terms: up to two proclitics (و ب ل ف ك) on the left; on the right
    no word character at all (FIX-C: was (?![a-z]), which let «الانمي» match inside «الانميشن», «بارق» in «بارقام»)."""
    alts = sorted(terms, key=len, reverse=True)
    # the last letter may be stretched («تماراا», «تابيي»; normalize() already collapses runs of 3+)
    pieces = [re.escape(t) + (re.escape(t[-1]) + "*" if t[-1].isalpha() else "") for t in alts]
    return re.compile(r"(?<![\w])(?:[وبلفك]{0,2})(?:" + "|".join(pieces) + r")(?![\w])")


def load_alias_patterns(alias_csv: Path):
    """Return ({app_key: compiled regex}, {app_key: set of normalised terms}).

    match_policy (aliases.csv, FIX-C): 'safe' -> the alias itself; 'needs_context' -> only its safer_pattern pieces;
    'never_auto' -> nothing. A term that equals (after normalisation) any non-safe alias of any app is dropped, so
    e.g. a bare 'ساب' or 'الاول' can never come back through another row. Files without match_policy fall back to
    the old rule (ambiguous == true -> needs_context)."""
    al = pd.read_csv(alias_csv, dtype=str).fillna("")
    if "match_policy" not in al.columns:
        al["match_policy"] = ["needs_context" if a.lower() == "true" else "safe" for a in al.ambiguous]
    bad = al[al.match_policy != "safe"]
    bad_norm = {normalize(a) for a in bad.alias}
    bad_norm.add(normalize("تبي"))
    terms = {}
    for r in al.itertuples():
        if r.match_policy == "never_auto":
            continue
        if r.match_policy == "needs_context":
            pieces = [_clean_pattern_piece(x) for x in r.safer_pattern.split("|")]
        else:
            pieces = [r.alias]
        for p in pieces:
            n = normalize(p)
            if len(n) < 3 or n in bad_norm:
                continue
            terms.setdefault(r.app_key, set()).add(n)
    out = {k: alias_regex(ts) for k, ts in terms.items()}
    return out, terms


def competitor_hits(norm_text: str, own_app: str, alias_rx: dict):
    return [k for k, rx in alias_rx.items() if k != own_app and rx.search(norm_text)]
