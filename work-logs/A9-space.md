# A9 — Saudi FinPulse Space (Streamlit, Docker)

Builder: A9 (Claude Opus). Date: 2026-12-23. Status: **built and tested locally. Nothing has been uploaded.**
The orchestrator handles the private Hugging Face upload after QA.

## Result

`space/` holds one Streamlit 1.69 app with 4 tabs, set up as a Docker Space (`sdk: docker`, `app_port: 8501`, user 1000).
- It reads only 26 Parquet tables in `space/data/` (1,796,745 bytes, plus a 37.6 KB `manifest.json`). They are registered as views in an in-memory DuckDB.
- There is no model, no DuckDB file and no raw review at runtime.
- Every chart card shows its n and has a **SQL / CSV** button. The button opens a drawer with:
  - the query behind the chart;
  - the source view's definition as stored in `finpulse.duckdb`, shown as text;
  - the view the Space registers;
  - a CSV of the chart rows and a CSV of the whole table.

Results:
- **AppTest suite:** 9/9 pass.
- **Headless Chromium check:** all 4 tabs have 0 exceptions, 0 error alerts, 0 empty charts and 0 console errors.
- **Docker:** the build succeeds, and the container passes the same check.

## Structure

```
space/
  README.md              HF front-matter (sdk: docker, app_port: 8501) + what/data/privacy/run/rebuild
  Dockerfile             python:3.11-slim, useradd -u 1000 user, USER user, HOME=/home/user, PATH=/home/user/.local/bin:$PATH,
                         WORKDIR $HOME/app, pip install --user -r requirements.txt, EXPOSE 8501, HEALTHCHECK /_stcore/health
  .dockerignore          tests/, __pycache__, secrets.toml, logs, .git
  .gitignore             __pycache__/, *.pyc, .pytest_cache/, secrets.toml
  requirements.txt       pinned: streamlit 1.69.0, duckdb 2.0.1, pandas 3.1.2, pyarrow 26.0.1, numpy 2.4.6 + full closure (35 pins)
  .streamlit/config.toml headless, no file watcher, XSRF on, usage stats off, toolbar "viewer", error details "type", theme + fonts
  app.py                 page config, CSS, masthead, st.tabs(..., key="tab", bind="query-params") with lazy .open guards, footer
  fp/tokens.py           colours (validated palettes, see Design)
  fp/data.py             manifest, identifier/literal guards, in-memory DuckDB (cache_resource), q() (cache_data), CSV export
  fp/ui.py               CSS, number formats, tiles, HTML legends, ui.echart() wrapper, tables, chart_card + SQL/CSV drawer
  fp/charts.py           ECharts option builders (dot+CI, heatmap, line+band, sankey, range bars, dumbbell, fan) with
                         deterministic layout (label widths computed in Python, HTML legends, round axis ticks)
  fp/masthead.py         bilingual title + "Two clocks" weave (signature chart)
  fp/tab_churn.py        Tab 1   fp/tab_pos.py  Tab 2   fp/tab_bridge.py  Tab 3   fp/tab_method.py  Tab 4
  tests/test_app.py      AppTest + data privacy tests; runs as a plain script or under pytest
  data/                  26 Parquet tables + manifest.json
scripts/export_space_data.py   copies and slims the marts deterministically (written by A9; run from the project root)
work-logs/A9-screens/          A9-1..4-<tab>.png (full page, 1440 px wide) + A9-1..4-drawer.png
```

Run locally from `space/`:
```
..\.venv\Scripts\python.exe -I -m streamlit run app.py --server.address=127.0.0.1 --server.port=8765
```
Tabs can be deep-linked with `?tab=POS+engine` and similar.

## Data: `scripts/export_space_data.py`

- **Inputs:**
  - the 23 marts listed in `MARTS_TO_EXPORT`;
  - `_manifest_a8b.json`;
  - `finpulse.duckdb`, opened read-only and used only for the view SQL;
  - the A6 metrics (`summary.json`, `posthoc_finetuned_vs_zeroshot.json`, `cv_thin.json`);
  - `label_schema.json` (names and questions only).
