"""Parse SAMA Open Data Portal grids saved by fetch_sama_portal.py (horizontal city x sector grids and vertical history grids)."""
import re, html, datetime as dt, calendar, pathlib

def _txt(x):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", x))).strip()

def _tables(t):
    out = []
    for m in re.finditer(r'<table[^>]*rgMasterTable[^>]*>', t):
        j = t.find("</table>", m.start())
        out.append(t[m.start(): j])
    return out

def _footnotes(t):
    k = t.find("Foot Notes")
    if k < 0: return {}
    seg = re.sub(r"<[^>]+>", "|", t[k:k + 4000]); seg = re.sub(r"\s+", " ", html.unescape(seg))
    notes = {}
    for m in re.finditer(r"\((\d+)\)\s*\|?\s*([^()|]*(?:\|[^()|]*)*?)(?=\|\s*\(\d+\)|\|\s*\|\s*\||$)", seg):
        notes[m.group(1)] = re.sub(r"[|\s]+", " ", m.group(2)).strip()
    free = re.sub(r"[|\s]+", " ", seg).strip()
    return {"numbered": notes, "text": free[:1500]}

def _meta(t):
    m = re.match(r"<!-- label=(.*?) cid=(\d+) freq=(\w) range=(\S+) url=(\S+) nodes=(\d+) -->", t)
    return dict(label=m.group(1), freq=m.group(3), url=m.group(5)) if m else {}

def _month(s):
    s = s.strip()
    for fmt in ("%Y-%b", "%b %Y", "%b-%Y", "%Y-%m"):
        try:
            d = dt.datetime.strptime(s, fmt); return d.year, d.month
        except ValueError: pass
    return None

def parse_horizontal(path):
    """city x sector monthly grid: header 'Column', '2024-Jan', ...; rows: measure header rows then sector rows"""
    t = pathlib.Path(path).read_text(encoding="utf-8"); meta = _meta(t); tabs = _tables(t)
    hdr = [_txt(h) for h in re.findall(r"<th[^>]*>(.*?)</th>", tabs[0], flags=re.S)]
    months = [_month(h) for h in hdr[1:]]
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", tabs[1], flags=re.S)
    fn = _footnotes(t)
    out = []; measure = None; parent = None; kids_left = 0
    KIDS = {"Transportation": 6, "Health": 3, "Recreation and Culture": 2}
    for r in rows:
        cells = [_txt(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", r, flags=re.S)]
        if not cells or not cells[0]: continue
        lab = cells[0]; vals = cells[1:]
        if lab in ("Value of Transactions", "Number of Transactions", "Sales") and not any(vals):
            measure = lab; parent = None; kids_left = 0; continue
        m = re.match(r"^(.*?)\s*\((\d+)\)$", lab)
        name = (m.group(1) if m else lab).strip(); note = m.group(2) if m else None
        is_parent = (note is None and name in KIDS)
        if is_parent:
            parent = name; kids_left = KIDS[name]; role = "parent"
        elif kids_left > 0 and name != "Total":
            kids_left -= 1; role = "child"
            if kids_left == 0: pass
        else:
            parent = None; role = "flat" if name != "Total" else "total"
        for mo, v in zip(months, vals):
            if mo is None or v in ("", "-", "--"): continue
            try: x = float(v.replace(",", ""))
            except ValueError: continue
            out.append(dict(measure_label=measure, sector_raw=name, role=role, parent=parent if role == "child" else None, year=mo[0], month=mo[1], value=x, note=note))
    return meta, fn, out

def parse_vertical(path):
    """history grid: two-level header (group x measure), first column = date 'Jan 2016'"""
    t = pathlib.Path(path).read_text(encoding="utf-8"); meta = _meta(t); tabs = _tables(t)
    head = tabs[0]
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", head, flags=re.S)
    groups = []
    for th in re.findall(r"<th([^>]*)>(.*?)</th>", trs[0], flags=re.S):
        span = int(re.search(r'colspan="(\d+)"', th[0]).group(1)) if "colspan" in th[0] else 1
        groups.append((_txt(th[1]), span))
    subs = [_txt(x[1]) for x in re.findall(r"<th([^>]*)>(.*?)</th>", trs[1], flags=re.S)] if len(trs) > 1 else []
    cols = []
    si = 0
    for g, span in groups:
        if g == "Date": continue
        for k in range(span):
            cols.append((g, subs[si] if si < len(subs) else "")); si += 1
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", tabs[1], flags=re.S)
    out = []
    for r in rows:
        cells = [_txt(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", r, flags=re.S)]
        if len(cells) < 2: continue
        mo = _month(cells[0])
        if not mo: continue
        for (g, s), v in zip(cols, cells[1:]):
            if v in ("", "-", "--"): continue
            try: x = float(v.replace(",", ""))
            except ValueError: continue
            out.append(dict(group=g, sub=s, year=mo[0], month=mo[1], value=x))
    return meta, _footnotes(t), cols, out

if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    p = sys.argv[1]
    if "hist" in p:
        meta, fn, cols, out = parse_vertical(p); print(meta, fn); print(len(cols), cols[:6], len(out)); print(out[:3], out[-2:])
    else:
        meta, fn, out = parse_horizontal(p); print(meta, fn); print(len(out), out[:3], out[-2:])
