"""Probe GASTAT / data.gov.sa download routes and record exactly what is reachable.
Re-runnable: if a route stops being blocked the file is saved to data/raw/gastat/.
We do NOT try to defeat bot protection (F5 'TSPD' JavaScript challenge on stats.gov.sa; WAF 'Request Rejected' on open.data.gov.sa APIs)."""
import sys, csv, time, pathlib, datetime as dt, requests
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from sama_common import RAW_GASTAT, HEAD

TARGETS = [
    ("GASTAT Hajj report 1447H (2026)", "https://www.stats.gov.sa/documents/d/guest/hajj-report-1447h-en"),
    ("GASTAT Hajj report 1446H (2025)", "https://www.stats.gov.sa/documents/d/guest/hajj-report-1446h-en-1-"),
    ("GASTAT Hajj statistics publication 2025", "https://www.stats.gov.sa/documents/d/guest/hajj-statistics-publication-2025en-1-pdf"),
    ("GASTAT CPI news release Nov 2026", "https://www.stats.gov.sa/en/w/news/249"),
    ("GASTAT home", "https://www.stats.gov.sa/en"),
    ("GASTAT database portal", "https://database.stats.gov.sa/"),
    ("open.data.gov.sa dataset API (json)", "https://open.data.gov.sa/data/api/datasets?version=-1&dataset="),
    ("open.data.gov.sa search API", "https://open.data.gov.sa/data/api/v1/datasets/search?query=hajj"),
    ("data.gov.sa CKAN package_show", "https://data.gov.sa/Data/api/3/action/package_show?id=hajj-statistics-from-1436-until-1440"),
    ("od.data.gov.sa CKAN package_show", "https://od.data.gov.sa/Data/api/3/action/package_show?id=hajj-statistics-from-1436-until-1440"),
]
RAW_GASTAT.mkdir(parents=True, exist_ok=True)
log = RAW_GASTAT / "ACCESS_LOG.csv"
s = requests.Session()
rows = []
for name, url in TARGETS:
    time.sleep(2)
    try:
        r = s.get(url, headers={**HEAD, "Accept": "application/json, text/html, */*"}, timeout=60)
        b = r.content
        if b.startswith(b"%PDF"): verdict = "OK_PDF"
        elif b"TSPD" in b[:20000]: verdict = "BLOCKED_F5_TSPD_JS_CHALLENGE"
        elif b"Request Rejected" in b[:2000]: verdict = "BLOCKED_WAF_REQUEST_REJECTED"
        elif b"<app-root" in b[:3000] or b"Open Data Platform" in b[:3000]: verdict = "JS_SPA_NO_DATA_IN_HTML"
        else: verdict = f"HTTP_{r.status_code}_{r.headers.get('content-type','')[:30]}"
        if verdict == "OK_PDF":
            (RAW_GASTAT / (url.rstrip("/").split("/")[-1] + ".pdf")).write_bytes(b)
    except Exception as e:
        verdict = "ERROR_" + type(e).__name__; r = None; b = b""
    rows.append(dict(checked_at=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), name=name, url=url, http=getattr(r, "status_code", ""), bytes=len(b), verdict=verdict))
    print(verdict, name, flush=True)
with open(log, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

# ---------------------------------------------------------------------------------------------
# Part 2: GASTAT 'Build Your Own Report' database API (public, documented by its own swagger UI):
#   https://database.stats.gov.sa/Build_Reports/reportapi/swagger/index.html
# /reports/fetch (catalogue), /reports/metadata/{id}, /reports/sample-data/{id} (xlsx, ONLY a ~10-row sample).
# The full-data route (Flexmonster '/select') is rejected by the site's WAF for scripted clients -> not used.
import json, io
API = "https://database.stats.gov.sa/Build_Reports/reportapi"
HJ = {**HEAD, "accept-language": "en", "Accept": "application/json", "Content-Type": "application/json"}
CATS = {99994: "Hajj Statistics", 441: "Consumer Price Index", 999999999999565: "Consumer Prices Statistics", 999999999999588: "Quarterly Umrah Statistics", 99995: "Umrah Statistics"}
out = RAW_GASTAT / "api_sample"; out.mkdir(parents=True, exist_ok=True)
cat_rows = []
for cid, cname in CATS.items():
    time.sleep(1.5)
    r = s.post(API + "/reports/fetch", headers=HJ, json={"take": 100, "skip": 0, "categoryId": cid, "sortBy": [{"sortBy": "name", "order": "ASC"}]}, timeout=60)
    if r.status_code not in (200, 201): print("catalogue failed", cid, r.status_code); continue
    for x in r.json()["data"]["data"]:
        rid = x["id"]
        time.sleep(1.5)
        md = s.get(f"{API}/reports/metadata/{rid}", headers=HJ, timeout=60).json().get("data") or {}
        ts = (md.get("timeSeries") or {}).get("timeSeriesEn", "")
        f = out / f"report_{rid}.xlsx"
        if not f.exists():
            time.sleep(1.5)
            sd = s.get(f"{API}/reports/sample-data/{rid}", headers=HJ, timeout=120).json().get("data", {}).get("csv", {}).get("data")
            if sd: f.write_bytes(bytes(sd))
        cat_rows.append(dict(category=cname, report_id=rid, name=x["nameEn"], frequency=(x.get("frequency") or {}).get("nameEn"), last_updated=x.get("lastUpdated"), time_series=ts,
                             unit=(md.get("unit") or {}).get("nameEn"), sample_file=f.name if f.exists() else ""))
        print(cname, rid, x["nameEn"][:70], "|", ts, flush=True)
with open(RAW_GASTAT / "api_report_catalogue.csv", "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.DictWriter(fh, fieldnames=list(cat_rows[0])); w.writeheader(); w.writerows(cat_rows)