- **Never reads** `data/processed/labeling/verified_candidates/`, which is recorded in the manifest under `never_read`.
- **Output:**
  - 23 slimmed marts and 3 derived tables: `space_model_quality` (8 rows), `space_label_schema` (28) and `space_bridge_leave_one_out` (8);
  - zstd-9 Parquet with schema metadata stripped;
  - `manifest.json`: per table, the kind, source, view SQL with the local root removed, the columns, the bytes, a SHA-256 and every dropped column with its reason.
- **Deterministic:** two full runs produced byte-identical files.
- **Excluded:** `mart_law_calendar`. Law events appear only through the changepoint co-occurrence table.
- **Dropped columns** (reasons are stored in the manifest and shown in each drawer):
  - `mart_review_migration_matrix`:
    - `praise_argmax_from` is a model praise count. It is never to be read as a migration count (SCHEMA rule).
    - `candidates_from` is a model candidate count (AUDIT-F).
    - `alias_match_share_from` and `ambiguous_from` are candidate-stage diagnostics.
  - `mart_review_escalation_monthly`: `sama_candidate_count`. AUDIT-F says never show model counts of SAMA escalation.
  - `mart_review_escalation_law_refs`: `topic_en` and `scope_en` paraphrase article content, `note` is a free-text verification note, and `mcp_lookup_hint` is internal.
  - `mart_changepoint_law_attribution`: `mcp_note` paraphrases articles, and `relevance_terms` are screening keywords.
- **Privacy checks** are asserted at export time and recorded in `manifest.json`:
  - 0 forbidden columns;
  - 0 cells with a local path;
  - 0 long hex runs outside URLs;
  - 302,426 reviews scanned: 0 share a 6-word run with any exported string (58 export 6-grams that lie inside public law titles are excluded);
  - 0 review IDs;
  - 16,259 law articles scanned: 0 share a 7-word run outside titles;
  - 3,150 distinct string cells checked.
- **Size:** `space/data` is 1.9 MB, well under the 50 MB budget. The largest table is `mart_review_post_update_events` at 737 KB.

## What each tab shows, and the required caveats

| Tab | Content | Caveats on screen |
|---|---|---|
| Churn radar | <ul><li>5 headline tiles (bilingual labels)</li><li>App scorecard heatmap: 6 measures against the other 17 apps, ▲▼ at BH q < 0.05</li><li>Rage-quit index by app (dot + 95% Wilson CI, colour by app type)</li><li>Weekly trailing fixed-weight market line with an optional app overlay (n ≥ 200)</li><li>Friction mix</li><li>Sankey **"Compared with or moving to"** with a top-14 table of verified reviews, **stated moves** and share CI</li><li>Unmet needs per app (NBO), ◆ = clear top need</li><li>Escalation grid (red/amber with icons) plus a law-refs table: citation string, MCP call, check level</li><li>Post-update dot + CI</li></ul> | <ul><li>Common window only (Play, Arabic, Mar 2025 – Nov 2026)</li><li>Verified-only counts:<ul><li>escalation 87/127, 68.5% [60.0, 75.9]</li><li>migration 89.7% [86.7, 92.0]</li></ul></li><li>Lower bounds</li><li>"Considering a switch" is never shown alone (merged into "Quit or considering")</li></ul> |
| POS engine | <ul><li>6 tiles</li><li>Fan chart for 22 series (80/95% bands, shaded Ramadan/Eid periods)</li><li>Scorecard vs seasonal naive (backtest / 2026 holdout)</li><li>Calendar ablation (weekly ridge dense + monthly SARIMAX)</li><li>Ramadan/Eid error table</li><li>Sector/city effects as range bars, with every % reading defined</li><li>Cashless scenarios</li></ul> | <ul><li>The NOT CONFIRMED holdout sentence appears in the tile, a warning, the ablation warning, the table note, the fan note (monthly) and a tooltip</li><li>Holdout "lightly used, not pristine"</li><li>+school −3.5% (p = 0.29) as the primary result</li><li>Construction / Recreation picks marked as a toss-up</li><li>One-day events: quote the typical reading</li></ul> |
| Peak-load bridge | <ul><li>Two aligned panels: failure index with CI, and POS value. Week-after-payday and Ramadan/Eid weeks are shaded.</li><li>Forest plot of odds ratios (log scale)</li><li>Per-app week-after-payday dots</li><li>Leave-one-app-out table</li></ul> | <ul><li>Warning built from the marts: "driven by Barq … with Barq left out, p = 0.66; p < 0.05 in 17 of 18 leave-one-out fits"</li><li>Payday week n.s. and leans on Al Rajhi</li><li>Ramadan OR 0.99 [0.86, 1.14]</li><li>Without the two highest weeks: OR 1.08 (p = 0.15)</li></ul> |
| Methodology and laws | <ul><li>Pipeline diagram (HTML, 3 lanes)</li><li>Rubric table: 6 questions, 28 classes, shown / merged / verified-only / not-shown pills, CV F1 for thin classes</li><li>Model-quality tiles: **0.767 [0.720, 0.879] next to the 4-question mean 0.834 [0.775, 0.874]**, gain over zero-shot +0.609, human verification **pending**</li><li>F1 dumbbell (zero-shot → fine-tuned) and ECE dumbbell</li><li>Changepoint → law table grouped by changepoint</li><li>Limits / PDPL card</li><li>Data inventory</li></ul> | <ul><li>"Co-occurrence, not attribution" warning</li><li>Citation strings only; ISO dates are bidi-isolated so they keep their order inside the Arabic</li><li>No SAMA circulars</li><li>Claude-family labels</li><li>Play-only common window</li><li>Aggregates only</li><li>Dialect calibration not measured</li></ul> |

