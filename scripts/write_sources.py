"""Generate data/raw/sama/SOURCES.md from what is actually on disk (re-runnable)."""
import sys, re, pathlib, datetime as dt
import pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from sama_common import ROOT, RAW_SAMA, RAW_GASTAT, SAMA
sys.stdout.reconfigure(encoding="utf-8")
PROC = ROOT / "data" / "processed" / "macro"
L = []
A = L.append
A("# SOURCES - SAMA / GASTAT downloads for Saudi FinPulse (agent A2)\n")
A(f"_Generated {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M UTC} by `scripts/write_sources.py` from the files on disk. All URLs were fetched with plain `requests` (no browser, no bot-protection circumvention)._\n")
A("## 1. Weekly Point of Sale (POS) transactions - PDFs (sama.gov.sa)\n")
A("Listing page (SharePoint list view, 10 rows/page, paged through `NextHref`): `https://www.sama.gov.sa/en-US/Statistics/Indices/Pages/POS.aspx`  \nEach PDF = one weekly publication covering the latest 4 weeks (Sunday-Saturday) by sector/activity (Table 1) and by city (Table 2 / 2.1 / 2.2). Value in SAR thousand, count in thousand transactions. Index of all files: `weekly_pos_index.csv`.\n")
idx = pd.read_csv(RAW_SAMA / "weekly_pos_index.csv")
idx["file"] = idx.file_ref.str.split("/").str[-1]
cache = PROC / "interim" / "weekly_parsed.parquet"
cov = {}
if cache.exists():
    d = pd.read_parquet(cache)
    g = d.groupby("file").agg(a=("week_start", "min"), b=("week_end", "max"), sch=("scheme_title", "first"))
    cov = {k: (pd.Timestamp(v.a).date(), pd.Timestamp(v.b).date()) for k, v in g.iterrows()}
A(f"Files listed: {len(idx)}; downloaded to `weekly_pos_pdf/`: {len(list((RAW_SAMA/'weekly_pos_pdf').glob('*.pdf')))}.\n")
A("| # | published (list) | file | weeks covered (parsed) | URL |\n|---|---|---|---|---|")
for i, r in enumerate(idx.itertuples(), 1):
    c = cov.get(r.file)
    A(f"| {i} | {str(r.publish_date).replace(chr(92)+'u002f','/')} | {r.file} | {f'{c[0]} .. {c[1]}' if c else 'n/a'} | {SAMA}{r.file_ref.replace(' ', '%20')} |")
A("\n## 2. Monthly Statistical Bulletin (xlsx) - sama.gov.sa\n")
A("- Listing page: `https://www.sama.gov.sa/en-US/Statistics/Pages/MonthlyStatistics.aspx`")
for f in sorted((RAW_SAMA / "bulletin").glob("*.xlsx")):
    A(f"- `{SAMA}/en-US/Statistics/MonthlyStatistics/{f.name}` ({f.stat().st_size/1e6:.1f} MB) -> `bulletin/{f.name}`. Tables used: 3 (money supply M1/M2/M3), 11 (deposits by type), 12d (credit by economic activity), 30a (ATM), 30c (POS & e-commerce totals incl. terminals), 30d/30e (POS by activity, national, Jan-2024+), 5-6 (SAIBOR 3M monthly average + repo rates), 8-1 (CPI by expenditure division, GASTAT index), plus 5-5 / 7a / 12c etc. present in the workbook but not extracted.")
A("\n## 3. SAMA Open Data Portal (report.aspx, ASP.NET wizard) - monthly POS grids\n")
A("Portal front page: `https://www.sama.gov.sa/en-US/Publications/EconomicReports/Pages/database.aspx`; category 'Clearing and Payment Systems' = `https://www.sama.gov.sa/en-US/Publications/EconomicReports/Pages/report.aspx?cid=116`. "
  "Columns were selected in the tree (Telerik RadTreeView), frequency=Monthly, date range chosen, and the rendered grid saved (`scripts/fetch_sama_portal.py`, `scripts/sama_portal.py`). Raw grids in `portal_pos/`.\n")
A("| saved grid | selection | frequency / range | bytes |\n|---|---|---|---|")
for f in sorted((RAW_SAMA / "portal_pos").glob("*.grid.html")):
    head = f.read_text(encoding="utf-8")[:400]
    m = re.match(r"<!-- label=(.*?) cid=(\d+) freq=(\w) range=(\S+) url=(\S+) nodes=(\d+)", head)
    A(f"| {f.name} | {m.group(1) if m else ''} ({m.group(6) if m else '?'} tree columns) | {m.group(3) if m else ''} / {m.group(4) if m else ''} | {f.stat().st_size} |")
A("\n## 4. GASTAT (stats.gov.sa)\n")
A("- `https://www.stats.gov.sa/...` (Hajj reports 1446H/1447H PDFs, CPI news pages): **blocked** for scripted clients (F5 'TSPD' JavaScript challenge; later 'Request Rejected' WAF page). Nothing downloaded. See `data/raw/gastat/ACCESS_LOG.csv`.")
A("- GASTAT 'Build Your Own Report' database API (public swagger: `https://database.stats.gov.sa/Build_Reports/reportapi/swagger/index.html`): catalogue (`/reports/fetch`), `/reports/metadata/{id}`, `/reports/sample-data/{id}` used. `sample-data` returns only ~10 rows per report; the full-data route (`/flexmonster/select`) is rejected by the WAF for scripted clients and was not pursued. Catalogue + time-series ranges: `data/raw/gastat/api_report_catalogue.csv`; samples: `data/raw/gastat/api_sample/report_<id>.xlsx`.")
g = RAW_GASTAT / "api_report_catalogue.csv"
if g.exists():
    c = pd.read_csv(g)
    A("\n| category | report id | name | frequency | time series (per metadata) | sample file |\n|---|---|---|---|---|---|")
    for r in c[c.category.isin(["Hajj Statistics", "Consumer Price Index", "Consumer Prices Statistics"])].itertuples():
        A(f"| {r.category} | {r.report_id} | {r.name} | {r.frequency} | {r.time_series} | {r.sample_file} |")
A("\n## 5. Probed but not usable\n")
A("- `https://open.data.gov.sa/data/api/...`, `https://data.gov.sa/Data/api/3/action/...`, `https://od.data.gov.sa/...`: single-page apps / WAF 'Request Rejected' for scripted clients (dataset catalogue could not be listed). Hajj/CPI/POS datasets reported by search engines on that portal could therefore not be downloaded.")
A("- SAMA REST/`_api` endpoints of the SharePoint list (`/_api/web/GetFolderByServerRelativeUrl(...)/Files`): return the portal's HTML shell; the HTML list view was used instead.")
(RAW_SAMA / "SOURCES.md").write_text("\n".join(L), encoding="utf-8")
print("written", len(L), "lines")
