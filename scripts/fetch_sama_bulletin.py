"""Download the Monthly Statistical Bulletin workbook(s) (xlsx) listed on the SAMA 'Monthly Bulletin Statistics' page."""
import re, sys, pathlib, requests
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from sama_common import RAW_SAMA, get, SAMA
out = RAW_SAMA / "bulletin"; out.mkdir(parents=True, exist_ok=True)
s = requests.Session()
page = get(s, SAMA + "/en-US/Statistics/Pages/MonthlyStatistics.aspx").text.replace("\\u002f", "/")
links = sorted(set(re.findall(r"/en-US/Statistics/MonthlyStatistics/[A-Za-z0-9_\-. %]+\.xlsx", page)))
print("xlsx links on page:", links)
for l in links:
    f = out / l.split("/")[-1]
    if f.exists() and f.stat().st_size > 100000: print("skip", f.name); continue
    r = get(s, SAMA + requests.utils.quote(l))
    if r.content[:2] != b"PK": print("not an xlsx:", l); continue
    f.write_bytes(r.content); print("saved", f.name, len(r.content))
