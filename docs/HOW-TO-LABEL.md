# How to label the 300 human-gold reviews · طريقة وسم ٣٠٠ مراجعة

## Current plan: VERIFY mode, 200 reviews · الخطة الحالية: وضع التدقيق
The AI (Claude Opus) has already answered the 6 questions for 200 of the test reviews. You only check them.

```powershell
cd <repo-root>
.venv\Scripts\streamlit.exe run scripts\label_app.py --server.address localhost -- --verify
```

1. Read the review in the big box (app name and stars above it), then look at the 6 answer cards.
2. All right → **✓ All correct** (`Ctrl+Enter`): saved, and the next review opens.
3. One wrong → **✎ change** on that card → pick the right answer → **💾 Save** (or `Ctrl+Enter`). Several wrong → open each one, then save once.
4. Hard to call → tick **Unsure** before saving. **Back** = `Alt+B`, **Skip** = `Alt+S`, **Go to #** in the sidebar.

Every review is saved at once to `data\processed\labeling\human_verified.jsonl` (with a `.bak` copy and a journal). Close any time; the app reopens at the first review you have not checked. About **1–1.5 hours** (≈15–25 s per review). · اقرأ المراجعة وتأكد من الإجابات الست: إذا كلها صحيحة اضغط «كلها صحيحة»، وإذا وحدة غلط اضغط «تعديل» عليها واختر الصحيح ثم احفظ.

When all 200 are done, score them: `.venv\Scripts\python.exe -I -X utf8 scripts\score_verified.py` → `reports\human-verification.md`.

The rest of this page is the original blind labeling mode (all 6 answers chosen by you, no AI answers shown).

## Start · التشغيل
Open PowerShell and run:

```powershell
cd <repo-root>
.venv\Scripts\streamlit.exe run scripts\label_app.py --server.address localhost
```

The browser opens at **http://localhost:8501**. The app runs only on this computer and nothing is uploaded. It refuses to show reviews if it is not bound to localhost.
To stop, press `Ctrl+C` in PowerShell. You can stop at any point: every save is written immediately to `data\processed\labeling\human_labels.jsonl`, and next time the app opens at the first review you have not labeled yet.

افتح PowerShell وشغّل الأمرين أعلاه. ستفتح الصفحة في المتصفح على جهازك فقط. كل مراجعة تُحفظ فوراً، وتقدر توقف وترجع تكمل من حيث وقفت.

**Time · الوقت:** about **2–2.5 hours** for 300 reviews (≈25–30 s each). Two or three sittings of 45 minutes work well. · حوالي ساعتين إلى ساعتين ونص، والأفضل تقسيمها على جلستين أو ثلاث.

## Per review · لكل مراجعة
1. Read the review (right-to-left box). Note the app name and stars, then answer the **6 questions**. Every question needs one choice.
2. If `competitor` ≠ none, choose the competitor app in the dropdown: *unnamed* for "other banks", or *other* plus its name for a bank or app outside the 18.
3. If you are unsure, still pick the best answer **and** tick **Ambiguous · غامض**. Notes are optional.
4. **Save & Next** (`Ctrl+Enter`). **Back** = `Alt+B`, **Skip** = `Alt+S`. Use `Tab` to move between questions and the arrow keys to choose an option.

## The 5 most important rules · أهم ٥ قواعد
1. **The text beats the stars.** Label what is written. A 5★ review that complains about a crash is still `app_crash_slow_bug`. A 1★ "ممتاز" is `no_problem`, ticked as ambiguous. · **النص أهم من النجوم.**
2. **Crash during a transfer → `transfer_payment_card_fail` only if the transfer or payment itself failed, or the money is stuck.** If the app only froze and nothing is said about the money → `app_crash_slow_bug`. · **انخصم وما وصل = فشل تحويل؛ يعلق فقط = عطل تطبيق.**
3. **A competitor is a comparison, not just a mention.** "حولت للراجحي وما وصل" is a transfer destination, so competitor = none. "الراجحي أحسن منكم" or "نقلت على STC Pay" counts as a competitor, with its app key. · **ذكر بنك كجهة تحويل ليس مقارنة.**
4. **Idioms are not Sharia.** «حرام عليكم» and «حلال عليكم النجوم» → `none`. Fees that are high but were disclosed → `none` (only *hidden or unclear* fees count). · **«حرام عليكم» ليست مسألة شرعية.**
5. **One main problem.** If there are several, pick the root cause the reviewer stresses most. A product failure plus "and customer service didn't help" → label the product failure. Use `customer_service_unresolved` only when the service itself is the complaint. A Tabby/Tamara/finance **rejection or limit cut** ("رفضوني"، "نزلوا الحد") → `credit_decision_limit`. A checkout that shows an error → `transfer_payment_card_fail`. Churn: deleted or closed = `active_quit`; "if not fixed I'll leave" = `considering_switch`; "لا أنصح به" alone = `frustrated_staying`. · **مشكلة رئيسية واحدة.**

Rubric v1.2 also settles: freezing at the login screen = *app crash*, but code/Nafath/session-logout loops = *login*. A refused account opening = *login*. A card or SIM not delivered = *other problem*. "أفضل بنك" alone is not a competitor comparison, while "like other banks" is.

**v1.3 (your decision):** escalation now has two options only. Pick *SAMA / formal complaint* when the reviewer complained, or says they will complain, to SAMA or another outside authority (Ministry of Commerce, consumer protection, police, a court). Repeated calls, tickets and «رفعت شكوى» with no outside body are *none*. · **التصعيد = شكوى لساما أو جهة رسمية خارجية فقط.** The §12 addendum in the rubric adds 10 short rules (e.g. «أفضل بنك تعاملت معه» is not a comparison; a problem already fixed = *no problem*).

Full rules and examples: `docs\RUBRIC.md` (v1.3, also inside the app's sidebar). · الدليل الكامل في `docs\RUBRIC.md`.

When you finish (optional check):
`.venv\Scripts\python.exe -I scripts\validate_labels.py --human data\processed\labeling\test_human.parquet data\processed\labeling\human_labels.jsonl`
