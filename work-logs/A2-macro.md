# A2 — Macro / payments series (SAMA, GASTAT)

Outputs (`data/processed/macro/`): `series.parquet` (201,571 rows, 4,655 series), `catalog.csv`, `checks.csv`, `sector_map.csv`, `city_map.csv`. Raw files and URL list: `data/raw/sama/SOURCES.md`, `data/raw/gastat/ACCESS_LOG.csv`.

## What exists and how far back
| Series | Freq | Range | Source file |
|---|---|---|---|
| POS by sector + city (value SAR thousand→mn, count k), W1 16 flat sectors | W | 2020-05-10 → 2024-11-23 (237 wks) | 324 weekly PDFs |
| same, W2 (renamed with "&") | W | 2024-11-03 → 2025-07-19 (37 wks) | PDFs |
| same, W3 "By Activities" (parents Transportation 6 kids, Health 3, Recreation&Culture 2) | W | 2025-06-29 → 2026-12-19 (77 wks) | PDFs |
| POS city x sector (62 city nodes incl. "Total" and "Other cities") | M | 2024-01 → 2026-11 | SAMA open-data portal (cid=116) |
| POS hist by sector (17 groups, W1-like) and by city (incl. terminals, 14 main cities) | M | 2016-01 → 2023-12 | portal |
| POS national by activity (30d/30e) | M/Q/A | 2024-01 → 2026-10 | Monthly Statistical Bulletin Oct-2026 |
| POS totals (30c) | M | 1995-01 → 2026-10 | bulletin |
| ATM withdrawals (30a) | M | 1996-07 → 2026-10 | bulletin |
| E-commerce / mada (30c) | M | 2019-01 → | bulletin |
| M3 (3) / deposits demand, time&savings (11) | M | 1993-01 → 2026-10 | bulletin |
| Bank credit by economic activity (12d) | M | 2021-08 → 2026-10 | bulletin |
| 3M SAIBOR (5-6, monthly average) | M | 2007-01 → 2026-10 | bulletin |
| CPI headline + divisions (8-1, GASTAT index base 2023=100) | M | 2013-01 → 2026-10 | bulletin (GASTAT-sourced) |
| Hajj pilgrims | A | **2026 only**: 1,707,301 (M 893,396, F 813,905) | GASTAT DB API sample file |

## Week definition (weekly POS)
Each PDF covers a rolling 4 weeks, Sunday–Saturday (all 55,372 rows: start weekday Sunday, end Saturday, end−start = 6 days). Dates kept as published ("dd Mon,yy - dd Mon,yy"). 2020 reports print no year; the year is inferred from the SharePoint publish date. Each week appears in up to 4 reports; latest vintage kept. Revisions: max |first vs last| 0.258%, none >0.5%. One source typo: `Z2_Weekly_Point_of_Sales_Transactions.pdf` lists 2020-06-20..2020-06-27 (8 days); start reset to end−6 (29 rows, flagged in checks).

## Sanity checks (see checks.csv)
- Weekly sum of top-level sectors vs Total: value 0.0000%, count ≤0.0052% (all schemes). W3 children vs parent ≤0.0003% value, ≤0.033% count. Sum of city rows vs sector Total ≤0.0052%.
- Portal city x sector: sectors vs city total ≤0.0067% value, ≤0.354% count; children vs parent ≤0.12% value (count up to 13% from small-number rounding). Sum of 61 cities (excluding the "Total" node) vs bulletin national: 0.000% for value and count, 34 months.
- Hist sector total vs bulletin 30c: exact. Weekly (day-weighted) vs hist monthly by sector: ratios 0.999–1.02; "Others" 0.72 because hist has no separate Gas Stations (Others+Gas Stations = 0.9992).
- Weekly vs bulletin 30c monthly total: mean −0.07%, mean |diff| 0.71%, max 5.5% (day-weighting of straddling weeks).
- Bulletin internal consistency (Q4 = annual; 3 months = quarter; quarter-end = quarter for stocks): exact. 8 garbled date cells repaired.
- Duplicates (series_id, freq, period_start, measure): 0. Catalog gaps: 0 for all series.

## Scheme breaks (important for forecasting)
- Sector: W1→W2 is a rename only. W2→W3 (from week ending 2025-07-26) redefines sectors. W3/W2 ratios over 3 overlap weeks and the 17-month bulletin bridge: Furniture ×1.5, Transportation ×1.35, Construction ×1.24, Telecom ×1.27, Recreation ×1.27, Health ×1.18, Restaurants ×0.86; Food, Hotels, Utilities, Gas, Total ≈1.00. Misc/Others re-cut, no equivalent. See `sector_map.csv`.
- City: 11 cities incl. "OTHER" until Jul 2025, then ~63 cities; "OTHER" definition changes. See `city_map.csv`.

## Blockers
- GASTAT stats.gov.sa: F5 TSPD JS challenge, later WAF "Request Rejected". open.data.gov.sa / data.gov.sa: WAF "Request Rejected"/SPA with no data in HTML. Not circumvented.
- `database.stats.gov.sa` report API gives only ~10-row sample files; the full-data Flexmonster `/select` was WAF-rejected (stopped). Consequence: Hajj only 2026; CPI taken from SAMA bulletin 8-1 (GASTAT index). Hajj history by year is NOT obtained.
- SAMA city portal: one city per request, ~2 min each; 2024-01 start returned data for all 62 cities (some after retry).
- Arabic text in PDFs unusable (glyph encodings); Arabic names come from the portal's bilingual tree (identical node order en/ar).

## Assumptions
- Value SAR thousand→SAR mn (÷1000); counts kept in thousand as published.
- Weekly→monthly comparisons are day-weighted.
- Annual bulletin date cell year = date.year; quarter years inferred backwards from the last month; garbled dates repaired by row sequence.
- Latest vintage kept for overlapping weekly reports.
- CPI labelled source=GASTAT though retrieved via the SAMA bulletin.
- Portal ATM and mada/e-commerce history grids were saved but not parsed (the bulletin covers them).
- Portal "Total" city node kept as dimension_type=city, value "Total"; excluded from city sums.
- Series_ids carry a `__a/__q/__m` suffix so one id = one frequency.

## Re-run order
`fetch_sama_pos_weekly.py` → `fetch_sama_portal_trees.py` → `fetch_sama_portal.py` (optional `--reverse`, `--start N` in parallel) → `fetch_sama_bulletin.py` → `fetch_gastat.py` (light; WAF risk) → `tidy_macro.py` → `write_sources.py` → `summarize_macro.py`. Run with `.venv\Scripts\python.exe -I`.
