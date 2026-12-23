# series_v2.parquet: changelog (AUDIT-B, 2026-12-23)

`series_v2.parquet` is `series.parquet` plus audited corrections. `series.parquet` itself was not modified (sha256 `67dbbe22…37fa`).

- Same 201,571 rows, in the same order. Same `series_id`, `period_start` and `period_end`.
- **No `value` changed.** The build asserts this.
- `series_v2_changelog.csv` lists all 9,144 changed cells, one row per cell: change_id, series_id, period_start, column, old, new.
- Full audit: `work-logs/AUDIT-B.md`.
- To rebuild: `.venv\Scripts\python.exe -I work-logs\AUDIT-B-backup\build_series_v2.py work-logs\AUDIT-B-backup [out_dir]`. Rebuilding gives a frame-identical file.

## Changed cells (no value changes)
| id | rows | series_id / periods | columns | why |
|---|---|---|---|---|
| C1 | 52 | `sama_pos_w__W1__{26 entities}__{val,cnt}` at period_start **2024-10-20** only. Entities: beverage_food, clothing_footwear, construction_building_materials, education, electronic_electric_devices, furniture, gas_stations, health, jewelry, miscellaneous_goods_services, others, public_utilities, recreation_culture, restaurants_caf_s, telecommunication, transportation, total, city_abha, city_al_khubar, city_buraidah, city_dammam, city_hail, city_makkah, city_other_cities, city_riyadh, city_tabuk | source_file, source_url, retrieved_at: `…Report_9th_Nov_2024.pdf` → `…Report_16th_Nov_2024.pdf` | The old parser silently dropped 26 of the 29 lines of the 16th-Nov report (U+2010 minus signs; see AUDIT-B D1). That report is the latest vintage for this week. Its values equal the 9th-Nov values, so only provenance changes. |
| C2 | 8,680 | 248 series `sama_pos_m__city_x_sector__<62 cities>__recreation_and_culture_{books_stationery,recreation}__{val,cnt}`, 2024-01..2026-11 | sector_parent: `Recreation and Culture` → `Recreation & Culture` | Now matches the parent node's label, so children can be joined to their parent by name. The series_ids are unchanged. |
| C3 | 154 | `sama_pos_w__W3__city_al_majma_a__{val,cnt}`, all 77 weeks 2025-06-29..2026-12-13 | dimension_value, city: `Al-Majma'a` → `Al-Majmaa` | Matches the portal spelling: same Arabic name (المجمعة), and the weekly-to-portal monthly ratio is 1.0000. The series_id is unchanged. |

## New columns
| column | type | meaning |
|---|---|---|
| `is_canonical` | bool | For weekly rows, True when the row comes from the latest report scheme that covers that week. Rows outside the weekly table are all True. 348 rows are False (116 series): W1 weeks 2024-11-03/10/17 and W2 weeks 2025-06-29, 2025-07-06 and 2025-07-13. **Filter `is_canonical` before stacking W1/W2/W3**, otherwise those 6 weeks are counted twice. |
| `n_vintages` | Int64 | Weekly rows only: how many weekly reports of the same scheme printed this week (1–4). Distribution {1: 600, 2: 1,296, 3: 4,954, 4: 23,210}. |
| `may_be_revised` | boolean | Weekly rows only: True for weeks that later reports will print again (2026-11-29, 2026-12-06, 2026-12-13). Past revisions were at most 0.26% for value and 0.23% for count. |
| `value_flag` | str | `rounded_to_zero` on 3,101 portal city × sector cells published as 0. The portal publishes integers in thousands, so 0 means "< 0.5 thousand", not "no activity". Of these, 2,201 are count = 0 while value > 0. |

## Impact on A7
None for the numbers. Every value and every `series_id` is unchanged. A7's code reads by `series_id` and builds the same canonical weekly flag itself (latest scheme wins). A7 does not use `sector_parent`, `city` labels or `source_*`.
