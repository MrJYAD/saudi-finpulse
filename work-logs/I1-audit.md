# I1: audit and integration of C1 (churn drivers) and C2 (early-warning alerts)

Date: 2026-12-23. Integrator and auditor: I1 (Opus). Scope: the C1 and C2 marts, scripts and logs, then their
integration into DuckDB, `docs/SCHEMA.md`, the Space (Tab 1, "Why they leave"), the article, the X drafts, the
README and the executive memo. Python ran as `.venv\Scripts\python.exe -I`; no non-Claude model was used; backups
of every changed file sit in `../finpulse-I1-backup/pre/`.

## 1. Verdict

**PASS WITH FIXES.** Every headline number of C1 and C2 recomputes from the marts and their inputs with independent
code. I found two clear-cut defects and fixed them (section 5); both builds re-run byte for byte. The judgment
calls in section 6 stay as built and are flagged on screen and in the text.

## 2. How I checked

- **C1** (`scripts/build_marts_churn_drivers.py`, 7 marts). Independent re-implementation from
  `reviews_clean.parquet` + the A6 final-run predictions: window filter, argmax classes, quit and exit-intent rules,
  logistic regressions with app fixed effects and CR1 standard errors by app x Sun-Sat week, the app jackknife
  (CV3, t with 17 df), Benjamini-Hochberg q, the attributable fractions with a 2,000-draw week-cluster bootstrap,
  and the silver-label refits. 117 of 117 recomputed values match the marts. CR1 from my code and from statsmodels
  agree to 4e-13. A scratch rebuild is byte-identical to the production marts.
- **C2** (`scripts/build_marts_churn_alerts.py`, 3 marts). Independent weekly series (0 mismatches in 4,914 rows),
  baselines, predictive beta-binomial p-values (largest difference 3.3e-12 for quit, 4.0e-8 for complaint, 2.7e-12
  for involuntary failure), alert flags (0 disagreements), BH q, and my own placebo of 2,177 within-app shuffles.
- **Window.** C1 uses only common-window Play reviews: 62,559 reviews of 18 apps, 2025-03-01..2026-11-30, Arabic,
  usable. No Apple row and no review outside the window enters a C1 model or share (the silver refits use the
  4,850 silver reviews by design and say so).
- **Look-ahead (C2).** The baseline of week t uses weeks t-13..t-2 only. I cut the input at 2026-03-01 and at
  2025-09-07 and re-ran C2's own code: all 28 columns that do not pool over the whole window stayed byte-identical
  for the weeks before each cut (2,808 and 1,458 rows). q-values move after a cut because Benjamini-Hochberg pools
  every tested week; that makes the q-values a look back, which the app and the article say. The release context
  needs >= 5 reviews of a version, so about 3 events per cut become known only in hindsight (1-2 app-weeks).

## 3. Verified numbers

One line per number group, cited by `work-logs/A14-numbers.csv` and the A12 registry. Brackets are 95% CIs.

- V01 problem reviews: 29,998 of the 62,559 window reviews name a problem (18 apps).
- V02 mix of problem reviews: involuntary-type 65.5% [65.0%, 66.0%]; voluntary-type 22.2% [21.7%, 22.7%]; unspecified 12.3%.
- V03 involuntary-type is the largest group in 16 of 18 apps.
- V04 rage-quit reviews: 771 in the window; 770 inside problem reviews (1 names no problem).
- V05 voluntary vs involuntary, odds of a rage-quit: 1.38 [1.12, 1.70], p = 0.003 (CR1 by app-week, 1,543 clusters).
- V06 the same across apps: jackknife CI [0.83, 2.30]; leaving one app out moves it from 1.13 to 1.52; CR1 by app [0.87, 2.17].
- V07 credit counted as involuntary: 1.04 [0.83, 1.29].
- V08 silver labels: 1.62 [1.17, 2.23] (3,489 problem reviews, 282 quits); credit as involuntary 1.45 [1.06, 1.98].
- V09 credit decision vs an unspecified complaint: 2.13 [1.50, 3.02] (404 reviews, 48 quits); silver labels 0.76 [0.37, 1.56] (75 reviews).
- V10 87% of the 404 credit-decision reviews come from tabby and Tamara, the two BNPL apps (224 and 127).
- V11 login / OTP / Nafath vs unspecified: 0.74 [0.60, 0.92], q = 0.007; crash / slowness: 0.11 [0.08, 0.16].
- V12 fix first: 10 apps have at least 20 rage-quit reviews; login / OTP first in 6, transfer failure in 2, credit decision in 1, fees in 1.
- V13 the top class is clear (first in at least 95% of 2,000 bootstrap draws) in 6 of the 10.
- V14 market-wide, login / OTP sits behind 24.7% [21.2%, 28.4%] of the 771 rage-quit reviews; transfer 16.5%; fees 15.2%; unspecified 22.3%.
- V15 tabby: credit decision ranks first in 94.55% of draws, so its flag is borderline (14 of 40 seeds would call it clear).
- V16 alerts: 2,052 app-week tests (684 app-weeks, each tested on 3 metrics); 95 raw alerts (4.6%); 21 pass FDR (complaint 10, involuntary failure 10, quit 1).
- V17 the 21 FDR alerts fall in 14 app-weeks at 6 apps.
- V18 placebo: 200 within-app shuffles leave 6.25 FDR alerts per shuffle on average (my 2,177-shuffle run: 6.47), against 21.
- V19 largest FDR alert by effect: Alinma Bank, any complaint, week of 2026-04-26: 91.9% vs 41.3% (n = 24).
- V20 tabby, involuntary failure, week of 2026-07-26: 56.7% vs a baseline of 10.4% (n = 286); q = 0.0002; releases 4.85.1 and 4.85.2; payday week.
- V21 payday and post-payday weeks are 42 of the 91 weeks (46%).
- V22 CX proxies: effort proxy 1.7% [1.6%, 1.8%] of reviews market-wide; average stars run from Tamara 4.39 to SAB 1.70.
- V23 limits: 6 of 12 standard churn analyses cannot be done with app reviews.

