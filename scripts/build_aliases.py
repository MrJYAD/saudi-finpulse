"""Build data/processed/aliases/aliases.csv.

Columns: app_key, alias, lang, kind, ambiguous, safer_pattern, match_policy.

match_policy (FIX-C, 2026-12-23) - how automatic matching (ar_text.load_alias_patterns) may use the row:
  safe           the alias itself is matched (word-bounded on both sides).
  needs_context  the alias alone is NEVER matched; only its safer_pattern pieces are (each piece must itself be
                 unambiguous). ambiguous == true for these rows.
  never_auto     never matched automatically, not even through context: generic phrases («البنك الأول» = "the
                 number-one bank", «تطبيق الأول» = "the first/old app"), punctuation/spacing variants of an ambiguous
                 word («برق.», «برق ي»), words that are another common word («تبي» = "you want", «انمى» = anime).
                 Kept in the file for human reference / manual search only. ambiguous == true for these rows.
FIX-C also removed factually wrong aliases ("BSF Albilad", «بنك ساب فرانسي», «ساب استثمار», «بنك الرؤية») and added
SAB's current English name "Saudi Awwal Bank" (AUDIT-C D-A1, D-A3, D-A4).
"""
import csv, pathlib

R = pathlib.Path(__file__).resolve().parents[1]
rows = []  # (app_key, alias, lang, kind, ambiguous, safer)


def add(app, kind, lang, aliases, amb=False, safer=""):
    for a in aliases:
        rows.append((app, a, lang, kind, str(amb).lower(), safer))


def app(key, official_ar=(), official_en=(), colloq=(), miss=(), english=(), arabizi=(), amb=()):
    add(key, "official", "ar", official_ar)
    add(key, "official", "en", official_en)
    add(key, "colloquial", "ar", colloq)
    add(key, "misspelling", "ar", miss)
    add(key, "english", "en", english)
    add(key, "arabizi", "en", arabizi)
    for a, safer in amb:
        add(key, "colloquial", "ar", [a], True, safer)


app("al_rajhi", ["مصرف الراجحي", "بنك الراجحي"], ["Al Rajhi Bank", "Alrajhi Bank"],
    ["الراجحي", "راجحي", "الراجحى", "تطبيق الراجحي", "الراجحي موبايل"],
    ["الرجحي", "الراجحى بنك", "الراجحي بنك"], ["alrajhi", "al rajhi", "rajhi", "al-rajhi"],
    ["alrajhy", "rajhy", "al rajhy", "alrajhi bank"])
app("snb", ["البنك الأهلي السعودي", "سامبا المالية", "البنك الاهلي السعودي"],
    ["Saudi National Bank", "SNB"],
    ["الأهلي", "الاهلي", "الأهلي السعودي", "الاهلي السعودي", "بنك الأهلي", "بنك الاهلي", "الاهلي الان", "الأهلي نت",
     "سامبا", "الأهلي كابيتال", "تطبيق الاهلي", "تطبيق الأهلي", "الاهلي التجاري", "الأهلي التجاري", "NCB", "ncb"],
    ["الاهلى", "الأهلى", "الاهلى السعودي", "الاهلي سعودي"], ["snb", "ncb", "alahli", "al ahli", "saudi national bank", "alahli bank"],
    ["alahly", "al ahly", "alahli snb", "snb alahli", "اس ان بي", "إس إن بي", "اسنب"],
    amb=[("الاهلي", "البنك الأهلي السعودي|بنك الاهلي|تطبيق الاهلي|snb  (الأهلي وحده يشمل نادي الأهلي)"),
         ("الأهلي", "البنك الأهلي السعودي|بنك الأهلي|تطبيق الأهلي|snb")])
app("riyad", ["بنك الرياض"], ["Riyad Bank"],
    ["الرياض بنك", "بنك الرياض", "تطبيق بنك الرياض", "رياض بنك", "تطبيق الرياض"],
    ["بنك رياض", "بنك الريّاض", "بنك الرياظ"], ["riyad bank", "riyadbank", "riyad bank app", "riyadh bank"],
    ["riyadh bnk", "bank alriyad", "bank al riyad", "riyad bnk"],
    amb=[("الرياض", "بنك الرياض|تطبيق بنك الرياض|riyad bank")])
app("alinma", ["مصرف الإنماء", "مصرف الانماء", "بنك الإنماء"], ["Alinma Bank"],
    ["الإنماء", "الانماء", "انماء", "إنماء", "الانماء بنك", "تطبيق الانماء", "تطبيق الإنماء", "الانماء باي", "إنماء باي"],
    ["الانماء", "الانمآء", "الانماا", "الإنمى", "الانمى", "انمى"], ["alinma", "al inma", "alinma bank", "inma", "alinma pay"],
    ["alenma", "alenmaa", "al enma", "alinmaa", "alinma bnk"])
