---
title: "Two Clocks: What 62,000 Arabic Banking Reviews and SAMA Card Data Say About Saudi Money"
thumbnail: "[THUMBNAIL: crop of the Two clocks chart]"
authors:
- user: IJyad
---

# Two Clocks: What 62,000 Arabic Banking Reviews and SAMA Card Data Say About Saudi Money

Since 2018 the Saudi government has paid salaries on the 27th of each Gregorian month, moving the date when the 27th falls on a weekend. Before that, payday tracked the Hijri month and then, from late 2016, a solar calendar. Ramadan and the two Eids still follow the Hijri calendar, so they arrive about 11 days earlier each year. Between 2016 and 2026, the start of Ramadan slid from June to February.

On a chart of the Gregorian year, payday weeks line up in fixed columns while the Ramadan band drifts a little further left each year.

[CHART: Two clocks — top of the app, the "Two clocks · ساعتان" calendar grid above the four tabs; crop to the grid]

I built Saudi FinPulse, a portfolio analysis, to measure how each calendar moves card spending and to read what customers say about their banking apps. I joined two public sources through one calendar table:

- Point-of-sale statistics from SAMA, the Saudi Central Bank, which show the value of card payments at merchant terminals, monthly from January 2016 and weekly from 2020.
- 62,559 Arabic reviews from one app store, covering 18 banking, wallet and buy-now-pay-later (BNPL) apps and posted between March 2025 and November 2026.

Each headline number below carries its 95% confidence interval (CI), the range of plausible values given the sample, and its main caveat.

## Card spending

I compared each week of national card spending with an ordinary week of the same season and trend, over 333 weeks from August 2020 to December 2026. Salary week runs 23% higher (95% CI 21% to 25%), and the week after payday 12% higher (95% CI 10% to 13%).

The Hijri calendar adds its own swings. Each day of Ramadan's last ten nights runs 27% above an ordinary day (95% CI 16% to 38%), while on Eid holidays spending runs 18% below an ordinary day for Eid al-Fitr and 25% below for Eid al-Adha. I estimated these effects with a regression, which ties spending to the calendar without proving cause.

[CHART: Salary-week lift — POS engine tab, "Calendar effects by sector" with the effect set to "Salary (payday) week"; the National total row shows the 23%]

Next I tested whether the calendar improves forecasts. I gave the models Hijri terms, which flag six kinds of Hijri day from early Ramadan to Eid al-Adha, and payday terms. Then I ran a backtest. From a series of past dates, I forecast the weeks and months ahead with the data available at the time and scored each forecast against what happened. Forecast error here means the average size of the miss.

On weekly data, Hijri terms cut forecast error in Ramadan and Eid weeks by 68% (95% CI 53% to 76%). I scored 22 distinct Ramadan and Eid weeks across three seasons, 2023 to 2025. The calendar model won in all three. Payday terms did the same job for ordinary weeks and cut their error by 30% (95% CI 18% to 44%).

I kept the final year out of model selection as a holdout. In its 7 Ramadan and Eid weeks, the error fell from 1.23 without calendar terms to 0.68 with them, on a scale where 1.0 means no better than repeating last year's figure.

[CHART: Calendar ablation — POS engine tab, "Calendar ablation" with "Ramadan / Eid periods" selected]

On monthly data the gain did not hold up on the holdout. In the backtest, Hijri terms cut error in Ramadan and Eid months by 32%, but on a small sample of 13 months, with a wide interval (95% CI 2% to 47%) and a p-value of 0.051. A p-value is the chance of seeing a gain at least this large if the calendar terms did nothing, and 0.05 is the usual bar. On the 12-month holdout, the model without calendar terms scored 0.320 and the calendar model 0.365, where lower is better. Both beat repeating last year (0.662). I report the monthly gain as not confirmed, and the holdout's 3 Ramadan or Eid months make a small test in either direction.

The holdout is no longer a clean test. I looked at it three times during the build and changed one monthly setting after a look. I based that change on backtest evidence, and it made the calendar model's holdout score worse. Later, the agentic system ran an independent audit of the forecasting. Its re-run of the whole pipeline reproduced all 37 output files byte for byte. To test whether future data leaked into past forecasts, it corrupted the data after each forecast date and re-ran the models, and the earlier forecasts came out identical.

If I planned card volumes for a bank, I'd add Hijri and payday terms to weekly forecasts and keep monthly models simple.

