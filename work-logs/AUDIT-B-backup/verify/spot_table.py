"""AUDIT-B explicit spot-check table: raw cell (independent read) vs series.parquet."""
import sys, re, datetime as dt
import pandas as pd, pdfplumber, openpyxl
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, sys.argv[1])
import grid
R = "./"
S = pd.read_parquet(R + "data/processed/macro/series.parquet")
S["period_start"] = pd.to_datetime(S.period_start)
num = lambda t: float(t.replace(",", "").replace("\u2010", "-").replace("\u2212", "-"))
norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
out = []

# ---------------- weekly: re-extract from the PDF named in the row's source_file
MON = {m: i for i, m in enumerate(["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"], 1)}
def weeks_in_header(lines, year_hint):
    for l in lines:
        r = re.findall(r"(\d{1,2}) ([A-Za-z]{3}),?(\d{2})? ?- ?(\d{1,2}) ([A-Za-z]{3}),?(\d{2})?", l)
        if len(r) >= 4:
            return [dt.date(2000 + int(y) if y else year_hint, MON[m.lower()], int(d)) for d, m, y, *_ in r[:4]]
        r = re.findall(r"(\d{1,2})(?: ([A-Za-z]{3}))? - (\d{1,2}) ([A-Za-z]{3})", l)   # 2020 style: '10 - 16 May', '31 May - 6 Jun'
        if len(r) >= 4:
            return [dt.date(year_hint, MON[(m1 or m2).lower()], int(d1)) for d1, m1, d2, m2 in r[:4]]
    return None
NUMRE = re.compile(r"^[\-\u2010\u2212]?[\d,]+(\.\d+)?$")
def weekly(sid, period, rawlab=None):
    """independent of tidy_weekly: header weeks from page text; row = numeric words on the y-band nearest the label words"""
    row = S[(S.series_id == sid) & (S.period_start == period)].iloc[0]
    f = R + "data/raw/sama/" + row.source_file
    key = (lambda x: re.sub(r"\s", "", x)) if rawlab else norm   # raw labels: case-sensitive (OTHER city vs Other sector)
    lab = key(rawlab or row.dimension_value)
    with pdfplumber.open(f) as pdf:
        for p in pdf.pages:
            lines = [re.sub(r"[\u0600-\u06FF\u200f\u200e]", "", l).strip() for l in (p.extract_text() or "").splitlines()]
            wk = weeks_in_header(lines, pd.Timestamp(period).year)
            if not wk or pd.Timestamp(period).date() not in wk: continue
            W = [w for w in p.extract_words() if not re.search(r"[\u0600-\u06FF]", w["text"])]
            nums = [w for w in W if NUMRE.match(w["text"])]
            for i in range(len(W)):
                if NUMRE.match(W[i]["text"]): continue
                j = i; acc = ""
                while j < len(W) and not NUMRE.match(W[j]["text"]) and abs(W[j]["top"] - W[i]["top"]) < 2 and len(key(acc + W[j]["text"])) <= len(lab):
                    acc += W[j]["text"]; j += 1
                    if key(acc) == lab: break
                if key(acc) != lab: continue
                if i > 0 and abs(W[i - 1]["top"] - W[i]["top"]) < 2 and not NUMRE.match(W[i - 1]["text"]): continue   # label must start the row
                x1 = W[j - 1]["x1"]; yc = (W[i]["top"] + W[i]["bottom"]) / 2
                cand = sorted({round(w["top"], 1) for w in nums if w["x0"] > x1 and abs((w["top"] + w["bottom"]) / 2 - yc) < 8}, key=lambda t: abs(t + 4 - yc))
                if not cand: continue
                toks = [w["text"] for w in sorted([w for w in nums if abs(w["top"] - cand[0]) < 1.5 and w["x0"] > x1], key=lambda w: w["x0"])]
                if len(toks) < 8: continue
                k = wk.index(pd.Timestamp(period).date())
                n_k, v_k = num(toks[2 * k]), num(toks[2 * k + 1])
                raw = v_k / 1000.0 if row.measure == "value_sar_mn" else n_k
                out.append(("weekly", row.source_file.split("/")[-1][:48], f"{(rawlab or row.dimension_value)[:24]} wk{k+1}", f"{toks[2*k+1] if row.measure=='value_sar_mn' else toks[2*k]} (thousand)", sid, str(period)[:10], row.value, raw))
                return
    out.append(("weekly", row.source_file, "NOT FOUND", "", sid, str(period)[:10], row.value, None))

