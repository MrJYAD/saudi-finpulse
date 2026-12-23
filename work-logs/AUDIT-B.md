# AUDIT-B: SAMA/GASTAT macro pipeline (built by A2)

- **Auditor:** AUDIT-B (Opus, max effort), 2026-12-23. I followed `docs/AUDIT-BRIEF.md`.
- **Scope:**
  - Scripts: `scripts/fetch_sama_*.py`, `sama_common.py`, `sama_portal.py`, `bulletin_parse.py`, `tidy_weekly.py`, `tidy_portal.py`, `tidy_bulletin.py`, `tidy_macro.py`, `summarize_macro.py`, `fetch_gastat.py`, `write_sources.py`.
  - Raw data: `data/raw/sama` and `data/raw/gastat`.
  - Outputs: `data/processed/macro/` (series.parquet, catalog.csv, checks.csv, sector_map.csv, city_map.csv).
  - Logs: `work-logs/A2-macro.md` and the macro section of `work-logs/GATE1-review.md`.
- **Method:** I read every script in scope line by line. Then I re-derived the data from the local raw files with my own code:
  - Portal grids: a stdlib HTML parser.
  - Bulletin: openpyxl, with my own period and unit rules.
  - Weekly PDFs: pdfplumber word positions, plus rendered page images that I compared by eye.

  The reconciliations cover every cell, not just samples. Nothing was re-scraped and no external LLM was used. Python ran as `.venv\Scripts\python.exe -I`. Scratch files are in `<scratch>\AUDIT-B\`. Verification scripts and evidence are archived in `work-logs/AUDIT-B-backup/verify/`.

## Verdict: **PASS-WITH-FIXES**

Every published number I re-derived matched the raw source exactly. That covers:
- 171,508 portal and bulletin cells, reconciled programmatically;
- 35 explicit spot values (table below);
- 38 weekly values compared by eye on rendered PDF pages.

Units, scaling, period conventions and the latest-vintage choice are all correct. **No value in `series.parquet` is wrong.**

The defects:
- **D1, major (latent):** the weekly parser silently drops lines. The data impact today is zero. Fixed in code.
- **D3, major:** Gate-1 M1 (no canonical weekly flag) is still open in the data. Fixed in `series_v2.parquet`.
- **D2, major (method):** the sector splice ratios are described wrongly and are not constant. Reported for AUDIT-E; not changed, because it is a judgment call.
- **Minor:** labelling, metadata and latent issues. Some are fixed in v2 or in code; the rest are reported.

### For the orchestrator → A7 / AUDIT-E
1. **`series.parquet` was not modified** (sha256 `67dbbe22…37fa`, same as before the audit).
   - `series_v2.parquet` has the same 201,571 rows, `series_id`s, periods and **values** (the build asserts this). It changes metadata only (details in `data/processed/macro/series_v2_CHANGELOG.md`; every changed cell is in `series_v2_changelog.csv`):
     - **C1:** `source_file` / `source_url` / `retrieved_at` change on 52 rows. These are `sama_pos_w__W1__<entity>__{val,cnt}` for 26 entities, at **period 2024-10-20 only**. Entities: beverage_food, clothing_footwear, construction_building_materials, education, electronic_electric_devices, furniture, gas_stations, health, jewelry, miscellaneous_goods_services, others, public_utilities, recreation_culture, restaurants_caf_s, telecommunication, transportation, total, city_abha, city_al_khubar, city_buraidah, city_dammam, city_hail, city_makkah, city_other_cities, city_riyadh, city_tabuk.
     - **C2:** `sector_parent` changes from `Recreation and Culture` to `Recreation & Culture` on 8,680 rows. That is 248 series, `sama_pos_m__city_x_sector__<62 city nodes>__recreation_and_culture_{books_stationery,recreation}__{val,cnt}`, over 2024-01..2026-11.
     - **C3:** `dimension_value` and `city` change from `Al-Majma'a` to `Al-Majmaa` on 154 rows. That is `sama_pos_w__W3__city_al_majma_a__{val,cnt}`, over 2025-06-29..2026-12-13. The `series_id` is unchanged.
     - **New columns:** `is_canonical`, `n_vintages`, `may_be_revised`, `value_flag`.
   - ⇒ **No A7 input value changed. A7 does not need to re-run because of v2.** I grepped `scripts/forecast/`: A7 reads by `series_id`, builds the same "latest scheme wins" canonical flag itself, and does not use `sector_parent`, `city` labels or `source_*`.
