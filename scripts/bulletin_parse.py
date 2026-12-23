"""Parse the SAMA Monthly Statistical Bulletin workbook (xlsx) into a tidy frame.
Handles: bilingual multi-row headers (English kept), merged group headers, annual / quarterly / monthly row blocks,
side-by-side table blocks, and the bulletin's irregular date cells (e.g. 2021-10-01 meaning Oct-2021)."""
import re, datetime as dt, calendar
import openpyxl

LATIN = re.compile(r"[A-Za-z]")

def _merged_fill(ws):
    vals = {}
    for rng in ws.merged_cells.ranges:
        v = ws.cell(rng.min_row, rng.min_col).value
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                vals[(r, c)] = v
    return vals

def clean(s):
    return re.sub(r"\s+", " ", str(s).replace("\u200f", "").replace("\u200e", "")).strip(" *")

def sheet_table(ws, period_col=1, data_cols=None):
    """Return (colnames {col_idx: name}, rows [(label_raw, {col: value})], title)"""
    merged = _merged_fill(ws)
    def cell(r, c):
        v = ws.cell(r, c).value
        return merged.get((r, c), v) if v is None else v
    maxr, maxc = ws.max_row, ws.max_column
    title = ""
    for r in range(1, 8):
        v = ws.cell(r, 1).value
        if isinstance(v, str) and v.strip().lower().startswith("table"):
            title = clean(v); break
    # first data row: col A is number/datetime (not str) after row 6
    first = None
    for r in range(6, min(maxr, 30) + 1):
        v = ws.cell(r, period_col).value
        if isinstance(v, (int, float, dt.datetime)) and not isinstance(v, bool):
            first = r; break
    if first is None: raise ValueError("no data row in " + ws.title)
    names = {}
    for c in range(period_col + 1, maxc + 1):
        parts = []
        for r in range(4, first):
            v = cell(r, c)
            if isinstance(v, str) and LATIN.search(v) and not re.match(r"^\s*\d+\s*(=|$)", v):
                t = clean(v)
                if t and t not in parts and not t.lower().startswith(("table", "cont", "(")): parts.append(t)
        if parts: names[c] = " | ".join(parts)
    rows = []
    for r in range(first, maxr + 1):
        v = ws.cell(r, period_col).value
        if isinstance(v, str) and (v.strip().startswith(("*", "-", "Note", "Source")) or v.strip().lower().startswith("notes")):
            break
        if v is None: continue
        rows.append((v, r))
    return names, rows, title, first

def assign_periods(rows, ws, period_col=1):
    """rows: [(label, row_idx)] in sheet order. Returns list of dict(freq, start, end, label, anomaly)."""
    out = []
    # locate sections
    kinds = []
    for v, r in rows:
        if isinstance(v, (int, float)): kinds.append("A")
        elif isinstance(v, dt.datetime): kinds.append("D")
        elif isinstance(v, str) and re.match(r"^Q[1-4]$", v.strip()): kinds.append("Q")
        else: kinds.append("?")
    # dates: first block of D rows before any Q = annual (year-end); D after Q block = monthly
    seen_q = False
    sec = []
    for k in kinds:
        if k == "Q": seen_q = True
        sec.append("DA" if (k == "D" and not seen_q) else ("DM" if k == "D" else k))
    # if no Q rows exist, D rows are annual until the dates become consecutive months: handle: treat D rows whose
    # successor is exactly ~1 month later as monthly; else annual
    if "Q" not in kinds:
        ds = [i for i, k in enumerate(sec) if k == "DA"]
        for pos, i in enumerate(ds):
            d = rows[i][0]
            nxt = rows[ds[pos + 1]][0] if pos + 1 < len(ds) else None
            if nxt is not None and 25 <= (nxt - d).days <= 35: sec[i] = "DM"
            elif nxt is None and pos > 0 and 25 <= (d - rows[ds[pos - 1]][0]).days <= 35: sec[i] = "DM"
    # quarterly rows: year inferred backwards from the first monthly row (last quarter = latest completed quarter before/at first month's data end)
    m_idx = [i for i, s in enumerate(sec) if s == "DM"]
    q_idx = [i for i, s in enumerate(sec) if s == "Q"]
    a_idx = [i for i, s in enumerate(sec) if s in ("A", "DA")]
    last_month = rows[m_idx[-1]][0] if m_idx else None
    q_year_q = {}
    if q_idx and last_month is not None:
        # latest quarter whose end <= last monthly date
        y, m = last_month.year, last_month.month
        lq = (m // 3)  # complete quarters in year
        if lq == 0: y, lq = y - 1, 4
        cur = (y, lq)
        for i in reversed(q_idx):
            q_year_q[i] = cur
            cur = (cur[0], cur[1] - 1) if cur[1] > 1 else (cur[0] - 1, 4)
    prev_key = None
    for i, (v, r) in enumerate(rows):
        s = sec[i]; rec = {"row": r, "label": v if not isinstance(v, dt.datetime) else v.strftime("%Y-%m-%d"), "anomaly": ""}
        if s == "A":
            y = int(v); rec.update(freq="A", start=dt.date(y, 1, 1), end=dt.date(y, 12, 31))
        elif s == "DA":
            y = v.year; rec.update(freq="A", start=dt.date(y, 1, 1), end=dt.date(y, 12, 31))
            if not (v.month == 12 and v.day == 31): rec["anomaly"] = "annual date cell not Dec-31 (year taken from date.year)"
        elif s == "Q":
            if i in q_year_q:
                y, q = q_year_q[i]
                rec.update(freq="Q", start=dt.date(y, 3 * q - 2, 1), end=dt.date(y, 3 * q, calendar.monthrange(y, 3 * q)[1]))
                rec["label"] = f"{v.strip()} (year inferred {y})"
            else: rec.update(freq=None)
        elif s == "DM":
            key = (v.year, v.month)
            if prev_key is not None:
                exp = (prev_key[0], prev_key[1] + 1) if prev_key[1] < 12 else (prev_key[0] + 1, 1)
                if key != exp:
                    # dates like 2021-10-01 / day-1 style stored as first of next/previous month: trust sequence
                    rec["anomaly"] = f"month from date {key} != expected {exp}; sequence used"
                    key = exp
            prev_key = key
            y, mth = key
            rec.update(freq="M", start=dt.date(y, mth, 1), end=dt.date(y, mth, calendar.monthrange(y, mth)[1]))
        else:
            rec.update(freq=None)
        out.append(rec)
    return out