app("sab", ["البنك السعودي البريطاني", "ساب", "البنك الأول", "البنك السعودي الأول"],
    ["Saudi British Bank", "SABB", "SAB", "Alawwal Bank", "Saudi Awwal Bank"],
    ["ساب", "ساب بنك", "بنك ساب", "الأول", "الاول", "بنك الاول", "بنك الأول", "الاول بنك", "تطبيق ساب", "تطبيق الأول", "ساب موبايل",
     "الاول ساب", "ساب الاول", "ساب (SAB)"],
    ["ساپ", "سآب", "الاوّل", "البنك الاول"], ["sab", "sabb", "sab bank", "alawwal", "al awwal", "saudi british bank", "alawwal bank", "saudi awwal", "saudi awwal bank"],
    ["sab bnk", "saab", "alawal", "al awal", "sabb bank"],
    amb=[("الأول", "البنك السعودي الأول|السعودي الأول|ساب الأول|الأول ساب"),
         ("الاول", "البنك السعودي الاول|السعودي الاول|ساب الاول|الاول ساب"),
         ("ساب", "تطبيق ساب|بنك ساب|SAB  (ساب قد تأتي كفعل/كلمة عامة: 'ساب' = ترك)")])
app("bsf", ["البنك السعودي الفرنسي", "بنك السعودي الفرنسي"], ["Banque Saudi Fransi", "BSF", "Saudi Fransi Bank"],
    ["الفرنسي", "بنك الفرنسي", "السعودي الفرنسي", "الفرنسي بنك", "تطبيق الفرنسي", "فرنسي", "البنك الفرنسي", "الفرنسى", "بنك فرنسي"],
    ["السعودي الفرنسى", "الفرنسي السعودي", "الفرنسيي", "بنك الفرنسى"], ["bsf", "banque saudi fransi", "saudi fransi", "bsf bank", "fransi"],
    ["fransi bank", "alfransi", "al fransi", "alfransy", "fransy", "bsf app"],
    amb=[("الفرنسي", "البنك السعودي الفرنسي|بنك الفرنسي|BSF  (الفرنسي وحده = جنسية/لغة)"),
         ("فرنسي", "البنك السعودي الفرنسي|بنك فرنسي|BSF")])
app("stc_bank", ["بنك إس تي سي", "اس تي سي بنك", "إس تي سي بنك", "stc bank"], ["STC Bank", "stc pay", "STC Pay"],
    ["stc pay", "اس تي سي باي", "إس تي سي باي", "اس تي سي", "إس تي سي", "ستك باي", "ستي سي باي", "ستك", "stc", "STC", "ستك بنك",
     "اس تي سي بنك", "ستسي باي", "اس تي سي بي", "STC Bank", "stc بنك", "تطبيق stc", "تطبيق اس تي سي"],
    ["ستيسي باي", "ستسي", "استي سي باي", "ستي سي", "اس تى سى باى", "ستك بي", "stcpay", "stc-pay"],
    ["stc pay", "stcpay", "stc bank", "stc"], ["stc pay app", "stc bnk", "sitc pay", "stcbank", "stc paay", "setc pay"],
    amb=[("اس تي سي", "stc pay|اس تي سي باي|stc bank  (STC وحدها قد تعني شركة الاتصالات)"),
         ("إس تي سي", "stc pay|إس تي سي باي|stc bank"), ("ستك", "stc pay|ستك باي"),
         ("stc", "stc pay|stc bank (stc وحدها = شركة الاتصالات stc)"), ("STC", "stc pay|STC Bank")])
app("urpay", ["يورباي", "يور باي"], ["UrPay", "Ur Pay", "UR Pay"],
    ["يورباي", "يور باي", "اور باي", "أور باي", "يو ار باي", "يو آر باي", "تطبيق يورباي", "يورباى"],
    ["يوربي", "يورپاي", "يور بي", "اورباي", "يورباي كاش"], ["urpay", "ur pay", "u r pay", "urpay app"],
    ["yourpay", "your pay", "ur-pay", "urpai", "urbay", "yoorpay"])