2. **For AUDIT-E (see D2).** A7 splices each sector's 2016–2023 history using the 17-month average bridge ratio (`sector_map.ratio_bulletin30e_W3_to_weekly_W1W2_2024_01_to_2025_05`). That ratio drifts over time. Compared with the ratio measured at the seam (2024-Q1), A7's pre-2024 sector levels are off by:
   - Furniture **+2.3%**, Recreation +1.4%, Construction +1.2%, Health +1.1%;
   - Restaurants +0.7%, Jewelry +0.4%;
   - Hotels −0.8%, Food −0.3%;
   - Apparel and Transportation about +0.1%.

   These show up as small steps at 2024-01. Also, A7's Hotels training window contains a one-month **source** spike in Feb-2019 (D13).
3. `scripts/tidy_weekly.py` and `scripts/tidy_macro.py` are now patched (see Changes made). **Re-running `tidy_macro.py` rewrites `series.parquet` in place.**
   - I ran the patched pipeline end to end into a scratch folder. Its output equals today's `series.parquet` except for the 52 C1 provenance rows, which equal `series_v2`.
   - Do not re-run it while consumers are reading. The v2 columns and labels are not yet built by the pipeline; see Residual risks.

## Verified claims (claim → how verified → result)

### Weekly POS PDFs (324 reports: W1 222, W2 31, W3 71)
| # | Claim (A2 log / outputs) | How verified | Result |
|---|---|---|---|
| W-1 | The PDFs are parsed correctly | I rendered pages of 7 reports and compared 38 values by eye: the 2020 report with no year printed, the Z2 typo report, 9th-Mar-2024, 16th_Nov_2024, W2 POS_Report_17_May_2025, W3 POS_Report_26_Jul_2025, W3 19th-Dec-2026. They cover sectors, W3 children and cities, for value and count. I also re-extracted 13 values independently from word positions (spot table below). | **PASS**: 38/38 and 13/13 |
| W-2 | Value is in SAR thousand and is ÷1000 to SAR mn; count is in thousand and kept | Page headers say "Value of Transactions: In Thousand" (SAR / ⃁) and "Number of Transactions: In Thousand". | **PASS** |
| W-3 | Every report parses completely | I built a per-file signature (rows per scheme template: 116 for W1/W2, 368 for W3). | **FAIL for 1 file → D1.** `…16th_Nov_2024.pdf` yields 12 of 116 rows. The other 323 files are complete. |
| W-4 | Weeks run Sun–Sat; 2020 years are inferred | All 30,060 final weekly rows start on Sunday, end on Saturday and span 6 days. The 2020 year inference matches publish dates (lag 3–6 days). The Z2 typo week (06-20..06-27) is reset to Sunday 2020-06-21, and its final value comes from a later report. | **PASS** |
| W-5 | Coverage | W1 has 237 weeks (starts 2020-05-10..2024-11-17), W2 has 37 (2024-11-03..2025-07-13), W3 has 77 (2025-06-29..2026-12-13). The union is **345 contiguous Sundays**. Overlaps are exactly W1∩W2 = 3 weeks and W2∩W3 = 3 weeks. | **PASS** |
| W-6 | "Latest vintage kept; revisions ≤0.258%, none >0.5%" | I recomputed this from all vintages. Max abs revision is 0.2575% for value and 0.234% for count, there are no ties, and none exceed 0.5%. All 15,030 final (entity, week) pairs (30,060 rows) and their `source_file`s equal the latest vintage. | **PASS** |
| W-7 | Sectors add to Total; cities add to Total; W3 children add to parents | Recomputed: value max 0.0000%, count ≤0.0052%; W3 children ≤0.0003% (value) and ≤0.033% (count). | **PASS** |
| W-8 | W1→W2 is a rename only | The 174 overlap rows (3 weeks × 29 entities × 2 measures) are identical. | **PASS** |
| W-9 | W2→W3 cities | Named cities have ratio 1.000 over the overlap. "OTHER" has ratio 0.214 because its definition changes; `city_map` documents this. | **PASS** |
| W-10 | No week gaps | There are no gaps. However, 62 interior (scheme, week) pairs have only 2–3 vintages, so about 18 reports are missing from SAMA's listing. | **PASS** (info) |

