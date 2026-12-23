"""Regression tests for scripts/parse_laws.py on SYNTHETIC text (FIX-C).

The texts below are invented for the test in the style of the laws.boe.gov.sa export; no law text is used.
Run: .venv\\Scripts\\python.exe -I scripts\\test_parse_laws.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import parse_laws as P  # noqa: E402


def parse(text):
    return {d["article_key"]: d for d in P.parse_file(text.strip("\n"), "LTEST")}


# 1) layout B: original first, then the panel with a full restatement (quoted) -> current = new wording
t = parse("""
المادة الأولى:
يلتزم المزود بتقديم الخدمة خلال يومين.
تعديلات المادة
المادة الأولى:
عدلت هذه المادة بموجب المرسوم الملكي رقم (م/9) وتاريخ 1440/1/2هـ، لتكون بالنص الآتي:
"يلتزم المزود بتقديم الخدمة خلال يوم واحد."
المادة الثانية:
يعمل بهذا التنظيم من تاريخ نشره.
""")
a = t["1"]
assert a["text_status"] == "amended_full_text" and a["is_amended"], a
assert a["article_text"] == "يلتزم المزود بتقديم الخدمة خلال يوم واحد.", a["article_text"]
assert a["original_text"] == "يلتزم المزود بتقديم الخدمة خلال يومين."
assert "RD م/9 (1440/01/02H)" in a["amendment_ref"] and a["amendment_last_hijri"] == "1440/01/02"
assert t["2"]["text_status"] == "original" and not t["2"]["is_amended"]

# 2) layout A: panel BEFORE the original (the old parser dropped these articles: AUDIT-C D-L1)
t = parse("""
المادة الأولى:
تعديلات المادة
المادة الأولى:
تم تعديل هذه المادة بموجب المرسوم الملكي رقم (م/4) وتاريخ 1445/3/1هـ، لتكون بالنص الآتي:
"تحدد اللائحة رسوم الخدمة وتنشرها للعملاء."
تحدد اللائحة رسوم الخدمة.
المادة الثانية:
نص المادة الثانية هنا.
""")
assert t["1"]["layout"] == "A" and t["1"]["text_status"] == "amended_full_text"
assert t["1"]["article_text"] == "تحدد اللائحة رسوم الخدمة وتنشرها للعملاء."
assert t["1"]["original_text"] == "تحدد اللائحة رسوم الخدمة."
assert t["2"]["article_text"] == "نص المادة الثانية هنا."

# 3) phrase replacement and phrase deletion
t = parse("""
المادة الأولى:
تتولى الهيئة الإشراف على المنشآت المرخصة دون تأخير.
تعديلات المادة
المادة الأولى:
عدلت هذه المادة بإحلال عبارة "البنك المركزي" محل عبارة "الهيئة".
المادة الأولى:
عدلت هذه المادة بحذف عبارة "دون تأخير".
""")
a = t["1"]
assert a["article_text"] == "تتولى البنك المركزي الإشراف على المنشآت المرخصة.", a["article_text"]
assert a["text_status"] == "amended_partial_applied" and a["n_ops_applied"] == 2 and a["n_ops_unapplied"] == 0

# 4) explicit paragraph replacement keeps the other paragraphs
t = parse("""
المادة الثالثة:
1- يقدم الطلب إلى الجهة المختصة.
2- يبت في الطلب خلال ستين يوما.
3- يجوز التظلم من القرار.
تعديلات المادة
المادة الثالثة:
عدلت الفقرة (2) من هذه المادة لتكون بالنص الآتي:
"2- يبت في الطلب خلال ثلاثين يوما."
""")
assert t["3"]["article_text"].split("\n") == ["1- يقدم الطلب إلى الجهة المختصة.", "2- يبت في الطلب خلال ثلاثين يوما.",
                                             "3- يجوز التظلم من القرار."], t["3"]["article_text"]
assert "paragraph_explicit" in t["3"]["op_kinds"]

# 5) repeal -> empty text, is_repealed
t = parse("""
المادة الرابعة:
نص سيلغى لاحقا.
تعديلات المادة
المادة الرابعة:
ألغيت هذه المادة بموجب المرسوم الملكي رقم (م/2) وتاريخ 1441/5/5هـ.
""")
assert t["4"]["is_repealed"] and t["4"]["article_text"] == "" and t["4"]["text_status"] == "repealed"

# 6) addition to the end of the article (note with trailing words after the introducer)
t = parse("""
المادة الخامسة:
يعاقب المخالف بغرامة.
تعديلات المادة
المادة الخامسة:
تم تعديل هذه المادة بموجب المرسوم الملكي رقم (م/7) بتاريخ 1436/7/22هـ،
وذلك بإضافة النص الآتي إلى نهايتها:
"ويجوز نشر الحكم على نفقة المخالف."
""")
assert t["5"]["article_text"].split("\n") == ["يعاقب المخالف بغرامة.", "ويجوز نشر الحكم على نفقة المخالف."]
assert t["5"]["op_kinds"] == "append" and t["5"]["text_status"] == "amended_partial_applied"

# 7) heading forms (AUDIT-C D-L2): titled without colon, «مادة (n):», مكرر, inline title, glued colon
t = parse("""
المادة الأولى تعريفات
يقصد بالمصطلحات الآتية المعاني المبينة أمامها.
المادة الثانية:التطبيق
يطبق هذا النظام على جميع المنشآت.
مادة (3):
تصدر اللوائح خلال سنة.
المادة الثالثة مكرر:
تنشأ لجنة للنظر في التظلمات.
أحكام ختامية ( المادة الرابعة )
ينشر هذا النظام في الجريدة الرسمية.
""")
assert list(t) == ["1", "2", "3", "3bis", "4"], list(t)
assert t["1"]["article_title"] == "تعريفات" and t["1"]["heading_kind"] == "titled"
assert t["2"]["article_title"] == "التطبيق"
assert t["3"]["heading_kind"] == "madda" and t["3bis"]["article_bis"] == 1
assert t["4"]["heading_kind"] == "inline" and t["4"]["article_text"] == "ينشر هذا النظام في الجريدة الرسمية."

# 8) chapter titles and trailing section titles are not article text (AUDIT-C D-L3)
t = parse("""
المادة الأولى:
يسري هذا النظام على المصارف.
الفصل الثاني: الترخيص
المادة الثانية:
لا يجوز مزاولة النشاط دون ترخيص.
تنظيم الجلسات
المادة الثالثة:
للمحكمة أن تأمر بالحجز.
""")
assert t["1"]["article_text"] == "يسري هذا النظام على المصارف."
assert t["2"]["article_text"] == "لا يجوز مزاولة النشاط دون ترخيص." and "trailing_title_removed" in t["2"]["parse_warnings"]

# 9) one note restating several articles: each article takes its own part; absorbed articles are repealed
t = parse("""
المادة العاشرة:
نص قديم للمادة العاشرة.
تعديلات المادة
المادة العاشرة:
تم تعديل أحكام المواد (العاشرة) و(الحادية عشرة) و(الثانية عشرة) وإعادة صياغتها لتكون في مادتين على النحو الآتي:
"المادة العاشرة:
نص جديد للمادة العاشرة."
"المادة الحادية عشرة:
نص جديد للمادة الحادية عشرة."
المادة الثانية عشرة:
نص قديم للمادة الثانية عشرة.
تعديلات المادة
المادة الثانية عشرة:
تم تعديل أحكام المواد (العاشرة) و(الحادية عشرة) و(الثانية عشرة) وإعادة صياغتها لتكون في مادتين على النحو الآتي:
"المادة العاشرة:
نص جديد للمادة العاشرة."
"المادة الحادية عشرة:
نص جديد للمادة الحادية عشرة."
""")
assert t["10"]["article_text"] == "نص جديد للمادة العاشرة." and t["10"]["op_kinds"] == "full_text_multi"
assert t["12"]["is_repealed"] and "superseded_merge" in t["12"]["op_kinds"]

# 10) an operation that cannot be applied is counted, never guessed (text stays as it was)
t = parse("""
المادة السادسة:
تلتزم المنشأة بحفظ السجلات.
تعديلات المادة
المادة السادسة:
عدلت هذه المادة بإحلال عبارة "خمس سنوات" محل عبارة "عشر سنوات".
""")
assert t["6"]["text_status"] == "amended_partial_unapplied" and t["6"]["n_ops_unapplied"] == 1
assert t["6"]["article_text"] == "تلتزم المنشأة بحفظ السجلات."

print("ALL PARSE_LAWS TESTS PASSED")
