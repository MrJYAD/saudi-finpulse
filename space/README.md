---
title: Saudi FinPulse
emoji: 🌙
colorFrom: green
colorTo: indigo
sdk: docker
app_port: 8501
pinned: false
license: mit
short_description: Saudi banking-app churn and two-calendar card spending
---

# Saudi FinPulse · النبض المالي السعودي

Why customers leave Saudi banking apps, and how the Hijri and Gregorian calendars move card spending. This Streamlit app reads precomputed aggregates from two public Saudi sources: 62,559 Arabic Google Play reviews of 18 banking, wallet and BNPL apps, and SAMA point-of-sale (POS) statistics.

## Three results to start with

- Hijri calendar terms cut weekly forecast error in Ramadan and Eid weeks by 68% (95% CI 53–76%, 22 weeks). On monthly data the same gain is **not confirmed** on the 2026 holdout.
- 1.23% of reviews read as an outright quit (95% CI 1.15–1.32%). The index counts reviews above P = 0.75, so it under-counts real exits.
- Payment-failure complaints rise in the week after payday (odds ratio 1.17, 95% CI 1.04–1.31), and one wallet carries the effect: with Barq left out, p = 0.66.

## The four tabs

| Tab | What it shows | Read it with |
|---|---|---|
| **Churn radar** | App scorecard against the market; "Why they leave" (failures against choices, the problems that come with a quit, what each app should fix first, customer-experience proxies, weekly early-warning alerts, and what reviews cannot measure); rage-quit index by app and week, friction mix, the "compared with or moving to" Sankey, unmet needs per app (next best offer), escalation flags, and complaints after app updates | Sankey and escalation counts are reviews that the agentic system confirmed (verified precision 89.7% and 68.5%). Recall is unknown, so both counts are lower bounds. "Why they leave" shows associations, not causes: the gap between voluntary and involuntary friction is fragile, and alert q-values are screening scores. |
| **POS engine** | Forecast fan charts, a backtest scorecard against seasonal naive, the Ramadan/Eid error table, the calendar ablation, city and sector calendar effects, and Vision 2030 cashless scenarios | The no-calendar model beat the calendar model on the monthly holdout (MASE 0.320 against 0.365). Cashless paths are scenarios, with ATM withdrawals as the cash proxy. |
| **Peak-load bridge** | Payment-failure complaints in payday, POS-peak and Ramadan weeks, app by app, with a leave-one-app-out check | The week-after-payday effect depends on one wallet. |
| **Methodology and laws** | Pipeline, label rubric, model quality and calibration, the human check, changepoint-to-law co-occurrence, and the limits | The headline macro-F1 of 0.767 (95% CI 0.720–0.879) sits next to the 4-question mean of 0.834. Against 200 human-verified reviews the headline is 0.753 (95% CI 0.695–0.805), an upper bound because the checker saw the AI answers first. Laws appear as dated context and never as causes. |

Every chart shows its n and opens a **SQL / CSV** drawer: the query behind the chart, the DuckDB view definition of each source table, and downloads for the chart rows and the whole table.

## Data and privacy

- `data/` holds the small Parquet tables listed in `data/manifest.json`. At start-up the app registers them as views in an in-memory DuckDB. It runs no model, opens no DuckDB file and writes nothing.
- Aggregates only: no review text, user names, review IDs or law text. The export script checks every string cell against the 302,426 source reviews (no shared 6-word run) and the 16,259 law articles (no shared 7-word run outside public law titles), records the results in `manifest.json`, and fails if any check fails.
- Review labels are predictions from a fine-tuned Arabic language model, trained on labels from an agentic system (two independent passes plus adjudication). A native Saudi Arabic speaker checked 200 held-out reviews with the agentic system's answers pre-filled and changed 2 of 1,200 answers. Unmet need is the weakest question against those labels (macro-F1 0.545), and escalation has no human-labelled score, because none of the 200 reviews names SAMA or another outside authority.
- Cross-app comparisons use Google Play Arabic reviews from 2025-03-01 to 2026-11-30. Vision Bank's Play history starts on 2025-10-25.
- The law corpus holds Saudi laws and regulations; SAMA circulars are absent. Law references give context and are not compliance findings. Nothing here is legal or investment advice.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

Or with Docker, as the Space runs it:

```bash
docker build -t finpulse-space .
docker run --rm -p 127.0.0.1:8501:8501 finpulse-space
```

## Tests

Streamlit AppTest across all four tabs, the SQL drawer, the required caveats and the data privacy checks:

```bash
python tests/test_app.py        # or: python -m pytest tests
```

## Rebuild the data

`scripts/export_space_data.py` exports these tables from the project's marts. It lives in the main project (GitHub repo `saudi-finpulse`), not in this Space. The script slims the marts deterministically, drops columns that must not be shown, writes `manifest.json` with the source view SQL, a SHA-256 per file and the privacy checks, and fails if any check fails. The same tables, with a dataset card, go to the Hugging Face dataset `IJyad/saudi-finpulse-stats`.
