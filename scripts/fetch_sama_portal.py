"""Download monthly POS series from the SAMA Open Data Portal (report.aspx?cid=116, 'Clearing and Payment Systems').
Emulates the portal's wizard (select tree columns -> Next -> choose frequency/date range -> Next) and saves the
rendered grid (header+body+footnotes) as raw HTML per request in data/raw/sama/portal_pos/.
Re-runnable: skips labels already saved.  Usage: fetch_sama_portal.py [--only label_substring] [--reverse]   (--reverse lets a 2nd process work from the other end)"""
import sys, re, json, pathlib, time, html
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from sama_portal import Portal
from sama_common import RAW_SAMA

OUT = RAW_SAMA / "portal_pos"; OUT.mkdir(parents=True, exist_ok=True)
CID = 116

def grid_html(t):
    """Extract the rendered report grid (header table, body table) and footnotes from the response page."""
    m = re.search(r'<div id="[^"]*(?:RadHorizontalReport|RadReportGrid)" class="RadGrid', t)
    if not m: return None
    start = t.rfind("<div", 0, m.start())
    end = t.find("Foot Notes", m.start())
    end2 = t.find("</div>", t.find("Close", end)) if end > 0 else m.start() + 400000
    seg = t[start: (end + 1500) if end > 0 else end2]
    return seg

def run(p, label, pred, freq, start, end, sleep=3, fallback_starts=("01/2025", "07/2025")):
    f = OUT / (re.sub(r"[^A-Za-z0-9_.-]+", "_", label) + ".grid.html")
    if f.exists() and f.stat().st_size > 2000:
        print("skip", label, flush=True); return
    sel = p.select(pred)
    if not sel:
        print("NO NODES", label, flush=True); return
    pf = p.prefix
    p.wizard_post(sel, 1, 0, 1)
    extra = {pf + "$rblReportType": "1", pf + "$rblFrequency": freq,
             pf + "$txtMonthYearPickerFrom": start, pf + "$txtMonthYearPickerTo": end,
             pf + "$hdnStart": "01/" + start, pf + "$hdnEnd": "01/" + end}
    r = p.wizard_post(sel, 1, 1, 2, extra)
    g = grid_html(r.text)
    if not g:
        # some cities return 'No Data As Per your chosen Frequency Or Date Range' for the whole 2024.. window (probably one empty
        # column in the selection): retry with later start dates; the range actually used is recorded in the saved file header
        for fb in fallback_starts:
            extra[pf + "$txtMonthYearPickerFrom"] = fb; extra[pf + "$hdnStart"] = "01/" + fb
            r = p.wizard_post(sel, 1, 1, 2, extra)
            g = grid_html(r.text)
            if g: start = fb; print("  fallback start", fb, "worked for", label, flush=True); break
    if not g:
        print("NO GRID", label, flush=True); return
    meta = f"<!-- label={label} cid={CID} freq={freq} range={start}..{end} url={p.url} nodes={len(sel)} -->\n"
    f.write_text(meta + g, encoding="utf-8")
    print("saved", label, len(g), flush=True)
    time.sleep(sleep)

if __name__ == "__main__":
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    p0 = Portal(CID)
    cities = sorted({nm[4] for _, nm, leaf in p0.walk() if len(nm) > 4 and nm[3] == "Points of Sale Transactions"})
    print(len(cities), "cities", flush=True)
    jobs = []
    # older long-history series (2016-2023) first, then newer city x sector grid (2024+)
    for key in ["Points of Sale Transactions by Sectors ( Jan 2016 To Dec 2023 )", "Points of Sale Transactions by Main Cities ( Jan 2016 To Dec 2023 )",
                "Points Of Sale Transactions And E-Commerce Transactions (Mada Cards)", "Automated Teller Machines Statistics"]:
        jobs.append(("hist_" + key.split("(")[0].strip(), (lambda k: (lambda nm: len(nm) > 3 and nm[3] == k))(key), "01/2016", "12/2026"))
    order = list(reversed(cities)) if "--reverse" in sys.argv else list(cities)
    if "--start" in sys.argv:                       # rotate the list so a 3rd worker can start mid-way
        k = int(sys.argv[sys.argv.index("--start") + 1]); order = order[k:] + order[:k]
    for c in order:
        jobs.append(("city_" + c, (lambda c: (lambda nm: len(nm) > 4 and nm[3] == "Points of Sale Transactions" and nm[4] == c))(c), "01/2024", "12/2026"))
    for label, pred, a, b in jobs:
        if only and only not in label: continue
        for attempt in range(3):
            try:
                p = Portal(CID)
                run(p, label, pred, "M", a, b); break
            except Exception as e:
                print("ERR", label, repr(e)[:200], flush=True); time.sleep(30)
