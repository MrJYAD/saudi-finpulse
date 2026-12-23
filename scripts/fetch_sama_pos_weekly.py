"""Step 1: list every weekly POS report on sama.gov.sa (SharePoint list) and download the PDFs.
Re-runnable: skips files already present. Output: data/raw/sama/weekly_pos_pdf/*.pdf, weekly_pos_index.csv"""
import sys, csv, requests, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from sama_common import *

PAGES = {"en": SAMA + "/en-US/Statistics/Indices/Pages/POS.aspx"}
out = RAW_SAMA / "weekly_pos_pdf"; out.mkdir(parents=True, exist_ok=True)
s = requests.Session()
rows = []
for lang, url in PAGES.items():
    rr = sp_list_rows(s, url)
    for r in rr: r["lang"] = lang
    rows += rr
    print(lang, len(rr), "listed", flush=True)
seen = set(); uniq = []
for r in rows:
    if r["file_ref"] in seen: continue
    seen.add(r["file_ref"]); uniq.append(r)
with open(RAW_SAMA / "weekly_pos_index.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["file_ref", "publish_date", "lang"]); w.writeheader(); w.writerows(uniq)
for r in uniq:
    name = r["file_ref"].split("/")[-1]
    dest = out / name
    if dest.exists() and dest.stat().st_size > 10000: continue
    resp = get(s, SAMA + requests.utils.quote(r["file_ref"]), want="pdf")
    if resp.status_code != 200 or not resp.content.startswith(b"%PDF"):
        print("FAIL", name, resp.status_code, flush=True); continue
    dest.write_bytes(resp.content); print("ok", name, len(resp.content), flush=True)
