"""Banking-relevant law subset by keyword rules -> data/processed/laws/banking_subset.csv"""
import json, re
from pathlib import Path
import pandas as pd

R = Path(__file__).resolve().parents[1]
OUT = R / "data" / "processed" / "laws"
cat = json.loads((R / "data/raw/laws/laws_catalog.json").read_text(encoding="utf-8"))
arts = pd.read_parquet(OUT / "articles.parquet")

BASE_CATS = {"financial", "commercial", "real_estate", "technology"}
# Rule T: title keywords (applied to ANY category; for non-base categories only STRONG ones count)
TITLE_STRONG = r"البنك المركزي|النقد العرب[يى]|مراقبة البنوك|المدفوعات|غسل\s+الأموال|تمويل الإرهاب|جرائم الإرهاب وتمويله|الاحتيال المالي|المنشآت المالية|الرقابة المالية|مراقبة شركات التأمين|هيئة التأمين|شركات التمويل|التمويل العقاري|الايجار التمويلي|الإيجار التمويلي|المعلومات الائتمانية|حماية المستهلك|التجارة الإلكترونية|التعاملات الإلكترونية|حماية البيانات الشخصية|معلومات المتعاملين|الإفلاس|السوق المالية|الأوراق التجارية|الرهن|ضمان الحقوق|إدارة الدين|بنك المنشآت|بنك التصدير|بنك التنمية|المساهمات العقارية|بيع وتأجير مشروعات عقارية|صندوق التنمية العقارية|الغش التجاري|مكافحة جرائم المعلوماتية|الأوراق المالية"
TITLE_STRONG = TITLE_STRONG.replace("التجارة الإلكترونية", "التجارة الإلكترونية")
# Rule X: text-density keywords (only for BASE_CATS laws not matched by title)
TXT = re.compile(r"البنك|بنك|مصرف|المصارف|البنوك|البنك المركزي|مؤسسة النقد|شركة التمويل|شركات التمويل|التمويل|الائتمان|المدفوعات|الدفع|المستهلك|العميل|العملاء|غسل الأموال|الودائع|حساب مصرفي|المنشأة المالية|التأمين|الإيجار التمويلي")
EXCLUDE_TITLE = r"التأمينات الاجتماعية|الضمان الصحي|الحماية التأمينية|التأمين ضد التعطل|الضمان الاجتماعي|التقاعد|الجمارك|براءات|العلامات التجارية|الغرف التجارية|مدينة الملك|الفضاء|البريد|الإحصاءات|تعداد|ديوان المراقبة|المحاسب|المراجع|المحاسبة|نقابة السيارات|المعادن الثمينة|المقيمين المعتمدين|الأسماء التجارية|البيانات التجارية|الامتياز التجاري|الوكالات التجارية|السجل التجاري|الدفاتر التجارية|المنافسات والمشتريات|المحتوى المحلي|المعالجات التجارية|الإيداع في المخازن"

rows = []
for i, c in enumerate(cat):
    lid = f"L{i:03d}"
    sub = arts[arts.law_id == lid]
    words = int(sub.n_words.sum())
    reasons = []
    t = c["title"]
    strong = re.search(TITLE_STRONG, t)
    excluded = re.search(EXCLUDE_TITLE, t)
    if strong and not excluded:
        reasons.append("title:" + strong.group(0))
    elif c["category"] in BASE_CATS and not excluded and words:
        text = "\n".join(sub.article_text)
        hits = len(TXT.findall(text))
        dens = hits / words * 1000
        if hits >= 40 and dens >= 12:
            reasons.append(f"text_density:{hits}hits/{dens:.0f}per1k")
    if reasons:
        rows.append(dict(law_id=lid, title=t, category=c["category"], n_articles=len(sub), n_words=words, reason=";".join(reasons)))
df = pd.DataFrame(rows)
df.to_csv(OUT / "banking_subset.csv", index=False, encoding="utf-8-sig")
print(len(df), "laws,", int(df.n_articles.sum()), "articles")
print(df.category.value_counts().to_dict())
for r in df.itertuples():
    print(r.law_id, r.category[:5], r.n_articles, r.title[:60], "|", r.reason[:40])