## 4. Top alerts, checked by hand

1. Alinma Bank, complaint, 2026-04-26: n 24, 91.9% vs 41.3%, +50.6 points [37.6, 61.2], q 0.0047, placebo 0.022;
   payday week, patch 1.10.5, and SNB and stc bank flagged the same week.
2. Tamara, complaint, 2026-02-15: n 37, 72.4% vs 19.7%, +52.7 points, q 0.00045, placebo 0.061; Ramadan, four
   releases, and review volume at 0.36 of its baseline (a change in who reviews is possible).
3. tabby, involuntary failure, 2026-07-26: n 286, 56.7% vs 10.4%, +46.3 points [39.5, 52.7], q 0.00023, placebo
   0.286; payday week, releases 4.85.1 and 4.85.2, volume 3.69 times its baseline.

## 5. Defects fixed

| # | Where | Defect | Fix | Before -> after |
|---|---|---|---|---|
| D1 | C2 `CAV["model"]` | The model caveat in all three alert marts still said the human VERIFY round was pending, and quoted pre-A13 scores. | Replaced with the post-A13 A8b wording (human-verified headline 0.753 [0.695, 0.805], 4-head mean 0.784 [0.730, 0.828], unmet need 0.545 [0.399, 0.699], no human score for escalation). New `human_check_caveat()` asserts the quoted numbers against `reports/human-verification.json` and fails the build if the caveat says "pending"; the JSON joins the hashed inputs. Only the `caveat` column changed (95 + 4,914 cells; validation content identical). | events `3884da82…` -> `a91b1dfd…`; validation `347fb888…` -> `13602f32…`; weekly `f153a9e3…` -> `9c56a719…`; script `11fc646a…` -> `4ab7b1d4…` |
| D2 | C1 headline CH7 | `source_filter` said `scope='app'`, but the value, CI and n come from the market row. | `scope='market_pooled'`. One cell changed. | headlines `36ca78b5…` -> `687e54d1…`; script `9f338b88…` -> `227b3f28…` |

Both builds ran twice into scratch and once into production; the three outputs are byte-identical, and no other
mart changed (the other six C1 marts keep the hashes in the C1 log). Three slips in the C2 log were corrected in
place, without moving any line: line 121 listed alerts per app as app-weeks; line 200 gave the release odds ratio's
lower bound as 0.33 (it is 0.3248); line 246 gave 1,975 string cells (the build reports 1,986).

## 6. Reported, not changed

- **tabby's fix-first flag is a coin flip** (V15). The app shows the share and marks it "Borderline".
- **Credit decisions are a lead, not a finding.** The model and silver labels disagree (V09), and the class sits in
  two apps (V10). The app, the article and the memo say so.
- **The voluntary-versus-involuntary gap is fragile** (V05-V08). It rests on credit decisions in the model labels.
- **q-values are screening scores.** The placebo leaves about 6 FDR alerts per shuffle (V18); raw alerts fire at
  about the chance rate; BH pools all weeks, so this is a retrospective look, not live monitoring. Dropping the
  in-sample training rows keeps 20 of the 21 FDR alerts (tabby complaint 2026-07-26 goes from q 0.047 to 0.081).
- **Salary-week alerts are a lead.** Alert weeks fall in payday weeks more often (odds ratio about 3.5), but payday
  and post-payday weeks are 46% of all weeks (V21), and only one exit-intent alert passes FDR (barq, 2025-08-31).
- A6 argmax ties: 100 rows in the corpus, 50 in the window, resolved by the first class. Negligible; worth one line
  in the methods.
