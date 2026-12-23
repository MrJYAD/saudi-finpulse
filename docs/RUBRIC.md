# FinPulse annotation rubric: Saudi bank and fintech app reviews (v1.3, 2026-12-23)

**v1.3 (A5d):** escalation is redefined by Jyad's decision: only a complaint to SAMA or another outside authority counts, and the class `mentions_repeat_contact_or_tickets` is removed (old labels become `none`; §6). The addendum in §12 settles 10 recurring gaps with one rule each (A1–A10). Where §12 differs from an earlier section, §12 wins. No other class was added, removed or renamed. Changelog in §13.
**v1.2 (AUDIT-D):** no new classes. The six heads and every class id are unchanged, so v1.1 labels stay valid. New and rewritten tie-breaks settle the 25 gaps the annotators reported (changelog in §11). `competitor_app_key` is now one of the 18 app keys, `other`, `unnamed`, or null. The old `other:<name>` form is retired; write the name in `notes`.
**v1.1:** added friction class `credit_decision_limit` (orchestrator decision). Accepted as is: `satisfied` includes neutral reviews; Sharia covers doubts and complaints only; escalation needs at least 2 contacts or a ticket.

This rubric is binding for everyone who labels reviews: human (Jyad, `test_human`) and LLM annotators (`train_label_set`, `val`, `test_silver`).
The machine-readable version is `data/processed/labeling/label_schema.json`. If the two ever disagree, **this file wins** and the JSON must be fixed.

---

## 0. What you label

Each item contains `review_uid`, `app_key` (the app being reviewed), `rating` (1–5 stars) and `text` (the review, mostly Saudi/Gulf dialect).

Pick **exactly one class for each of the six heads**:

| # | head | question it answers |
|---|---|---|
| 1 | `friction` | What is the **main** problem the reviewer has with *this* app? |
| 2 | `churn_intent` | Is the reviewer leaving, thinking of leaving, unhappy but staying, or satisfied? |
| 3 | `competitor` | Does the reviewer compare this app with another bank/app? In whose favour? |
| 4 | `unmet_need` | Does the reviewer ask for a capability that is missing or too limited? |
| 5 | `escalation` | Has the reviewer complained, or said they will complain, to SAMA or another outside authority? |
| 6 | `sharia_fee_transparency` | Does the reviewer raise a Sharia-compliance doubt, or say fees were hidden or unclear? |

Other fields:
- `competitor_app_key`: required when `competitor` ≠ `none`, and **null** when `competitor` = `none`. Allowed values:
  - one of the 18 app keys in §8, never the reviewed app itself;
  - `other` for a named bank or app outside the 18 (put its name in `notes`, e.g. `other: wise`);
  - `unnamed` when the review only says "other banks", "another app", "غيركم", "بنك ثاني" or similar.
- `ambiguous`: `true` when (a) a careful Saudi native reader could reasonably choose a different label on at least one head, (b) the text is garbled or content-free, or (c) the text contradicts its stars. Do not set it only because the review touches a case that a v1.2 rule now settles. **You must still choose the best label on every head.** `ambiguous` is a flag, not a class.
- `notes`: optional, at most 12 English words. Never copy review text into notes.

---

## 1. General rules (apply to every head)

1. **Text over stars.** Label what the text says on every head. Stars never override a clear text signal:
   - Complaint-only text is a complaint even at 4–5★. This includes a polite bug report and "please fix it". Use churn `frustrated_staying` and set `ambiguous=true`. A 5★ review that complains about a crash still gets `friction=app_crash_slow_bug`.
   - Praise-only text at 1–2★ ("ممتاز" with 1★): `friction=no_problem`, `churn=satisfied`, `ambiguous=true`.
   - Stars decide **only** when the text carries no evaluation (a bare question, a bare feature request, content-free text) or is evenly balanced ("التطبيق تمام بس عداد الخطوات ما يشتغل"). Then 1–2★ → the negative reading, 3–5★ → the positive or neutral reading.
2. **Only label what is in the text.** Do not infer from what you know about the bank. "Tabby rejected me" says nothing about fees.
3. **Heads are independent.** One review can trigger several heads at once, e.g. a transfer failure, a SAMA complaint and a plan to leave. Fill each head on its own.
4. **This app = `app_key`.** Read every complaint as being about the reviewed app. Another bank named only as the **destination or source of a transfer** ("حولت من الراجحي وما وصل"), a card issuer or a bill ("فاتورة stc") is **not** a competitor mention.
5. **Mixed language is normal.** English words such as *app, update, OTP, transfer, login, limit, cashback, Apple Pay* and Arabizi such as *7lw, 5ara, mo zain, wallah* count like their Arabic equivalents. Spelling mistakes, missing hamzas and letter repetition ("سيييء") do not change meaning.
6. **Sarcasm and idioms.** Read the intended meaning:
   - "تطبيق يرفع الضغط" ("this app raises my blood pressure") is negative frustration.
   - "ما شاء الله تبارك الله، ثلاث أيام والتحويل ما وصل 👏" is sarcastic, so negative.
   - "حرام عليكم" means "shame on you / that's unfair". It is **not** a Sharia concern. Neither are "حرامي/حرامية" (thief), the oath "علي الحرام", or "حرام فيه النجمة" (see §7).
   - "حلال عليكم الخمس نجوم" means "you deserve 5 stars". It is **not** a Sharia mention.
   - "الله يعين", "الله المستعان" and "حسبي الله ونعم الوكيل" express resignation or anger, so negative.
   - "سلملي على X" is sarcastic ("so much for X").
   - "يفك أزمات" ("gets you out of a tight spot") is praise, usually for BNPL or instant credit.
7. **Very short / one-word reviews** ("ممتاز", "زفت", "👍👍 رائع"): use `friction=no_problem` for praise and `friction=other_problem` for unspecific negativity. Set all other heads to their none or default value (churn: `satisfied` for praise, `frustrated_staying` for negativity).
8. **Garbled, off-topic or content-free text.** This covers text with no recoverable meaning, text that is not about the app, and a fragment that slipped past the low-content filter. Label it from the stars:
   - friction `no_problem` at 3–5★, or `other_problem` at 1–2★;
   - churn `satisfied` at 3–5★, or `frustrated_staying` at 1–2★;
   - all other heads `none`, and `ambiguous=true`.
   If part of the text is readable, label that part and set `ambiguous=true`.
9. **Several issues in one review.** Use the tie-break rules of each head. If those still leave a tie, choose what the reviewer spends the most words on. If that is also even, choose the issue mentioned first.

---

## 2. `friction`: main problem (single label)

