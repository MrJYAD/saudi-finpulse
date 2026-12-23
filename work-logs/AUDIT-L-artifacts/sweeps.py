"""AUDIT-L keyword sweeps over all 4,850 final labels. Writes per-sweep candidate reading files (scratch only)."""
import sys, re
sys.path.insert(0, r"scratch\AUDIT-L")
sys.stdout.reconfigure(encoding="utf-8")
import pandas as pd
from load import load, norm, S

f = load()
f["nt"] = f.text.map(norm)
AB = {'login_otp_nafath_lock': 'LOG', 'transfer_payment_card_fail': 'TRF', 'app_crash_slow_bug': 'CRA',
      'fees_charges_refund': 'FEE', 'credit_decision_limit': 'CRD', 'customer_service_unresolved': 'CS',
      'feature_missing_request': 'FEAT', 'other_problem': 'OTH', 'no_problem': 'NO', 'active_quit': 'Q',
      'considering_switch': 'C', 'frustrated_staying': 'F', 'satisfied': 'S', 'none': '-',
      'instant_finance_bnpl': 'BNPL', 'cheaper_fx_international_transfer': 'FX', 'cards_cashback_rewards': 'CARD',
      'limits_bills_autopay_controls': 'LIM', 'sme_merchant_tools': 'SME', 'other_need': 'ON',
      'sharia_compliance_concern': 'SH', 'hidden_or_unclear_fees': 'HID', 'praises_or_moving_to_competitor': 'P',
      'prefers_this_over_competitor': 'T', 'mentions_sama_or_formal_complaint': 'SAMA'}

# patterns run on normalized text (alef/yaa/taa-marbuta unified, diacritics and letter runs collapsed)
ESC = (r"ساما|\bسما\b|sama|البنك المركزي|بنك المركزي|المركزي|مءسسه النقد|موسسه النقد|مؤسسه النقد|موسسة النقد|"
       r"حمايه المستهلك|وزاره التجاره|التجاره|الشرطه|شرطه|النيابه|محكمه|المحكمه|دعوي|دعوه|قضيه|قضايا|محامي|"
       r"الجهات المختصه|الجهات الرسميه|الجهات المعنيه|الجهات|ديوان المظالم|المظالم|لجنه|المنازعات|هيءه|هيئه|"
       r"نزاهه|الحقوق|الاماره|اماره|بلاغ رسمي|محضر|central bank|police|court|lawyer|consumer protection")
SHA_STRONG = r"ربا|ربوي|ربويه|مرابا|مرابين|مرابي|فتوي|فتاوي|مفتي|شرعي|شرعيه|الشرعيه|تورق|مرابحه|قمار|ميسر|يانصيب|riba|haram|halal"
SHA_WEAK = r"حلال|حرام|محرم|فوايد|فوائد|فايده|فائده|interest"
QUIT = (r"حذفت|حذفته|حذفتها|حذفناه|حذفنا|مسحت|مسحته|مسحتها|شلته|سكرت|قفلت|اقفلت|اغلقت|سكرنا|نقلت راتب|حولت راتب|"
        r"نقلت حساب|بحذف|بحذفه|بحذفها|بمسح|بمسحه|بسكر|بقفل|راح احذف|سوف احذف|ساحذف|سأحذف|حذف التطبيق|الغيت|"
        r"الغاء الحساب|الغاء حساب|اخر مره|اخر تعامل|وداعا|باي باي|لن اتعامل|ما راح اتعامل|ماراح اتعامل|ما عاد|ماعاد|"
        r"uninstall|deleted|delete|goodbye|bye")
HID = (r"مخفي|مخفيه|بدون علم|من غير علم|بدون ما|من غير ما|بدون اشعار|بدون رساله|فجاه|فجا|ما ادري|مدري|لا اعلم|"
       r"ما اعرف|من تحت لتحت|غير واضح|مو واضح|بدون سبب|بدون اي سبب|بدون توضيح|ما وضحوا|without notice|hidden")
FEEW = r"رسوم|رسم|خصم|انخصم|يخصم|خصمو|خصموا|سحب|سحبو|سحبوا|عموله|ضريبه|اقتطاع|مبلغ"
SME = (r"منشاه|منشات|المنشات|مءسسه|موسسه|مؤسسه|مؤسسات|موسسات|سجل تجاري|السجل التجاري|تاجر|التجار|تجار|نقاط بيع|"
       r"نقطه بيع|نقاط البيع|\bpos\b|اعمال|business|merchant|حساب تجاري|حسابات تجاريه|رواتب الموظفين|متجري|محلي التجاري|شركتي")

sweeps = {
    "ESC_kw_none": f.nt.str.contains(ESC) & (f.escalation == "none"),
    "ESC_label_no_kw": ~f.nt.str.contains(ESC) & (f.escalation != "none"),
    "SHA_strong_none": f.nt.str.contains(SHA_STRONG) & (f.sharia_fee_transparency != "sharia_compliance_concern"),
    "SHA_label_no_strong": ~f.nt.str.contains(SHA_STRONG) & (f.sharia_fee_transparency == "sharia_compliance_concern"),
    "SHA_weak_only_none": ~f.nt.str.contains(SHA_STRONG) & f.nt.str.contains(SHA_WEAK) & (f.sharia_fee_transparency == "none"),
    "QUIT_kw_not_quit": f.nt.str.contains(QUIT) & ~f.churn_intent.isin(["active_quit", "considering_switch"]),
    "QUIT_label_no_kw": ~f.nt.str.contains(QUIT) & (f.churn_intent == "active_quit"),
    "HID_kw_none": f.nt.str.contains(HID) & f.nt.str.contains(FEEW) & (f.sharia_fee_transparency == "none"),
    "SME_kw": f.nt.str.contains(SME) & (f.unmet_need != "sme_merchant_tools"),
}
for name, mask in sweeps.items():
    sub = f[mask]
    print(f"{name:22s} {len(sub):5d}")
    with open(S / f"sw_{name}.txt", "w", encoding="utf-8") as fh:
        for _, r in sub.iterrows():
            k = "" if r.competitor_app_key is None else ":" + str(r.competitor_app_key)
            lab = "|".join(AB[r[h]] for h in ["friction", "churn_intent"]) + "|" + AB[r.competitor] + k + "|" + \
                  "|".join(AB[r[h]] for h in ["unmet_need", "escalation", "sharia_fee_transparency"])
            t = " ".join(r.text.split())
            fh.write(f"{r.review_uid[:10]} [{r.app_key} {r.rating}*] {lab}|amb={int(r.ambiguous)} :: {t}\n")
print("total SAMA labels:", int((f.escalation != 'none').sum()))