- A hard-coded 10 at `build_marts_churn_drivers.py` line 643 (minimum events) and the group tie rule at line 1334.
  Both match the documented rules; I left them.
- C2's `tested_app_weeks` for metric `all` (2,052) sums the three metrics: 684 app-weeks, each tested on all three.
  The app, the article and the README say "2,052 app-week tests" or "684 app-weeks on three measures".

## 7. Integration

- **DuckDB.** `scripts/build_duckdb.py` registered the 10 `mart_churn_*` views: 62 -> 72 views, 0 removed, 0 of the
  62 earlier definitions changed.
- **SCHEMA.** New sections "Churn-driver marts" and "Churn-alert marts" with reading rules.
- **Space export.** `scripts/export_space_data.py` ships the 10 marts (38 tables, 2.84 MB), drops
  `ibm_churn_type`, and applies the public naming rule to every string cell and to the manifest (section 8). Two
  exports are byte-identical; privacy checks are 0 over 302,426 reviews and 16,259 law articles.
- **Space, Tab 1.** New module `space/fp/why_leave.py`, shown after the scorecard: a caveat banner, five tiles, the
  problem mix (three views), the voluntary-versus-involuntary forest (six estimates), the class forest with silver
  rings, attributable fractions market-wide and per app (with stability verdicts), the CX proxies, the weekly
  alerts (app and metric selectors, baseline band, FDR triangles, top-10 table with release and calendar context)
  and the limits table. Every card has its n, a SQL / CSV drawer and its caveats. Screenshots: `work-logs/I1-screens/`.
- **Tests.** `space/tests/test_app.py` gained four tests (the section on screen with its caveats; alert markers and
  verdicts against the marts; the churn marts in the export; the naming rule), `test_new_drawers_open` opens three
  more drawers, and the Churn radar minimum rose from 9 to 17 charts.
- **Article.** `reports/hf-article.md` "Why they leave" is filled: what the two kinds of churn mean and what reviews
  cannot measure, then four findings (the problem mix; the fragile voluntary gap and the credit lead; login first on
  the fix list; the weekly alerts with the placebo and one checked alert) and two chart markers. The article said
  "2,052 app-weeks tested on three measures"; 2,052 counts tests (684 app-weeks x 3 metrics), so the article, the
  app tiles and V16 now say so.
- **X drafts.** The six lines A14 listed now say "agentic system" (Arabic: نظام ذكاء اصطناعي وكيلي), the stale
  "human check pending" caveats are gone, the quit examples are labelled as my paraphrase, and macro-F1 has a plain
  gloss. To stay within 276 weighted characters, post 7 drops "kept 1,198 of 1,200" (the README and the dataset card
  keep it); English 7/7 weighs 276 and Arabic 7/7 267.
- **README and memo.** README finding 8 ("Eight results") and a memo bullet under "Other results", both from section 3.
- **Number traces.** `work-logs/A12-numbers.csv` (247 registry entries, 332 rows) and `work-logs/A14-numbers.csv`
  (106 rows) rebuild with 0 errors; the tools sit in `work-logs/I1-artifacts/numbers/` and `.../a14/`. The A14
  trace's README citations were stale after A13's README edits (1 to 8 lines off), so each now points to the line
  that holds its excerpt; one row cited `A12-numbers.csv` line 152, which never held its excerpt, and now cites
  `reports/human-verification.md` line 6.
- **Push scan.** `work-logs/A10-artifacts/push_scan.py` gained the naming check and exits 1 on any hit. Run on the
  77 changed or new files plus every tracked public file (99 files): 0 secrets or tokens, 0 review IDs, 0 reviews
  sharing a 6-word run, 0 law articles sharing a 7-word run, 0 naming hits in 59 public files. The 2 path hits are
  the scan's own patterns.
- **Tests.** Space 22 of 22 pass; `scripts/test_*.py` 8 of 8 pass.

## 8. Naming rule (Jyad's decision, relayed by the coordinator)

The app names no vendor, model or compute provider. User-visible text says "agentic system" or "a fine-tuned Arabic
language model". The export rewrites the phrases in the A8a / A8b / C1 / C2 caveats (`PUBLIC_TEXT`) and asserts that
no string cell and no manifest line matches `PUBLIC_BANNED`. The Space test `test_public_text_names_no_vendor_or_model`
and the push scan both check the Space files, every string cell of `space/data`, `reports/hf-article.md` and
`reports/x-drafts.md`. The root README, the technical reports and the work logs keep the model names. I also took
the outside framing source's name out of the app, the article and the X drafts; the A14 rule already kept it out of
the article.

Open for Jyad: the executive memo (3 mentions) and the Hugging Face dataset card `docs/DATASET-CARD.md` (7) still
name the labelling models and the classifier. The relayed rule did not list them, so I left them.