### SAMA open-data portal
| # | Claim | How verified | Result |
|---|---|---|---|
| P-1 | 62 city × sector grids cover 2024-01..2026-11 | All 62 grids have 35 month columns, 2024-Jan..2026-Nov. None needed a later fallback start. | **PASS** |
| P-2 | Cells are parsed correctly | An independent stdlib HTML parser reproduces all **134,540** city-grid cells (multiset per file, measure and month), all 3,264 hist-sector cells and all 4,032 hist-city cells. I also checked 8 explicit values (spot table). | **PASS**, exact |
| P-3 | Units | The grid footnotes say "Unit: Thousand, Currency: Riyal" for value and "Unit: Thousand" for count. The hist grids say "Sales in Thousand Riyals, Transactions in Thousand". Value is ÷1000; count and terminals are kept. | **PASS** |
| P-4 | Σ 61 cities (excluding the "Total" node) = national | Matches bulletin 30d/30e to ≤0.00045%. The "Total" node matches 30c to ≤0.0005 SAR mn. | **PASS** |
| P-5 | Children = parent | Transportation and Health pass. **Recreation was never checked by A2**: its children carry `sector_parent` "Recreation and Culture" but the parent is "Recreation & Culture" (A2's n = 4,340 = 62×35×2 parents). My check of the Recreation children against the parent gives ≤0.002 SAR mn. | **PASS** (see D5) |
| P-6 | Blank and zero handling | Blank cells appear only on the measure-header rows. There are 3,101 published zeros, which are rounding: 2,201 of them have count = 0 while value > 0. | **PASS** (see D6) |
| P-7 | The weekly and portal city series are comparable | Day-weighted weekly city ÷ hist city averages 0.999 (sd ~1.5%). Weekly city ÷ portal city averages 0.999 (sd ~0.6%) across 9 cities. So **A7's city splice ratio of 1.0 is valid.** | **PASS** |

### Monthly Statistical Bulletin (Oct-2026 xlsx)
| # | Claim | How verified | Result |
|---|---|---|---|
| B-1 | Tables 3, 11, 12d, 30a, 30c, 5-6 and 8-1 are parsed correctly | My own re-read uses the quarterly year from column B, sequence-checked annual rows, contiguous months and my own unit scaling. **26,758 cells match exactly, with 0 issues.** | **PASS** |
| B-2 | 30d/30e (POS by activity) | 2,914 cells match exactly. Annual = Σ months and quarter = Σ months. | **PASS** |
| B-3 | Units | 3/11/12d are SAR mn. 30a: ATMs and cards in units, transactions in units ÷1000, withdrawals in SAR mn. 30c: sales in SAR k ÷1000, transactions in units ÷1000, terminals in units. 30d is in thousand. 30e is SAR k ÷1000. 5-6 is percent. 8-1 is an index with 2023 = 100. | **PASS** |
| B-4 | Period labels, including garbled annual date cells | 0 M/Q/A rows are misaligned. 8 garbled cells were repaired correctly; for example, 12d X13 (dated 2021-01-01) = X47 = 2,059,219.988, so that row is the year 2021. The checks.csv note lists only 6 of the 8. | **PASS** |
| B-5 | Missing vs zero | `---` cells are skipped (missing, not zero). The zeros on Table 11 repo rows are published zeros. No values are negative. | **PASS** |
| B-6 | Internal consistency (Q4 = annual, Σ3 months = quarter) | Reproduced. | **PASS** |
| B-7 | Hijri→Gregorian conversion | There is none anywhere in the pipeline. All sources use Gregorian periods. The GASTAT Hajj `PERIOD = 2026` is Gregorian (Hajj 1447H fell in May 2026). | **PASS** (n/a) |

### GASTAT
| # | Claim | How verified | Result |
|---|---|---|---|
| G-1 | Hajj 2026 = 1,707,301 (M 893,396, F 813,905) | Read `report_9515799.xlsx`: 893,396 + 813,905 = 1,707,301. | **PASS** |

### Cross-source claims in the A2 log (re-derived with my own day-weighting code)
| # | Claim | My result | Result |
|---|---|---|---|
| X-1 | Hist total vs 30c: value exact, count ≤0.0011% | n = 96: value 0.00000%, count ≤0.00108% | **PASS** |
| X-2 | Weekly (day-weighted) vs 30c monthly: mean −0.07%, mean abs 0.71%, max 5.5% | n = 77: −0.068%, 0.710%, 5.537%. The max is **2020-06**, the month of the VAT-hike pull-forward. | **PASS** |
| X-3 | W1 sectors vs hist sectors 0.999–1.02; "Others" 0.72; Others + Gas = 0.9992 | All 17 ratios match to 4 decimals. | **PASS** |
| X-4 | Hist sector grid has no break at the Apr-2019 backcast | Checked shares and average tickets. No level break. One source outlier (D13). | **PASS** |

### Outputs
| # | Claim | How verified | Result |
|---|---|---|---|
| O-1 | No duplicate (series_id, period) | 0 duplicates on (series_id, period_start). | **PASS** |
| O-2 | catalog `n_obs`, `expected_obs`, `first_period`, `gaps` | Recomputed for all 4,655 series. All match, and `gaps` = 0 is correct. | **PASS** (last_period semantics: D12) |
| O-3 | `source_url` present on every row | Non-null on all 201,571 rows. Each weekly URL's last segment equals its `source_file`. All 390 distinct source files exist on disk. | **PASS** (37 URLs contain unencoded spaces: D12) |
| O-4 | sector_map ratios | Re-derived exactly. Example, Furniture: overlap ratio 1.770233 (Σ W3 ÷ Σ W2 over the 3 overlap weeks); bridge 1.501641 (mean of 17 monthly ratios, bulletin 30e W3 ÷ day-weighted weekly W1-W2, 2024-01..2025-05). | Arithmetic **PASS**; interpretation **D2** |
| O-5 | `summarize_macro.py` runs | Ran it. | **PASS** |

### Explicit spot values (independent re-extraction → series.parquet), 35/35 match
| src | raw location | raw | series_id | period | parquet | ok |
|---|---|---|---|---|---|---|
| weekly | `Weekly_Point_of_Sales_Transactions.pdf`: Total wk1 | 6,002,585 (thousand) | `sama_pos_w__W1__total__val` | 2020-05-10 | 6,002.585 | ✓ |
| weekly | `Weekly_Point_of_Sales_Transactions.pdf`: Total wk1 | 38,132 (thousand) | `sama_pos_w__W1__total__cnt` | 2020-05-10 | 38,132 | ✓ |
| weekly | `…Report 3Apr2021.pdf`: Riyadh wk1 | 24,598 (thousand) | `sama_pos_w__W1__city_riyadh__cnt` | 2021-03-07 | 24,598 | ✓ |
| weekly | `…Report_10th-Sep-2022.pdf`: Restaurants & Café wk1 | 1,497,832 (thousand) | `sama_pos_w__W1__restaurants_caf_s__val` | 2022-08-14 | 1,497.832 | ✓ |
| weekly | `…Report_9th_Nov_2024.pdf`: Furniture wk2 | 245,620 (thousand) | `sama_pos_w__W1__furniture__val` | 2024-10-20 | 245.62 | ✓ |
| weekly | `…Report_27th_Jan_2024.pdf`: OTHER (city) wk1 | 3,892,630 (thousand) | `sama_pos_w__W1__city_other_cities__val` | 2023-12-31 | 3,892.63 | ✓ |
| weekly | `POS_Report_22_Mar_2025.pdf`: Clothing & Footwear wk2 | 1,227,495 (thousand) | `sama_pos_w__W2__clothing_footwear__val` | 2025-03-02 | 1,227.495 | ✓ |
| weekly | `POS_Report_31_May_2025.pdf`: Jeddah wk1 | 26,586 (thousand) | `sama_pos_w__W2__city_jeddah__cnt` | 2025-05-04 | 26,586 | ✓ |
| weekly | `…Report_6th-Sep-2025.pdf`: Al-Majma'a wk1 | 32,261 (thousand) | `sama_pos_w__W3__city_al_majma_a__val` | 2025-08-10 | 32.261 | ✓ |
| weekly | `…Report_31-Jan-2026.pdf`: Health wk1 | 863,454 (thousand) | `sama_pos_w__W3__health__val` | 2026-01-04 | 863.454 | ✓ |
| weekly | `…Report_11th-Jul-2026.pdf`: Riyadh wk1 | 74,063 (thousand) | `sama_pos_w__W3__city_riyadh__cnt` | 2026-06-14 | 74,063 | ✓ |
| weekly | `…Report_19th-Dec-2026.pdf`: Total wk4 | 12,878,586 (thousand) | `sama_pos_w__W3__total__val` | 2026-12-13 | 12,878.586 | ✓ |
| weekly | `POS_Report_04_Oct_2025.pdf`: Airlines wk1 | 40,357 (thousand) | `sama_pos_w__W3__transportation_airlines__val` | 2025-09-07 | 40.357 | ✓ |
| portal | `city_Riyadh`: Transportation / 2024-Jan / value | 1,552,233 | `sama_pos_m__city_x_sector__riyadh__transportation__val` | 2024-01 | 1,552.233 | ✓ |
| portal | `city_Riyadh`: Airlines / 2024-May / value | 110,787 | `sama_pos_m__city_x_sector__riyadh__transportation_airlines__val` | 2024-05 | 110.787 | ✓ |
| portal | `city_Jeddah`: Hotels / 2025-Jun / count | 370 | `sama_pos_m__city_x_sector__jeddah__hotels__cnt` | 2025-06 | 370 | ✓ |
| portal | `city_Total`: Total / 2026-Nov / value | 62,720,498 | `sama_pos_m__city_x_sector__total__total__val` | 2026-11 | 62,720.498 | ✓ |
| portal | hist sectors: Transportation / Jan 2016 / Sales | 1,407,472 | `sama_pos_m__hist_sector__transportation__val` | 2016-01 | 1,407.472 | ✓ |
| portal | hist sectors: Hotels / Dec 2023 / transactions | 3,019 | `sama_pos_m__hist_sector__hotels__cnt` | 2023-12 | 3,019 | ✓ |
| portal | hist cities: Riyadh / Jan 2016 / terminals | 78,177 | `sama_pos_m__hist_city__riyadh__term` | 2016-01 | 78,177 | ✓ |
| portal | hist cities: Jeddah / Jun 2021 / Sales | 6,215,592 | `sama_pos_m__hist_city__jeddah__val` | 2021-06 | 6,215.592 | ✓ |
| bulletin | `30c!C555` (2026-10) POS sales, SAR k | 60,377,128.21 | `sama_bull_30c__total_points_of_sale_transactions_sales__value_sar_mn__m` | 2026-10 | 60,377.128 | ✓ |
| bulletin | `30c!D555` (2026-10) POS transactions, units | 1,114,812,875 | `…30c__…number_of_transactions__count_k__m` | 2026-10 | 1,114,812.875 | ✓ |
| bulletin | `30c!C174` (1995-01) POS sales, SAR k | 91,030.964 | `…30c__…sales__value_sar_mn__m` | 1995-01 | 91.030964 | ✓ |
| bulletin | `30a!N529` (2026-10) ATM withdrawals, SAR mn | 42,016.053 | `sama_bull_30a__cash_withdrawals_total__value_sar_mn__m` | 2026-10 | 42,016.053 | ✓ |
| bulletin | `30a!K529` (2026-10) ATM transactions, units | 128,326,204 | `sama_bull_30a__no_of_transactions_total__count_k__m` | 2026-10 | 128,326.204 | ✓ |
| bulletin | `30a!C529` (2026-10) number of ATMs | 14,308 | `sama_bull_30a__no_of_atms__count__m` | 2026-10 | 14,308 | ✓ |
| bulletin | `3!I586` (2026-10) M3 | 3,343,903.987 | `sama_bull_3__money_supply_m3__value_sar_mn__m` | 2026-10 | 3,343,903.987 | ✓ |
| bulletin | `3!I45` (Q1 1993) M3 | 233,401.2255 | `sama_bull_3__money_supply_m3__value_sar_mn__q` | 1993-Q1 | 233,401.2255 | ✓ |
| bulletin | `5-6!E111` (2007-01) 3M SAIBOR | 4.96813 | `sama_bull_5-6__3m_saibor_monthly_average__rate_pct__m` | 2007-01 | 4.96813 | ✓ |
| bulletin | `5-6!E348` (2026-10) 3M SAIBOR | 5.459717 | same | 2026-10 | 5.459717 | ✓ |
| bulletin | `8-1!C82` (2013-01) CPI | 84.634418 | `sama_bull_8-1__general_index__index__m` | 2013-01 | 84.634418 | ✓ |
| bulletin | `8-1!C247` (2026-10) CPI | 105.892954 | same | 2026-10 | 105.892954 | ✓ |
| bulletin | `11!P586` (2026-10) total deposits | 3,095,739.507 | `sama_bull_11__total_deposits__value_sar_mn__m` | 2026-10 | 3,095,739.507 | ✓ |
| bulletin | `12d!X13` (garbled date 2021-01-01 = year 2021) | 2,059,219.988 | `sama_bull_12d__total__value_sar_mn__a` | 2021 | 2,059,219.988 | ✓ |

## Defects

| id | severity | defect | evidence | status |
|---|---|---|---|---|
| **D1** | **major** (latent; 0 value impact today) | **The weekly parser silently drops lines.** `tidy_weekly.NUM = ^-?[\d,]+…` accepts only an ASCII `-`. The 16th-Nov-2024 report prints negative weekly changes with U+2010, so every line with a negative change failed the number test and was skipped without a warning. The date regex (`DR`) already allowed Unicode dashes, but the number regex did not. Also, `parse_all` only prints `PARSE FAIL` / `EMPTY` and continues, and nothing checks rows per file. | The file yields 12 of 116 rows; 26 of 29 lines are lost. That report is the latest vintage for week 2024-10-20. Its values happen to equal the 9th-Nov vintage, so **no value is wrong**. Provenance is wrong on 52 rows. `sector_map.n_reports` says 221 instead of 222 on 17 W1 rows. In checks.csv, the parsed-row count (55,372 instead of 55,476) and the share of weeks with more than one vintage (0.9783 instead of 0.98) are understated. | **FIXED in code** (`tidy_weekly.py`: accept U+2010–U+2015 and U+2212, normalise them to `-`, and add `PARSER_VERSION` cache invalidation). **FIXED in data**: v2 C1. Tests: below. Recommended, not done: a checks.csv row for rows per file against the scheme template, and a non-zero exit on `PARSE FAIL`. |
| **D2** | **major** (method; judgment, so not changed) | **The scheme-break splice ratios are described wrongly and are not constant.** `sector_map.csv` carries two ratio sets that differ a lot: the 3-week overlap ratio (mid-2025) and the 17-month bridge (2024-01..2025-05). For Furniture they are 1.770 and 1.502; Telecom 1.302 / 1.266; Recreation 1.302 / 1.271; Transportation 1.366 / 1.346. The A2 log quotes one set as if it were both ("over 3 overlap weeks and the 17-month bulletin bridge: Furniture ×1.5"). | The monthly W3 ÷ W1-W2 ratio drifts. Furniture goes from 1.425 (Jan-24) to 1.629 (May-25) to 1.792 (Jun-25), a slope of +0.108/yr. Electronics +0.036/yr, Education +0.032/yr (noisy, sd 0.058), Telecom +0.025/yr, Recreation −0.030/yr. Bridge ÷ 2024-Q1 ratio: Education +5.2%, Furniture +2.3%, Electronics +1.9%, Recreation +1.4%, Construction +1.2%, Health +1.1%, Telecom +1.0%, Restaurants +0.7%, Hotels −0.8%, Gas −0.7%. Monthly ratios are written to `data/processed/macro/sector_bridge_monthly_auditB.csv`. A7 multiplies hist by the bridge ratio at the **2024-01** seam, which leaves the steps listed above in its sector series. At the weekly seam A7 uses a step dummy at 2025-06-29, which is correct. | **REPORTED → AUDIT-E.** Recommendations: (a) at the monthly 2024-01 seam, use a seam-window ratio (2024-Q1 mean, in my CSV) or fit a level-shift dummy at 2024-01; (b) at the weekly 2025-06-29 seam, use the overlap ratio or a step dummy, never the 17-month mean; (c) treat Furniture, Electronics and Education as non-spliceable for level comparisons; (d) fix the wording in the A2 log. |
| **D3** | **major** (Gate-1 M1, still open in the data) | No canonical flag for the overlapping weekly schemes. A naive union counts 6 weeks twice. | W1∩W2 = 2024-11-03/10/17, W2∩W3 = 2025-06-29 / 07-06 / 07-13. A7 de-duplicates correctly in its own code; other consumers would not. | **FIXED in v2**: `is_canonical`, False on 348 rows / 116 series. |
| D4 | minor | The portal pseudo-city "Total" is stored as a city: `city = "Total"` on 2,170 rows, and its total row has `dimension_type = city`, `role = city_total`. Grouping portal rows by sector across cities double-counts the nation. | A2 documents it and excludes it from its sums. A7 uses it on purpose as the national series. | Reported. I recommend an `is_national_aggregate` flag. Not renamed, because A7 depends on the ids `…__city_x_sector__total__…`. |
| D5 | minor | Recreation naming is inconsistent. Portal children carry `sector_parent = "Recreation and Culture"`, but the parent node is "Recreation & Culture". The child ids are `…recreation_and_culture_*`, while the parent id is `…recreation_culture…`. As a result, A2's children-vs-parent check silently skipped Recreation. | Check rows 23/26 have n = 4,340 = 62 cities × 35 months × 2 parents. | `sector_parent` **FIXED in v2** (C2); ids kept stable. My Recreation check passes (≤0.002 SAR mn). |
| D6 | minor | Portal zeros are rounding but are not flagged. | 3,101 cells; 2,201 have count = 0 while value > 0. A2's children-vs-parent count differences up to 13% come from the same integer rounding. | **FIXED in v2**: `value_flag = rounded_to_zero`. |
| D7 | minor | Preliminary weeks and vintage depth are not exported. | The last 3 weeks of the latest report (2026-11-29, 12-06, 12-13) will be revised again, so far by at most 0.26%. | **FIXED in v2**: `may_be_revised`, `n_vintages`. |
| D8 | minor (latent) | `tidy_macro.bulletin_rows` picks the bulletin with `sorted(glob)[-1]`, which is alphabetical. The fetcher keeps old files, so the next refresh could silently reuse a stale bulletin: "Oct2026" sorts after "Nov2026" and "Jan2027". | Unit test: the old rule picks Oct2026 over Jan2027, and Sep2026 over Oct2026. | **FIXED in code**: `latest_bulletin()` sorts by the month and year in the file name, falls back to mtime, and logs the choice. Today it picks the same file (Oct2026). |
| D9 | minor | The same city is spelled two ways: weekly "Al-Majma'a" and portal "Al-Majmaa". | Same Arabic name (المجمعة); the weekly ÷ portal monthly ratio is 1.0000 (sd 0.0045). | **FIXED in v2** (C3, labels only). |
| D10 | minor | `docs/SCHEMA.md` is stale (Gate-1 M2, still open). Line 61 names the table `macro_series` with `freq ∈ D/W/M/Q`. Line 69 says the SAMA week definition "is being determined". | The file is `series.parquet` (view `series`), `freq ∈ W/M/Q/A`, and SAMA weekly POS weeks run **Sun–Sat ⇒ `week_def='sun'`, `period_start = week_start`**. All 30,060 rows were verified. | Reported with the exact text above. I did not edit the shared contract document. |
| D11 | minor | A swallowed-exception pattern and a weak cache key. `parse_all` catches every exception per PDF and continues. The cache key is (file name, size), so a same-size re-download is not re-parsed. | Code reading. No file failed in the current run: all 324 parsed. | Reported (see D1 recommendation). |
| D12 | minor / cosmetic | Several small issues: (a) two unit-string variants remain for one unit (Gate-1 M3); (b) weekly `period_label_raw` is rebuilt rather than raw — 2020 rows show "10 May,20 - 16 May,20" although those PDFs print no year; (c) 37 weekly `source_url`s contain unencoded spaces; (d) catalog `first_period` = min(period_start) but `last_period` = max(period_end); (e) `n_missing_values_note` is empty for every series; (f) the A2 log says "~63 cities", but W3 weekly has 61 city lines (60 named + "Other cities") and the portal has 62 nodes (those 61 + "Total"); (g) 78,050 portal sector rows have no Arabic name; (h) the checks.csv date-anomaly note lists 6 of its 8 cells. | Recomputed. | Reported. |
| D13 | info (source) | The hist sector grid has a **Hotels Feb-2019 spike in the source**: 1,144.9 SAR mn against 685.2 (Jan) and 586.4 (Mar). Hotels' share jumps to 5.95% (normally ~3%), and the average ticket is SAR 1,247 against ~650, while the transaction count is normal. | Reconciled to the raw grid cell, so this is not a parser error. It lies inside A7's Hotels training window (from 2016-01). | Reported → AUDIT-E. Suggest a one-off dummy or winsorising. |
| D14 | info (hygiene) | `tidy_macro.py` wrote two pickles nothing reads: `interim/series_stage1.pkl` (102 MB) and `weekly_all_vintages.pkl` (21 MB). This is the CWE-502 pattern the Semgrep hook flags. | grep: there are no readers in the project. | **FIXED in code**: the dumps are removed. A parquet swap would fail, because stage-1 `period_label_raw` mixes int and str; the end-to-end run showed this. The old .pkl files are left on disk and are safe to delete. |

## Changes made
All changes are reversible from the backups, and no `review_uid` or labeling files were touched (they are out of scope).

1. **`scripts/tidy_weekly.py`** (D1)
   - Backup: `work-logs/AUDIT-B-backup/tidy_weekly.py.orig`.
   - sha256 changed from `81fb1a78…` to `bad73481…`.
   - Change: `NUM` now accepts U+2010–U+2015 and U+2212; `_num()` normalises them to ASCII `-`; `PARSER_VERSION = 2` is stored per cached row, and a cache built by another version is re-parsed.
   - Tests:
     - A full re-parse of all 324 PDFs gives the same 55,372 rows as before plus 104 new rows, all from `16th_Nov_2024`. No other file changed.
     - A cache test: the old cache is ignored, rows get the version tag, and a second run parses 0 files.
2. **`scripts/tidy_macro.py`** (D8, D14)
   - Backup: `work-logs/AUDIT-B-backup/tidy_macro.py.orig`.
   - sha256 changed from `c7d73b4e…` to `81eb6b1e…`.
   - Changes: added `latest_bulletin()` and used it in `bulletin_rows()`; removed the two `to_pickle` debug dumps.
   - Tests:
     - The `latest_bulletin` unit tests pass: month ordering, a cross-year case, a long month name, the mtime fallback, an empty folder, and the real folder (which picks Oct2026).
     - **End-to-end:** I ran the patched pipeline with outputs redirected to scratch (exit 0). Compared with the published outputs:
       - `series.parquet`: identical except the 52 C1 provenance rows, which equal `series_v2`;
       - `catalog.csv` and `city_map.csv`: identical;
       - `sector_map.csv`: `n_reports` 221 → 222 on 17 W1 rows;
       - `checks.csv`: 4 cells change (row counts 55,372 → 55,476; share of weeks with more than one vintage 0.9783 → 0.98).
     - The project outputs and caches were byte-identical before and after (hash check).
3. **New files in `data/processed/macro/`** (nothing existing was overwritten):
   - `series_v2.parquet` (sha256 `f11b7589…`), `series_v2_changelog.csv` (9,144 cells; `c6788b6d…`) and `series_v2_CHANGELOG.md`.
   - `sector_bridge_monthly_auditB.csv`: 288 rows of monthly W3 ÷ W1-W2 ratios per sector, 2024-01..2025-06, for D2.
4. **Reproducibility.** The builder `work-logs/AUDIT-B-backup/build_series_v2.py` uses its input `weekly_reparsed_unicode_minus.parquet`, archived in the same folder. A rebuild into scratch is frame-identical to the published v2 (checked with `assert_frame_equal`). Verification scripts and `spot_table.csv` are in `work-logs/AUDIT-B-backup/verify/`.
5. **Not changed** (sha256 verified):
   - `series.parquet` `67dbbe22…`, `catalog.csv` `b660c36d…`, `checks.csv` `0f524150…`, `sector_map.csv` `368cf1d3…`, `city_map.csv` `538169c7…`;
   - the `interim/` cache and pickles;
   - all raw files;
   - `docs/SCHEMA.md`.

## Residual risks
- **Re-running `tidy_macro.py` overwrites `series.parquet` in place.** The first run will re-parse all 324 PDFs (about 4 min), because the old cache has no `parser_version`. It does **not** yet produce the v2 columns or the C2/C3 labels. The orchestrator should either adopt `series_v2` as canonical, or port `build_series_v2.py` steps C2, C3 and N1–N4 into `tidy_macro.py` before the next refresh.
- **Preliminary data:**
  - The last 3 weekly weeks will be revised (historically ≤0.26%).
  - The portal's latest month (2026-11) and the single bulletin vintage (Oct-2026) have unknown revision policies, and their revisions are not tracked.
- **Sector splicing (D2)** carries roughly ±1–5% level uncertainty at the 2024-01 seam for the drifting sectors. Weekly "OTHER" cities are not comparable across W2→W3.
- **Listing completeness:** about 18 weekly reports are missing from SAMA's listing. This only lowers vintage depth; there are no gaps. Completeness against the live site was not re-checked (no re-scrape, by policy).
- **Day-weighting:** weekly→monthly differs from the bulletin by up to 5.5% (2020-06, VAT pull-forward; Gate-1 M4). Do not mix weekly-derived and bulletin months in one target.
- **Small cells:** small city × sector cells are coarse because of integer-thousand rounding (D6), so ratios built on them are unreliable.
- **GASTAT:** Hajj is available for 2026 only, and CPI comes via bulletin table 8-1 (A2 blockers, not re-tested).
- **Not audited:** the portal ATM and e-commerce hist grids are saved but not parsed (the bulletin covers them).
