"""Compare question formats against silver (keyword) labels on the banking subset (AUC). Diagnostic only."""
import sys, re, json
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import jeb_infer as J
from run_law_decisions import QUESTIONS
O = J.ROOT / "data/processed/laws"
a = pd.read_parquet(O / "articles.parquet"); s = pd.read_csv(O / "banking_subset.csv")
a = a[a.law_id.isin(s.law_id)].reset_index(drop=True)
SILVER = {
 "q_service_availability": r"استمرار|انقطاع|توقف|إتاحة|توافر|مواصلة|تعطل|تعليق الخدمة",
 "q_dispute_timeline": r"شكوى|شكاوى|تظلم|منازع|اعتراض|لجنة .*النظر|خلال \S+ يوم",
 "q_fee_transparency": r"رسوم|عمولة|أتعاب|الإفصاح|يفصح|الإعلان عن|تكاليف|مقابل مالي|شروط العقد",
 "q_compensation": r"تعويض|يعوض|استرداد|رد المبلغ|يرد |جبر الضرر|ضرر",
 "q_consumer_protection": r"المستهلك|العميل|العملاء|المتعامل|حماية",
 "q_privacy_secrecy": r"سري|سرية|البيانات الشخصية|الخصوصية|إفشاء|المعلومات الائتمانية",
 "q_penalty": r"عقوبة|غرامة|السجن|يعاقب|جزاء|مخالفة",
 "q_licensing": r"ترخيص|رخصة|يرخص|المرخص|الترخيص|إذن|تصريح",
}
sil = {q: a.article_text.str.contains(p, regex=True).values for q, p in SILVER.items()}
def auc(score, y):
    y = np.asarray(y); r = pd.Series(score).rank().values
    n1 = y.sum(); n0 = len(y) - n1
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0) if n1 and n0 else float("nan")
if __name__ == '__main__':
    m = J.load_model(); texts = a.article_text.tolist()
    res = {}
    # A: current binary
    for q in QUESTIONS:
        p = J.predict(texts, q, model=m, batch_size=16, max_len=512)
        sc = p[p.option_id == "yes"].prob.values
        res.setdefault(q["id"], {})["A_current"] = auc(sc, sil[q["id"]])
    # C: binary with contrasting 'other topic' none
    for q in QUESTIONS:
        q2 = {"id": q["id"], "text_ar": q["text_ar"], "options": [q["options"][0], {"id": "none", "text_ar": "لا، تتناول موضوعاً مختلفاً"}]}
        p = J.predict(texts, q2, model=m, batch_size=16, max_len=512)
        res[q["id"]]["C_contrast_none"] = auc(p[p.option_id == "yes"].prob.values, sil[q["id"]])
    # B: one multi-way topic question
    TOP = [("q_service_availability", "استمرارية الخدمة وتوافرها للعملاء"), ("q_dispute_timeline", "إجراءات الشكاوى والمنازعات ومددها"),
           ("q_fee_transparency", "الإفصاح عن الرسوم والتكاليف وشروط العقد"), ("q_compensation", "التعويض والاسترداد وجبر الضرر"),
           ("q_consumer_protection", "حماية العميل والمستهلك"), ("q_privacy_secrecy", "السرية والبيانات الشخصية والخصوصية"),
           ("q_penalty", "العقوبات والغرامات"), ("q_licensing", "الترخيص ومزاولة النشاط المالي"),
           ("none", "تعريفات أو أحكام إدارية وتنظيمية أخرى")]
    QB = {"id": "topic", "text_ar": "ما هو الموضوع الرئيسي لهذه المادة النظامية؟", "options": [{"id": i, "text_ar": t} for i, t in TOP]}
    p = J.predict(texts, QB, model=m, batch_size=16, max_len=512)
    for q in SILVER:
        res[q]["B_multiway_topic"] = auc(p[p.option_id == q].prob.values, sil[q])
        res[q]["silver_prevalence"] = float(sil[q].mean())
    df = pd.DataFrame(res).T.round(3); print(df.to_string()); print(df.mean().round(3).to_string())
    p.to_parquet(O / "law_topic_multiway.parquet", index=False)
