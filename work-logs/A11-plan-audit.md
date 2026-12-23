# A11: plan conformance audit (2026-12-23)

Auditor: A10/A11, Opus 5.5 at max effort.
- Sources checked:
  - `../19-AUDIT-everything-google-said.md`: every ➕ item, plus its ✅ items where they make a concrete promise;
  - `../18-FINAL-PLAN.md`;
  - `../20-EXECUTION-PLAN.md`.
- Reasons for changes come from `work-logs/ORCHESTRATION.md` (cited as **O-Ln**, the log line), from the decision files and from the agent logs.
- Evidence was checked in the files themselves, not taken from the logs alone.

Status legend:
- ✅ done;
- 🔄 changed (with the reason);
- ❌ missing;
- ⏸ parked by the plan itself.

## Verdict

**PASS-WITH-FIXES.**
- **Delivered:** the scope that matters for a first private release. That is the 4-tab Space on one data layer: churn radar, calendar-adjusted POS engine, bridge, and methodology & laws. Every chart has its SQL / CSV drawer, and every number carries its n.
- **Changes are explained:** most departures from the plan come from later decisions by Jyad or from audit findings, and each is recorded below with its reason.
- **Built in this pass:** one cheap missing item, `reports/calibration.md`.
- **Still missing, none blocking a private release:**
  - the A12 write-ups (never launched);
  - reliability diagrams and anything by dialect slice;
  - the SAMA Care cross-check;
  - a dialect/sarcasm error analysis;
  - MAPE / RMSE / 95% interval coverage;
  - the human VERIFY round.

## 1. Decisions made later that override the plan

| plan said | overridden by | where |
|---|---|---|
| Sonnet workers, with an Opus/Sonnet split (20 §How it runs, §Model assignment) | **Opus only, max effort**, for every worker and audit after AUDIT-D. The early Sonnet passes are archived and were not used as evidence. The ORCHESTRATION header still says "Workers: Sonnet agents"; that line is stale | O-L13, O-L30, Jyad's standing rule; A5d §0 |
| A cross-family check (GLM) of the labels | **No GLM anywhere in the project.** A5c was stopped and its files deleted | O-L25 |
| Escalation = "support-loop" detector: repeated tickets, branch visits, SAMA mentions (19 Round C) | **Escalation = going to SAMA or another outside authority only.** Repeat contact is not escalation; that class was removed and mapped to none (rubric v1.3) | O-L34, A5d |
| Human gold set of 550 hand labels (18 Trust), or 550 LLM-adjudicated plus an optional spot check of 50 (20 A5) | **Human VERIFY mode at the end:** about 200 test_human reviews, Opus labels pre-filled, one click to accept or fix. Reported as "human-verified" with an anchoring caveat. **Still pending** | O-L35, O-L36 |
| Labeling on the RTX 2060, FP16, batch 32 (19 file 17, 20 A6) | **Fine-tune on RunPod**, not locally ($0.27, 0 pods left). test_human is scored only on local CPU | O-L41, O-L45, A6 D3/D4 |
| Zero-shot `IJyad/jeb` with typed questions (18 Tab 1) | **Distilled, fine-tuned MARBERTv2** trained on Claude Opus silver labels. Zero-shot jeb was about 2/5 on a probe; it is kept as the baseline (macro-F1 0.158) | O-L16, decision 02 |
| Gradio or Streamlit (18 "still open") | **Streamlit on a private Docker Space**, because the HF account is PRO | O-L12, O-L14, decision 01 |
| LinkedIn post (18 week 6) | **X only, no LinkedIn** | 20 §Publishing map |
| Publish when ready | **Everything private first; Jyad flips to public.** Nothing was uploaded in A10/A11 | 20 §Visibility rule |

## 2. Checklist: `19-AUDIT-everything-google-said.md`

