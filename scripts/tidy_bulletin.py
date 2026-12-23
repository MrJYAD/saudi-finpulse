"""Turn selected tables of the SAMA Monthly Statistical Bulletin xlsx into long records."""
import re, datetime as dt, calendar, collections
import openpyxl
from bulletin_parse import sheet_table, assign_periods, clean

AR = re.compile(r"[\u0600-\u06FF]+")

# sheet -> (series family name, unit_note, default measure, scale)
TABLES = {
    "3":   dict(name="Money supply (M1/M2/M3 and components)", table="3", stock=True),
    "11":  dict(name="Bank deposits by type", table="11", stock=True),
    "12d": dict(name="Commercial bank credit by economic activity", table="12d", stock=True),
    "30a": dict(name="ATM statistics", table="30a"),
    "30c": dict(name="POS and e-commerce (mada) totals", table="30c"),
    "5-6": dict(name="Monetary indicators / interest rates (SAIBOR, repo)", table="5-6"),
    "8-1": dict(name="Consumer price index by expenditure division (2023=100, GASTAT index republished by SAMA)", table="8-1"),
}

def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:60]

def col_measure(sheet, name):
    """return (measure, scale, unit)"""
    n = name.lower()
    if sheet in ("3", "11", "12d"): return "value_sar_mn", 1.0, "SAR million"
    if sheet == "5-6": return "rate_pct", 1.0, "percent p.a."
    if sheet == "8-1": return "index", 1.0, "index (2023=100)"
    if sheet == "30a":
        if n.startswith("cash withdrawals"): return "value_sar_mn", 1.0, "SAR million"
        if "no. of transactions" in n: return "count_k", 1e-3, "thousand transactions (published: units)"
        return "count", 1.0, "units (ATMs / cards at end of period)"
    if sheet == "30c":
        if "sales" in n and "number" not in n.split("|")[-1]: return "value_sar_mn", 1e-3, "SAR million (published: SAR thousand)"
        if "terminals" in n: return "count", 1.0, "terminals (end of period)"
        return "count_k", 1e-3, "thousand transactions (published: units)"
    return "value", 1.0, ""

def is_total(sheet, name):
    n = name.lower()
    return (sheet == "3" and n.endswith("m3")) or (sheet == "11" and n.startswith("total")) or (sheet == "12d" and n.endswith("| total") or n == "total") \
        or (sheet == "8-1" and n.startswith("general")) or (sheet == "30c" and n.startswith("total points of sale transactions")) or (sheet == "30a" and n.startswith("no. of transactions | total"))

def tidy_sheet(wb, sheet, retrieved_at, url, fname):
    ws = wb[sheet]
    names, rows, title, first = sheet_table(ws)
    # drop non-data columns
    for c in list(names):
        nm = names[c]
        nm2 = re.sub(r"[\u0600-\u06FF]+", "", nm); nm2 = re.sub(r"\s+", " ", nm2).replace("| |", "|").strip(" |")
        nm2 = " | ".join(p.strip() for p in nm2.split("|") if p.strip() and not re.match(r"^(table|cont\.?)\b.*$|^\d+[a-z]?:?$", p.strip(), re.I))
        if re.match(r"^(end of\s*\|?\s*period|period( \| average)?)$", nm2, re.I) or not nm2: del names[c]
        else: names[c] = nm2
    per = assign_periods(rows, ws)
    out = []; issues = []
    for (lab, r), p in zip(rows, per):
        if p["freq"] is None: continue
        if p["anomaly"]: issues.append((sheet, r, p["label"], p["anomaly"]))
        for c, nm in names.items():
            v = ws.cell(r, c).value
            if not isinstance(v, (int, float)) or isinstance(v, bool): continue
            measure, scale, unit = col_measure(sheet, nm)
            out.append(dict(table=sheet, col_idx=c, col_name=nm, freq=p["freq"], period_start=p["start"], period_end=p["end"], period_label_raw=p["label"],
                            measure=measure, value=float(v) * scale, unit=unit, dim_type="total" if is_total(sheet, nm) else "component", sheet_row=r))
    return out, names, issues, title

def tidy_30de(wb, retrieved_at):
    """national POS by activity (transposed: activity rows x [annual|quarterly|monthly] columns)."""
    out = []; issues = []
    for sheet, measure, scale, unit in (("30d", "count_k", 1.0, "thousand transactions"), ("30e", "value_sar_mn", 1e-3, "SAR million (published: SAR thousand)")):
        ws = wb[sheet]
        hdr_r = next(r for r in range(1, 15) if ws.cell(r, 1).value == "Activity")
        hdr = [ws.cell(hdr_r, c).value for c in range(1, ws.max_column + 1)]
        colinfo = {}
        ncount = 0
        mprev = None
        for c, h in enumerate(hdr, start=1):
            if c == 1 or h is None: continue
            if isinstance(h, str):
                m = re.match(r"^Q([1-4]) (\d{4})$", h.strip())
                if m:
                    q, y = int(m.group(1)), int(m.group(2))
                    colinfo[c] = ("Q", dt.date(y, 3 * q - 2, 1), dt.date(y, 3 * q, calendar.monthrange(y, 3 * q)[1]), h)
            elif isinstance(h, dt.datetime):
                if not colinfo or all(v[0] == "A" for v in colinfo.values()) and len(colinfo) < 2:
                    y = h.year; colinfo[c] = ("A", dt.date(y, 1, 1), dt.date(y, 12, 31), h.strftime("%Y-%m-%d")); continue
                # monthly block (after the quarters): sequential months from first date's (year, month)
                key = (h.year, h.month)
                if mprev is not None:
                    exp = (mprev[0], mprev[1] + 1) if mprev[1] < 12 else (mprev[0] + 1, 1)
                    if key != exp:
                        issues.append((sheet, c, h.strftime("%Y-%m-%d"), f"month {key} != expected {exp}; sequence used")); key = exp
                mprev = key
                colinfo[c] = ("M", dt.date(key[0], key[1], 1), dt.date(key[0], key[1], calendar.monthrange(*key)[1]), h.strftime("%Y-%m-%d"))
        parents = {"Transportation": 6, "Health": 3, "Recreation & Culture": 2}
        kids = 0; parent = None
        for r in range(hdr_r + 1, ws.max_row + 1):
            lab = ws.cell(r, 1).value
            if not isinstance(lab, str) or lab.startswith("Note"): continue
            lab_c = clean(lab); ar = ws.cell(r, ws.max_column).value
            ar = clean(ar) if isinstance(ar, str) else ""
            if lab_c in parents and kids == 0: parent = lab_c; kids = parents[lab_c]; role = "parent"
            elif kids > 0 and lab_c != "Total": kids -= 1; role = "child"
            else: parent = None; role = "total" if lab_c == "Total" else "flat"
            for c, (fq, s, e, raw) in colinfo.items():
                v = ws.cell(r, c).value
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out.append(dict(table=sheet, activity=lab_c, activity_ar=ar, role=role, parent=parent if role == "child" else None, freq=fq, period_start=s, period_end=e, period_label_raw=raw,
                                    measure=measure, value=float(v) * scale, unit=unit))
    return out, issues