app("d360", ["دي ٣٦٠", "بنك دي 360", "d360 bank", "D360 Bank"], ["D360 Bank", "D360"],
    ["دي 360", "دي٣٦٠", "دي ثلاثمية وستين", "دي ٣٦٠", "d360", "D360", "دي360", "بنك d360", "تطبيق دي 360", "دي ثري سيكستي", "بنك دي ٣٦٠"],
    ["دي 306", "دى 360", "دي ثلثمية وستين", "d 360", "d-360"], ["d360", "d360 bank", "d 360", "d360 app"],
    ["dee 360", "d three sixty", "dthreesixty", "d360bank", "d36o", "d three 60"])
app("tabby", ["تابي"], ["Tabby"],
    ["تابي", "تابى", "تطبيق تابي", "تابي اشتري الان وادفع لاحقا", "تابي تقسيط", "تابي باي لاتر", "تابي للتقسيط", "تابي كارد", "tabby", "Tabby"],
    ["تابّي", "تبي", "تابيي", "تابي.", "تابى", "تاابي", "تابي كاش"], ["tabby", "tabby app", "tabby card", "tabby.ai", "Tabby"],
    ["tabi", "tabbi", "tabby pay", "tabbi app", "tapi", "tabby saudi"],
    amb=[("تبي", "تطبيق تبي|تابي  (تبي = 'تريد' بالعامية السعودية! تجنبها تماماً)")])
app("tamara", ["تمارا"], ["Tamara"],
    ["تمارا", "تطبيق تمارا", "تمارا تقسيط", "تمارا كارد", "تمارة", "تمارا للتقسيط", "tamara", "Tamara", "تمارا اشتري الان وادفع لاحقا",
     "تمارا ادفع لاحقا", "تمارا باي"],
    ["تمارة", "تمرا", "تمراا", "تماارا", "طمارا", "تامارا"], ["tamara", "tamara app", "tamara pay", "tamara.co", "Tamara"],
    ["tamarah", "tamera", "tamaraa", "tamra", "tamara bnpl", "tammara"],
    amb=[("تمرا", "تطبيق تمارا|تمارا (تمرا قد تعني 'تمر')"), ("تمارة", "تطبيق تمارا|تمارا (تمارة = اسم مدينة مغربية)")])
app("barq", ["برق"], ["Barq"],
    ["تطبيق برق", "برق باي", "برق كاش", "برق المحفظة", "محفظة برق", "برق للدفع", "برق", "barq", "Barq", "تحويل برق", "بنك برق"],
    ["برك", "بارق", "برق ي", "بررق", "برق.", "تطبيق بارق"], ["barq", "barq app", "barq pay", "barq wallet", "Barq"],
    ["bark app", "barg", "barq cash", "baraq", "barq paay", "barek"],
    amb=[("برق", "تطبيق برق|برق باي|محفظة برق  (برق = lightning/برقية)"), ("برك", "تطبيق برق|برق باي")])
app("tiqmo", ["تيقمو"], ["Tiqmo"],
    ["تيقمو", "تطبيق تيقمو", "تيكمو", "تكمو", "تيقمو باي", "تيقمو كاش", "تيقمو للتحويل", "محفظة تيقمو", "tiqmo", "Tiqmo"],
    ["تيكمو", "تكمو", "تيقمة", "تيقمو.", "تيقمي", "تقمو", "تيمقو"], ["tiqmo", "tiqmo app", "tiqmo wallet", "Tiqmo", "tiqmo pay"],
    ["tikmo", "tiqmu", "tiqmoo", "teekmo", "tikmoo", "tekmo", "tiqmu app"])
app("anb", ["البنك العربي الوطني", "بنك العربي الوطني"], ["Arab National Bank", "ANB"],
    ["العربي الوطني", "البنك العربي", "بنك العربي", "العربي", "تطبيق العربي", "العربي الوطني", "البنك العربي الوطني", "العربى الوطني", "ANB", "anb",
     "تطبيق ANB", "تطبيق العربي الوطني", "العربي بنك"],
    ["العربى الوطنى", "العربي الوطني بنك", "الوطني العربي", "العربي الوطنى", "البنك العربى الوطنى"],
    ["anb", "arab national bank", "arab national", "ANB bank", "arab bank"],
    ["anb bnk", "alarabi alwatani", "al arabi", "alarabi bank", "arabi national", "arabi bank"],
    amb=[("العربي", "البنك العربي الوطني|بنك العربي الوطني|ANB  (العربي وحده = لغة/جنسية)"),
         ("البنك العربي", "البنك العربي الوطني|ANB  (قد يشير لبنك آخر أو للأردن 'Arab Bank')"),
         ("بنك العربي", "البنك العربي الوطني|ANB"), ("arab bank", "arab national bank|ANB (قد يعني Arab Bank الأردني)")])
