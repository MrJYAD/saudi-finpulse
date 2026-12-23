"""Parse data/raw/laws into articles.parquet (local only; proprietary text, never upload).

FIX-C rewrite (2026-12-23). The raw files are exports of laws.boe.gov.sa pages.

Article layout in the raw text
------------------------------
    <heading>            «المادة الرابعة عشرة», «المادة (36) عنوان», «المادة 53 مكرر», «عنوان ( المادة الثالثة عشرة )», «مادة (5):»
    <original wording>
    [تعديلات المادة       amendment panel, in one of two layouts:
        A)  heading / panel / heading / notes (+ new wording) / ORIGINAL wording / next heading
        B)  heading / ORIGINAL wording / panel / heading / notes (+ new wording) [/ heading / notes ...] / next heading]

The main text is always the ORIGINAL wording (verified: AML art. 14-18 still contain the phrase the 1447
amendment deleted). The panel lists the amendments, oldest first, and quotes the new wording where the
source gives it. Current text = the latest full restatement of the article, then the later partial
amendments applied where that can be done mechanically:
    phrase replace / delete / insert       exact match (diacritic-, alef-, ya-, ta-marbuta-tolerant)
    paragraph or preamble replacement      by explicit numbering, else by line similarity (Jaccard >= 0.35)
    paragraph / text additions             appended at the end of the article
Operations that cannot be applied are counted (n_ops_unapplied) and the article gets text_status
'amended_partial_unapplied'; nothing is guessed silently.

Output columns (articles.parquet)
--------------------------------
law_id, law_title, category, year, decree_no            catalog fields (law_id = L### = catalog index)
article_no (int), article_bis (0 = none, 1 = مكرر, 2 = مكرر 2), article_key (str, unique per law: '4', '4bis')
article_heading, article_title                         raw heading line; title after the number (if any)
article_text, n_words                                   CURRENT text ('' for repealed articles), FULL length (no truncation;
                                                        model inputs are truncated and logged in run_law_decisions.py)
is_amended, is_repealed, is_added                       amendment panel present / article repealed / article added by amendment
text_status   original | amended_full_text | amended_partial_applied | amended_partial_unapplied |
              amended_text_missing (source says "amended" but gives no wording) | amended_no_text_change | repealed
amendment_ref        '; '-joined instruments, e.g. 'RD م/223 (1447/10/27H)', 'CoM 412 (1443/07/28H)'
amendment_last_hijri latest dated instrument (YYYY/MM/DD Hijri) or ''
n_amend_ops, n_ops_applied, n_ops_unapplied
amendment_notes      the panel's note lines (raw, local only)
original_text        original wording (amended articles only; else '')
heading_kind         standard | titled | inline | madda | parenthesised (how the heading was recognised)
src_line             0-based line of the heading in the raw file
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

R = Path(__file__).resolve().parents[1]
RAW = R / "data" / "raw" / "laws"
OUT = R / "data" / "processed" / "laws"

# ----------------------------------------------------------------------------------------- normalisation
DIAC = re.compile(r"[\u064B-\u0652\u0640\u0670]")
BIDI = re.compile(r"[\u200c\u200d\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def norm(s: str) -> str:
    s = DIAC.sub("", s)
    s = re.sub("[إأآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    return s


def clean_line(s: str) -> str:
    return BIDI.sub("", s.replace("\xa0", " ")).rstrip()


def tol(word: str) -> str:
    """Regex for `word` that tolerates diacritics/tatweel and alef/ya/ta-marbuta spelling variants."""
    cls = {"ا": "[اأإآٱ]", "أ": "[اأإآٱ]", "إ": "[اأإآٱ]", "آ": "[اأإآٱ]", "ي": "[يى]", "ى": "[يى]",
           "ه": "[هة]", "ة": "[هة]"}
    out = []
    for ch in word:
        if ch.isspace():
            out.append(r"\s+")
        else:
            out.append(cls.get(ch, re.escape(ch)) + r"[\u064B-\u0652\u0640\u0670]*")
    return "".join(out)


# ----------------------------------------------------------------------------------------- ordinals
UNITS = {"اول": 1, "اولي": 1, "ثاني": 2, "ثانيه": 2, "ثالث": 3, "ثالثه": 3, "رابع": 4, "رابعه": 4, "خامس": 5, "خامسه": 5,
         "سادس": 6, "سادسه": 6, "سابع": 7, "سابعه": 7, "ثامن": 8, "ثامنه": 8, "تاسع": 9, "تاسعه": 9, "عاشر": 10, "عاشره": 10,
         "حادي": 1, "حاديه": 1, "عشر": 10, "عشره": 10, "عشرون": 20, "عشرين": 20, "ثلاثون": 30, "ثلاثين": 30,
         "ثالثون": 30, "ثالثين": 30,  # frequent misspelling of ثلاثون in the source
         "اربعون": 40, "اربعين": 40, "خمسون": 50, "خمسين": 50, "ستون": 60, "ستين": 60, "سبعون": 70, "سبعين": 70,
         "ثمانون": 80, "ثمانين": 80, "تسعون": 90, "تسعين": 90, "مايه": 100, "ماه": 100, "مئه": 100, "مائه": 100,
         "مائتان": 200, "مائتين": 200, "مئتان": 200, "مئتين": 200, "ثلاثمائه": 300, "اربعمائه": 400, "خمسمائه": 500,
         "ستمائه": 600, "سبعمائه": 700, "ثمانمائه": 800, "تسعمائه": 900, "بعد": 0}
AR_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def ordinal_value(tok: str):
    """Arabic ordinal words or digits -> int, else None."""
    t = norm(tok).translate(AR_DIG).strip(" ()[]:-–،.")
    if re.fullmatch(r"\d{1,4}", t):
        return int(t)
    words = [w for w in re.split(r"\s+", t) if w]
    if not words:
        return None
    total, ok = 0, False
    for w in words:
        for part in re.split(r"(?<=\S)و(?=ال)|^و", w):
            p = part.strip()
            if p.startswith("ال"):
                p = p[2:]
            if p.startswith("و") and p[1:] in UNITS:
                p = p[1:]
            if not p:
                continue
            if p in UNITS:
                total += UNITS[p]
                ok = True
            else:
                return None
    return total if ok and total > 0 else None


# ----------------------------------------------------------------------------------------- headings
@dataclass
class Head:
    num: int
    bis: int
    title: str
    kind: str      # standard | titled | inline | madda | parenthesised
    strong: bool   # strong forms are accepted anywhere; weak forms need sequence support


BIS_RX = re.compile(r"^\s*[\(\[]?\s*[-–]?\s*مكرر(?:ا|اً|ًا)?\s*(?:[\(\[]?\s*(\d+)\s*[\)\]]?)?\s*[\)\]]?")
SEP_RX = re.compile(r"^\s*[:：\-–.]+\s*")
BAD_TITLE_START = {"من", "في", "على", "علي", "إلى", "الى", "عن", "أو", "او", "و", "التي", "الذي", "هذا", "هذه", "المشار",
                   "المذكوره", "المذكورة", "السابقه", "السابقة", "بعد", "قبل", "مع", "وفقا", "وفقاً", "رقم", "لا", "ما"}
HEAD_START = re.compile(r"^\(?\s*(ال)?مادة\s*(?:رقم\s*)?(.*)$")
INLINE_RX = re.compile(r"^(?P<title>[^()\[\]]{2,90}?)\s*[\(\[]\s*المادة\s+(?P<ord>[^)\]]{1,45}?)\s*[\)\]]\s*$")


def _split_ordinal(rest: str):
    """rest = text after 'المادة'. Returns (num, tail) or None."""
    r = rest.strip()
    if not r:
        return None
    if r[0] in "([":
        close = r.find(")" if r[0] == "(" else "]")
        if close == -1:
            return None
        inner, tail = r[1:close], r[close + 1:]
        # «( 53 مكرر)» -> number + bis inside the parentheses
        mb = re.match(r"^\s*(.+?)\s*[-–]?\s*(مكرر(?:ا|اً|ًا)?\s*\d*)\s*$", inner)
        if mb and ordinal_value(mb.group(1)) is not None:
            return ordinal_value(mb.group(1)), mb.group(2) + " " + tail
        v = ordinal_value(inner)
        return (v, tail) if v is not None else None
    toks = r.split()
    for k in range(min(7, len(toks)), 0, -1):
        cand = " ".join(toks[:k])
        cand_clean = re.sub(r"[:：\-–.]+$", "", cand)
        v = ordinal_value(cand_clean)
        if v is not None:
            # keep any punctuation glued to the last ordinal token in the tail
            glued = cand[len(cand_clean):]
            return v, glued + " " + " ".join(toks[k:])
    return None


def parse_heading(line: str):
    s = clean_line(line).strip()
    if not s or s[0] in '"“”«»':
        return None
    s = s.lstrip("•*").strip()
    s = re.sub(r"([:：])(?=[^\s:：])", r"\1 ", s)        # «المادة السادسة:عنوان:»
    words = s.split()
    if len(words) > 16:
        return None
    m = HEAD_START.match(s)
    if m:
        has_al = bool(m.group(1))
        sp = _split_ordinal(m.group(2))
        if sp is None:
            return None
        num, tail = sp
        if not has_al and not re.match(r"^\s*[\(\[]?\s*[\d٠-٩]", m.group(2)):
            return None  # «مادة» without «ال» only with a digit number (avoid «مادة» = substance)
        bis = 0
        mb = BIS_RX.match(tail)
        if mb and "مكرر" in mb.group(0):
            bis = int(mb.group(1)) if mb.group(1) else 1
            tail = tail[mb.end():]
        tail = tail.strip()
        parenthesised = s.startswith("(")
        if parenthesised:
            tail = tail.rstrip(") ").strip()
        kind = "madda" if not has_al else ("parenthesised" if parenthesised else "standard")
        if not tail:
            return Head(num, bis, "", kind, True)
        ms = SEP_RX.match(tail)
        if ms:  # «المادة الرابعة: عنوان» / «المادة الثالثة.» / «المادة (5) :»
            title = tail[ms.end():].strip().rstrip(":：").strip()
            if len(title.split()) > 12:
                return None
            return Head(num, bis, title, kind, True)
        # title without separator: «المادة الأولى تعريفات», «المادة الخامسة (عنوان) :»
        title = tail.rstrip(":： ").strip()
        tw = title.split()
        if not tw or len(tw) > 9 or norm(tw[0].strip("(")) in {norm(x) for x in BAD_TITLE_START}:
            return None
        if re.search(r"[.،؛]$", title) and not title.endswith(")"):
            return None
        return Head(num, bis, title.strip("() ").strip(), "titled" if kind == "standard" else kind, False)
    mi = INLINE_RX.match(s)
    if mi and len(words) <= 14:
        sp = _split_ordinal(mi.group("ord"))
        if sp is None:
            return None
        num, tail = sp
        bis = 0
        mb = BIS_RX.match(tail)
        if mb and "مكرر" in mb.group(0):
            bis = int(mb.group(1)) if mb.group(1) else 1
            tail = tail[mb.end():]
        if tail.strip(" :-–"):
            return None
        title = re.sub(r"^\s*(?:أولا|ثانيا|ثالثا|رابعا|خامسا)[ًا]?\s*[-–:]\s*", "", mi.group("title").strip())
        return Head(num, bis, title.strip(), "inline", False)
    return None


CHAPTER_RX = re.compile(r"^\s*(?:ال)?(?:باب|فصل|فرع|قسم|جزء)\s+(.*)$")


def is_chapter_line(line: str) -> bool:
    """«الفصل الرابع: ...», «الباب الأول», «الفرع (2)» (but not «الفصل في المنازعات ...»)."""
    s = clean_line(line).strip()
    m = CHAPTER_RX.match(s)
    if not m or len(s.split()) > 24:
        return False
    rest = m.group(1).strip()
    if not rest:
        return False
    toks = re.split(r"[\s:：\-–]+", rest)
    for k in range(min(5, len(toks)), 0, -1):
        if ordinal_value(" ".join(toks[:k])) is not None:
            return True
    return bool(re.match(r"^[\(\[]\s*[\d٠-٩]+\s*[\)\]]", rest))


def is_section_title(last: str, prev: str) -> bool:
    """A short unpunctuated line after a sentence-final line, at the end of an article, is the title of the next
    (sub)section in the export: a 1-5 word heading such as «عنوان القسم» or «(الفصل الثاني) عنوان»."""
    t = clean_line(last).strip()
    w = t.split()
    if not w or len(w) > 5 or re.match(r"^\s*[-–•*]", t) or re.match(r"^\s*\(?\s*(?:[\d٠-٩]{1,2}|[اأإآب-ي]{1,2})\s*[-–).ـ]", t):
        return False
    if re.search(r"[.:،؛)\]»\"”]$", t) or re.search(r"[0-9٠-٩]", t) or re.search(r"(?:عضوا|عضواً|رئيسا|رئيساً)$", t):
        return False
    return bool(re.search(r"[.؛]$", clean_line(prev).strip()))


MARKER_RX = re.compile(r"^\s*تعديلات\s+المادة\s*$")
NOISE_RX = re.compile(r"^\s*(?:مرفق المادة|•)\s*$")

# ----------------------------------------------------------------------------------------- amendment notes
VERB = (r"(?:تم|صدر|عدلت|عدل|اضيفت|اضيف|الغيت|الغي|الغاء|حذفت|حذف|احلال|استبدال|تعديل|تصحيح|اضافه|زيد|يعدل|تعدل|"
        r"وتعديل|واضافه|وحذف|واحلال|الموافقه|استثناء من هذه)")
LEAD_RX = re.compile(r"^(?:[-*•–]\s*)?(?:\(\s*)?" + VERB + r"(?:\s|$|،|:)")
BULLET_LEAD_RX = re.compile(r"^[-*•–]\s*(?:و|ب)?(?:تم|صدر|عدلت|عدل|اضيفت|اضيف|الغيت|الغي|الغاء|حذفت|حذف|احلال|استبدال|"
                            r"تعديل|تصحيح|اضافه)(?:\s|$|،|:)")
CONT_RX = re.compile(r"^(?:[-*•–]\s*)?(?:وذلك\s|وذلك$|لتكون\s|لتصبح\s|ليكون\s|ليصبح\s|بحيث\s+(?:يكون|تكون|يصبح|تصبح)|"
                     r"كما\s+(?:يلي|يلى|ياتي|يأتي)|علي\s+النحو|على\s+النحو|محل\s+(?:ال)?(?:كلمه|عباره|كلمتي|عبارتي|كلمات|عبارات|رقم)|"
                     r'محل\s*["“«(]|' r"المرسوم\s+الملكي|مرسوم\s+ملكي|قرار\s+مجلس\s+الوزراء|الامر\s+الملكي|امر\s+ملكي|بموجب\s|"
                     r"وبهذا\s+يصبح|ونصت\s|ونص\s+علي|ونص\s+على|والتي\s+نصت|والمتضمن|المتضمن\s|الوارده\s+في|بالنص\s|"
                     r"باحلال|باضافه|بحذف|بتعديل|و(?:عدلت|عدل|اضيفت|اضيف|الغيت|الغي|حذفت)\s|"
                     r"(?:الي|إلى)\s+(?:صدر|نهايه|عجز|اخر|الفقره|البند|الماده|هذه))")
REF_RX = re.compile(r"رقم\s*[:(]?[^\n]{0,40}?(?:وتاريخ|بتاريخ|وتأريخ|تاريخ)\s*:?\s*[\d٠-٩]{1,4}\s*/\s*[\d٠-٩]{1,2}\s*/\s*[\d٠-٩]{1,4}")
W_HEAD_RX = re.compile(r"^\(?\s*المادة\s")      # quoted wording that opens with an article heading
# «وبهذا يصبح نص المادة كما يلي:» after a partial amendment introduces the consolidated wording (a new operation)
RESULT_RX = re.compile(r"^(?:و?بهذا|وبذلك|و)\s*(?:يصبح|تصبح)\s+نص\s+(?:الماده|المادة)")
SUBOP_RX = re.compile(r"^(?:[اأإآب-ي]{1,2}|[\d٠-٩]{1,2})\s*[-–)]\s*(?:ب|و)?(?:تعديل|اضافه|حذف|احلال|الغاء|استبدال|تصحيح)\s+"
                      r"(?:ال)?(?:فقره|فقرات|فقرتين|فقرتي|بند|بنود|عباره|عبارات|عبارتي|كلمه|كلمات|كلمتي|نص|تعريف|تعريفات|"
                      r"صدر|ديباجه|ماده|هذه|رقم|جمله|حرف)")
INTRO_WORDS = ["بالنص الآتي", "بالنص الاتي", "بالنص التالي", "بالنص التالى", "كالآتي", "كالآتى", "كالاتي", "كالتالي",
               "كما يلي", "كما يلى", "كما يأتي", "على النحو الآتي", "على النحو التالي", "على الآتي", "على الاتي",
               "ما يلي", "ما يلى", "ما يأتي", "بعد التعديل", "بالنصين الآتيين", "الآتيين", "التاليين", "الآتية",
               "الآتي", "التالي", "نصها", "نصه"]
INTRO_CORE = "(?:" + "|".join(tol(w) for w in INTRO_WORDS) + ")"
INTRO_RX = re.compile(INTRO_CORE + r"(?:\s*[:：]?\s*$|[^\"“«:：]{1,40}[:：]\s*$)")   # «... الآتي:» / «... الآتي إلى نهايتها:»
INTRO_Q_RX = re.compile(INTRO_CORE + r"\s*[:：]?\s*[\"“«]")
QUOTE_CH = '"“”«»'


def is_note_line(raw: str) -> bool:
    n = norm(clean_line(raw)).strip()
    if not n:
        return False
    return bool(LEAD_RX.match(n) or CONT_RX.match(n) or REF_RX.search(n) or SUBOP_RX.match(n))


def is_lead_line(raw: str) -> bool:
    n = norm(clean_line(raw)).strip()
    return bool(LEAD_RX.match(n) or BULLET_LEAD_RX.match(n) or SUBOP_RX.match(n) or re.fullmatch(r"[-*•–]", n))


def quote_parity(s: str) -> int:
    return sum(s.count(q) for q in QUOTE_CH) % 2


@dataclass
class Op:
    lead: list = field(default_factory=list)       # note text lines (phrases kept in quotes)
    quoted: list = field(default_factory=list)     # quoted new wording
    unquoted: list = field(default_factory=list)   # unquoted new wording after an introducer
    intro_open: bool = False                       # note ended with an introducer and no wording yet


REF_FULL = re.compile(
    r"(?P<kind>المرسوم\s+الملكي|مرسوم\s+ملكي|المرسوم\s+ملكي|قرار\s+مجلس\s+الوزراء|الأمر\s+الملكي|الامر\s+الملكي|أمر\s+ملكي|الأمر\s+السامي|"
    r"قرار\s+مجلس\s+الشورى|قرار)\s*(?:رقم)?\s*[:：]?\s*\(?\s*(?P<num>[^)\s،,]{1,12}(?:\s*/\s*[^)\s،,]{1,8})?)\s*\)?\s*"
    r"(?:وتاريخ|بتاريخ|وتأريخ|تاريخ)\s*[:：]?\s*(?P<date>[\d٠-٩]{1,4}\s*/\s*[\d٠-٩]{1,2}\s*/\s*[\d٠-٩]{1,4})")


def parse_refs(text: str):
    out = []
    for m in REF_FULL.finditer(text.replace("\xa0", " ")):
        k = norm(m.group("kind"))
        kind = "RD" if "مرسوم" in k else ("CoM" if "مجلس الوزراء" in k else ("RO" if "امر" in k else "Dec"))
        num = re.sub(r"\s+", "", m.group("num"))
        parts = [int(p.strip().translate(AR_DIG)) for p in m.group("date").split("/")]
        if parts[0] > 1000:
            y, mo, d = parts
        elif parts[2] > 1000:
            d, mo, y = parts
        else:
            continue
        if not (1300 <= y <= 1500 and 1 <= mo <= 12 and 1 <= d <= 30):
            continue
        out.append((kind, num, f"{y}/{mo:02d}/{d:02d}"))
    return out


# ----------------------------------------------------------------------------------------- applying operations
NUM_MARK = re.compile(r"^\s*\(?\s*([\d٠-٩]{1,2})\s*(?:مكرر)?\s*[-–).ـ]")
LET_MARK = re.compile(r"^\s*\(?\s*([اأإآب-ي]{1,2})\s*[-–)ـ]")   # «أ-», «ب)», «أـ» (tatweel as dash), «هـ -»
LETTERS = ["ا", "ب", "ج", "د", "ه", "و", "ز", "ح", "ط", "ي", "ك", "ل", "م", "ن", "س", "ع", "ف", "ص", "ق", "ر"]


def ntoks(s: str):
    s = norm(s)
    s = re.sub(r"[^\w\s]", " ", s)
    return [w for w in s.split() if not re.fullmatch(r"[\d٠-٩]+|[اأب-ي]|مكرر", w)]


def jacc(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a and b else 0.0


MARK_ONLY_RX = re.compile(r"^\(?\s*(?:[\d٠-٩]{1,2}|[اأإآب-ي]{1,2})\s*[-–).]\s*$")


def strip_wording(lines):
    """Clean new wording: drop wrapping quotes (also «"text".»), a leading «المادة ...:» heading and quote-only
    lines; «...:....» -> «...:»; a paragraph marker alone on its line («1-») is joined to the next line."""
    out, pending = [], ""
    for l in lines:
        s = clean_line(l).strip()
        s = s.strip('"“”«»').strip()
        if s.startswith("((") or s.endswith("))"):
            s = s.strip("()").strip()
        s = re.sub(r'["“”«»]+\s*[.،]?\s*$', "", s).strip()
        s = s.strip('"“”«»').strip()
        s = re.sub(r"([:：])\s*[.…]+$", r"\1", s)
        if not s or s in {".", "،", ":"}:
            continue
        if not out and not pending:
            h = re.match(r"^\(?\s*المادة\s*[\(\[]?[^:：]{1,45}[\)\]]?\s*\)?\s*[:：]\s*", s)
            if h and parse_heading(s[:h.end()].rstrip(": ：")) is not None:
                s = s[h.end():].strip().strip('"“”«»').strip()
                if not s:
                    continue
        if MARK_ONLY_RX.match(s):
            pending = s + " "
            continue
        out.append(pending + s)
        pending = ""
    if pending.strip():
        out.append(pending.strip())
    return out


def article_segments(lines):
    """Split quoted wording that restates several articles («المادة 229: ...» «المادة 230: ...») into
    {(num, bis): lines}. Returns {} when the wording has fewer than two article headings."""
    segs, cur, n_heads = {}, None, 0
    for l in lines:
        s = clean_line(l).strip().strip('"“”«»').strip()
        h = re.match(r"^\(?\s*المادة\s*[\(\[]?[^:：]{1,45}[\)\]]?\s*\)?\s*[:：]", s)
        hh = parse_heading(s[:h.end()].rstrip(": ：")) if h else None
        if hh is not None:
            cur = (hh.num, hh.bis)
            n_heads += 1
            segs.setdefault(cur, [])
            rest = s[h.end():].strip()
            if rest:
                segs[cur].append(rest)
            continue
        if cur is not None:
            segs[cur].append(l)
    return segs if n_heads >= 2 else {}


def wording_heading_num(lines):
    """Article number of a heading that opens the quoted wording («"المادة الرابعة عشرة:»), else None."""
    for l in lines:
        s = clean_line(l).strip().strip('"“”«»').strip()
        if not s:
            continue
        h = re.match(r"^\(?\s*المادة\s*[\(\[]?[^:：]{1,45}[\)\]]?\s*\)?\s*[:：]?", s)
        if h:
            hh = parse_heading(s[:h.end()].rstrip(": ："))
            return hh.num if hh else None
        return None
    return None


HAMZA = "ءؤئ"


def tol_phrase(p: str):
    """Tolerant regex for a quoted phrase: diacritics, alef/ya/ta/hamza variants, dash variants, optional punctuation."""
    words = [w for w in re.split(r"[\s،,؛]+", p.strip()) if w]
    parts = []
    for w in words:
        rx = []
        for ch in w:
            if ch in "-–—":
                rx.append("[-–—]")
            elif ch in HAMZA:
                rx.append("[ءؤئ]" + r"[\u064B-\u0652\u0640\u0670]*")
            else:
                rx.append(tol(ch))
        parts.append("".join(rx))
    return r"[\s،,؛]*".join(parts) if parts else None


def phrase_rx(p: str):
    p = DIAC.sub("", p)                      # the pattern itself tolerates diacritics in the text
    p = re.sub(r"\s+", " ", p.strip().strip('"“”«»').strip())
    p = p.strip(" ،,.")
    if len(norm(p)) < 2:
        return None
    t = tol_phrase(p)
    return re.compile(t) if t else None


QPH = r'(?:"\s*([^"]{1,250}?)\s*"|“\s*([^”]{1,250}?)\s*”|«\s*([^»]{1,250}?)\s*»|\(\s*([^()]{1,120}?)\s*\))'
KW = r"(?:ال)?(?:كلمه|كلمة|كلمتي|كلمتى|عباره|عبارة|عبارتي|عبارتى|كلمات|عبارات|رقم|الرقم|حرف|جمله|جملة|اسم|نص)?"


_NMAP = {"إ": "ا", "أ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه"}


def norm_map(s: str):
    """norm(s) plus, for every output character, its index in s (to cut phrases out of the raw text)."""
    out, idx = [], []
    for i, ch in enumerate(s):
        if DIAC.match(ch):
            continue
        out.append(_NMAP.get(ch, ch))
        idx.append(i)
    return "".join(out), idx


def _g(m, start, raw=None, idx=None):
    """First non-None of the 4 QPH groups starting at group index `start` (raw spelling when raw/idx given)."""
    for k in range(start, start + 4):
        if m.group(k) is not None:
            if raw is None or m.end(k) <= m.start(k):
                return m.group(k)
            return raw[idx[m.start(k)]:idx[m.end(k) - 1] + 1]
    return None


def try_phrase_op(lead: str, base: str, scope_lines=None):
    """Phrase-level operation of `lead` applied to `base` (str).
    Returns (new_base|None, kind|None). Occurrence policy: inside an explicit scope or for law-/article-wide notes
    («أينما وردت», «الواردة في هذه المادة») every occurrence is replaced; otherwise only a unique occurrence."""
    raw = lead.replace("\xa0", " ")
    nL, idx = norm_map(raw)

    def G(mm, st):
        return _g(mm, st, raw, idx)
    kw = norm(KW)
    every = bool(scope_lines) or bool(EVERY_RX.search(nL)) or bool(re.search(r"(?:الوارده|ورد|وردت)\s+(?:في|ب)\s*(?:هذه\s+)?(?:الماده)", nL)
                                                                and not re.search(r"(?:الفقره|البند)\s*\(", nL))

    def sub_unique(rx, repl):
        hits = list(rx.finditer(base))
        if not hits:
            return None
        if len(hits) > 1 and not every:
            return None
        return rx.sub(repl, base) if every else rx.sub(repl, base, count=1)

    m = re.search(r"احلال\s*" + kw + r"\s*" + QPH + r"\s*(?:،|,)?\s*(?:و\s*)?(?:محل|مكان|بدلا من)\s*" + kw + r"\s*" + QPH, nL)
    if m:
        new, old = G(m, 1), G(m, 5)
        olds = [old]
        m2 = re.compile(r"\s*(?:،|,)?\s*و\s*" + QPH).match(nL, m.end())
        if m2:
            olds.append(G(m2, 1))         # «محل كلمتي "X" و "Y"»
        nb, hit = base, False
        for o_ in olds:
            rx = phrase_rx(o_)
            if rx is None:
                continue
            hits = list(rx.finditer(nb))
            if hits and (len(hits) == 1 or every):
                nb = rx.sub(lambda _: new.strip(), nb) if every else rx.sub(lambda _: new.strip(), nb, count=1)
                hit = True
        return (nb if hit else None), "replace"
    m = re.search(r"استبدال\s*" + kw + r"\s*" + QPH + r"\s*ب\s*" + kw + r"\s*" + QPH, nL)
    if m:
        old, new = G(m, 1), G(m, 5)
        rx = phrase_rx(old)
        nb = sub_unique(rx, lambda _: new.strip()) if rx else None
        return nb, "replace"
    m = re.search(r"اضافه\s*" + kw + r"\s*" + QPH + r"\s*(بعد|قبل)\s*" + kw + r"\s*" + QPH, nL)
    if m:
        ins, where, anchor = G(m, 1).strip(), m.group(5), G(m, 6)
        rx = phrase_rx(anchor)
        if rx is None:
            return None, "insert"
        if where == "بعد":
            return sub_unique(rx, lambda mm: mm.group(0) + " " + ins), "insert"
        return sub_unique(rx, lambda mm: ins + " " + mm.group(0)), "insert"
    m = re.search(r"اضافه\s*" + kw + r"\s*" + QPH + r"\s*(?:الي|إلى)\s+(?:عجز|نهايه|اخر)\s+(?:هذه\s+)?(?:الماده|المادة)", nL)
    if m:
        ins = G(m, 1).strip()
        lines = base.rstrip().split("\n")
        lines[-1] = lines[-1].rstrip() + " " + ins
        return "\n".join(lines), "append_phrase"
    m = re.search(r"(?:حذف|حذفت|وحذف)\s*" + kw + r"\s*" + QPH, nL)
    if m and not re.search(r"(?:حذف|وحذف|حذفت)\s+(?:ال)?(?:فقره|فقرات|فقرتين|بند|البند|الماده|هذه الماده|تعريف)", nL):
        rx = phrase_rx(G(m, 1))
        nb = sub_unique(rx, lambda _: "") if rx else None
        if nb is not None:
            nb = re.sub(r"[ \t]{2,}", " ", nb)
            nb = re.sub(r"\s+([،,.؛])", r"\1", nb)
            nb = re.sub(r"([،,])\s*([،,.])", r"\2", nb)
        return nb, "delete"
    return None, None


def para_index(ref: str):
    """'(3)' -> ('num', 3); '(ب)' -> ('let', 2); else None."""
    r = ref.strip("() ").translate(AR_DIG)
    if re.fullmatch(r"\d{1,2}", r):
        return "num", int(r)
    r = norm(r)
    if r in ("هـ", "ه"):
        r = "ه"
    if r in LETTERS:
        return "let", LETTERS.index(r) + 1
    v = ordinal_value(r)
    if v:
        return "num", v
    return None


def _marker_of(line):
    m = NUM_MARK.match(line)
    if m:
        return "num", int(m.group(1).translate(AR_DIG))
    m = LET_MARK.match(line)
    if m:
        t = norm(m.group(1))
        t = "ه" if t in ("هـ", "ه") else t
        if t in LETTERS:
            return "let", LETTERS.index(t) + 1
    return None


def _ends_intro(line: str) -> bool:
    return bool(re.search(r"[:：]\s*[.…]*\s*$", line))


def _implicit_groups(lines):
    """Numbering lost in the export: one top-level paragraph per line; lettered lines attach to the line before.
    A first line ending with ':' that is followed by unlettered lines is an intro (not a paragraph).
    Returns list of (i, j) spans or None when the structure is ambiguous."""
    if not lines:
        return None
    lettered = [bool(_marker_of(l) and _marker_of(l)[0] == "let") for l in lines]
    groups, start = [], None
    for i, l in enumerate(lines):
        if lettered[i] and start is not None:
            continue
        if start is not None:
            groups.append((start, i))
        start = i
    groups.append((start, len(lines)))
    if _ends_intro(lines[0]) and len(lines) > 1 and not lettered[1]:
        groups = groups[1:]                     # intro line
    for (i, j) in groups:
        if _ends_intro(lines[i]) and (j - i) == 1 and i != 0:
            return None                         # a nested list whose items are not lettered: ambiguous
    return groups


def locate_para(base_lines, ref):
    """Span (i, j) of paragraph `ref`: explicit numbering, else implicit (one paragraph per line, see above)."""
    pi = para_index(ref) if ref else None
    if not pi:
        return None, None
    kind, k = pi
    marks = [(_marker_of(l), i) for i, l in enumerate(base_lines)]
    hits = [i for mk, i in marks if mk == (kind, k)]
    if len(hits) == 1:
        i = hits[0]
        j = i + 1
        while j < len(base_lines) and not (marks[j][0] and marks[j][0][0] == kind):
            j += 1
        if kind == "let":      # a lettered item ends at the next unlettered top-level line too
            j2 = i + 1
            while j2 < j and not (base_lines[j2 - 1].rstrip().endswith((":", "："))) and _marker_of(base_lines[j2]) is None \
                    and len(base_lines[j2].split()) > 3:
                break
        return (i, j), "explicit"
    if any(mk and mk[0] == kind for mk, _ in marks):
        return None, None          # numbered article but this number is absent / ambiguous
    if kind == "let":
        return None, None          # letters never implicit
    groups = _implicit_groups(base_lines)
    if groups and 1 <= k <= len(groups):
        return groups[k - 1], "implicit"
    return None, None


def best_window(base_lines, new_lines, starts=None):
    target = ntoks(" ".join(new_lines))
    best = (0.0, None, None)
    max_w = min(len(base_lines), len(new_lines) + 3)
    for s in (starts if starts is not None else range(len(base_lines))):
        for w in range(1, max_w + 1):
            if s + w > len(base_lines):
                break
            sim = jacc(ntoks(" ".join(base_lines[s:s + w])), target)
            if sim > best[0] + 1e-9:
                best = (sim, s, w)
    return best


def replace_paragraph(base_lines, new_lines, ref=None, preamble=False, para_opening=False):
    """Replace one paragraph (or the article preamble / a paragraph's opening) with new_lines."""
    if not new_lines:
        return None, None
    if preamble:
        sim, s, w = best_window(base_lines, new_lines, starts=[0])
        if s is not None and sim >= 0.25:
            return base_lines[:s] + new_lines + base_lines[s + w:], "preamble"
        return None, None
    if ref:
        span, how = locate_para(base_lines, ref)
        if span:
            i, j = span
            if how == "explicit" and _marker_of(new_lines[0]) is None:
                mk = NUM_MARK.match(base_lines[i]) or LET_MARK.match(base_lines[i])
                if mk:   # keep the paragraph's marker when the new wording omits it
                    new_lines = [base_lines[i][:mk.end()].strip() + " " + new_lines[0]] + list(new_lines[1:])
            if para_opening:
                if jacc(ntoks(base_lines[i]), ntoks(" ".join(new_lines))) >= 0.3:
                    return base_lines[:i] + new_lines + base_lines[i + 1:], "paragraph_opening"
                return None, None
            if how == "explicit" or jacc(ntoks(" ".join(base_lines[i:j])), ntoks(" ".join(new_lines))) >= 0.15 \
                    or len(ntoks(" ".join(new_lines))) < 6:
                return base_lines[:i] + new_lines + base_lines[j:], "paragraph_" + how
    sim, s, w = best_window(base_lines, new_lines)
    if s is not None and sim >= 0.35:
        return base_lines[:s] + new_lines + base_lines[s + w:], "paragraph_similar"
    return None, None


def split_chunks(lines):
    """Split wording into numbered chunks («7- مصطلح:» ... «8- مصطلح:» ...)."""
    chunks, cur = [], []
    for l in lines:
        if NUM_MARK.match(l) and cur:
            chunks.append(cur)
            cur = []
        cur.append(l)
    if cur:
        chunks.append(cur)
    return chunks


def replace_definitions(base_lines, chunks):
    """Each chunk starts with «n- term:»; replace the base definition of that term."""
    out = list(base_lines)
    for ch in chunks:
        head = re.sub(r"^\s*\(?\s*[\d٠-٩]{1,2}\s*[-–).]\s*", "", ch[0])
        term = head.split(":")[0].split("：")[0].strip()
        if not term or len(term.split()) > 6:
            return None
        nt = norm(term)
        idx = None
        for i, l in enumerate(out):
            nl = norm(re.sub(r"^\s*\(?\s*[\d٠-٩]{1,2}\s*[-–).]\s*", "", l)).strip()
            if nl == nt or nl.startswith(nt + ":") or nl.startswith(nt + " :") or nl.rstrip(": ") == nt:
                idx = i
                break
        if idx is None:
            return None
        j = idx + 1
        inline = ":" in out[idx] and len(out[idx].split(":", 1)[1].strip()) > 3
        if not inline:
            # definition text = following lines up to the next term line (short line ending with ':')
            while j < len(out) and not (out[j].rstrip().endswith((":", "：")) and len(out[j].split()) <= 6):
                j += 1
                if j - idx >= 2 and not out[j - 1].lstrip().startswith(":"):
                    break
        new = [re.sub(r"^\s*\(?\s*[\d٠-٩]{1,2}\s*[-–).]\s*", "", ch[0])] + ch[1:]
        out = out[:idx] + new + out[j:]
    return out


ADD_PARA_RX = re.compile(r"(?:اضافه|اضيفت|اضيف|واضافه|باضافه|تم اضافه)\s+(?:ال)?(?:فقره|فقرات|فقرتين|بند|بنود|فقرة|نص|النص|"
                         r"عباره|جمله|حكم)|(?:اضافه|اضيفت|اضيف)\s+.{0,80}?(?:الي|إلى)\s+(?:نهايه|عجز|اخر)")
GLOBAL_RX = re.compile(r"اينما\s+ورد(?:ت|تا|ا)?\s+(?:في|فى)\s+(?:هذا\s+)?(?:النظام|التنظيم|نظام)")   # law-wide
EVERY_RX = re.compile(r"اينما\s+ورد(?:ت|تا|ا)?")
EXCEPT_RX = re.compile(r"(?:عدا|باستثناء|ما عدا)\s+(?:الماده|المواد)\s*((?:\s*(?:و|،|,)?\s*\([^)]{1,40}\))+)")
_REF = r"(?:\(\s*([\d٠-٩]{1,2}|[اأإآب-ي]{1,2})\s*\)|([\d٠-٩]{1,2})(?![\d٠-٩/]))"
PARA_REF_RX = re.compile(r"(?:الفقره|البند)(?:\s+الفرعيه)?\s*(?:رقم\s*)?" + _REF)
# «الفقرة الفرعية (3) من الفقرة (أ)» and «الفقرة (أ / 3)»: child inside parent
NEST_RX = re.compile(r"(?:الفقره|البند)\s+الفرعيه\s*(?:رقم\s*)?" + _REF + r"\s*(?:من|في)\s+(?:الفقره|البند)\s*(?:رقم\s*)?" + _REF)
NEST2_RX = re.compile(r"(?:الفقره|البند)\s*\(\s*([اأإآب-ي]{1,2}|[\d٠-٩]{1,2})\s*/\s*([\d٠-٩]{1,2}|[اأإآب-ي]{1,2})\s*\)")


def _ref_of(m, a=1, b=2):
    return m.group(a) if m.group(a) is not None else m.group(b)


def locate_ref(base_lines, nL):
    """(span, how, ref) of the paragraph a note refers to; nested «sub-paragraph X of paragraph Y» references are
    located inside Y (explicit numbering only). span is None when it cannot be located safely."""
    mn = NEST_RX.search(nL)
    child = parent = None
    if mn:
        child, parent = _ref_of(mn, 1, 2), _ref_of(mn, 3, 4)
    else:
        m2 = NEST2_RX.search(nL)
        if m2:
            parent, child = m2.group(1), m2.group(2)
    if child and parent:
        psp, _ = locate_para(base_lines, parent)
        if not psp:
            return None, None, child
        inner = base_lines[psp[0] + 1:psp[1]]
        csp, how = locate_para(inner, child)
        if csp and how == "explicit":
            return (psp[0] + 1 + csp[0], psp[0] + 1 + csp[1]), "nested", child
        return None, None, child
    mref = PARA_REF_RX.search(nL)
    if not mref:
        return None, None, None
    ref = _ref_of(mref)
    span, how = locate_para(base_lines, ref)
    return span, how, ref


def classify_and_apply(op: Op, base_lines: list, num: int, has_next: bool = False, bis: int = 0):
    """Apply one amendment operation. Returns (new_base_lines|None, outcome, kind).
    outcome: 'full' (whole-article wording), 'applied', 'unapplied', 'noop', 'repeal', 'missing'."""
    lead_raw = " ".join(clean_line(x).strip() for x in op.lead).strip()
    nL = norm(lead_raw)
    raw_w = op.quoted + op.unquoted
    segs = article_segments(raw_w)
    if segs:   # one note restating several articles: keep this article's part only
        if (num, bis) not in segs:
            if re.search(r"(?:اعاده\s+صياغ|دمج)", nL) and re.search(r"(?:في|الي)\s+(?:مادتين|ماده\s+واحده|مواد)", nL):
                return None, "repeal", "superseded_merge"   # «... re-drafted into two articles»: absorbed
            return None, "unapplied", "multi_article_wording_missing"
        w = strip_wording(segs[(num, bis)])
        return (w, "full", "full_text_multi") if w else (None, "unapplied", "multi_article_wording_missing")
    wording = strip_wording(raw_w)
    art = r"(?:هذه\s+)?(?:الماده|المادة)"
    has_para = re.search(r"(?:الفقره|الفقرات|فقره|فقرات|فقرتين|فقرتي|البند|البنود|بند|الفقره الفرعيه|"
                         r"(?:صدر|ديباجه)\s+(?:ال)?(?:فقره|ماده|هذه)|التعريف|تعريف|التعريفات|عجز|العنوان|نهايتها|نهايه)", nL)
    if re.search(r"(?:الغيت|الغي|الغاء|حذف|حذفت)\s+(?:هذا\s+)?(?:ال)?(?:باب|فصل|فرع|قسم)\b", nL):
        return None, "repeal", "repeal_chapter"
    if re.search(r"(?:الغيت|الغي|الغاء|حذفت|حذف)\s+" + art + r"(?!\s*\()", nL) and \
            not re.search(r"(?:الغيت|الغاء|حذف)\s+(?:ال)?(?:فقره|بند)", nL):
        if wording and re.search(r"(?:اضيفت|اضافه|واضافه|واضيف)\s+(?:ماده|الماده|هذه)", nL):
            return wording, "full", "full_text_readded"
        return None, "repeal", "repeal_article"
    ma = re.search(r"اضافه\s+(?:ال)?ماده\s*\(\s*([\d٠-٩]+)\s*\)", nL)
    if ma and int(ma.group(1).translate(AR_DIG)) != num:
        return None, "noop", "adds_other_article"
    if re.search(r"اضافه\s+ماده\s+(?:الي|إلى|جديده)", nL) and re.search(r"مكرر", nL):
        return None, "noop", "adds_other_article"
    if re.search(r"^(?:[-*•–]\s*)?(?:صدر\s+بشان\s+هذه\s+الماده|الموافقه\s+علي\s+اعمال|استثناء\s+من\s+هذه\s+الماده)", nL) and not wording:
        return None, "noop", "decision_note"
    if re.search(r"تفسير", nL) and not wording:
        return None, "noop", "interpretation"
    if re.search(r"العنوان|عنوان الماده|العنوان الفرعي", nL) and not re.search(r"(?:الفقره|فقره|البند)", nL):
        return None, "noop", "title_only"
    full_kw = re.search(r"(?:يصبح|ليصبح|ليكون|يكون)\s+نص\s+(?:الماده|المادة)", nL)
    art_amend = re.search(r"(?:عدلت|عدل|تعديل|تم تعديل|يعدل|تعدل|صحح|تصحيح)\s+" + art, nL)
    added_this = re.search(r"(?:اضيفت|تم اضافه|اضافه)\s+هذه\s+(?:الماده|المادة)", nL)
    whn = wording_heading_num(raw_w)
    if wording and (whn == num or full_kw or added_this or
                    (art_amend and not has_para and not SUBOP_RX.match(norm(wording[0])))):
        return wording, "full", "full_text"
    if not wording and INTRO_RX.search(lead_raw) and has_next:
        return None, "noop", "header"          # «... على النحو الآتي:» followed by its sub-items
    span, span_how, ref = locate_ref(base_lines, nL)
    nested = bool(NEST_RX.search(nL) or NEST2_RX.search(nL))
    para_opening = bool(re.search(r"(?:صدر|ديباجه)\s+(?:ال)?فقره", nL))
    preamble = bool(re.search(r"(?:صدر|ديباجه)\s+(?:هذه\s+)?(?:الماده|المادة)", nL)) and not para_opening
    is_def = bool(re.search(r"(?:تعديل|عدل|عدلت|بتعديل)\s+(?:ال)?(?:تعريف|تعريفات|التعريفات)", nL))
    is_add = bool(ADD_PARA_RX.search(nL)) and not re.search(r"(?:تعديل|عدلت)\s+(?:ال)?(?:فقره|صدر|ديباجه)", nL)
    # 1) wording for a referenced paragraph: replace that paragraph (scoped; better than a phrase op)
    if wording and ref and not is_add and not is_def:
        if nested:
            if span and not para_opening:
                return base_lines[:span[0]] + wording + base_lines[span[1]:], "applied", "paragraph_nested"
            res, how = replace_paragraph(base_lines, wording, None)       # similarity only
        else:
            res, how = replace_paragraph(base_lines, wording, ref, para_opening=para_opening)
        if res is not None:
            return res, "applied", how
    # 2) phrase operation, scoped to the referenced paragraph when it can be located
    if span:
        seg = "\n".join(base_lines[span[0]:span[1]])
        nb, pk = try_phrase_op(lead_raw, seg, scope_lines=span)
        if nb is not None:
            return base_lines[:span[0]] + nb.split("\n") + base_lines[span[1]:], "applied", "phrase_" + pk
    else:
        nb, pk = try_phrase_op(lead_raw, "\n".join(base_lines))
        if nb is not None:
            return nb.split("\n"), "applied", "phrase_" + pk
    if pk is not None and GLOBAL_RX.search(nL) and not wording:
        return None, "noop", "global_phrase"   # law-wide substitution, applied to every article by the caller
    if wording:
        chunks = split_chunks(wording)
        if is_def:
            res = replace_definitions(base_lines, chunks)
            if res is not None:
                return res, "applied", "definition_replace"
        if len(chunks) > 1 and not preamble:
            out, ok = list(base_lines), True
            for ch in chunks:
                mk = _marker_of(ch[0])
                cref = str(mk[1]) if mk and mk[0] == "num" else None
                res, how = replace_paragraph(out, ch, cref) if cref else (None, None)
                if res is not None and how in ("paragraph_explicit", "paragraph_similar"):
                    out = res
                elif is_add or re.search(r"(?:اضافه|اضيفت|واضافه)", nL):
                    out = out + ch
                elif res is not None:
                    out = res
                else:
                    ok = False
                    break
            if ok:
                return out, "applied", "paragraphs_chunked"
        if is_add:
            return base_lines + wording, "applied", "append"
        res, how = replace_paragraph(base_lines, wording, None if nested else ref, preamble=preamble,
                                     para_opening=para_opening)
        if res is not None:
            return res, "applied", how
        return None, "unapplied", "paragraph_unlocated"
    if pk is not None:
        return None, "unapplied", "phrase_" + pk + "_unmatched"
    # paragraph deletion / repeal (one or several numbers)
    if nested and re.search(r"(?:الغيت|الغاء|الغي|حذف|حذفت)\s+(?:ال)?(?:فقره|البند|بند)", nL):
        if span and span_how == "nested":
            return base_lines[:span[0]] + base_lines[span[1]:], "applied", "delete_subparagraph"
        return None, "unapplied", "delete_paragraph_unlocated"
    if re.search(r"(?:الغيت|الغاء|الغي|حذف|حذفت)\s+(?:ال)?(?:فقره|فقرات|فقرتين|البند|بند|البنود)", nL):
        seg = re.search(r"(?:الغيت|الغاء|الغي|حذف|حذفت)\s+(?:ال)?(?:فقره|فقرات|فقرتين|البند|بند|البنود)([^.]{0,60})", nL).group(1)
        refs = re.findall(r"\(\s*([\d٠-٩]{1,2}|[اأإآب-ي]{1,2})\s*\)", seg)
        refs += re.findall(r"(?<=[(،,\s])([\d٠-٩]{1,2})(?=[)،,\s])", seg) if not refs else []
        spans = []
        for r_ in dict.fromkeys(refs):
            sp, how = locate_para(base_lines, r_)
            if not sp:
                spans = None
                break
            spans.append(sp)
        if spans:
            out = list(base_lines)
            for i, j in sorted(spans, reverse=True):
                out = out[:i] + out[j:]
            return out, "applied", "delete_paragraph"
        return None, "unapplied", "delete_paragraph_unlocated"
    if art_amend or re.search(r"(?:عدلت|تعديل|تم تعديل|صدر)", nL):
        return None, "missing", "amended_no_wording"
    return None, "unapplied", "unparsed"


# ----------------------------------------------------------------------------------------- article units
@dataclass
class Unit:
    head: Head
    head_line: str
    src_line: int
    original: list = field(default_factory=list)
    ops: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    has_panel: bool = False
    added: bool = False
    layout: str = ""
    warnings: list = field(default_factory=list)


# Unquoted new wording in layout A (panel BEFORE the original text) has no syntactic end; for these
# cases the number of new-wording lines was read off the source by FIX-C. Keyed (law_id, article_key, op#).
UNQUOTED_A_LINES = {
    ("L265", "118", 0): 8,   # Commercial Paper law art. 118 (RD M/45 1409): 8 lines, then the 1383 wording
    ("L265", "119", 0): 2,   # art. 119: 2 lines
    ("L265", "120", 0): 4,   # art. 120: 4 lines
    ("L265", "120", 1): 1,   # art. 120 second note (adds art. 121; that text appears again as art. 121)
    ("L289", "14", 0): 3,    # SCB law art. 14 (CoM 412, 1443): 3 lines, then the 1442 wording
}


def article_key(num, bis):
    return str(num) if not bis else (f"{num}bis" if bis == 1 else f"{num}bis{bis}")


def _restart(first_new: str, line: str) -> bool:
    a, b = ntoks(first_new)[:2], ntoks(line)[:2]
    return len(a) == 2 and a == b


def split_units(lines, law_id=""):
    """State machine over the raw lines -> list[Unit]. Handles both panel layouts."""
    units: list[Unit] = []
    st8 = dict(cur=None, mode="body", in_quote=False, dquote=False, qkind="wording", op=None, unq=None, op_idx=-1,
               last_num=0)

    def cur():
        return st8["cur"]

    def close_op():
        op, u = st8["op"], st8["cur"]
        if op is not None and u is not None and (op.lead or op.quoted or op.unquoted):
            u.ops.append(op)
        st8["op"] = None
        st8["unq"] = None

    def new_op():
        close_op()
        st8["op"] = Op()
        st8["op_idx"] += 1
        return st8["op"]

    def start_unit(h, raw, i):
        close_op()
        u = Unit(h, raw.strip(), i)
        units.append(u)
        st8.update(cur=u, mode="body", in_quote=False, dquote=False, op_idx=-1)
        st8["last_num"] = max(st8["last_num"], h.num)

    def end_quote():
        st8["in_quote"] = st8["dquote"] = False
        st8["pq"] = None

    n = len(lines)
    i = 0
    while i < n:
        s = clean_line(lines[i]).strip()
        i += 1
        if not s:
            continue
        u = cur()
        if MARKER_RX.match(s):
            if u is None:
                continue
            if st8["in_quote"]:
                u.warnings.append("unclosed_quote")
            close_op()
            end_quote()
            u.has_panel = True
            u.layout = "B" if u.original else (u.layout or "A")
            st8.update(mode="panel", op_idx=-1)
            j = i
            while j < n and not clean_line(lines[j]).strip():
                j += 1
            if j < n:
                hh = parse_heading(lines[j])
                if hh is not None and (hh.num, hh.bis) == (u.head.num, u.head.bis):
                    i = j + 1
            continue
        h = parse_heading(s)
        if h is not None and u is not None and st8["mode"] == "panel":
            same = (h.num, h.bis) == (u.head.num, u.head.bis)
            if st8["in_quote"]:
                if h.strong and not same and (h.num > u.head.num or (h.num == u.head.num and h.bis > u.head.bis)):
                    u.warnings.append("unclosed_quote")
                    pq = st8.get("pq")
                    if st8["qkind"] == "phrase" and u.layout == "A" and not u.original and pq and st8["op"] is not None:
                        # a stray quote in a note swallowed the original wording that follows the panel: recover it
                        st8["op"].lead = st8["op"].lead[:pq[1]] + [pq[2]]
                        u.original.extend(clean_line(x).strip() for x in lines[pq[0] + 1:i - 1] if clean_line(x).strip())
                        u.warnings.append("recovered_after_stray_quote")
                    close_op()
                    end_quote()
                else:
                    h = None
            elif st8["op"] is not None and st8["op"].intro_open and h.num == u.head.num and same:
                h = None              # the new wording starts with the article heading
        if h is not None:
            last = st8["last_num"]
            accept = h.strong or (u is None and h.num in (1, 2)) or (u is not None and (
                u.head.num < h.num <= last + 3 or (h.num == u.head.num and h.bis > u.head.bis)))
            if accept:
                if u is not None and (h.num, h.bis) == (u.head.num, u.head.bis):
                    if st8["mode"] == "panel":
                        close_op()         # repeated heading inside the panel = separator between notes
                        continue
                    if not u.original and not u.ops:
                        continue           # duplicated heading line
                start_unit(h, s, i - 1)
                u = cur()
                j = i
                while j < n and not clean_line(lines[j]).strip():
                    j += 1
                nxt = clean_line(lines[j]) if j < n else ""
                nxt2 = clean_line(lines[j + 1]) if j + 1 < n else ""
                if j < n and is_lead_line(nxt) and re.search(
                        "|".join(tol(w) for w in ("أضيفت", "إضافة", "أضيف", "ونصت")), nxt + " " + nxt2):
                    u.added = u.has_panel = True
                    u.layout = "added"
                    st8["mode"] = "panel"
                continue
        if st8["mode"] == "body":
            if u is None or NOISE_RX.match(s):
                continue
            u.original.append(s)
            continue
        # ------------------------------------------------------------------ panel mode
        op = st8["op"]
        nS = norm(s).strip()
        if st8["in_quote"] and (SUBOP_RX.match(nS) or BULLET_LEAD_RX.match(nS)):
            u.warnings.append("unclosed_quote")
            end_quote()                     # the source forgot to close the quote
        if st8["in_quote"]:
            if op is None:
                op = new_op()
            if st8["dquote"]:
                if "))" in s:
                    before, _, after = s.partition("))")
                    op.quoted.append(before)
                    end_quote()
                    if after.strip(" .،"):
                        op.lead.append(after)
                else:
                    op.quoted.append(s)
                continue
            if quote_parity(s):
                k = max(s.rfind(q) for q in QUOTE_CH)
                content, after = s[:k], s[k + 1:].strip(" .،")
                if st8["qkind"] == "phrase":
                    op.lead[-1] = op.lead[-1] + content + '"' if op.lead else '"' + content + '"'
                else:
                    op.quoted.append(content)
                    op.intro_open = False
                end_quote()
                if after:
                    op.lead.append(after)
                    if INTRO_RX.search(after):
                        op.intro_open = True
            else:
                if st8["qkind"] == "phrase":
                    if op.lead:
                        op.lead[-1] = op.lead[-1] + " " + s
                    else:
                        op.lead.append('"' + s)
                else:
                    op.quoted.append(s)
            continue
        if NOISE_RX.match(s) or (re.match(r"^[•\-*–]\s*المادة\s", s) and parse_heading(s.lstrip("•*-– ")) is not None
                                 and parse_heading(s.lstrip("•*-– ")).num == u.head.num):
            close_op()
            continue
        if st8["unq"] is not None and op is not None:
            if st8["unq"] > 0:
                op.unquoted.append(s)
                st8["unq"] -= 1
                if st8["unq"] == 0:
                    op.intro_open = False
                    st8["unq"] = None
                continue
            st8["unq"] = None
        if op is not None and re.fullmatch(r"\(?\s*[\d٠-٩]{1,2}\s*\)?\s*[-–.)]?", nS):
            j = i
            while j < n and not clean_line(lines[j]).strip():
                j += 1
            if j < n and is_lead_line(clean_line(lines[j]).lstrip("-–— ")):
                if not op.quoted and not op.unquoted:
                    op.intro_open = False          # «... وفقاً لما يلي:» header of numbered sub-notes
                close_op()                         # «1» alone on a line separates numbered sub-notes
                continue
        if RESULT_RX.match(nS) and op is not None and (op.quoted or op.unquoted):
            op = new_op()
            op.lead.append(s)
            op.intro_open = True
            continue
        lead = is_lead_line(s)
        if lead and not (op is not None and op.intro_open and op.unquoted and not SUBOP_RX.match(nS)
                         and not BULLET_LEAD_RX.match(nS)):
            op = new_op()
            if re.fullmatch(r"[-*•–]", nS):
                continue
        elif op is None:
            if u.layout in ("B", "added") and not is_note_line(s):
                op = new_op()               # panel with wording but no note (e.g. L258): implicit restatement
                op.lead.append("تعديل هذه المادة")
                op.intro_open = True
                op.unquoted.append(s)
                continue
            if u.layout == "A" and not is_note_line(s):
                u.original.append(s)       # panel had no notes: the original wording starts here
                st8["mode"] = "body"
                continue
            op = new_op()
        st_ = s.lstrip("-*•– ").strip() if lead else s
        # ((...)) quotes
        if st_.startswith("((") and "))" not in st_[2:]:
            st8.update(in_quote=True, dquote=True, qkind="wording")
            op.quoted.append(st_[2:])
            continue
        if quote_parity(st_):
            k = max(st_.rfind(q) for q in QUOTE_CH)
            pre, post = st_[:k], st_[k + 1:]
            if op.intro_open and op.unquoted and pre.strip() and not post.strip(" .،:"):
                op.unquoted.append(pre)        # closing quote of wording whose opening quote was unbalanced
                op.intro_open = False
                continue
            is_wording = op.intro_open or bool(INTRO_RX.search(pre)) or (not pre.strip() and not op.lead) or \
                (not pre.strip() and bool(W_HEAD_RX.match(post.strip())))   # another restated article
            if pre.strip():
                op.lead.append(pre)
            if is_wording:
                st8.update(in_quote=True, qkind="wording")
                if post.strip():
                    op.quoted.append(post)
                op.intro_open = False
            else:
                st8.update(in_quote=True, qkind="phrase")
                op.lead.append('"' + post)
                st8["pq"] = (i - 1, len(op.lead) - 1, op.lead[-1])   # where an (unbalanced?) phrase quote opened
            continue
        if op.intro_open and st_[:1] in QUOTE_CH:
            op.quoted.append(st_)          # whole wording quoted on one line
            op.intro_open = False
            continue
        if st_[:1] in QUOTE_CH and W_HEAD_RX.match(st_[1:].strip()):
            hq = parse_heading(st_.strip('"“”«»:： ').strip())
            if hq is not None and not re.sub(r"^.*?[\"”»]\s*[:：]?", "", st_[1:], count=1).strip():
                op.unquoted.append(st_)    # «"المادة الأولى":» alone: the unquoted wording follows
                op.intro_open = True
                continue
            op.quoted.append(st_)          # a further restated article quoted on one line
            continue
        if st_[:1] in QUOTE_CH and op.lead and not op.quoted and not op.unquoted and _ends_intro(op.lead[-1]):
            op.quoted.append(st_)          # whole wording quoted on one line after «...:»
            continue
        if st_[:1] in QUOTE_CH and (op.lead or op.quoted):
            op.lead.append(st_)            # a quoted phrase on its own line
            continue
        if is_note_line(st_) or lead:
            mq = INTRO_Q_RX.search(st_)
            if mq and quote_parity(st_[mq.end() - 1:]) == 0 and st_.rstrip(" .،")[-1:] in QUOTE_CH:
                op.lead.append(st_[:mq.end() - 1])
                op.quoted.append(st_[mq.end():].rstrip(" .،").rstrip('"”»'))
                op.intro_open = False
            else:
                if op.quoted and not op.unquoted and INTRO_RX.search(st_):
                    # what was quoted before this introducer was a phrase, not the wording
                    op.lead.append('"' + " ".join(op.quoted) + '"')
                    op.quoted = []
                op.lead.append(st_)
                op.intro_open = bool(INTRO_RX.search(st_))
                if op.intro_open and u.layout == "A":
                    unq = UNQUOTED_A_LINES.get((law_id, article_key(u.head.num, u.head.bis), st8["op_idx"]))
                    if unq:
                        st8["unq"] = unq
            continue
        # plain line
        if not op.intro_open and not op.quoted and not op.unquoted and op.lead and INTRO_RX.search(s) and (
                u.layout != "A" or re.match(r"^(?:ل|و)?(?:ت|ي)(?:كون|صبح)\s", nS)):
            op.lead.append(s)              # «تكون بالنص الآتي :» continuing the note
            op.intro_open = True
            continue
        if op.intro_open:
            if u.layout == "A" and op.unquoted and _restart(op.unquoted[0], s):
                close_op()                 # the original wording restarts (same opening words)
                u.original.append(s)
                st8["mode"] = "body"
                continue
            op.unquoted.append(s)
            continue
        if u.layout == "A":
            close_op()
            u.original.append(s)
            st8["mode"] = "body"
            continue
        u.notes.append(s)                  # stray line after a closed quote (e.g. cabinet boilerplate)
    close_op()
    return units


def finish_unit(u: Unit, law_id: str, global_ops: list):
    """Compute current text and flags for one unit."""
    orig = [l for l in u.original if not NOISE_RX.match(l)]
    k = len(orig)
    for idx in range(len(orig)):   # trailing chapter/section header (+ up to 2 short subtitle lines)
        if is_chapter_line(orig[idx]) and all(len(x.split()) <= 10 for x in orig[idx + 1:]) and len(orig) - idx <= 3:
            k = idx
            break
    orig = orig[:k]
    if len(orig) >= 2 and is_section_title(orig[-1], orig[-2]):
        orig = orig[:-1]                   # the next (sub)section's title, not article text
        u.warnings.append("trailing_title_removed")
    notes, refs = [], []
    for op in u.ops:
        notes.extend(x for x in op.lead if x.strip())
        refs.extend(parse_refs(" ".join(op.lead)))
    notes.extend(u.notes)
    ops = list(u.ops)
    dates = [max((r[2] for r in parse_refs(" ".join(o.lead))), default="") for o in ops]
    if all(dates) and len(set(dates)) > 1:
        ops = [o for _, o in sorted(zip(dates, ops), key=lambda t: t[0])]
    base = list(orig)
    n_app = n_un = 0
    repealed = missing = full_seen = False
    kinds = []
    for oi, o in enumerate(ops):
        nb, outcome, kind = classify_and_apply(o, base, u.head.num, has_next=oi + 1 < len(ops), bis=u.head.bis)
        kinds.append(kind)
        if outcome == "full":
            base, full_seen, repealed, missing = nb, True, False, False
            n_app += 1
        elif outcome == "applied":
            base = nb
            n_app += 1
        elif outcome == "repeal":
            repealed = True
            n_app += 1
        elif outcome == "missing":
            missing = True
        elif outcome == "unapplied":
            n_un += 1
        if GLOBAL_RX.search(norm(" ".join(o.lead))):
            global_ops.append(" ".join(o.lead))
    n_ops = len(ops)
    noop_kinds = {"interpretation", "title_only", "adds_other_article", "decision_note", "header", "global_phrase"}
    real = [k for k in kinds if k not in noop_kinds]
    is_amended = bool(u.has_panel and real)
    if not is_amended:
        status = "amended_no_text_change" if (u.has_panel and "title_only" in kinds) else "original"
    elif repealed:
        status = "repealed"
    elif n_un:
        status = "amended_partial_unapplied"
    elif full_seen and all(k.startswith("full_text") for k in real):
        status = "amended_full_text"
    elif n_app:
        status = "amended_partial_applied" if not (missing and not full_seen) else "amended_text_missing"
    elif missing:
        status = "amended_text_missing"
    else:
        status = "amended_no_text_change"
    if u.added:
        orig = []
    text = "" if repealed else "\n".join(x for x in base if x.strip()).strip()
    refs_u = []
    for r in refs:
        if r not in refs_u:
            refs_u.append(r)
    return dict(article_text=text, is_amended=is_amended, is_repealed=bool(repealed), is_added=bool(u.added),
                text_status=status, amendment_ref="; ".join(f"{k} {nm} ({d}H)" for k, nm, d in refs_u),
                amendment_last_hijri=max((r[2] for r in refs_u), default=""),
                n_amend_ops=len(real), n_ops_applied=n_app, n_ops_unapplied=n_un,
                amendment_notes="\n".join(notes), original_text="\n".join(orig) if is_amended else "",
                op_kinds="|".join(kinds), parse_warnings="|".join(sorted(set(u.warnings))))


def parse_file(text: str, law_id: str = ""):
    lines = text.splitlines()
    if lines and lines[0].startswith("# "):
        lines = ["" if l.startswith("# ") else l for l in lines]   # blank the export header, keep line numbers
    units = split_units(lines, law_id)
    global_ops = []
    rows = []
    for u in units:
        d = finish_unit(u, law_id, global_ops)
        d.update(article_no=u.head.num, article_bis=u.head.bis, article_key=article_key(u.head.num, u.head.bis),
                 article_heading=u.head_line, article_title=u.head.title, heading_kind=u.head.kind,
                 src_line=u.src_line, layout=u.layout)
        rows.append(d)
    # law-wide substitutions («أينما وردت في النظام») declared in one article's panel apply to every article
    for g in global_ops:
        mx = EXCEPT_RX.search(norm(g))
        skip = {ordinal_value(x) for x in re.findall(r"\(([^)]{1,40})\)", mx.group(1))} if mx else set()
        for d in rows:
            if d["article_text"] and d["article_no"] not in skip:
                nb, _ = try_phrase_op(g, d["article_text"])
                if nb is not None and nb != d["article_text"]:
                    if not d["is_amended"]:
                        d["original_text"] = d["article_text"]
                        d["is_amended"] = True
                        d["text_status"] = "amended_partial_applied"
                    d["article_text"] = nb
                    d["op_kinds"] = (d["op_kinds"] + "|" if d["op_kinds"] else "") + "global_phrase_applied"
    return rows


COLS = ["law_id", "law_title", "category", "year", "decree_no", "article_no", "article_bis", "article_key",
        "article_heading", "article_title", "article_text", "n_words", "is_amended", "is_repealed", "is_added",
        "text_status", "amendment_ref", "amendment_last_hijri", "n_amend_ops", "n_ops_applied", "n_ops_unapplied",
        "amendment_notes", "original_text", "op_kinds", "parse_warnings", "heading_kind", "layout", "src_line"]


def build(cat):
    rows, nolaw, dups = [], [], 0
    for idx, c in enumerate(cat):
        fp = RAW / "laws" / c["filename"]
        if not fp.exists():
            nolaw.append(c["filename"])
            continue
        lid = f"L{idx:03d}"
        seen = {}
        for d in parse_file(fp.read_text(encoding="utf-8"), lid):
            key = d["article_key"]
            if not d["article_text"] and not d["is_repealed"] and not d["is_amended"]:
                continue  # empty stub (heading with no text)
            if key in seen:
                dups += 1
                prev = seen[key]
                # first occurrence wins unless it was empty and this one has text
                if prev["article_text"] or prev["is_repealed"] or not d["article_text"]:
                    continue
                rows.remove(prev)
            d.update(law_id=lid, law_title=c["title"], category=c["category"], year=c.get("year_hijri"),
                     decree_no=c.get("royal_decree"))
            seen[key] = d
            rows.append(d)
    df = pd.DataFrame(rows)
    df["n_words"] = df.article_text.str.split().str.len().fillna(0).astype(int)
    return df[COLS], nolaw, dups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT / "articles.parquet"))
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    cat = json.loads((RAW / "laws_catalog.json").read_text(encoding="utf-8"))
    df, nolaw, dups = build(cat)
    df.to_parquet(a.out, index=False)
    per = df.groupby("law_id").size()
    print("laws in catalog", len(cat), "missing files", len(nolaw), "| duplicate article keys skipped", dups)
    print("articles", len(df), "laws with >=1 article", per.size, "laws with 0:", len(cat) - per.size - len(nolaw))
    print("amended", int(df.is_amended.sum()), "repealed", int(df.is_repealed.sum()), "added", int(df.is_added.sum()))
    print("text_status:", df.text_status.value_counts().to_dict())
    print("heading_kind:", df.heading_kind.value_counts().to_dict())
    print("parse_warnings:", df.parse_warnings.value_counts().to_dict())
    print("n_words describe:", df.n_words.describe().round(1).to_dict())


if __name__ == "__main__":
    main()