wsel = [("sama_pos_w__W1__total__val", "2020-05-10", None), ("sama_pos_w__W1__total__cnt", "2020-05-10", None),
        ("sama_pos_w__W1__city_riyadh__cnt", "2021-03-07", None), ("sama_pos_w__W1__restaurants_caf_s__val", "2022-08-14", "Restaurants & Caf\u00e9"),
        ("sama_pos_w__W1__furniture__val", "2024-10-20", None), ("sama_pos_w__W1__city_other_cities__val", "2023-12-31", "OTHER"),
        ("sama_pos_w__W2__clothing_footwear__val", "2025-03-02", None), ("sama_pos_w__W2__city_jeddah__cnt", "2025-05-04", None),
        ("sama_pos_w__W3__city_al_majma_a__val", "2025-08-10", None), ("sama_pos_w__W3__health__val", "2026-01-04", None),
        ("sama_pos_w__W3__city_riyadh__cnt", "2026-06-14", None), ("sama_pos_w__W3__total__val", "2026-12-13", None)]
air = sorted(S[(S.table_id == "weekly_pos") & (S.scheme == "W3") & (S.dimension_value == "Airlines") & (S.measure == "value_sar_mn")].series_id.unique())
wsel.append((air[0], "2025-09-07", None))
for sid, p, rl in wsel: weekly(sid, pd.Timestamp(p), rl)

# ---------------- portal grids (independent stdlib parser)
def portal(fname, rowlab, col, sid, period, measure_block):
    t, tabs = grid.read(R + "data/raw/sama/portal_pos/" + fname)
    hdr = [c[1] for c in tabs[0]["rows"][0]]
    if fname.startswith("city_"):
        block = None
        for r in tabs[1]["rows"]:
            cells = [c[1] for c in r]
            if len(cells) and cells[0] in ("Value of Transactions", "Number of Transactions"): block = cells[0]; continue
            if block == measure_block and cells and re.sub(r"\s*\(\d+\)$", "", cells[0]) == rowlab:
                rawtxt = cells[hdr.index(col)]; break
    else:
        sub = [c[1] for c in tabs[0]["rows"][1]]
        top = []; 
        for c in tabs[0]["rows"][0]: top += [c[1]] * c[2]
        j = [i for i in range(len(sub)) if top[i + 1 - 1 + 1] == rowlab and sub[i] == measure_block][0] + 1 if False else None
        # columns: Date | (group x measures...) ; resolve by walking colspans
        names = []
        for c in tabs[0]["rows"][0][1:]: names += [c[1]] * c[2]
        idx = [i for i, (g, m) in enumerate(zip(names, sub)) if g == rowlab and m == measure_block][0] + 1
        for r in tabs[1]["rows"]:
            cells = [c[1] for c in r]
            if cells and cells[0] == col: rawtxt = cells[idx]; break
    row = S[(S.series_id == sid) & (S.period_start == pd.Timestamp(period))].iloc[0]
    raw = num(rawtxt) / (1000.0 if row.measure == "value_sar_mn" else 1.0)
    out.append(("portal", fname[:48], f"{rowlab[:24]} | {col} | {measure_block[:12]}", rawtxt, sid, period, row.value, raw))

def find_id(**kw):
    d = S
    for k, v in kw.items(): d = d[d[k] == v]
    return sorted(d.series_id.unique())[0]