app("albilad", ["بنك البلاد"], ["Bank Albilad", "Albilad"],
    ["البلاد", "بنك البلاد", "تطبيق البلاد", "تطبيق بنك البلاد", "البلاد بنك", "البلاد المصرفي", "البلاد كاش", "البلاد موبايل", "بلاد بنك", "البلاد مصرف"],
    ["البلد", "البلاد بنك", "بنك بلاد", "بنك البلادد", "بنك الباد", "بنك البلاط", "بنك البلاد."],
    ["albilad", "al bilad", "bank albilad", "albilad bank", "bilad", "Albilad", "Bank Albilad"],
    ["albelad", "al belad", "albilad bnk", "albeled", "bank al bilad", "bank albelad", "albilad app"],
    amb=[("البلاد", "بنك البلاد|تطبيق بنك البلاد|albilad bank (البلاد = البلد/الوطن/جريدة)"),
         ("البلد", "بنك البلاد (البلد = country)"), ("بلاد", "بنك البلاد (بلاد = countries)")])
app("aljazira", ["بنك الجزيرة"], ["Bank AlJazira", "AlJazira", "Bank Aljazira"],
    ["الجزيرة", "بنك الجزيرة", "تطبيق الجزيرة", "تطبيق بنك الجزيرة", "الجزيرة بنك", "مصرف الجزيرة", "الجزيرة موبايل", "الجزيرة كابيتال", "الجزيرة تكافل", "بنك الجزيره", "الجزيره"],
    ["الجزيره", "بنك الجزيرا", "بنك الجزيره", "الجزيرة بنك", "بنك جزيرة", "الجزيرةة", "بنك الجزرة"],
    ["aljazira", "al jazira", "bank aljazira", "aljazira bank", "jazira", "AlJazira", "Bank AlJazira"],
    ["aljazeera bank", "al jazeera bank", "aljazera", "aljazeera", "jazira bank", "bank al jazira", "bank aljazeera"],
    amb=[("الجزيرة", "بنك الجزيرة|تطبيق بنك الجزيرة|aljazira bank  (الجزيرة = قناة الجزيرة/جزيرة)"),
         ("الجزيره", "بنك الجزيرة|تطبيق بنك الجزيرة"), ("aljazeera", "aljazira bank (aljazeera = قناة)"),
         ("al jazeera bank", "aljazira bank")])
app("saib", ["البنك السعودي للاستثمار"], ["Saudi Investment Bank", "SAIB"],
    ["السعودي للاستثمار", "بنك الاستثمار", "بنك الإستثمار", "الاستثمار", "سايب", "بنك سايب", "تطبيق سايب", "الاستثمار بنك", "الإستثمار", "سايب بنك",
     "تطبيق السعودي للاستثمار", "البنك السعودي للإستثمار", "سايب موبايل"],
    ["السعودي للاستتمار", "السعودي للإستثمار", "بنك الاستثمر", "سايب بانك", "سائب", "بنك الاستثمار السعودي"],
    ["saib", "saudi investment bank", "SAIB", "saib bank", "saib app", "saudi investment"],
    ["saeb", "sayeb", "saib bnk", "saaib", "sayb", "sa-ib"],
    amb=[("الاستثمار", "البنك السعودي للاستثمار|سايب|saib  (الاستثمار = investment عامة)"),
         ("الإستثمار", "البنك السعودي للاستثمار|سايب|saib"), ("بنك الاستثمار", "البنك السعودي للاستثمار|سايب|saib  (اسم عام)"),
         ("سائب", "سايب (سائب = اسم/صفة)"), ("sayeb", "saib (قد تعني اسم شخص)")])
app("vision_bank", ["بنك فيجن", "فيجن بنك", "فيجن"], ["Vision Bank"],
    ["فيجن", "فجن", "فيزن", "فيشن", "بنك فيجن", "تطبيق فيجن", "فيجن بنك", "تطبيق فيشن", "فيجن كاش", "بنك فيشن", "بنك الفيجن"],
    ["فيجين", "فيجنن", "فيجن.", "فيجان", "فيجون", "فيجنـ", "فيجن بانك", "بنك فيجنن"], ["vision bank", "vision", "visionbank", "Vision Bank", "vision bank app", "vision app"],
    ["vishn", "vision bnk", "vishon", "vishen", "vijn", "fijn", "veeshn"],
    amb=[("فيجن", "بنك فيجن|تطبيق فيجن|vision bank  (فيجن قد تكون شركة أخرى)"),
         ("vision", "vision bank|بنك فيجن (vision كلمة إنجليزية عامة)"),
         ("فيشن", "بنك فيجن|vision bank (fashion/vision)"), ("فيزن", "بنك فيجن|vision bank")])