| class | Arabic name | definition |
|---|---|---|
| `login_otp_nafath_lock` | الدخول والتحقق ونفاذ وإيقاف الحساب | The reviewer cannot get in or is blocked: login fails, session expires or logs out repeatedly, no OTP/SMS/call code arrives, Nafath/Absher verification fails, device registration (توثيق الجهاز) fails, password or PIN problems, biometrics fail, an error at the sign-in step keeps them out, account frozen or suspended (including "update your ID/data" freezes), changing the registered mobile number fails. Also **account opening or registration that is refused or cannot be completed**, for any stated reason (identity check, residency, profession, age, "لا يمكن الاستمرار"). |
| `transfer_payment_card_fail` | فشل التحويل أو الدفع أو البطاقة | A **money movement** failed, was rejected, is stuck or pending, or arrived late: transfers (local, SARIE, quick/instant, international), incoming transfers or salary arriving late, bill/SADAD payments, card declined or blocked at payment, Apple Pay/mada Pay not working at a till, ATM/withdrawal problems, top-up failed, a BNPL checkout that fails **technically** (error, timeout, payment page won't load), an instalment payment that would not go through or is not recorded, adding or activating a beneficiary that fails. This applies **even if money was deducted**: "انخصم المبلغ وما وصل" is a failed transfer. |
| `app_crash_slow_bug` | أعطال التطبيق والبطء والأخطاء التقنية | The app itself misbehaves without a specific transaction or login being the point: crashes, freezes, won't open, very slow, error messages, a broken update (including vague "bad since the update"), blank screens, features that throw errors, the app sending you to a browser, web page or app store instead of working, incompatibility with the phone or OS (Huawei, root/jailbreak detection, "لا يعمل خارج السعودية"), plain "التطبيق لا يعمل" and "فيه مشكلة في التطبيق، أصلحوها". |
| `fees_charges_refund` | الرسوم والخصومات والاسترداد | The transaction went through but the reviewer disputes **money taken or owed**: fees, commissions, VAT, late-payment fees and collection fines, profit/interest rates, a wish to lower or remove a fee, double or unauthorised deductions, money stolen or fraudulently taken (hack, scam merchant), a refund for a returned or cancelled purchase not processed, promised cashback not credited. |
| `credit_decision_limit` | رفض التمويل أو التقسيط أو تخفيض الحد | A **credit decision** went against the reviewer: a BNPL or finance application/order was rejected ("تم رفض طلبك", "غير مؤهل"), eligibility was refused despite a clean credit record, a credit/BNPL limit is too low, was reduced, frozen, or not raised (including a polite "ياليت ترفعون الحد"), a large down payment was demanded, a BNPL/finance account or its purchasing was suspended for payment or credit reasons, or a finance request was not approved. This covers credit/BNPL/finance decisions only. Transfer or spending limits belong elsewhere (tie-break 8). |
| `customer_service_unresolved` | خدمة العملاء وعدم حل المشكلة | The complaint is **about the support experience itself**: no answer, long waits, rude or unhelpful agents, IVR or chat-bot problems, being bounced between channels, "they promised and nothing happened", branch staff. Use this when no specific product failure is described, **or** when the failure is mere background and the reviewer's anger is about the service. |
| `feature_missing_request` | ميزة ناقصة أو طلب إضافة | The main point is that something is **absent, was removed, or is requested**: "ليش ما فيه…", "ياليت تضيفون…", "شالوا خدمة…", a feature the old app had that the new one lacks, a transfer/withdrawal/spending limit or a minimum/maximum amount that is too restrictive by design (credit/BNPL limits → `credit_decision_limit`), wishes about BNPL product terms (more months, longer grace period, more stores). Works the same in positive reviews ("ممتاز بس ناقصه آبل باي"). |
| `other_problem` | مشكلة أخرى أو غير محددة | A problem exists but is not covered above, **or** the negativity is unspecific: "تطبيق سيء", "زفت", "تجربة سيئة", "فيه مشاكل كثير", sarcasm with no stated cause. Also: complaints about the new design/UX and preferring the old app, cards or SIMs ordered but not delivered or not issued, debt-collection practices, branch or policy issues, KYC/ID requests the reviewer objects to, security or privacy worries, marketing SMS and pop-ups, non-financial religious objections (music, images). |
| `no_problem` | لا توجد مشكلة | Praise, thanks, prayers, neutral statements or questions with no complaint: "ممتاز", "الله يعطيكم العافية", "كيف أفعّل البطاقة؟", "هل هو حلال؟". |

**Tie-breaks (friction)**
1. **Crash during an operation.** Say "the app crashed during a transfer". If the review says or implies **the transfer or payment failed, didn't arrive, couldn't be made, or money is stuck**, label `transfer_payment_card_fail`. If the app just crashes or freezes at the transfer screen and nothing is said about the money, label `app_crash_slow_bug`. A form field that does not work, with nothing said about money, is `app_crash_slow_bug`.
2. **Freeze vs login (v1.2).** Decide by what fails:
   - The app won't open, closes, freezes, spins or is slow, at any screen including the login screen → `app_crash_slow_bug`.
   - Authentication itself fails → `login_otp_nafath_lock`. This covers:
     - a password or PIN that is rejected;
     - an OTP, SMS or call code that does not arrive;
     - a Nafath, Absher, biometric or device-registration failure;
     - "انتهت الجلسة", or being logged out to the login screen again and again ("يسجل خروج", "خروج تلقائي" plus the login screen);
     - an error shown at the sign-in step that keeps the reviewer out ("خطأ في الشبكة" when entering the phone number, "Internal Server Error" after login).
   - "يطلعني/يخرجني من التطبيق" on its own → `app_crash_slow_bug`. Use `login_otp_nafath_lock` instead if it sends them back to the login screen. If you cannot tell, use `app_crash_slow_bug` with `ambiguous=true`.
   - "ما أقدر أدخل" with no detail → `login_otp_nafath_lock`. Errors on entering and ejection right after login: §12 A4.
3. **Failed transaction vs fees/refund.** The operation did not happen or is stuck: `transfer_payment_card_fail` ("انخصم المبلغ وما انعمل الطلب" included). The operation happened but the amount or charge is wrong, or a refund of a completed, returned or cancelled purchase is missing: `fees_charges_refund`.
4. **Product problem + "and customer service didn't help"** → label the product problem. Use `customer_service_unresolved` only when service is the core complaint. (Since v1.3 repeated contacts are not labeled on any head; escalation is only a complaint to an outside authority.)
5. **A complaint plus a request** ("transfers fail, and please add Apple Pay") → label the complaint in `friction` and put the request in `unmet_need`. If the only problem is that something is absent, limited or removed, use `feature_missing_request`. "Please fix it" / "حلوا المشكلة" is not a request for a capability.
6. **A minor problem inside praise** ("ممتاز بس أحياناً يعلق") → still label the problem (`app_crash_slow_bug`). Churn will usually be `satisfied`.
7. **Credit decision vs technical checkout failure.** A rejection or limit decision ("رفضوني", "تم رفض الطلب", "غير مؤهل", "نزلوا الحد", "ما رفعوا الحد", "فوق ٢٠٠ ما يقبل") → `credit_decision_limit`. A checkout that **errors technically** ("أجي أدفع بتابي في المتجر ويطلع خطأ", "صفحة الدفع ما تفتح") → `transfer_payment_card_fail`. If you can't tell whether it was a decline or an error, choose `credit_decision_limit` when the words رفض/مرفوض/غير مؤهل appear or an amount threshold is named, otherwise `transfer_payment_card_fail`.
8. **Which limit?** Credit, BNPL, or finance limit (how much they will lend) → `credit_decision_limit`. Transfer, withdrawal or spending limit, or a minimum/maximum amount (minimum top-up of 100 SAR, daily cap) → `feature_missing_request`, with unmet_need=`limits_bills_autopay_controls`.
9. **`credit_decision_limit` vs `fees_charges_refund`.** The complaint is about **being refused or limited** → `credit_decision_limit`, even when a down payment was involved. Only when the anger is about **money taken and not returned** after a rejected order ("رفضوا الطلب وخصموا الدفعة الأولى وللحين ما رجعت") → `fees_charges_refund`. Late fees, processing fees, or interest on an approved plan are always `fees_charges_refund`.
10. **`credit_decision_limit` vs `customer_service_unresolved`.** Rejection or limit cut + "support couldn't explain why / didn't help" → `credit_decision_limit`, because the decision is the root cause. Use `customer_service_unresolved` only if the review is about the support interaction and the credit decision is not stated as the problem.
11. **BNPL limit vs BNPL terms (v1.2).** Anything about *this reviewer's* limit or acceptance goes to `credit_decision_limit`: too low, cut, frozen, not raised, a polite "ياليت ترفعون الحد", or a down payment demanded. Wishes about the product's general terms go to `feature_missing_request`: more months ("خلوها ٦ شهور"), a longer grace period, more stores, new products. In both cases unmet_need=`instant_finance_bnpl` when they ask for more.
12. **Account blocked: credit or access? (v1.2)**
    - A BNPL/finance account, or its purchasing, suspended because of late payment, a credit review or "risk" → `credit_decision_limit`.
    - Access blocked (cannot log in, or frozen for ID expiry, KYC, "update your data" or security) → `login_otp_nafath_lock`.
    - Reason not stated: `credit_decision_limit` in a BNPL app where purchases are blocked, otherwise `login_otp_nafath_lock`.
13. **Old vs new version, forced migration (v1.2).** Label the concrete symptom:
    - won't open, crashes or is slow → `app_crash_slow_bug`;
    - cannot log in or register on the new app → `login_otp_nafath_lock`;
    - a feature the old app had is gone → `feature_missing_request`, with unmet_need = that feature's class;
    - a transfer fails → `transfer_payment_card_fail`.
    Vague negativity about an update ("سيء بعد التحديث", "التحديث الأخير زبالة") → `app_crash_slow_bug`. Design or layout complaints, or a preference for the old app with no functional symptom ("القديم أحسن", "التصميم الجديد معقد", being forced onto the new app) → `other_problem`.
14. **Beneficiaries (v1.2).**
    - Adding or activating a beneficiary fails (an error, the name is rejected, it never activates) → `transfer_payment_card_fail`.
    - The beneficiary OTP does not arrive → `login_otp_nafath_lock`.
    - The waiting period, or verification at every transfer, is itself the complaint (it works as designed) → `other_problem`, with unmet_need=`limits_bills_autopay_controls`.
15. **Account opening (v1.2).** A refused or uncompletable account opening, whatever the stated reason, → `login_otp_nafath_lock`. Set unmet_need=`other_need` only when the reviewer asks for eligibility to be extended ("افتحوا للمقيمين", "ليش ما يقبل المقيم؟"). An onboarding that merely asks for too much, with no failure, → `other_problem`. Onboarding that fails because the app crashes: §12 A5.
16. **Cards and SIMs not delivered (v1.2).**
    - A card, card PIN or SIM ordered through the app that has not arrived, is late, or whose issuance or application is stuck → `other_problem`, unmet_need `none`.
    - No option to order a card exists in the app → `feature_missing_request` + `cards_cashback_rewards`.
    - A card that exists but is declined or blocked at payment → `transfer_payment_card_fail`.
17. **Debt collection (v1.2).** Harassing collection calls or messages, threats, or contacting relatives or the employer → `other_problem`. If the anger is about the late fee or fine itself → `fees_charges_refund`.
18. **Fee-reduction wishes (v1.2).** "خفضوا الرسوم", "ياليت تلغون العمولة" → `fees_charges_refund` (the fee is the problem), not `feature_missing_request`. The unmet_need class follows §5.
19. **Generic problem statements (v1.2).** A defect report without details ("فيه مشكلة في التطبيق، أصلحوها") → `app_crash_slow_bug`. A general verdict ("سيء", "فاشل", "فيه مشاكل كثير", "أسوأ تطبيق") → `other_problem`.

**Examples (paraphrased dialect)**
- `login_otp_nafath_lock`: "كل ما ادخل يطلب رمز التحقق والرسالة ما توصل" · "نفاذ يعلق وما اقدر اوثق الجهاز الجديد" · "وقفوا حسابي يقولون حدث بياناتك وحدثتها ولسا موقوف" · "يقول لي انتهت الجلسة كل دقيقة" · "رفضوا يفتحون لي حساب لأني مقيم، ياليت تسمحون للمقيمين"
- `transfer_payment_card_fail`: "حولت لأخوي من أمس وللحين معلقة" · "البطاقة ترفض في الكاشير وفيها رصيد" · "سداد الفاتورة يطلع عملية غير ناجحة وانخصم المبلغ" · "أبل باي وقف فجأة ما يقبل" · "أضيف مستفيد ويرفض الاسم"
- `app_crash_slow_bug`: "بعد التحديث الأخير التطبيق يقفل لحاله" · "بطيء مرة ياخذ دقيقة عشان يفتح" · "ما يشتغل على جوالي الهواوي" · "شاشة بيضا وبعدين يطلع خطأ غير معروف" · "كل ما أفتحه يوديني للمتصفح"
- `fees_charges_refund`: "خصموا علي رسوم تأخير وأنا مسدد بوقتها" · "رجعت الطلب للمتجر وللحين ما رجعوا فلوسي" · "عمولة التحويل الدولي غالية بشكل" · "انسحب من حسابي مبلغ ما اعرف وش هو"
- `credit_decision_limit`: "سجلي الائتماني نظيف وكل مرة يرفضون الطلب" · "نزلوا حدي من ٢٥٠٠ إلى ٥٠٠ بدون سبب وأنا ملتزم بالسداد" · "يقول غير مؤهل حالياً، طيب ليش؟" · "صار لي سنة أسدد بوقتها وما رفعوا الحد"
- `customer_service_unresolved`: "خدمة العملاء ما يردون، ساعة انتظار وبالأخير يقفل الخط" · "كل موظف يقول كلام، ومحد حل مشكلتي" · "الشات الآلي ما يفهم ولا فيه موظف"
- `feature_missing_request`: "ليش ما فيه تحويل دولي؟" · "ياليت تضيفون خاصية تقسيم الفاتورة" · "شلتوا خدمة شحن الشريحة ليش؟" · "رائع بس نبي الوضع الليلي" · "الحد الأدنى للشحن ١٠٠ ريال، كيف لو معي ٥٠؟"
- `other_problem`: "أسوأ بنك تعاملت معه" · "تطبيق يرفع الضغط" · "التصميم الجديد معقد ومو مريح" · "كل يوم رسائل دعائية مزعجة" · "طلبت بطاقة من شهر وما وصلت"
- `no_problem`: "ممتاز وسهل الاستخدام" · "الله يوفقكم، خدمة سريعة" · "أفضل تطبيق أقساط" · "كيف اطلع كشف حساب؟"

---

## 3. `churn_intent` (single label)

| class | Arabic name | definition |
|---|---|---|
| `active_quit` | ترك فعلي أو قرار نهائي | **Explicit** first-person departure, done or firmly decided: deleted the app, closed or will close the account, moved salary or money out, "last time I deal with them", "goodbye". A firm future statement ("بسكر حسابي بكرة", "بحذفه", "بسدد آخر قسط وأحذفه") counts. |
| `considering_switch` | يفكر في الانتقال | Departure is possible but not decided: conditional threats ("إذا ما صلحتوه بحذفه", "رجعوها ولا بتخسرونا"), "I'm thinking of moving", "looking for an alternative", "if it weren't for X I'd leave", "seems I'll delete it", "time to find another bank?". |
| `frustrated_staying` | مستاء ولكن باقٍ | The dominant tone is dissatisfaction, with **no** signal of leaving. This is the default for complaint reviews, polite ones included. Includes "لا أنصح به" (advice to others), regret ("ندمت إني فتحت حساب"), resignation ("الله يعين"), and being locked in ("مجبور عليه عشان الراتب"). |
| `satisfied` | راضٍ | Positive or neutral overall: praise, thanks, a neutral question, a bare feature request at 3–5★, or a positive review with a small remark. |

**Tie-breaks (churn)**
1. Explicit action beats intention: if the review says "deleted it" and "thinking of moving", label `active_quit`.
2. Deleting only the **app** while staying with the bank ("حذفت التطبيق وصرت أروح الفرع") is still `active_quit`. We measure app churn.
3. **Reinstalling is not leaving.** "حذفته ونزلته من جديد", "مسحته ورجعته", "حذفت التطبيق وحملته" are troubleshooting steps, **not** churn. Use the review's tone instead. Only a deletion without a reinstall counts.
4. "لا أنصح به" on its own → `frustrated_staying`. Advice to others is not the writer's own exit.
5. Mostly-positive review with a minor complaint → `satisfied`. Complaint-dominant review → `frustrated_staying`. Evenly balanced → use the stars (§1 rule 1).
6. Moving **to** this app from another one ("تركت البنك الفلاني وجيت هنا") is not churn from this app. Usually `satisfied`.
7. **Short exit phrases (v1.2).** Use `active_quit` only when the phrase is clearly the reviewer's own departure: "آخر مرة أتعامل معكم", "أول وآخر تجربة", "وداعاً" or "باي باي" closing a complaint, "الله لا يردني لكم". "آخر مرة" that dates an event ("آخر مرة حولت…") is not churn. A bare sign-off whose meaning is unclear → `active_quit` + `ambiguous=true`.
8. **Conditional vs firm (v1.2).** "If/otherwise" forms ("وإلا بنقل", "ولا بتخسرونا", "إذا استمرت المشكلة بلغي تعاملي") → `considering_switch`. Hedged statements ("شكلي بحذفه") → `considering_switch`. A plain future statement ("بحذفه بعد ما أسترد فلوسي") → `active_quit`.
9. **v1.3:** problems already resolved → §12 A8; third-person or generalized exit remarks → §12 A9.

**Examples**
- `active_quit`: "حذفته وارتحت" · "نقلت راتبي لبنك ثاني والله ما ارجع" · "قفلت الحساب، آخر مرة أتعامل معكم" · "بسحب فلوسي كلها وأسكر الحساب"
- `considering_switch`: "إذا استمر الوضع كذا بغير البنك" · "قاعد أدور بديل صراحة" · "لولا إن راتبي ينزل هنا كان تركته" (the reviewer is signalling exit, so this is not just lock-in) · "فكرت أنقل على الإنماء"
- `frustrated_staying`: "تطبيق سيء والتحديث خربه" · "لا أنصح فيه أبداً" · "الله يعين، كل شهر نفس المشكلة" · "مجبورين عليه وش نسوي" · "بعد التحديث ما أقدر أسجل دخول، أرجو الحل" (5★)
- `satisfied`: "ممتاز ما شاء الله" · "سهل وسريع بس ودي يضيفون الوضع الليلي" · "متى ينزل الكاش باك؟"

---

## 4. `competitor` (single label + `competitor_app_key`)

| class | Arabic name | definition |
|---|---|---|
| `praises_or_moving_to_competitor` | يمدح منافساً أو ينتقل إليه | Another bank/app (named, or "other banks") is described as **better**, or the reviewer has moved, is moving, or is thinking of moving to it. Includes parity statements ("البنوك الثانية عندها هالخدمة وأنتم لا", "زي تابي") and "this app is worse/pricier than the others". |
| `prefers_this_over_competitor` | يفضّل هذا التطبيق على المنافس | This app is described as better than another app or bank (an explicit comparison), or the reviewer moved **from** another one to this app. |
| `none` | لا يوجد | No comparison. This includes **mere mentions** of another bank (as a transfer destination or source, salary bank, card issuer), merchants (noon, Shein, Jarir), payment rails (mada, SADAD, SARIE, Apple Pay), government apps (Absher, Nafath, Tawakkalna), telecom bills ("فاتورة stc"), sports clubs ("الأهلي", "الهلال"), and generic superlatives with no comparison set ("أفضل بنك"). |

**Rules**
- `competitor_app_key` must be filled whenever the class ≠ `none` and must be null when it is `none` (format in §0). Aliases are matched with `data/processed/aliases/aliases.csv`; remittance brands missing from it: §12 A10. Watch the traps: "تبي" means "you want", not Tabby. "الأهلي" can be the football club. "البلاد"/"الجزيرة"/"الرياض"/"العربي" are often ordinary words. "STC" alone may be the telecom company.
- **Own-brand names are not competitors.** In an SNB review, "سامبا"/"الأهلي" refers to SNB's own legacy brands. In a SAB review, "الأول"/"ساب" is SAB itself. In an stc bank review, "stc pay" is the same app's old name. In a urpay review, "يور باي" is itself. "The previous app" of the same bank is not a competitor either.
- Mixed comparison (better on one point, worse on another): choose the side the reviewer leans to. If they say they are leaving, choose `praises_or_moving_to_competitor`.
- "switching to STC Pay" / "نقلت على stc" → `praises_or_moving_to_competitor`, key `stc_bank`. The churn head is labeled independently (here `active_quit`).
- Several competitors named: choose the first **named** one presented as better, and mention the others in `notes`.
- **Superlatives are not comparisons (v1.2).** "أفضل بنك", "أحسن تطبيق", "من أفضل البنوك", "رقم واحد" → `none`. Only an explicit comparison set counts: "أفضل من البنوك الثانية", "أحسن من الراجحي", "جربت بنوك كثيرة وهذا أحسنها", "تركت X وجيت هنا" → `prefers_this_over_competitor`. Superlatives with an experience clause ("أفضل بنك تعاملت معه"): §12 A3.
- **Parity requests count (v1.2).** "مثل بعض البنوك", "زي تابي عندهم ١٢ شهر", "كل البنوك فيها أبل باي إلا أنتم" → `praises_or_moving_to_competitor` (the key, or `unnamed`), plus the unmet_need class. "حتى البنوك الثانية نفس الشي" / "كلهم سوا" → `none`.
- **Moving to an unnamed provider (v1.2).** "بنقل لبنك ثاني", "أشوف لي بنك ثاني", "أتعامل مع بنك أفضل منه", "أدور بديل" → `praises_or_moving_to_competitor`, key `unnamed`. Churn is labeled separately. Deleting or closing with no other provider mentioned → `none`.
- **"Worse than the others" counts (v1.2).** "أغلى من باقي المحافظ", "أعلى رسوم محلياً", "استخدمت محافظ كثير وما صارت معي إلا معكم" → `praises_or_moving_to_competitor`, key `unnamed`.

**Examples**
- `praises_or_moving_to_competitor` (key): "تطبيق الراجحي أسرع منكم بمراحل" (`al_rajhi`) · "حولت كل شغلي على stc bank" (`stc_bank`) · "تمارا تعطيك حد أعلى من تابي" in a tabby review (`tamara`) · "كل البنوك فيها أبل باي إلا أنتم" (`unnamed`) · "نقلت على Wise" (`other`, notes `other: wise`)
- `prefers_this_over_competitor`: "أحسن من تابي بمراحل" in a tamara review (`tabby`) · "تركت الأهلي وجيت للإنماء وما ندمت" in an alinma review (`snb`) · "أفضل من كل البنوك اللي جربتها" (`unnamed`)
- `none`: "التحويل للراجحي ما وصل" (destination) · "اشتريت من نون بتمارا" · "نفاذ ما يشتغل" · "الأهلي فاز اليوم 😂" · "أفضل بنك بالمملكة"

---

## 5. `unmet_need` (single label)

The reviewer **asks for, wishes for, or complains about the absence or limitation of** a capability. A failure of a feature that exists (a transfer that failed, an option that disappears until you reinstall) is **not** an unmet need. Put that in `friction`.

| class | Arabic name | definition |
|---|---|---|
| `instant_finance_bnpl` | تمويل فوري أو تقسيط | Instant loans or financing, BNPL/instalments, **higher credit or BNPL limits**, more instalments or longer terms, a longer grace period, a smaller down payment, more merchants accepting it, quicker or easier approval, new financed products. |
| `cheaper_fx_international_transfer` | تحويل دولي أو صرف أرخص | International transfers: availability, cost, speed, FX rate, more countries or currencies (including "رجعوا دولة اليمن"), multi-currency wallets, travel FX fees, international beneficiaries. |
| `cards_cashback_rewards` | البطاقات والكاش باك والمكافآت | Card products (virtual/physical/credit, card design, card fees), Apple Pay / Google Pay / Samsung Pay / mada Pay and other tap-to-pay support, cashback (including restoring a cut cashback rate), points, rewards, offers, discounts. |
| `limits_bills_autopay_controls` | الحدود والفواتير والدفع التلقائي والتحكم | **Domestic money movement and account controls:** transfer, withdrawal or spending limits (not credit limits), minimum/maximum amounts, domestic transfer fees and speed, wallet top-up methods (card, SADAD, bank transfer, cash deposit or ATM), salary crediting time, domestic-worker salary payments, bill/SADAD billers, scheduled or standing payments, auto-pay, beneficiary management, card freeze/controls, notifications, statements, IBAN letters and exports. |
| `sme_merchant_tools` | أدوات المنشآت والتجار | Business accounts and business apps, merchant/POS acceptance, invoicing, business payroll, commercial-registration services, payment links for sellers. |
| `other_need` | احتياج آخر | Any other explicit request: dark mode/themes, English language, Huawei/AppGallery version, savings goals or jars, investments or stocks, widgets, support channels (WhatsApp, live chat), automatic ID update, removing an authentication step, account-opening eligibility, better design. |
| `none` | لا يوجد | No need expressed. |

**Tie-breaks (unmet_need)**
- Choose the need the review emphasises. If equal, choose the first one mentioned.
- "The daily limit is too low" → `limits_bills_autopay_controls`. "My Tabby limit is too low, raise it" → `instant_finance_bnpl`.
- A complaint that a fee is high is **not** a need for cheaper service. Use `none`, with friction=`fees_charges_refund`. The exception is when it is phrased as a wish. Then the class follows the product whose fee it is:
  - international fees → `cheaper_fx_international_transfer` ("ياليت تخفضون رسوم التحويل الدولي");
  - domestic transfer fees → `limits_bills_autopay_controls`;
  - card fees → `cards_cashback_rewards`;
  - BNPL and finance fees → `instant_finance_bnpl` (§12 A1);
  - anything else → `other_need`.
- An implied need counts if it is unmistakable: "ليش ما فيه كاش باك مثل البنوك الثانية" → `cards_cashback_rewards`. A limitation complaint about a product's terms counts too ("مهلة السداد قصيرة", "يدفعك نص المنتج" → `instant_finance_bnpl`; "التوثيق عند كل تحويل مزعج" → `limits_bills_autopay_controls`).
- **"Bring back the old version/design" (v1.2)** is not a capability: `none`, unless a specific feature is named ("رجعوا أيقونة أسعار الصرف" → `cheaper_fx_international_transfer`).
- "Please fix it" is not a need: `none`.

**Examples**
- `instant_finance_bnpl`: "ياليت تزودون الحد" (BNPL) · "نبي تمويل فوري بدون ما نروح الفرع" · "ليش التقسيط على ٤ بس؟ خلوها ٦"
- `cheaper_fx_international_transfer`: "نبي تحويل دولي للهند" · "سعر الصرف عندكم غالي مرة، خلوه مثل غيركم" · "رجعوا التحويل لليمن الله يخليكم"
- `cards_cashback_rewards`: "متى تنزلون بطاقة ائتمانية؟" · "نبي كاش باك على المشتريات" · "ضيفوا أبل باي" · "ادعموا سامسونج باي"
- `limits_bills_autopay_controls`: "الحد اليومي للتحويل قليل" · "ياليت فيه خاصية دفع الفواتير تلقائي" · "أبي أقدر أوقف البطاقة من التطبيق" · "ضيفوا سداد لشحن المحفظة" · "ياليت تلغون رسوم التحويل للبنوك المحلية"
- `sme_merchant_tools`: "متى تفتحون حسابات للمؤسسات؟" · "نبي نقاط بيع للمحلات الصغيرة"
- `other_need`: "ضيفوا الوضع الليلي" · "نبي نسخة للهواوي" · "ودي بخاصية الادخار" · "ياليت فيه واتساب للاستفسارات"

---

## 6. `escalation` (single label) — redefined in v1.3 (decided by Jyad)

Escalation means **going to SAMA or another outside authority to report or complain, nothing else.** Contact with the bank itself, however often, is not escalation. The v1.1–v1.2 class `mentions_repeat_contact_or_tickets` is removed; every old label with it becomes `none`.

| class | Arabic name | definition |
|---|---|---|
| `mentions_sama_or_formal_complaint` | ذكر ساما أو شكوى رسمية | The reviewer **reports, has filed, or explicitly says they will file** a complaint with SAMA or another **outside authority**: SAMA / SAMA Care / البنك المركزي / ساما / مؤسسة النقد, the Ministry of Commerce or consumer protection (حماية المستهلك), the police or public prosecution, a court or lawsuit (دعوى، قضية, also "through a lawyer"), or "الجهات المختصة/الرسمية". An announced complaint counts even when conditional, as long as it names the body ("إذا ما رجعتوا فلوسي بشتكي لساما"). |
| `none` | لا يوجد | Everything else. This includes **all contact with the bank itself**: calls, chats, branch visits, emails, tickets, request or complaint numbers, and a complaint lodged with no outside body named ("رفعت شكوى", "قدمت بلاغ", "عندي رقم شكوى"), whether or not it solved the problem. |

**Tie-breaks (v1.3)**
1. **The outside body must be named** or unmistakable (ساما, البنك المركزي, مؤسسة النقد, حماية المستهلك, وزارة التجارة, الشرطة, النيابة, محكمة/دعوى/قضية/محامي, الجهات المختصة). A complaint or threat with no body named ("بشتكي عليكم", "برفع عليكم شكوى", "وين أقدر أشتكي عليهم؟") → `none`.
2. **The reviewer's own complaint only:** done, in progress, or announced (also conditionally). Urging others to complain ("اشتكوا عليهم في ساما"), a rhetorical or sarcastic mention ("وين ساما عنكم؟", "سلملي على حماية المستهلك"), the bank telling the reviewer to go to SAMA, and SAMA named for any other reason (licensing, regulations, fee rules) → `none`.
3. A threat only to call customer service ("بكلم خدمة العملاء") → `none`.

**Examples**
- `mentions_sama_or_formal_complaint`: "رفعت عليكم شكوى في ساما" · "بشتكي للبنك المركزي إذا ما رجعتوا فلوسي" · "رحت حماية المستهلك" · "إذا ما انحلت برفع دعوى" · "OTP ما يوصل، كلمتهم ٣ مرات، بشتكي لساما"
- `none`: "التطبيق يعلق" · "كلمت خدمة العملاء وحلوها بسرعة، شكراً" · "اتصلت خمس مرات وكل مرة يقولون ٤٨ ساعة" · "عندي رقم بلاغ من شهر ومحد رد" · "رفعت شكوى وللحين ما وصلت الحوالة" · "بشتكي عليكم" · "وين ساما عنكم؟"

---

## 7. `sharia_fee_transparency` (single label)

| class | Arabic name | definition |
|---|---|---|
| `sharia_compliance_concern` | تساؤل أو قلق شرعي | Doubt, question or complaint about the Sharia compliance **of the financial product**: riba/interest ("فيه ربا؟", "فوايد ربوية"), late fees framed as riba, "هل هو حلال؟", the Sharia board, tawarruq/murabaha doubts, prize draws called gambling (قمار/ميسر), "معاملة محرمة". |
| `hidden_or_unclear_fees` | رسوم مخفية أو غير واضحة | Fees or deductions **by the bank/app** that were **not disclosed, unexpected, or unexplained**: "رسوم مخفية", "خصموا بدون ما يعلمونا", "يخصمون من تحت لتحت", "ما أدري وش هالمبلغ المخصوم", fine print, "قالوا بدون فوايد وطلع فيه رسوم". |
| `none` | لا يوجد | Neither. This includes **clearly disclosed but expensive** fees ("الرسوم غالية", "سرقة" with no sign of surprise), religious courtesy phrases ("جزاكم الله خير", "ما شاء الله"), idioms (§1 rule 6), positive Sharia mentions without doubt ("تطبيق إسلامي ممتاز", "بدون فوائد"), non-financial religious objections (music, images), and deductions the reviewer blames on a hack or scam. |

**Tie-breaks**
1. If both apply, choose the one the reviewer stresses. If it is truly even, choose `sharia_compliance_concern` (the rarer class).
2. "Fees are high" alone → `none`, while friction=`fees_charges_refund`. "Fees are high **and** they never told us" → `hidden_or_unclear_fees`. `hidden_or_unclear_fees` needs a sign that the charge was not disclosed or not expected: بدون علم, فجأة, ما وضحوا, ما أدري وش هو. Calling a fee "theft" or "too high" is not enough on its own.
3. **Late fee + riba (v1.2).** Friction `fees_charges_refund`, sharia `sharia_compliance_concern`. A riba or halal doubt with no fee dispute: friction `no_problem` if it is a question or sits inside praise ("ممتاز بس هل هو حلال؟"), `other_problem` if it is a complaint ("تطبيق ربوي لا تستخدموه"). A riba objection to a fee clause when no fee was charged: §12 A2.
4. **Idioms vs rulings (v1.2).** Count a Sharia concern only when a ruling is invoked: ربا, ربوي, فوائد ربوية, محرم شرعاً, حلال؟, فتوى, الهيئة الشرعية, or "حرام" attached to interest or to the ruling on a transaction. A bare "هالرسوم حرام" with no religious framing → `none` + `ambiguous=true`.
5. **Non-financial religious objections (v1.2)** ("فيه موسيقى", images, ads) → `none`. Use friction `other_problem` if it is the complaint.
6. **Fraud vs hidden fee (v1.2).** A deduction the reviewer blames on a hack or a scam merchant → `none` (friction `fees_charges_refund`). A deduction blamed on the bank/app with no explanation → `hidden_or_unclear_fees`.

**Examples**
- `sharia_compliance_concern`: "رسوم التأخير هذي ربا صريح" · "أحد يعرف هل التطبيق مجاز شرعياً؟" · "يقولون إسلامي بس فيه فوائد"
- `hidden_or_unclear_fees`: "خصموا مني ٢٥ ريال وما فيه أي توضيح" · "قالوا مجاني وبعدين طلعت رسوم شهرية" · "التطبيق ما يوضح الرسوم إلا بعد التحويل"
- `none`: "رسوم التحويل الدولي غالية" · "حرام عليكم، التطبيق علق ثلاث أيام" · "الله يجزاكم خير، خدمة رائعة" · "انخصم مبلغ وأنا ما اشتريت، هل هو اختراق؟"

---

## 8. App keys (for `competitor_app_key`)

`al_rajhi` Al Rajhi · `snb` SNB AlAhli (incl. NCB, Samba) · `riyad` Riyad Bank · `alinma` Alinma · `sab` SAB (incl. Alawwal / الأول) · `bsf` Banque Saudi Fransi · `stc_bank` stc bank (incl. stc pay) · `urpay` urpay · `d360` D360 · `tabby` Tabby · `tamara` Tamara · `barq` Barq · `tiqmo` tiqmo · `anb` Arab National Bank · `albilad` Bank Albilad · `aljazira` Bank AlJazira · `saib` Saudi Investment Bank · `vision_bank` Vision Bank.
A named bank or app outside the 18: `other`, with the name in `notes` (e.g. `other: wise`, `other: alinma pay`, `other: mispay`). Unnamed ("other banks"): `unnamed`. No competitor: null.

---

## 9. Edge-case table (quick reference)

| text (paraphrased) | friction | churn | competitor | unmet_need | escalation | sharia_fee |
|---|---|---|---|---|---|---|
| "التطبيق قفل وأنا أحول والمبلغ انخصم وما وصل" | transfer_payment_card_fail | frustrated_staying | none | none | none | none |
| "التطبيق يقفل كل ما أفتح صفحة التحويل" | app_crash_slow_bug | frustrated_staying | none | none | none | none |
| "نقلت على STC Pay وارتحت" | other_problem | active_quit | praises_or_moving (stc_bank) | none | none | none |
| "تطبيق يرفع الضغط" | other_problem | frustrated_staying | none | none | none | none |
| "ممتاز" (1★) | no_problem (+ambiguous) | satisfied | none | none | none | none |
| "very bad app ما يفتح" | app_crash_slow_bug | frustrated_staying | none | none | none | none |
| "OTP ما يوصل، كلمتهم ٣ مرات، بشتكي لساما" | login_otp_nafath_lock | frustrated_staying | none | none | mentions_sama | none |
| "رسوم التأخير ربا" | fees_charges_refund | frustrated_staying | none | none | none | sharia_compliance_concern |
| "ممتاز بس ضيفوا أبل باي" | feature_missing_request | satisfied | none | cards_cashback_rewards | none | none |
| "الراجحي أحسن منكم في كل شي" | other_problem | frustrated_staying | praises_or_moving (al_rajhi) | none | none | none |
| "حولت من الراجحي للإنماء وتأخر" (alinma review) | transfer_payment_card_fail | frustrated_staying | none | none | none | none |
| "حرام عليكم وقفتوا حسابي بدون سبب" | login_otp_nafath_lock | frustrated_staying | none | none | none | none |
| "رفضوا طلبي وسجلي نظيف" (tabby) | credit_decision_limit | frustrated_staying | none | none | none | none |
| "إذا ما رجعتوا فلوسي بسكر الحساب" (after a refund issue) | fees_charges_refund | considering_switch | none | none | none | none |
| "بعد التحديث ما أقدر أسجل دخول، أرجو الحل" (5★) | login_otp_nafath_lock | frustrated_staying (+ambiguous) | none | none | none | none |
| "يعلق عند شاشة الدخول" | app_crash_slow_bug | frustrated_staying | none | none | none | none |
| "كل ما أدخل يقول انتهت الجلسة ويرجعني للدخول" | login_otp_nafath_lock | frustrated_staying | none | none | none | none |
| "سيء بعد التحديث، رجعوا القديم" | app_crash_slow_bug | frustrated_staying | none | none | none | none |
| "التصميم الجديد معقد، القديم أحسن" | other_problem | frustrated_staying | none | none | none | none |
| "رفضوا يفتحون لي حساب لأني مقيم، ياليت تسمحون للمقيمين" | login_otp_nafath_lock | frustrated_staying | none | other_need | none | none |
| "طلبت بطاقة من شهر وما وصلت" | other_problem | frustrated_staying | none | none | none | none |
| "ممتاز بس ياليت ترفعون الحد" (tabby) | credit_decision_limit | satisfied | none | instant_finance_bnpl | none | none |
| "ياليت تخلونها ٦ شهور" (tabby, 5★) | feature_missing_request | satisfied | none | instant_finance_bnpl | none | none |
| "ممتاز، ضيفوا طباعة الآيبان مثل البنوك الثانية" | feature_missing_request | satisfied | praises_or_moving (unnamed) | limits_bills_autopay_controls | none | none |
| "أفضل بنك" | no_problem | satisfied | none | none | none | none |
| "إذا استمرت المشكلة بشوف لي بنك ثاني" | (the problem) | considering_switch | praises_or_moving (unnamed) | none | none | none |
| "صار لي ساعة أتصل على الدعم ومحد يرد" | customer_service_unresolved | frustrated_staying | none | none | none | none |
| "حولت ١٠٠٠ وما وصلت، رفعت شكوى ولا فيه رد" | transfer_payment_card_fail | frustrated_staying | none | none | none (v1.3) | none |
| "ياليت تلغون رسوم التحويل للبنوك المحلية" (4★) | fees_charges_refund | satisfied | none | limits_bills_autopay_controls | none | none |
| "الحد الأدنى للشحن ١٠٠ ريال" | feature_missing_request | frustrated_staying | none | limits_bills_autopay_controls | none | none |
| "أضيف مستفيد ويرفض الاسم" | transfer_payment_card_fail | frustrated_staying | none | none | none | none |
| "يفتح لي المتصفح بدل التطبيق" | app_crash_slow_bug | frustrated_staying | none | none | none | none |
| "رجعوا الكاش باك ٢٪ ولا بتخسرونا" | feature_missing_request | considering_switch | none | cards_cashback_rewards | none | none |
| "تابي وقفوا حسابي لأني تأخرت يوم" | credit_decision_limit | frustrated_staying | none | none | none | none |
| "يتصلون علي كل يوم ويهددوني بسبب قسط" | other_problem | frustrated_staying | none | none | none | none |
| "التطبيق فيه موسيقى، حرام" | other_problem | frustrated_staying | none | none | none | none |
| "حذفته ونزلته من جديد وما زال يعلق" | app_crash_slow_bug | frustrated_staying | none | none | none | none |

(For "نقلت على STC Pay وارتحت" no problem is stated, but leaving implies dissatisfaction with no stated cause. So friction=`other_problem`, `ambiguous=false`.)

---

## 10. Annotator output format (LLM batches)

One JSON object per review, in the same order as the batch file:

```json
{"review_uid": "...", "friction": "...", "churn_intent": "...", "competitor": "...", "competitor_app_key": null,
 "unmet_need": "...", "escalation": "...", "sharia_fee_transparency": "...", "ambiguous": false, "notes": ""}
```

Use only the class ids exactly as written in this rubric. Do not invent classes. Do not leave a head empty. `competitor_app_key` is null exactly when `competitor` is `none`; otherwise it is an app key from §8 (not the reviewed app), `other`, or `unnamed`. `notes` is a string of at most 12 English words. `scripts/validate_labels.py` enforces all of this.

---

## 11. Changelog v1.1 → v1.2 (AUDIT-D, 2026-12-23)

(Section and tie-break numbers below refer to v1.2. §6 was rewritten in v1.3, so the escalation rows describe history.)

No class was added, removed or renamed. Candidate classes were sized on the 142,911 usable reviews and rejected:
- card or SIM delivery: about 0.14% of reviews, 16 rows in the 4,850 labeled batches;
- account-opening refusal: about 0.08%, 8 rows;
- app migration: 2.2%, but it is a cause, not a symptom. Sonnet's labels for these reviews already spread over crash, login, other and missing-feature.
Each gap is settled by a rule instead:

| reported gap | v1.2 rule |
|---|---|
| app hang vs login/auto-logout loop | §2 tie-break 2 |
| request combined with a complaint | §2 tie-break 5, §5 |
| vague "complaint" target for escalation | §6 tie-break 2 |
| threats to file a complaint | §6 definition + tie-break 3 |
| old-vs-new version / forced migration | §2 tie-break 13, §5 ("bring back the old version") |
| star/text contradictions | §1 rule 1, §3 tie-break 5 |
| "best bank" superlatives | §4 superlatives rule |
| "do it like other banks" parity | §4 parity rule |
| garbled or content-free reviews | §1 rule 8 |
| account-opening refusals | §2 `login_otp_nafath_lock` definition + tie-break 15 |
| card/SIM delivery delays | §2 tie-break 16 |
| collection harassment | §2 tie-break 17 |
| account blocked after late payment | §2 tie-break 12 |
| late fee + riba accusation | §7 tie-break 3 |
| non-financial religious objections (music) | §7 tie-break 5 |
| "حرام عليكم" as an idiom | §1 rule 6, §7 tie-break 4 |
| lower domestic transfer fees | §5 fee-wish tie-break, `limits_bills_autopay_controls` definition |
| cash-deposit, salary-timing, e-wallet needs | §5 `limits_bills_autopay_controls` and `cards_cashback_rewards` definitions |
| BNPL limit-increase requests | §2 tie-break 11 |
| reinstall-after-delete is not churn | §3 tie-break 3 |
| short exit phrases ("last time") | §3 tie-break 7 |
| moving to an unnamed bank | §4 unnamed-provider rule |
| adding a beneficiary failing | §2 tie-break 14 |
| minimum top-up policy | §2 tie-break 8 |
| app opening a browser page | §2 `app_crash_slow_bug` definition |

Added from the AUDIT-D Opus-vs-Sonnet review:
- fee-reduction wishes (§2 tie-break 18);
- generic "problem in the app" statements (§2 tie-break 19);
- counting unanswered contacts (§6 tie-break 4);
- conditional vs firm exits (§3 tie-break 8);
- fraud vs hidden fee (§7 tie-break 6);
- the `ambiguous` definition (§0);
- the `competitor_app_key` format: `other` + name in notes, null exactly when `competitor` = `none`.

---

## 12. v1.3 addendum (A5d, 2026-12-23)

One rule for each gap the annotators kept reporting after v1.2. Where a rule here differs from an earlier section, this section wins. Do not set `ambiguous` only because one of these rules settled the case.

**A1. Wishes to cut BNPL or finance fees (unmet_need).** A wish to lower, remove or replace a fee or charge of a BNPL, instalment or finance product (late-payment fee or fine, service, processing or "transaction" fee, profit or interest) → unmet_need `instant_finance_bnpl`. The §5 fee-wish rule routes a wish by product, and BNPL/finance is the product of `instant_finance_bnpl`. `other_need` stays for fees of products that no need class covers. A conditional demand counts as a wish ("شيلوا غرامة التأخير وإلا…"). Friction stays `fees_charges_refund` (§2 tie-break 18). A complaint that such a fee exists or is high, not phrased as a wish, keeps unmet_need `none`.

**A2. Riba objection to a fee clause (friction and sharia).** A riba or haram objection aimed at a named fee or fee clause (late fee or fine, interest, profit, a "transaction" fee) is a fee dispute **whether or not the reviewer was ever charged** ("أسمع إنهم ياخذون على التأخير وهذا ربا", "شرط غرامة التأخير ربوي"). Label friction `fees_charges_refund` and sharia `sharia_compliance_concern`, also when the objection sits inside praise (§2 tie-break 6).
- If another concrete problem is the main complaint, friction follows that problem and sharia stays `sharia_compliance_concern`.
- A riba doubt that names no fee (the product, financing or the company in general) keeps §7 tie-break 3: `no_problem` for a question or inside praise, `other_problem` for a complaint.
- A neutral question about a fee's ruling ("هل رسوم التأخير حلال؟") → friction `no_problem`, sharia `sharia_compliance_concern`.
- Advice to pay on time so the late fee does not turn into riba, with no complaint about the fee ("حلو للي يلتزم بالسداد عشان ما يدخل في الربا") → treat it like the neutral question: friction `no_problem` (or the review's other problem), sharia `sharia_compliance_concern`. A "but" doubt inside praise ("جميل لكن غرامة التأخير تجيب لي وسواس") is an objection → `fees_charges_refund`.

**A3. "Best/worst I've used" (competitor).** A superlative with an experience clause is still a superlative → `none`: "أفضل بنك تعاملت معه", "أحسن تطبيق شفته في حياتي", "أسوأ تطبيق استخدمته", "من أحسن البنوك اللي مرت علي بصراحة". `prefers_this_over_competitor` (or `praises_or_moving_to_competitor` for "worst") needs the other providers themselves in the text: a name, a phrase for them as a group ("البنوك الثانية", "غيرهم", "كل البنوك", "بنوك كثيرة", "جربت كذا تطبيق"), or a move from or to another provider. This rule covers overall verdicts only. A negative price, fee or rate superlative scoped to the market keeps §4 "worse than the others" ("أعلى رسوم محلياً", "أقل كاش باك في العالم" → `praises_or_moving_to_competitor`, `unnamed`). A positive market superlative, including a price one ("أفضل كاش باك في السعودية", "أفضل بنك بالمملكة"), stays `none` unless the others are named or grouped. "I have never tried a worse app" ("لم أجرب تطبيق أسوأ منه") is still an experience superlative → `none`.

**A4. "Can't enter", errors on entering, thrown out right after login (friction).** In reviews "أدخل / الدخول" usually means signing in.
- `login_otp_nafath_lock`:
  - (a) "ما أقدر أدخل", "ما يدخلني", "مشكلة في الدخول" with no other symptom;
  - (b) an error, rejection or "try again" message when entering or signing in, or a sign-in that only works on a second try ("كل ما أدخل يطلع خطأ", "خطأ أثناء استرداد البيانات");
  - (c) thrown out, or sent back to the start, right after entering the password, code or Nafath, so the reviewer never gets into the account ("أدخل وعلى طول يطلعني", "أول ما أدخل يسوي لي خروج").
- `app_crash_slow_bug` when the text describes the app's own behaviour instead:
  - it does not open, closes, freezes, spins, shows a blank screen or is slow, at any screen including entry ("كل ما أدخل التطبيق يعلق");
  - an error when *opening* ("أفتح") the app, with no sign-in context;
  - sign-in succeeds and the app then does not work;
  - the reviewer is thrown out later, while using the app, with no return to the login screen (§2 tie-break 2).
- How to tell (c) from "sign-in succeeds": if the text says the account or home screen opened, or that sign-in itself works, before the app closed ("أسجل دخول ويفتح وبعد ثواني يطلع", "التسجيل يشتغل عادي بس الواجهة تقفل") → `app_crash_slow_bug`. If it only says it ejects when or right after they enter ("كل ما أدخل يطلعني", "بعد تسجيل الدخول يخرج") → `login_otp_nafath_lock`. A device-security block ("جهازك غير آمن", untrusted keyboard, root detection) stays `app_crash_slow_bug` (§2 incompatibility).

**A5. Account opening blocked by a crash (friction).** An account opening or app registration that cannot be completed is `login_otp_nafath_lock` even when the stated cause is a crash, freeze, error or blank screen inside the onboarding flow: §2 tie-break 15 beats tie-break 2. Use `app_crash_slow_bug` only when the reviewer already has access and the app misbehaves in general.

**A6. Single contacts, tickets, complaints with no named target (escalation; decided by Jyad).** None of these is escalation any more. One contact or one ticket that solved the issue, repeated contacts, tickets, complaint numbers, and a complaint lodged or threatened with no named body ("رفعت شكوى", "قدمت بلاغ", "بشتكي عليكم") → `none`. Only a complaint to SAMA or another named outside authority is `mentions_sama_or_formal_complaint` (§6).

**A7. Updates that come too often (friction).** A complaint that updates are too frequent or forced while the app otherwise works ("كل يوم تحديث", "كل ما أفتحه يطلب تحديث", "تحديثات كثيرة بدون فايدة") → `other_problem`, unmet_need `none`. It is an annoyance with the update process, like being forced onto a new app (§2 tie-break 13).
- The forced update cannot be completed (no update in the store, an update loop, the update fails to install), so the app stays unusable → `app_crash_slow_bug`. A normal forced update that only blocks the app until it is downloaded is still the annoyance above → `other_problem`.
- An update broke something or removed a feature, or another concrete symptom is named → label that symptom (§2 tie-break 13).

**A8. Problems already resolved (friction and churn).** The reviewer says the problem was fixed and nothing negative remains (thanks, praise, a raised rating, an "edit: solved" note) → friction `no_problem`, churn `satisfied`. Label the other heads from the text as usual. If a complaint remains, label what remains and take churn from the tone: the original problem when the reviewer is still upset about it (the fix was slow or took many contacts, or the problem keeps coming back); otherwise the other issue that is still open (for example the branch's handling of it).

**A9. Generalized or third-person exit remarks (churn).** `active_quit` and `considering_switch` need the reviewer's own departure (I or we).
- Remarks about other people leaving and warnings to the company ("الناس تركتكم", "كثير حذفوه", "هذا بيفقدكم عملاء كثير") → `frustrated_staying`, or `satisfied` if the review is positive overall.
- Advice or dismissals aimed at others ("احذفوه", "لا تحملونه", "البدائل كثيرة ولا حاجة له") → the same.
- The first-person plural counts as the reviewer's own exit ("حذفناه", "ما راح نتعامل معكم", "ولا بتخسرونا").
- A relative's exit counts only if the reviewer says they left too.

**A10. Remittance brands missing from the aliases file (competitor).** A bank's own money-transfer brand is that bank:
- تحويل الراجحي / Tahweel Al Rajhi → `al_rajhi`; إنجاز / Enjaz → `albilad`; كويك باي / QuickPay → `snb`; تيلي موني / Telemoney → `anb`; الإنماء إكسبرس / Alinma Express → `alinma`.
- In a review of that bank the brand is the app itself, not a competitor.
- A bank's separate wallet app stays `other` (§8, e.g. `other: alinma pay`).
- Money-transfer operators and exchange houses outside the 18 (Western Union, MoneyGram, Wise, exchange houses), and brands whose owner is not certain → `other`, with the name in notes.
- A brand named only as the channel a transfer went through is a mere mention → `none` (§1 rule 4).
- Trap: "إنجاز" is also an ordinary word ("سرعة الإنجاز"). Count it only when it names the transfer provider.

**v1.3 edge cases**

| text (paraphrased) | head | v1.3 label | rule |
|---|---|---|---|
| "ممتاز بس ياليت تشيلون رسوم التأخير" (tabby) | unmet_need | instant_finance_bnpl | A1 |
| "ممتاز بس سمعت إنهم ياخذون على التأخير وهذا ربا" (4★) | friction / sharia | fees_charges_refund / sharia_compliance_concern | A2 |
| "أفضل بنك تعاملت معه" | competitor | none | A3 |
| "أفضل من كل البنوك اللي جربتها" | competitor | prefers_this_over_competitor (unnamed) | A3 |
| "كل ما أدخل يطلع لي خطأ" | friction | login_otp_nafath_lock | A4 |
| "أدخل الرمز وعلى طول يطلعني" | friction | login_otp_nafath_lock | A4 |
| "كل ما أفتح التطبيق يعلق" | friction | app_crash_slow_bug | A4 |
| "أبي أفتح حساب والتطبيق يقفل في نص التسجيل" | friction | login_otp_nafath_lock | A5 |
| "رفعت شكوى وحلوها، شكراً" | escalation | none | A6 |
| "اتصلت عليهم عشر مرات ورفعت بلاغ" | escalation | none | A6 |
| "كل يوم تحديث جديد، ملينا" | friction | other_problem | A7 |
| "كان التحويل متأخر وانحل، شكراً لكم" (5★) | friction / churn | no_problem / satisfied | A8 |
| "بتخسرون عملاءكم إذا ما صلحتوه" | churn | frustrated_staying | A9 |
| "تحويل الراجحي أرخص منكم" (urpay) | competitor | praises_or_moving_to_competitor (al_rajhi) | A10 |
| "إنجاز أسرع منكم" (stc_bank) | competitor | praises_or_moving_to_competitor (albilad) | A10 |

---

## 13. Changelog v1.2 → v1.3 (A5d, 2026-12-23)

- **Escalation redefined, decided by Jyad.** Escalation now means going to SAMA or another outside authority to report or complain, nothing else. Repeated contact with the bank and raising tickets are not escalation.
  - The class `mentions_repeat_contact_or_tickets` was removed from this rubric, `label_schema.json` (kept only under `retired_classes`, mapped to `none`), `scripts/label_app.py` and `scripts/validate_labels.py`.
  - Every old label with it maps to `none`.
  - §6 was rewritten; the §0 question, §2 tie-break 4 and one §9 row were updated.
- **Addendum §12 (A1–A10):** one rule each for the gaps the Opus annotators kept reporting: BNPL fee wishes, riba objections to fee clauses, experience superlatives, "can't enter" and ejection after login, onboarding crashes, single contacts and unnamed complaints (settled by the escalation decision), frequent updates, resolved problems, third-person exits, remittance brands.
- No other class was added, removed or renamed. Labels made under v1.2 stay valid, except for the removed escalation class.