portal("city_Riyadh.grid.html", "Transportation", "2024-Jan", find_id(table_id="portal_pos_city_sector", city="Riyadh", dimension_value="Transportation", measure="value_sar_mn"), "2024-01-01", "Value of Transactions")
portal("city_Riyadh.grid.html", "Airlines", "2024-May", find_id(table_id="portal_pos_city_sector", city="Riyadh", dimension_value="Airlines", measure="value_sar_mn"), "2024-05-01", "Value of Transactions")
portal("city_Jeddah.grid.html", "Hotels", "2025-Jun", find_id(table_id="portal_pos_city_sector", city="Jeddah", dimension_value="Hotels", measure="count_k"), "2025-06-01", "Number of Transactions")
portal("city_Total.grid.html", "Total", "2026-Nov", "sama_pos_m__city_x_sector__total__total__val", "2026-11-01", "Value of Transactions")
portal("hist_Points_of_Sale_Transactions_by_Sectors.grid.html", "Transportation", "Jan 2016", "sama_pos_m__hist_sector__transportation__val", "2016-01-01", "Sales")
portal("hist_Points_of_Sale_Transactions_by_Sectors.grid.html", "Hotels", "Dec 2023", "sama_pos_m__hist_sector__hotels__cnt", "2023-12-01", "Number of Transactions")
portal("hist_Points_of_Sale_Transactions_by_Main_Cities.grid.html", "Riyadh", "Jan 2016", "sama_pos_m__hist_city__riyadh__term", "2016-01-01", "Number of Terminals")
portal("hist_Points_of_Sale_Transactions_by_Main_Cities.grid.html", "Jeddah", "Jun 2021", "sama_pos_m__hist_city__jeddah__val", "2021-06-01", "Sales")

# ---------------- bulletin: raw cell + its row label; parquet row found by (table, period, value)
wb = openpyxl.load_workbook(R + "data/raw/sama/bulletin/Monthly_Statistical_Bulletin__Oct2026.xlsx", data_only=True, read_only=False)
sel = [("30c", "C555", 1e-3, "M"), ("30c", "D555", 1e-3, "M"), ("30c", "C174", 1e-3, "M"), ("30a", "N529", 1, "M"), ("30a", "K529", 1e-3, "M"), ("30a", "C529", 1, "M"),
       ("3", "I586", 1, "M"), ("3", "I45", 1, "Q"), ("5-6", "E111", 1, "M"), ("5-6", "E348", 1, "M"), ("8-1", "C82", 1, "M"), ("8-1", "C247", 1, "M"),
       ("11", "P586", 1, "M"), ("12d", "X13", 1, "A"), ("30e", None, None, None)]
for sh, cell, sc, fq in sel:
    if cell is None: continue
    ws = wb[sh]; v = ws[cell].value; r = ws[cell].row
    lab = " ".join(str(ws.cell(r, c).value) for c in (1, 2) if ws.cell(r, c).value is not None)[:22]
    cand = S[(S.table_id == sh) & (S.freq == fq) & ((S.value - float(v) * sc).abs() < 1e-6)]
    if len(cand) == 0:
        out.append(("bulletin", sh + "!" + cell, lab, str(v), "NO MATCH", "", None, float(v) * sc)); continue
    c0 = cand.iloc[0]
    out.append(("bulletin", sh + "!" + cell, lab, f"{v}", c0.series_id + (f" (+{len(cand)-1})" if len(cand) > 1 else ""), str(c0.period_start)[:10], c0.value, float(v) * sc))

T = pd.DataFrame(out, columns=["src", "file_or_cell", "raw_locator", "raw_text", "series_id", "period", "parquet", "raw_scaled"])
T["ok"] = (T.parquet - T.raw_scaled).abs() < 1e-6
pd.set_option("display.width", 300); pd.set_option("display.max_colwidth", 90)
print(T.to_string(index=False))
print("ALL OK:", T.ok.all(), "| n =", len(T))
T.to_csv(sys.argv[1] + "/../spot_table.csv", index=False, encoding="utf-8-sig")