## What customers say

A fine-tuned Arabic language model answered six questions about each review, including whether the writer is leaving and whether they name a rival app.

Outright quits make up 1.23% of reviews (95% CI 1.15% to 1.32%). That is 771 of 62,559, about one in 80. A typical one reads like this invented paraphrase: "I deleted the app and I'm closing my account." Across the 18 apps, the rate runs from 0.2% to 5.4%.

The model counts a quit when it is more than 75% sure, and that strict bar misses real exits. I estimate the index under-counts them by about 20% to 35%, and I can't see from a review whether the account closed. I use the index to compare apps and weeks.

Most reviewers who name a rival app are comparing apps. The model flagged 493 candidate reviews, and the agentic system read each one. It confirmed 431 that compare the app with another of the 18 apps or say the writer moved to it. Of those 431, 76 describe an actual move, along the lines of this invented paraphrase: "I moved my salary to another bank last month." Most of the others praise the rival, and 69 confirmed reviews ask for a feature that a named rival already has.

The comparisons stay inside each category. Of the 172 written about bank apps, 165 name another bank, and 137 of the 138 from BNPL apps name the other BNPL app. No human has checked this list. About nine in ten of the model's candidates held up when the agentic system read them (89.7%, 95% CI 86.7% to 92.0%). Reviews that never name the rival, or that the model scored low, never reached the reader, so these counts are lower bounds.

[CHART: Compared with or moving to — Churn radar tab, the "Compared with or moving to" Sankey at the "App types" level; crop to the diagram]

A final result ties the payday calendar to the reviews. Pooled over the 18 apps, payment-failure complaints (a failed transfer, payment or card) had 17% higher odds in the week after payday (odds ratio 1.17, 95% CI 1.04 to 1.31; 1,562 app-weeks). I refitted the model 18 times, leaving out one app each time, and the effect held in 17 of those fits. With one wallet app left out, it vanished. The p-value rose to 0.66, which means a pattern at least this large would turn up about two times in three with no real effect behind it. I found no rise in Ramadan weeks either (odds ratio 0.99, 95% CI 0.86 to 1.14). Until a second app shows the payday pattern, I treat it as a finding about one wallet.

[CHART: Leave one app out — Peak-load bridge tab, the "Leave one app out" table (its last column names the wallet)]

## Why they leave

The quit index counts announced exits, and to see what pushes people out, I sorted each complaint into the two standard kinds of churn. Involuntary problems happen to the customer, such as a failed transfer, a login lock or a crash. Voluntary problems are the customer's verdict on fees, service, a credit decision or a missing feature. For each kind of problem I estimated how the odds of a quit change, ranked the problems to fix first, and flagged weeks when complaints jumped. Reviews carry no customer-level data, so I can't measure a churn rate, the revenue lost to churn, or how long customers stay before leaving (survival analysis).

Most complaints are about something that broke. Of the 29,998 reviews that name a problem, 65.5% describe an involuntary one (95% CI 65.0% to 66.0%), and that kind leads in 16 of the 18 apps.

Voluntary problems carry higher odds of a quit, but the gap is fragile. Within the same app, a voluntary complaint carries 1.38 times the odds of a quit of an involuntary one (95% CI 1.12 to 1.70). The gap rests on credit decisions: when I count them as involuntary, it falls to 1.04 (95% CI 0.83 to 1.29). Credit decisions also top the list of single problems, at 2.13 times the odds of an unspecified complaint (95% CI 1.50 to 3.02), and I treat that as a lead to check. On the agentic system's own labels (3,489 problem reviews), the same regression gives 0.76 (95% CI 0.37 to 1.56), and 87% of the credit complaints come from the two BNPL apps.

Login failures come first on the fix list. I asked how many quit reviews would disappear if reviews about each problem had the quit rate of reviews with no problem, a measure called the population attributable fraction. Login failures, from one-time password (OTP) codes to Nafath identity checks and account locks, top the list in 6 of the 10 apps with at least 20 quit reviews. Across the market they sit behind 24.7% of quit reviews (95% CI 21.2% to 28.4%). The measure assumes the problem causes the quit, so I read the ranking as a map of where quit reviews come from.

[CHART: Fix this first — Churn radar tab, "Fix this first, app by app" (chart and verdict table)]