| # | promise | status | evidence / reason |
|---|---|---|---|
| 1 | Barq, Tiqmo, ANB, Albilad, AlJazira, SAIB, Vision Bank added; drop apps under ~300 Arabic reviews | ✅ | 18 apps. All have ≥ 316 reviews in the common window (smallest: tiqmo 316; Vision Bank only from 2025-10-25) |
| 2 | GASTAT covariates (CPI, Hajj stats) in Tab 2 inputs | 🔄 | CPI was downloaded (A2). Hajj counts were blocked by a WAF, and A2 did not try to get around it (O-L18). No macro covariate enters the models: "they would need their own forecasts for h>1" (`forecast-methods.md` §6) |
| 3 | Rolling-origin backtests: MAPE/sMAPE, RMSE, MASE vs seasonal naive, coverage and pinball for 80/95% intervals | 🔄 | Built: MASE, sMAPE, pinball 10/50/90 and 80% coverage, each split into Ramadan/Eid and normal periods (§3). **Missing: MAPE, RMSE, 95% coverage.** Low value: MASE/sMAPE are the scale-free choices |
| 4 | Ablation "money table" on calendar features | ✅ | A0–A5 nested ablation; `mart_pos_calendar_ablation`; Space tiles H1/H2 |
| 5 | Baselines: seasonal naive, ETS/ARIMA, Ridge/Lasso; main models SARIMAX/Prophet + LightGBM/CatBoost | 🔄 | Built: seasonal naive, ETS, SARIMA, SARIMAX, Ridge, LightGBM. Prophet was skipped: "adds nothing over SARIMAX with the same regressors and is a heavy install" (A7 log #15). CatBoost: not used, since LightGBM covers that role |
| 6 | Fan chart with event markers; ablation lollipop; residual diagnostics + error-by-regime boxplot | ✅ / 🔄 | The Space fan chart shades events. Ablation is charted. Error by regime appears as a Space table and as report figure 04. Residual diagnostics exist only as a residual/changepoint figure (07); there are no ACF or QQ plots |
| 7 | Document the "no SAMA circulars / rulebook" limit up front | ✅ | Space "Limits, privacy and PDPL" card; README; escalation card note |
| 8 | 1-page executive memo | ❌ | A12 was never launched (see §4) |
| 9 | Your MCP server as a citation drill-down for spikes | 🔄 | Changed in A10. The raw MCP call strings were unreadable and stay in the local mart (`mcp_call`). The Space shows the law title and article in Arabic, a link to the official page (laws.boe.gov.sa), and how each article was checked with the Saudi Laws MCP. No public MCP URL is known, so there is no direct link to the server |
| 10 | City and sector spending elasticity (monthly city, weekly sector, not crossed) | ✅ | `mart_pos_elasticity_city_monthly` / `_sector_weekly`; convention, typical and linear readings (A10 added the monthly caveat to `forecast-methods.md` §5) |
| 11 | Shared law feature file (`law_decisions`) | ✅ | `data/processed/laws/law_decisions.parquet`; DuckDB view (FIX-C re-run) |
| 12 | SAMA Care / official complaint statistics as an outside check on review spikes | ❌ | Not attempted. It needs published aggregates (and the plan said "if they exist"). Fits phase 2 |
| 13 | Support-loop escalation detector (question E) | 🔄 | Redefined by Jyad to SAMA / outside authority only (§1). Counts come only from Claude-verified complaints: 87 of 127 confirmed |
| 14 | SME / merchant tooling as an option in question D | 🔄 | The class exists, but has 1 training example, so it is merged into "Other need" at training and "not modelled" (A5d §8, A6 D2) |
| 15 | Sharia, profit-rate transparency and fee cues (question F) | ✅ / 🔄 | The head was trained. Sharia concern is not charted (BNPL-only, 5 of 10 right on a blind check). Hidden fees are never shown (CV F1 0.29). Both are stated in the Space |
| 16 | Back-to-school in the calendar | ✅ | K-12 school terms 2014/15–2027/28 (FIX-C); school-break terms in the forecasts |
| 17 | Calibration / drift audit by dialect slice (Najdi, Hijazi, MSA, Arabizi) | ❌ | No dialect tagger exists. Not cheap: it needs a dialect classifier or hand tags |
| 18 | Error analysis on dialect and sarcasm | ❌ | Only partly covered: there are disagreement analyses (AUDIT-D, A5d, AUDIT-L) and AUDIT-F blind spot checks, but none sliced by dialect or sarcasm |
| 19 | Deposits and credit by activity as backup series | ✅ | Downloaded (A2, 4,655 series); not used, as planned |
| 20 | Changepoints on residuals (PELT/ruptures) → laws from [T−1, T] ranked by classifier relevance → MCP citations | ✅ | `changepoints.parquet`; `mart_changepoint_law_attribution` (11 changepoints, 62 matches). Framed as co-occurrence only |
| 21 | Full feature schema: lags 1/2/3/6/12, rolling stats, ramadan_days_in_month, eid flags, hajj days, payday_weekend_shift, saibor_3m_lag1, m3_yoy_lag1, atm_cash_share_lag1 | 🔄 | Calendar terms are complete: six exclusive Hijri categories, paydays, weekend shift, school, official Eid windows. The direct models use momentum and lag terms. The macro lags (SAIBOR, M3, ATM share) are out of scope (§6 of the report) |
| 22 | Backtest: train 2015–2021, quarterly folds, h = 1..3, 1-month embargo, holdout 2025-10..2026-10, scalers inside folds, a direct model per horizon | ✅ / 🔄 | All of it, except that the holdout moved to the latest data: last 12 months (2025-12..2026-11) and last 52 weeks. Weekly horizons run h = 1..8. The holdout has been "lightly used" and is disclosed (§3) |
| 23 | Errors for Ramadan/Eid months reported separately from normal months | ✅ | `mart_pos_regime_errors`; Space H1/H2 and regime table |
| 24 | Ingestion with `hijri-converter` | 🔄 | Uses `hijridate`, the renamed successor of the same library |
| 25 | One Space, 4 tabs, shared calendar layer | ✅ | `space/` (Streamlit, Docker); DuckDB in memory over 26 Parquet tables |
| 26 | Calendar 25th–30th salary window and `regulatory_regime_id` | ✅ | Present in `cal_daily`, `cal_weekly*` and `cal_monthly`. The regime id is unused, because law features were dropped (by design) |
| 27 | Classifier run on the laws → regulatory escalation flag on severe complaint clusters | ✅ / 🔄 | `law_decisions` ranks the articles. Each was then read through the MCP and judged on its topic (A8b). The flags are app-months with verified outside complaints set against the market, and they cite the 3 most relevant articles per complaint type |
| 28 | Inference offline into Parquet; the Space never runs the model | ✅ | Test `test_app_code_never_reads_private_files` |
| 29 | "View SQL / export CSV" on every chart | ✅ | 27 drawers, all opened in A10 |
| 30 | README with real findings | ❌ | A12 (§4). The Space README describes the app but has no findings section |
| 31 | Play for long history, App Store for recent snapshots | ✅ | A1 (Apple capped at 500 per app) |
| 32 | Temperature scaling + reliability diagrams by dialect | 🔄 / ❌ | Temperature scaling and ECE before/after are done (Space; `reports/calibration.md`). **No reliability diagram and no dialect slices** |
| 33 | Time buckets + release dates, not appVersion | ✅ | Weekly/monthly buckets; release events |
| 34 | Release-history (changelog) table | 🔄 | Release dates are inferred as the first review that carries each version (`releases.parquet`, a lower-bound estimate, A1). AUDIT-A D6 flags stale builds; store changelogs were not scraped |
| 35 | Normalize to rates; cross-app charts limited to the overlap window | ✅ | Common window: Play, Arabic, 2025-03..2026-11, 62,559 reviews |
| 36 | Language-ID filter; drop reviews under 3 words or emoji-only | ✅ | `lang_flag`, `is_low_content` (A1) |
| 37 | Alias dictionary (Arabic / English / misspellings) | ✅ | `data/processed/aliases`; `match_policy` fix (FIX-C) |
| 38 | Gold set of 550, Label Studio | 🔄 | See §1: Claude silver (4,850, labeled by Opus agents) plus human VERIFY (pending). Human labels go through a local Streamlit label app (`scripts/label_app.py`, localhost only), not Label Studio |
| 39 | Macro-F1 ≥ 0.78, per-class P/R, ECE, reliability diagram | 🔄 | Headline 0.767 [0.720, 0.879]; the CI includes 0.78 and the point estimate is below it. The 4-question mean is 0.834. Per-class metrics are in the A6 log and ECE is shown. No reliability diagram. Gate 2 rule ("document the gap honestly") is met |
| 40 | Threshold tuning on a 150-review dev split, optimizing precision | 🔄 | No 150-review dev split. The display thresholds come from AUDIT-F blind precision: rage-quit uses P > 0.75 (precision about 0.93), and escalation and migration use verified lists. Temperatures were fitted on val (600) |
| 41 | Weekly rage-quit index (P > 0.75) and post-update spike delta (14 days after vs 30 before) | ✅ | 1.23% [1.15, 1.32]. Post-update: −0.53 pts [−2.48, 0.82] over 383 releases, using a 30-day window before and a 14-day window after (checked in the data) |
| 42 | Sankey chart for migration | ✅ | Verified flows only: 431 named flows, 76 stated moves |
| 43 | Smoke test (Al Rajhi IDs) | ✅ | A1 |
| 44 | Defamation framing: industry benchmarks, always state n, PDPL note in the app | ✅ | n on every card (A10 trace); a "screening signal, not a compliance finding" note; a PDPL bullet in the Limits card |
| 45 | PII stripping | ✅ | A1, A1-fix, AUDIT-A (`test_pii` 67 cases) |
| ⏸ | Phase-2 items: Tadawul, punitive-decisions risk matrix, Rulebook mapping, open banking, cross-city migration proxy | ⏸ | Parked by the plan; nothing built, as intended |

## 3. Checklist: `18-FINAL-PLAN.md` (items not already above)

| promise | status | evidence / reason |
|---|---|---|
| Tab 1 churn radar: friction, rage-quit over time, bank → fintech matrix | ✅ | Churn tab: scorecard, friction mix, weekly rage-quit, Sankey, needs, escalation grid, post-update |
| Tab 2 POS engine: real growth vs Ramadan/Eid/Hajj and paydays, plus a Vision 2030 cashless trajectory | ✅ | POS tab: tiles H1–H7, fan chart, elasticity, cashless scenarios (labelled as scenarios, not forecasts) |
| Tab 3 peak-load monitor | ✅ | Bridge tab. OR 1.17 [1.04, 1.31], driven by Barq: leave-one-out p = 0.66, shown as a warning |
| Tab 4 regulation and methodology; laws are NOT forecast features | ✅ | Methodology tab: laws appear as co-occurrence, never as causes |
| NBO from unmet needs | ✅ | Needs ranking per app (10 of 18 apps have a clear top need) |
| Publish only aggregates: no user names, no review IDs, no bulk text | ✅ | A10 privacy sweep: 0 IDs, 0 review or law text |
| README with 3 non-obvious findings; LinkedIn post | ❌ / 🔄 | A12; X instead of LinkedIn |
| Week-1 checks: jeb input format, POS back to ~2015, Arabic text with dates | ✅ | A4, A2 (monthly 2016+, weekly 2020+), A1 |

## 4. Checklist: `20-EXECUTION-PLAN.md`

| phase / agent | status | notes |
|---|---|---|
| Google AI Mode for judgment calls, logged in `decisions/` | ✅ | 2 decision files (UI and language; labeling design) |
| Data rules (polite scrape, PII at ingest, raw never published, `-I`) | ✅ | A1, AUDIT-A, A10 |
| A1–A4 + Gate 1 | ✅ | O-L15–L19 |
| A5 gold set | 🔄 | Opus A/B double labels plus Opus adjudication, with κ reported (O-L31, O-L33). Human VERIFY at the end (§1) |
| A6 labeling run | 🔄 | MARBERTv2 on RunPod; temperature scaling; metrics. **`reports/calibration.md` was missing: built in A11.** Dialect slices and the sarcasm analysis are still missing |
| A7 forecasting + Gate 2 | ✅ | A7v2 + AUDIT-E; `reports/forecast-methods.md` (planned as `forecasting.md`) |
| A8 marts (every number carries its n) | ✅ | A8a + A8b. The MCP citation links were made readable in A10 |
| A9 Space, checked in Playwright | ✅ | A9, then A10 re-walk |
| A10 code and data QA | ✅ | This round focused on the app. Script and leakage reviews were done earlier by AUDIT-A/B/C/D/E/F/L. 42 numbers re-derived |
| A11 plan auditor | ✅ | This file |
| **A12 write-ups:** README with 3 findings, 1-page executive memo, HF dataset card, X drafts | ❌ | Not launched. The language question is answered (decision 01: English-first, with separate EN and AR posts). Needs the safe-headline wording from AUDIT-E / A8b and Jyad's review |
| Gate 3 → Jyad; private uploads | ⏸ (pending) | Nothing uploaded. The Space is ready for a private upload after Jyad's OK |

## 5. Built in this pass (cheap, low-risk)

**`reports/calibration.md` (new).** The planned calibration report.
- Per-question test macro-F1 with CIs, zero-shot baseline and gain, ECE before → after, and temperatures.
- Thin-class 5-fold CV metrics.
- The display rules and the items not done.
- A script generates it from `space/data/space_model_quality.parquet` and `cv_thin.json`, so no number is retyped.
- It holds no review text or IDs.

The A10 fixes also closed or improved these plan items:
- MCP drill-down → readable citation + official link + check label (item 9);
- the monthly elasticity caveat (item 10);
- n on every card (item 44);
- the git-ignore coverage of DuckDB backups and of uid-bearing audit files.

## 6. Missing items not built (with a rough size)

| item | why not now | size |
|---|---|---|
| A12 write-ups (README findings, memo, dataset card, X drafts) | A whole phase; public-facing wording needs Jyad's review | A12 agent |
| Reliability diagrams (per question) | Needs binned test_silver probabilities exported as a new Space table, plus a chart and a test. At n = 250 the bins are noisy | about 0.5 day |
| Calibration and errors by dialect slice; sarcasm error analysis | No dialect tagger. Needs hand tags or a dialect model, and reading reviews | 1–2 days |
| SAMA Care cross-check | Needs published complaint aggregates, which may not exist | phase 2 |
| MAPE / RMSE / 95% interval coverage | 95% needs new interval quantiles from the backtests; MAPE adds little to MASE and sMAPE | about 0.5 day |
| Human VERIFY round (about 200 test_human) | Needs Jyad (VERIFY mode in the label app, at the end) | Jyad, about 1–2 h |