Hidden by design (AUDIT-F):
- considering-switch alone;
- prefers-this-over-competitor;
- hidden fees (CV F1 0.29);
- any model count of SAMA escalation or migration;
- `sama_candidate_count`;
- `praise_argmax_from`.

No review text, user names, review IDs or law text appear anywhere.

## Design

I loaded and followed the `frontend-design` and `dataviz` skills.

**Identity: an "Umm al-Qura almanac / two clocks" look.**
- Colours: paper #F7F8F5, ink #16201C, primary #0A5F4E.
- Fonts: Reem Kufi for headings, IBM Plex Sans Arabic for body text, IBM Plex Mono for metadata.
- The signature chart is the **Two clocks** weave: a 2015–2027 year × week grid. Payday columns stay fixed since 2018, while the Ramadan band drifts about 11 days earlier each year.

**Palettes** were checked with `validate_palette.js` in light mode on #F7F8F5. None fails.
- App types (#008463 #3A6FD8 #E46F2E #C2448F): CVD warning at 6.1 for bank vs BNPL, and orange contrast is below 3:1. So every Sankey node and dot row carries a text label.
- Calendar colours: contrast warnings only, covered by the legend and row labels.
- Diverging poles #2F6FD6 / #D0533A and the single-hue teal ramp: pass. The ramp is capped at step 6 so ink labels stay legible.
- Status red and amber always come with ▲ / ● icons.

**Layout fix this round.** ECharts measured text before the web font loaded, and this produced several visible faults:
- legends overlapped;
- long y-axis labels were clipped ("lational POS value", "AIB (Saudi …)");
- the "8.95%" axis ends were odd.

What changed:
- All legends are now HTML above the chart.
- Label margins are computed in Python. The width estimator is within −1% to +4% of the widths measured in the browser.
- Axes use round 1/2/2.5/5 ticks and are clamped at 0 for shares, MASE and F1.

**Other fixes this round:**
- Week-after-payday bands had zero width. They now use exclusive period ends (+7 days, or +1 month on monthly series).
- Sankey labels overlapped. `nodeGap` is now 14 and the height scales with the flows.
- Selectbox defaults were out of sync with the chart drawn on first load: the elasticity effect and the cashless basis.
- The masthead said POS data starts in 2015. It is corrected to 2016; the calendars cover 2015–2027.
- The Mermaid pipeline rendered at about 9 px. It is replaced by an HTML lane diagram.
- The rubric table repeated the same "how used" text on every row. It is now shown once per question.
- The changepoint table is grouped per changepoint.

**Mobile (420 px):**
- The masthead, tiles, pipeline and columns stack.
- Heatmaps and charts with long labels scroll sideways (CSS on `st-key-wide_*`, under 820 px only).
- Tables scroll sideways.

## Tests

1. **`python tests/test_app.py`** (from `space/`, with the project venv): **9 passed, 0 failed**.
   - For each tab:
     - no exception and no `st.error`;
     - at least 9 / 6 / 4 / 3 ECharts;
     - every chart has alt text, series, and data rows (Arrow datasets);
     - no private `_legend` key leaks into the spec.
   - The SQL drawer opens on each tab and shows `SELECT` and `CREATE VIEW`.
   - The required caveats are on screen: the NOT CONFIRMED sentence, "driven by Barq" with p = 0.66, and "Co-occurrence, not attribution".
   - No forbidden columns, and `data/` is under 50 MB.
   - The manifest privacy counters are all 0.
   - The app code never mentions `verified_candidates`, opens no `.duckdb` file and uses DuckDB in memory only.

   pytest is not installed in the project venv. I did not install it. The file is also pytest-compatible.

2. **Headless Chromium** (playwright-core, final run on 127.0.0.1:8765, 1440 px):

   | Tab | Page height | Exceptions | Error alerts | Charts | Empty charts | Console errors | Drawer |
   |---|---|---|---|---|---|---|---|
   | Churn radar | 7,422 | 0 | 0 | 9 | 0 | 0 | opens, 6 downloads |
   | POS engine | 5,190 | 0 | 0 | 6 | 0 | 0 | opens, 4 downloads |
   | Peak-load bridge | 3,209 | 0 | 0 | 4 | 0 | 0 | opens, 2 downloads |
   | Methodology and laws | 4,256 | 0 | 0 | 3 | 0 | 0 | opens, 2 downloads |

   The 420 px run also gave 0 exceptions and 0 console errors on every tab.
   Screenshots: `work-logs/A9-screens/A9-1-churn-radar.png`, `A9-2-pos-engine.png`, `A9-3-peak-load-bridge.png`, `A9-4-methodology-and-laws.png`, and `A9-1..4-drawer.png`.

3. **Docker.**
   - Docker 28.4.0 is installed, but the Docker Desktop engine was stopped. I started it for the build.
   - `docker build -t finpulse-space-a9 space/` exit 0, 2 min 27 s; image 938 MB. All 35 pinned wheels installed on Linux / CPython 3.11.
   - `docker run -p 127.0.0.1:8502:8501`: health "ok" after 2 s.
   - Inside the container: `uid=1000(user)`, `HOME=/home/user`, PATH starts with `/home/user/.local/bin`, app in `/home/user/app`, `.streamlit/config.toml` present, `tests/` excluded.
   - The same headless check against the container: 0 exceptions, 0 console errors, 9 / 6 / 4 / 3 charts, drawers open.
   - Afterwards I stopped the container, removed the image and stopped Docker Desktop again. The build grew Docker's disk by roughly 1 GB.

4. **Clean-up.**
   - The Streamlit server is stopped.
   - The MCP browser tab I used (index 6) is at about:blank. The other tabs were not touched.
   - My temporary screenshots and MCP snapshots under `Desktop\.playwright-mcp\` are deleted.
   - `__pycache__` is removed from `space/`.

## Known issues and notes for QA

1. **Fonts come from Google Fonts in the visitor's browser** (config.toml theme fonts). If that is blocked, the app falls back to system fonts. Chart layout no longer depends on font metrics.
2. **Citation strings carry an A8b template artifact.** In `mart_changepoint_law_attribution` the Arabic text includes an English word, e.g. «سريان بعد 1 days من النشر». They are shown as-is, because the brief says "MCP citation strings only". Fix in the A8b builder if wanted.
3. **The weave does not outline the review window.** An ECharts markArea on a category heatmap did not render, so the note names the window (rows 2025–2026) instead.
4. **Sankey tooltips show verified counts only.** Stated moves are shown in the table under the chart.
5. **The pipeline diagram has no drawer**, because it is not a data chart.
6. **Some caveats are stated rather than resolved:** human VERIFY round pending, dialect calibration not measured, no SAMA circulars, Claude-family labels.
7. **Hosting:**
   - `enableXsrfProtection = true` and uploads are off (max 1 MB).
   - CSV downloads use `on_click="ignore"`, so they do not rerun the app.
   - If HF's proxy ever breaks downloads, check XSRF first.
8. **README front-matter has no visibility key.** Create the Space as **private** at upload time; the README does not set it.