The weekly alerts compare each week with the same app's 12 earlier weeks, skipping the week just before. I tested 684 app-weeks on three measures (2,052 tests), and 21 alerts passed a false-discovery check, at 6 apps. When I shuffled each app's weeks 200 times, about 6 alerts per shuffle passed the same check, so I treat each alert as a prompt to read that week's reviews. In the week starting July 26, 2026, failure complaints made up 56.7% of tabby's 286 reviews, against a baseline of 10.4%. That was a payday week, and two app updates came out. Payday weeks and the weeks after them cover 46% of all weeks, so the payday match proves little.

[CHART: Early-warning alerts — Churn radar tab, "Early-warning alerts: weeks that stood out" with tabby and "Involuntary failure" selected]

## How the labels were made

My rubric asks six questions of each review: the main problem (nine options), whether the writer is leaving, whether they compare the app with a rival, what they need and can't get, whether they took a complaint to SAMA or another authority, and whether they raise a Sharia or hidden-fee concern. I approved the definitions.

An agentic system labeled 4,850 reviews in two independent passes. The passes disagreed on 262, and a third pass settled each disagreement. A separate audit pass then re-labeled 302 reviews blind, without seeing the final labels, in a sample weighted toward hard cases. Its answers matched the final label on 91.7% of main-problem answers and on 95.7% to 100% of the other questions, and it fixed 2 labels.

I fine-tuned an Arabic language model on 4,000 of those labels, which means I trained it further on this task. I used 600 more to tune its confidence scores and kept 250 for testing. The model then labeled 142,603 reviews.

One agentic system ran every step of that chain, from labeling to audit, so a blind spot it has on dialect or sarcasm would slip past the audit too. To catch that, I checked 200 reviews myself, all from a set the model never trained on. I kept the system's answers on 198 of them (99%) and changed 2 of the 1,200 answers in total.

The verification screen showed the system's answers first, and I could accept them with one click. Before that round, I had labeled 4 of the same reviews blind, with the system's answers hidden; on 22 of those 24 answers (six per review), my blind answer, the system's answer and my final answer all matched. On the other 2, the system had disagreed with my blind answer, and I switched to its answer once I saw it. Four reviews are too few to prove anything, and a switch can be a second thought. The pattern still matches anchoring, the pull toward an answer someone shows you, so I read my 99% as an upper bound.

Against my verified labels, the model scored 0.753 macro-F1 (95% CI 0.695 to 0.805). Macro-F1 averages, category by category, how many true cases the model catches and how many of its flags are right, so rare categories count as much as common ones; higher is better. I had set 0.78 as my target. The model fell short of it, though the interval includes it.

It did best on whether the writer is leaving (0.903) and worst on unmet needs (0.545, 95% CI 0.399 to 0.699). On unmet needs it gets 88.9% of answers right, but most reviews ask for nothing, and most of that accuracy comes from the easy "no need" answer. I'd read the app's unmet-needs chart with that in mind.

## What I'd do differently

- **Slice by dialect.** Saudi reviews mix Najdi, Hijazi, Modern Standard Arabic and Arabizi, which is Arabic typed in Latin letters. I had no dialect tagger, so I can't say whether the model does worse on any of them.
- **Check more rare cases.** I drew the 200 reviews by app and star rating, so they held almost no rare cases: zero complaints to SAMA, one Sharia concern and two hidden-fee complaints. Next time I'd add a batch of reviews that the model flags as rare.
- **Label blind first.** I'd label a sample with the system's answers hidden, then compare. That measures agreement without the anchoring.
- **Cross-check escalations with SAMA.** The app counts 87 reviews where the writer says they took a complaint to SAMA or another authority, and the agentic system confirmed 68.5% of the candidates behind that count. I never compared it with SAMA's own complaint figures.

## Links

I published aggregate tables, with no review text or user names. Each chart in the app shows its sample size and opens the query and table behind it.

- The app: [Hugging Face](https://huggingface.co/spaces/IJyad/saudi-finpulse) · [ModelScope](https://modelscope.ai/studios/imjyad/saudi-finpulse)
- The aggregate tables: [Hugging Face](https://huggingface.co/datasets/IJyad/saudi-finpulse-stats) · [ModelScope](https://modelscope.ai/datasets/imjyad/saudi-finpulse-stats)
- Code, methods and audit logs: [GitHub](https://github.com/MrJYAD/saudi-finpulse)

Nothing here is legal or investment advice.
