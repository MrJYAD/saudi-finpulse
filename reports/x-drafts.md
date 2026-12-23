# X drafts: Saudi FinPulse (for Jyad to post)

Two separate threads, English and Arabic, as decision 01 set: two native threads, no mixed-language thread, X only, no LinkedIn. Each post carries one headline number and its caveat. Every number traces to an audit log through `work-logs/A12-numbers.csv`.

Before posting:
- Post only after the Space is public. Replace `[LINK]` with the Space URL.
- Post the English thread first, then the Arabic thread as its own thread.
- Name no individual bank or wallet in the posts. The app shows per-app numbers with their n; the posts stay at market level.
- Every post fits in 276 characters with the link counted as 23, which leaves room to add "1/7" numbering (checked with X's weighting: Arabic letters count 1, emoji count 2).
- Suggested images: post 1, the "Two clocks" masthead; post 3, the calendar ablation; post 4, the weekly rage-quit chart; post 5, the Sankey; post 6, the leave-one-app-out chart; post 7, the human-check chart in the Methodology tab. Crop out browser chrome.

## English thread

**1/7**

Saudi card spending runs on two clocks: the Gregorian payday and the Hijri month.

I built a dashboard on SAMA point-of-sale data and 62,559 Arabic banking-app reviews to measure both. Each result below comes with its error bar 🧵

**2/7**

Salary week: national card spending runs 23% above an ordinary week of the same season (95% CI 21–25%).

Caveat: an association from a weekly regression with trend and seasonality, 2020–2026. It makes no causal claim.

**3/7**

Ramadan and Eid land on different Gregorian dates every year, so a Gregorian model misses them. Adding Hijri-calendar terms cut weekly forecast error in those weeks by 68% (95% CI 53–76%, 22 weeks).

Caveat: on monthly data the gain did not hold on the 2026 holdout.

**4/7**

1.23% of reviews read as an outright quit (95% CI 1.15–1.32%), in words like "I deleted it" or "I closed my account" (my paraphrase, not a quote).

Caveat: it's an index from a fine-tuned Arabic classifier at a strict probability threshold, so it under-counts real exits.

**5/7**

Most reviews that name another app as better are comparisons. Of 431 verified reviews naming a destination, 76 describe an actual move.

Caveat: the agentic system verified them, no human did, and reviews that never name the app are missing.

**6/7**

Payment-failure complaints have 17% higher odds in the week after payday (odds ratio 1.17, 95% CI 1.04–1.31).

Caveat: remove one wallet from the data and the effect disappears. It describes one app until a second one shows it.

**7/7**

Method: an agentic system's labels trained an Arabic model. On 200 hand-checked reviews it scores 0.753 macro-F1, a 0–1 accuracy score (95% CI 0.695–0.805).

Caveat: I saw the system's answers before judging, so it's an upper bound.

Dashboard and SQL: [LINK]

## Arabic thread

**1/7**

الإنفاق بالبطاقات عندنا يمشي على ساعتين: الراتب بالتاريخ الميلادي، ورمضان والعيد بالهجري.

سويت لوحة تحليل على بيانات نقاط البيع من ساما و62,559 تقييم عربي لتطبيقات البنوك والمحافظ، وقست فيها أثر الاثنين. كل نتيجة معها هامش الخطأ 🧵

**2/7**

أسبوع الراتب: الإنفاق عبر نقاط البيع أعلى بـ23% من أسبوع عادي في نفس الموسم (فترة الثقة 95%: من 21 إلى 25%).

تنبيه: هذا ارتباط من نموذج أسبوعي يحسب حساب الاتجاه العام والموسم، على بيانات 2020–2026، وما يثبت سببية.

**3/7**

رمضان والعيد كل سنة يجون في وقت مختلف من السنة الميلادية، فالنموذج اللي ما يعرف الهجري يغلط فيهم. لما أضفت التقويم الهجري للتوقع الأسبوعي، نزل الخطأ في أسابيع رمضان والعيد 68% (فترة الثقة: 53–76%، على 22 أسبوع).

تنبيه: في البيانات الشهرية ما صمد التحسن في اختبار 2026.

**4/7**

1.23% من التقييمات فيها ترك صريح للتطبيق (فترة الثقة: 1.15–1.32%)، بعبارات مثل "حذفته" أو "قفلت حسابي" (صياغتي، مو نص من التقييمات).

تنبيه: هذا مؤشر من نموذج عربي مدرّب بعتبة احتمال عالية، فهو يحسب أقل من الترك الحقيقي.

**5/7**

أغلب اللي يمدحون تطبيق ثاني يقارنون وبس. من 431 تقييم مؤكد يذكر تطبيق بديل بالاسم، 76 بس قالوا إنهم انتقلوا فعلًا.

تنبيه: التأكيد كان بقراءة نظام ذكاء اصطناعي وكيلي وما راجعها إنسان، والتقييمات اللي ما تذكر اسم التطبيق ما دخلت.

**6/7**

شكاوى فشل التحويل والدفع ترتفع في الأسبوع اللي بعد الراتب: نسبة الأرجحية 1.17 (فترة الثقة: 1.04–1.31).

تنبيه: لو شلت محفظة وحدة من البيانات يختفي الأثر، يعني النتيجة تخص تطبيق واحد لين يظهر نفس النمط في غيره.

**7/7**

الطريقة: درّبت نموذج عربي على تصنيفات نظام ذكاء اصطناعي وكيلي. على 200 تقييم راجعتها بنفسي جاب 0.753 في macro-F1، وهو مقياس دقة من 0 إلى 1 (فترة الثقة: 0.695–0.805).

تنبيه: شفت إجابات النظام قبل ما أحكم، فالرقم حد أعلى.

اللوحة مع SQL كل رسم: [LINK]
