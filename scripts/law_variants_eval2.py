"""Variant tests for the multi-way topic format: option-order bias, richer distractors, max_len. Diagnostic only."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import jeb_infer as J
from law_variants_eval import a, sil, auc, SILVER

TOP = [("q_service_availability", "استمرارية الخدمة وتوافرها للعملاء"), ("q_dispute_timeline", "إجراءات الشكاوى والمنازعات ومددها"),
       ("q_fee_transparency", "الإفصاح عن الرسوم والتكاليف وشروط العقد"), ("q_compensation", "التعويض والاسترداد وجبر الضرر"),
       ("q_consumer_protection", "حماية العميل والمستهلك"), ("q_privacy_secrecy", "السرية والبيانات الشخصية والخصوصية"),
       ("q_penalty", "العقوبات والغرامات"), ("q_licensing", "الترخيص ومزاولة النشاط المالي"),
       ("none", "تعريفات أو أحكام إدارية وتنظيمية أخرى")]
EXTRA = [("x_board", "صلاحيات المجلس والجهة الرقابية وتنظيمها"), ("x_def", "التعريفات ونطاق السريان"),
         ("x_court", "الاختصاص القضائي والإجراءات أمام المحاكم"), ("x_collateral", "الضمانات والرهن والديون")]
m = J.load_model(); texts = a.article_text.tolist()

def run(topics, ml=512, rev=False):
    tp = topics[::-1] if rev else topics
    q = {"id": "t", "text_ar": "ما هو الموضوع الرئيسي لهذه المادة النظامية؟", "options": [{"id": i, "text_ar": t} for i, t in tp]}
    p = J.predict(texts, q, model=m, batch_size=16, max_len=ml)
    return p.pivot(index="text_idx", columns="option_id", values="prob")

def score(P):
    return {q: auc(P[q].values, sil[q]) for q in SILVER}

out = {}
P1 = run(TOP); out["base"] = score(P1)
P2 = run(TOP, rev=True); out["reversed"] = score(P2)
out["avg_both_orders"] = score((P1 + P2[P1.columns]) / 2)
P3 = run(TOP + EXTRA); out["with_extra_distractors"] = score(P3)
P3r = run(TOP + EXTRA, rev=True); out["extra_avg_orders"] = score((P3 + P3r[P3.columns]) / 2)
P4 = run(TOP, ml=256); out["base_maxlen256"] = score(P4)
df = pd.DataFrame(out).T.round(3); df["mean"] = df.mean(axis=1).round(3); print(df.to_string())
