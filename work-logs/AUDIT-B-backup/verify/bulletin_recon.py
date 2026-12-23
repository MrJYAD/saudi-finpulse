"""AUDIT-B: independent re-read of bulletin sheets used by A2 and multiset reconciliation against series.parquet.
Period rules here (independent of bulletin_parse.py): annual = sequence-checked year; quarterly year = column B (or O for the
right-hand block of 12d); monthly = (date.year, date.month) checked for contiguity."""
import sys, re, datetime as dt, collections
import openpyxl, pandas as pd, numpy as np
R = r"."
wb = openpyxl.load_workbook(R + r"\data\raw\sama\bulletin\Monthly_Statistical_Bulletin__Oct2026.xlsx", data_only=True)
S = pd.read_parquet(R + r"\data\processed\macro\series.parquet")
# my unit scaling per (sheet, column letter)
def scale(sheet, col):
    if sheet in ("3", "11", "12d", "5-6", "8-1"): return 1.0
    if sheet == "30a": return {"C": 1.0, "D": 1.0, "L": 1.0, "M": 1.0, "N": 1.0}.get(col, 1e-3)   # E..K transactions in units -> thousand
    if sheet == "30c": return {"E": 1.0}.get(col, 1e-3)   # sales SAR k -> SAR mn ; txns units -> thousand ; E terminals units
first_data_row = {"30c": 12, "30a": 12, "3": 11, "5-6": 11, "8-1": 12, "11": 10, "12d": 10}
issues = []
recs = []
for sh, r0 in first_data_row.items():
    ws = wb[sh]
    period_cols = [1, 2] + ([14, 15] if sh == "12d" else [])
    last_year = None; prev_m = None; block = "A"
    for r in range(r0, ws.max_row + 1):
        a = ws.cell(r, 1).value
        if a is None: continue
        if isinstance(a, str) and re.fullmatch(r"\s*Q[1-4]\s*", a):
            block = "Q"; q = int(a.strip()[1]); y = ws.cell(r, 2).value
            if sh == "12d":
                y2 = ws.cell(r, 15).value; n2 = ws.cell(r, 14).value
                if y2 != y or str(n2).strip() != a.strip(): issues.append((sh, r, "12d right block Q label mismatch", a, y, n2, y2))
            y = int(y); start = dt.date(y, 3 * q - 2, 1); freq = "Q"
        elif isinstance(a, (int, float)) and not isinstance(a, bool) and block == "A":
            y = int(a); freq = "A"; start = dt.date(y, 1, 1)
            if last_year is not None and y != last_year + 1: issues.append((sh, r, "annual not sequential", y, last_year))
            last_year = y
        elif isinstance(a, dt.datetime) and block == "A":
            y_seq = (last_year + 1) if last_year is not None else a.year
            if a.year != y_seq: issues.append((sh, r, "annual date.year != sequence", a.date(), y_seq))
            y = y_seq; last_year = y; freq = "A"; start = dt.date(y, 1, 1)
        elif isinstance(a, dt.datetime):
            block = "M"; freq = "M"; key = (a.year, a.month)
            if prev_m is not None:
                exp = (prev_m[0] + (prev_m[1] == 12), prev_m[1] % 12 + 1)
                if key != exp: issues.append((sh, r, "monthly date not contiguous", a.date(), exp)); key = exp
            prev_m = key; start = dt.date(key[0], key[1], 1)
            if sh == "12d":
                n2 = ws.cell(r, 14).value
                if not isinstance(n2, dt.datetime) or (n2.year, n2.month) != (a.year, a.month): issues.append((sh, r, "12d right block month mismatch", a.date(), n2))
        else:
            continue
        for c in range(3, ws.max_column + 1):
            if c in period_cols: continue
            v = ws.cell(r, c).value
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                col = openpyxl.utils.get_column_letter(c)
                recs.append((sh, freq, pd.Timestamp(start), col, float(v) * scale(sh, col)))
M = pd.DataFrame(recs, columns=["table", "freq", "period_start", "col", "value"])
print("independent cells:", len(M), "issues:", len(issues))
for i in issues[:30]: print("  ", i)
P = S[S.table_id.isin(first_data_row)]
print("parquet rows for these tables:", len(P))
a = M.groupby(["table", "freq", "period_start"]).value.apply(lambda s: sorted(np.round(s.values, 6)))
b = P.groupby(["table_id", "freq", "period_start"]).value.apply(lambda s: sorted(np.round(s.values, 6)))
b.index.names = a.index.names
bad = [k for k in a.index.union(b.index) if a.get(k, []) != b.get(k, [])]
print("(table,freq,period) groups:", len(a), "parquet groups:", len(b), "mismatching groups:", len(bad))
for k in bad[:15]:
    x, y = a.get(k, []), b.get(k, [])
    print("  MISMATCH", k, "mine n=", len(x), "parquet n=", len(y), "only-mine:", sorted(set(x) - set(y))[:4], "only-parquet:", sorted(set(y) - set(x))[:4])
M.to_pickle(sys.argv[1])
