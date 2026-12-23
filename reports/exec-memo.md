# Memo: three Saudi FinPulse findings and what a bank can do with them

**For:** product and analytics leads at Saudi banks and fintechs
**From:** Jyad · **Date:** 2026-12-23
**Basis:** 62,559 Arabic Google Play reviews of 18 banking, wallet and BNPL apps (2025-03-01 to 2026-11-30), and SAMA point-of-sale data (monthly from 2016-01, weekly to 2026-12). Independent audits checked every number below. Jyad checked 200 held-out review labels by hand, with the AI answers pre-filled.

## 1. Plan weekly volumes on the Hijri calendar and the payday

**Finding.** Salary week lifts national card spending by 23% (95% CI 21–25%) over an ordinary week of the same season, and Ramadan's last ten nights add 27% per day (95% CI 16–38%). A weekly forecast with Hijri terms cut Ramadan/Eid-week error by 68% (95% CI 53–76%, 22 weeks), and the 2026 holdout agreed.

**What to do.** Add Hijri-day and payday terms to weekly forecasts of card volume, liquidity and staffing. Keep monthly models simple: on the 2026 monthly holdout the no-calendar model did better (MASE 0.320 against 0.365).

**Confidence.** High for weekly forecasts. Low for any monthly calendar gain.

## 2. Test failure complaints after payday on your own data

**Finding.** Across the 18 apps, transfer and payment-failure complaints have higher odds in the week after payday (odds ratio 1.17, 95% CI 1.04–1.31; 1,562 app-weeks). One wallet carries the effect: with Barq left out, p = 0.66.

**What to do.** Run the same test on your own tickets and reviews before you treat payday as a risk window. If it holds for you, keep risky releases and maintenance out of payday and post-payday weeks.

**Confidence.** Low as a market-wide claim. The test is cheap to repeat on internal data.

## 3. Benchmark exits and feature gaps against your own category

**Finding.** 1.23% of reviews read as an outright quit (95% CI 1.15–1.32%). Reviewers who name a competitor name one in their own category: 165 of 172 flows from bank apps point to another bank, and 137 of 138 flows from BNPL apps point to the other BNPL app. Only 76 of 431 verified flows state a move. The rest compare, and 69 of the confirmed reviews ask for parity with a named rival.

**What to do.** Set exit-rate and feature benchmarks against same-category peers. Treat parity requests that name a rival as a ranked feature backlog.

**Confidence.** Medium. The agentic system verified the flows (precision 89.7%, 95% CI 86.7–92.0%). The human check did not cover the flows, and recall is unknown, so the counts are lower bounds.

## Other results, with their limits

- **App updates.** No general complaint spike after releases: −0.53 points (95% CI −2.48 to +0.82) across 383 releases of 14 apps. Judge each release on its own before-and-after window.
- **Escalation to SAMA.** 87 verified complaints to SAMA or another outside body (precision 68.5%). No app-month rose above its own baseline; the flagged months show persistent levels, driven mostly by transfer failures and fees. Use it as a screening signal. The human check held no SAMA complaint, so this signal has no human-labelled score.
- **Unmet needs (next best offer).** The weakest label question on the human check: macro-F1 0.545 (95% CI 0.399–0.699), against 0.712 on agent-labelled test reviews. Treat the per-app need ranking as a rough guide, and test a need against your own requests before you build an offer on it.
- **Why customers leave.** Of the 29,998 reviews that name a problem, 65.5% describe something that broke: a failed transfer, a login lock or a crash. Login and OTP failures come first on the fix list in 6 of the 10 apps with at least 20 outright-quit reviews, and sit behind 24.7% of outright-quit reviews market-wide (95% CI 21.2–28.4%). Complaints about fees, service or credit decisions carry higher quit odds (odds ratio 1.38, 95% CI 1.12–1.70), but the gap vanishes when credit decisions count as failures, so check credit complaints on your own data before you act on them. A weekly alert screen flagged 21 alerts in 14 app-weeks after a false-discovery check, against about 6 when each app's weeks are shuffled: read each alert as a prompt to look at that week's reviews.
- **Not ready.** Hidden-fee and Sharia-concern signals (the model is too weak to chart them) and any breakdown by dialect.

## How the numbers were made

Two agentic-system passes and a third adjudication pass labelled 4,850 reviews. An Arabic text classifier trained on those labels scored macro-F1 0.767 (95% CI 0.720–0.879) on 250 held-out reviews, then labelled the rest. Against 200 other held-out reviews that Jyad verified by hand, it scored 0.753 (95% CI 0.695–0.805). Jyad saw the AI answers before judging and left 198 of the 200 reviews unchanged, so read that score as an upper bound. The forecasts come from rolling-origin backtests with a one-period embargo and a 2026 holdout. Laws appear only as dated context. The project README and the app's Methodology tab hold the full method and caveats.