# ---- FIX-C: flags for generic / dialect words (AUDIT-C D-A1, D-A4). Ambiguous rows sort first and win the dedup.
EXTRA_AMB = [
    ("sab", "البنك الأول", "البنك السعودي الأول|السعودي الأول"), ("sab", "البنك الاول", "البنك السعودي الاول|السعودي الاول"),
    ("sab", "بنك الأول", "البنك السعودي الأول|السعودي الأول"), ("sab", "بنك الاول", "البنك السعودي الاول|السعودي الاول"),
    ("sab", "الأول بنك", "السعودي الأول|ساب الأول"), ("sab", "الاول بنك", "السعودي الاول|ساب الاول"),
    ("sab", "تطبيق الأول", "تطبيق ساب|السعودي الأول"), ("sab", "تطبيق الاول", "تطبيق ساب|السعودي الاول"),
    ("sab", "الاوّل", "ساب الاول|الاول ساب"),
    ("saib", "سايب", "بنك سايب|تطبيق سايب|سايب بنك|سايب موبايل|سايب بانك|البنك السعودي للاستثمار  (سايب = مهمل/متروك بالعامية، وبداية «سايبر»)"),
    ("barq", "بارق", "تطبيق بارق|تطبيق برق  (بارق = اسم/مدينة، ويطابق «بارقام»)"),
    ("barq", "برق.", "تطبيق برق|برق باي"), ("barq", "برق ي", "تطبيق برق|برق باي"),
    ("barq", "تحويل برق", "تطبيق برق|برق باي|محفظة برق  (تحويل برق = تحويل سريع)"),
    ("stc_bank", "تطبيق stc", "stc pay|stc bank|اس تي سي باي|اس تي سي بنك  (قد يعني تطبيق شركة الاتصالات)"),
    ("stc_bank", "تطبيق اس تي سي", "stc pay|stc bank|اس تي سي باي|اس تي سي بنك"),
    ("stc_bank", "ستي سي", "ستي سي باي|stc pay|stc bank  (قد تعني شركة الاتصالات)"),
    ("anb", "تطبيق العربي", "تطبيق العربي الوطني|البنك العربي الوطني|ANB"),
    ("anb", "al arabi", "arab national bank|alarabi alwatani|ANB"),
    ("vision_bank", "vision app", "vision bank|بنك فيجن"),
    ("alinma", "الإنمى", "مصرف الانماء|بنك الانماء  (انمى = انمي/anime)"), ("alinma", "الانمى", "مصرف الانماء|بنك الانماء"),
    ("alinma", "انمى", "مصرف الانماء|بنك الانماء"),
]
for app_key, alias, safer in EXTRA_AMB:
    lang = "en" if alias.isascii() else "ar"
    rows.append((app_key, alias, lang, "colloquial" if lang == "ar" else "english", "true", safer))
NEVER_AUTO = {  # (app_key, alias): matched by humans only
    ("sab", "البنك الأول"), ("sab", "البنك الاول"), ("sab", "بنك الأول"), ("sab", "بنك الاول"), ("sab", "الأول بنك"),
    ("sab", "الاول بنك"), ("sab", "تطبيق الأول"), ("sab", "تطبيق الاول"), ("sab", "الاوّل"),
    ("barq", "برق."), ("barq", "برق ي"), ("tabby", "تبي"),
    ("alinma", "الإنمى"), ("alinma", "الانمى"), ("alinma", "انمى"),
}


def policy(app_key, alias, ambiguous):
    if (app_key, alias) in NEVER_AUTO:
        return "never_auto"
    return "needs_context" if ambiguous == "true" else "safe"


seen = set()
out = []
for r in sorted(rows, key=lambda r: r[4] != "true"):
    a = r[1].strip()
    key = (r[0], a.lower())
    if key in seen:
        continue
    seen.add(key)
    out.append((r[0], a, r[2], r[3], r[4], r[5], policy(r[0], a, r[4])))

p = R / "data" / "processed" / "aliases"
p.mkdir(parents=True, exist_ok=True)
with open(p / "aliases.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["app_key", "alias", "lang", "kind", "ambiguous", "safer_pattern", "match_policy"])
    w.writerows(out)
from collections import Counter
print(len(out), "aliases", len({r[0] for r in out}), "apps", "| match_policy:", dict(Counter(r[6] for r in out)))
