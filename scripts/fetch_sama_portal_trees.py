"""Save the portal category tree (cid=116) in English and Arabic: gives clean Arabic names for cities/sectors (same node order in both languages)."""
import sys, pathlib, requests
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from sama_common import RAW_SAMA, get, SAMA
out = RAW_SAMA / "portal_pos"; out.mkdir(parents=True, exist_ok=True)
s = requests.Session()
for lang, name in (("en-US", "_tree_en.html"), ("ar-sa", "_tree_ar.html")):
    f = out / name
    if f.exists() and f.stat().st_size > 100000: print("skip", name); continue
    r = get(s, f"{SAMA}/{lang}/Publications/EconomicReports/Pages/report.aspx?cid=116")
    f.write_bytes(r.content); print("saved", name, len(r.content))
