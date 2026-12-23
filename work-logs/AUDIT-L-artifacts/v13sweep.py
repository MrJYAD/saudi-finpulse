"""AUDIT-L: targeted sweeps for residual v1.3 rule misses (A3, A4, A7, A8, A9) over all 4,850 final labels."""
import sys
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
upd = f.nt.str.contains(r"تحديث|التحديث|يحدث|حدثت|احدث|update")
freq = f.nt.str.contains(r"يطلب|طلب|اجبار|اجباري|يجبر|يجبرني|كل يوم|كل اسبوع|كثره|كثير|كل شوي|كل مره|دايم|دايما|دائما|كل فتره|كل شهر|متكرر")
eject = f.nt.str.contains(r"يطلعني|يخرجني|يطردني|يطرني|يقلع|يسكر|يقفل|يطلع من|خروج|يخرج")
entry = f.nt.str.contains(r"ادخل|الدخول|دخول|تسجيل|سجلت|اسجل|الرمز|كلمه المرور|كلمه السر|الرقم السري|الباسورد|نفاذ|البصمه")
superl = f.nt.str.contains(r"افضل|احسن|اسوا|اسوء|اروع|اجمل|اخس")
exper = f.nt.str.contains(r"تعاملت|استخدمت|شفت|شفته|جربت|مر علي|عرفته|في حياتي|قابلته")
group = f.nt.str.contains(r"البنوك|بنوك|غيرهم|غيركم|المحافظ|التطبيقات|كل البنوك|باقي|الثانيه|الاخري|الراجحي|الاهلي|الانماء|تابي|تمارا|برق|stc|يورباي|الرياض|البلاد")
resolved = f.nt.str.contains(r"تم الحل|تم حل|انحلت|تم حلها|حلوها|حليتو|حلوا المشكله|تعديل|انحل|تم اصلاح|تم الاصلاح|رجع المبلغ|تم استرجاع|تم ارجاع")
third = f.nt.str.contains(r"الناس|العملاء|بيفقدكم|بتخسرون|تخسرون|خسرتو|احذفوه|لا تحملونه|لاتحملونه|لا تنزلونه|لا تنزلوه|ابعدوا|انحاشوا")
sweeps = {
    "A7_crash_update": (f.friction == "app_crash_slow_bug") & upd & freq,
    "A4_crash_eject_entry": (f.friction == "app_crash_slow_bug") & eject & entry,
    "A3_pref_superlative_nogroup": (f.competitor == "prefers_this_over_competitor") & superl & ~group,
    "A3_none_superlative_group": (f.competitor == "none") & superl & exper & group,
    "A8_resolved_not_no_problem": resolved & (f.friction != "no_problem"),
    "A9_exit_third_person": f.churn_intent.isin(["active_quit", "considering_switch"]) & third,
}
for name, mask in sweeps.items():
    sub = f[mask]
    print(f"{name:32s} {len(sub):4d}")
    with open(S / f"v13_{name}.txt", "w", encoding="utf-8") as fh:
        for _, r in sub.iterrows():
            k = "" if r.competitor_app_key is None else ":" + str(r.competitor_app_key)
            lab = f"{AB[r.friction]}|{AB[r.churn_intent]}|{AB[r.competitor]}{k}|{AB[r.unmet_need]}|{AB[r.escalation]}|{AB[r.sharia_fee_transparency]}"
            fh.write(f"{r.review_uid[:10]} [{r.app_key} {r.rating}*] {lab}|amb={int(r.ambiguous)} :: {' '.join(r.text.split())}\n")
