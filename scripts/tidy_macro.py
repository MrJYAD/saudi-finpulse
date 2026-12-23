"""Build data/processed/macro/{series.parquet, catalog.csv, sector_map.csv, city_map.csv, checks.csv} from raw SAMA downloads.
Inputs : data/raw/sama/{weekly_pos_pdf/*.pdf, weekly_pos_index.csv, portal_pos/*.grid.html, bulletin/*.xlsx}
Run    : python -I scripts/tidy_macro.py            (weekly PDF parse is cached in data/processed/macro/interim/)
"""
import sys, re, json, pathlib, datetime as dt, calendar, collections, glob
import numpy as np, pandas as pd
import openpyxl
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.stdout.reconfigure(encoding="utf-8")
from sama_common import ROOT, RAW_SAMA, SAMA
import tidy_weekly, tidy_portal, tidy_bulletin

PROC = ROOT / "data" / "processed" / "macro"; PROC.mkdir(parents=True, exist_ok=True)
(PROC / "interim").mkdir(exist_ok=True)
CHECKS = []   # (check, scope, metric, value, note)

def slug(s, n=70):
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")[:n]

def iso_mtime(p):
    return dt.datetime.fromtimestamp(pathlib.Path(p).stat().st_mtime, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# ----------------------------------------------------------------------------- sector / city dictionaries
SECTOR_STD = {  # raw label -> (std sector, harmonized group or None)
    "Clothing and Footwear": ("Clothing & Footwear", "Apparel"), "Clothing & Footwear": ("Clothing & Footwear", "Apparel"),
    "Apparel, Clothing & Accessories": ("Apparel, Clothing & Accessories", "Apparel"),
    "Construction & Building Materials": ("Construction & Building Materials", "Construction & Building Materials"),
    "Education": ("Education", "Education"), "Electronic & Electric Devices": ("Electronic & Electric Devices", "Electronic & Electric Devices"),
    "Gas Stations": ("Gas Stations", "Gas Stations"), "Health": ("Health", "Health"), "Hotels": ("Hotels", "Hotels"),
    "Furniture": ("Furniture", "Furniture"), "Furniture & Home Supplies": ("Furniture & Home Supplies", "Furniture"),
    "Public Utilities": ("Public Utilities", "Public Utilities"), "Public Utilities & Services": ("Public Utilities & Services", "Public Utilities"),
    "Jewelry": ("Jewelry", "Jewelry"), "Telecommunication": ("Telecommunication", "Telecommunication"),
    "Miscellaneous Goods and Services": ("Miscellaneous Goods & Services", None), "Miscellaneous Goods & Services": ("Miscellaneous Goods & Services", None),
    "Recreation and Culture": ("Recreation & Culture", "Recreation & Culture"), "Recreation & Culture": ("Recreation & Culture", "Recreation & Culture"),
    "Restaurants & Café": ("Restaurants & Cafés", "Restaurants & Cafés"), "Restaurants & Cafés": ("Restaurants & Cafés", "Restaurants & Cafés"),
    "Beverage and Food": ("Beverage & Food", "Food & Beverages"), "Beverage & Food": ("Beverage & Food", "Food & Beverages"),
    "Food & Beverages": ("Food & Beverages", "Food & Beverages"),
    "Transportation": ("Transportation", "Transportation"), "Other": ("Others", None), "Others": ("Others", None), "Total": ("Total", "Total"),
    "Airlines": ("Airlines", None), "Auto & Equipment Rentals": ("Auto & Equipment Rentals", None),
    "Trade of Vehicles & Spare Parts": ("Trade of Vehicles & Spare Parts", None),
    "Maintenance & Repair of Vehicles": ("Maintenance & Repair of Vehicles", None), "Maintenance & Repair of Motor Vehicles": ("Maintenance & Repair of Vehicles", None),
    "Freight Transport & Postal & Courier Services": ("Freight Transport & Postal & Courier Services", None),
    "Medical Services": ("Medical Services", None), "Pharmacies & Medical Supplies": ("Pharmacies & Medical Supplies", None), "Personal Care": ("Personal Care", None),
    "Bakeries & Pastries": ("Bakeries & Pastries", None), "Books & Stationery": ("Books & Stationery", None), "Recreation": ("Recreation", None),
    "Professional & Business Services": ("Professional & Business Services", None), "Laundry Services": ("Laundry Services", None),
    "Hotel": ("Hotels", "Hotels"),
}
CITY_ALIAS = {  # normalised key -> std city
    "abha": "Abha", "buraidah": "Buraidah", "dammam": "Dammam", "hail": "Hail", "hayel": "Hail", "jeddah": "Jeddah", "khobar": "Al-Khubar", "alkhubar": "Al-Khubar",
    "madina": "Al-Madinah", "almadinah": "Al-Madinah", "makkah": "Makkah", "other": "Other cities", "others": "Other cities", "riyadh": "Riyadh",
    "tabouk": "Tabuk", "tabuk": "Tabuk", "albahah": "Al-Baha", "albaha": "Al-Baha", "arar": "Ar'ar", "arar_": "Ar'ar", "skaka": "Sakaka", "sakaka": "Sakaka",
    "jazan": "Jazan", "najran": "Najran",
}
def std_city(raw):
    k = re.sub(r"[^a-z]", "", raw.lower())
    return CITY_ALIAS.get(k, raw.strip())
OLD_CITIES = {"ABHA", "HAIL", "TABOUK", "MAKKAH", "BURAIDAH", "KHOBAR", "MADINA", "DAMMAM", "JEDDAH", "RIYADH", "OTHER"}
PARENTS = {"Transportation": 6, "Health": 3, "Recreation & Culture": 2}

# ----------------------------------------------------------------------------- weekly POS
def arabic_names():
    """English->Arabic names for cities and sectors from the portal's bilingual category tree (same node order in en/ar)."""
    from sama_portal import _Tree
    d = RAW_SAMA / "portal_pos"
    if not (d / "_tree_en.html").exists() or not (d / "_tree_ar.html").exists(): return {}, {}
    def tree(f):
        p = _Tree(); p.feed((d / f).read_text(encoding="utf-8")); return p.root["c"]
    def walk(nodes, path=()):
        for i, n in enumerate(nodes):
            yield path + (i,), n
            yield from walk(n["c"], path + (i,))
    E = dict(walk(tree("_tree_en.html"))); A = dict(walk(tree("_tree_ar.html")))
    city, sector = {}, {}
    for k, n in E.items():
        a = A.get(k, {}).get("t")
        if not a: continue
        if len(k) == 5 and k[:4] == (0, 0, 3, 0): city[std_city(n["t"])] = a            # POS by city (2024+)
        if len(k) == 5 and k[:4] == (0, 0, 3, 2): city.setdefault(std_city(n["t"]), a)   # main cities 2016-2023
        if k[:7] == (0, 0, 3, 0, 0, 0) and len(k) >= 7 or (len(k) == 5 and k[:4] == (0, 0, 3, 1)):
            std = SECTOR_STD.get(n["t"].strip(), (None, None))[0]
            if std: sector.setdefault(std, a)
    return city, sector

def build_weekly():
    cache = PROC / "interim" / "weekly_parsed.parquet"
    idx = pd.read_csv(RAW_SAMA / "weekly_pos_index.csv")
    idx["file"] = idx.file_ref.str.split("/").str[-1]; idx["url"] = SAMA + idx.file_ref
    idx["publish_date"] = pd.to_datetime(idx.publish_date.str.replace("\\u002f", "/", regex=False), format="%d/%m/%Y", errors="coerce")
    url_of = dict(zip(idx.file, idx.url)); pub_of = dict(zip(idx.file, idx.publish_date))
    raw = tidy_weekly.parse_all(RAW_SAMA / "weekly_pos_pdf", cache, {k: v.date() for k, v in pub_of.items() if pd.notna(v)})
    raw["label"] = raw.label.str.replace(r"\s+", " ", regex=True).str.strip()
    raw.loc[raw.label.isin(OLD_CITIES), "section"] = "city"
    # scheme per file
    labs = raw.groupby("file").label.apply(set)
    def sch(s):
        if "Airlines" in s: return "W3"
        if "Clothing & Footwear" in s: return "W2"
        if "Clothing and Footwear" in s: return "W1"
        return None
    fs = pd.DataFrame({"scheme": labs.apply(sch)})
    fs["last_week_end"] = raw.groupby("file").week_end.max()
    fs = fs.sort_values("last_week_end"); fs["scheme"] = fs.scheme.ffill().bfill()
    raw["scheme"] = raw.file.map(fs.scheme)
    # hierarchy within W3 sector tables (first week's rows give the line order)
    raw = raw.sort_values(["file", "page", "line", "week_start"]).reset_index(drop=True)
    raw["role"] = "flat"; raw["parent"] = None
    for f, g in raw[(raw.section == "sector")].groupby("file"):
        first = g[g.week_start == g.week_start.min()]
        kids = 0; par = None; roles = {}
        for i, r in first.iterrows():
            lab = SECTOR_STD.get(r.label, (r.label, None))[0]
            if r.scheme == "W3" and lab in PARENTS and kids == 0: par = lab; kids = PARENTS[lab]; roles[(r.page, r.line)] = ("parent", None)
            elif r.scheme == "W3" and kids > 0 and lab != "Total": kids -= 1; roles[(r.page, r.line)] = ("child", par)
            else: roles[(r.page, r.line)] = ("total" if lab == "Total" else "flat", None); par = None
        key = list(zip(g.page, g.line))
        raw.loc[g.index, "role"] = [roles.get(k, ("flat", None))[0] for k in key]
        raw.loc[g.index, "parent"] = [roles.get(k, ("flat", None))[1] for k in key]
    raw["std_label"] = raw.apply(lambda r: std_city(r.label) if r.section == "city" else SECTOR_STD.get(r.label, (r.label, None))[0], axis=1)
    # Arabic labels come out of the PDFs in several glyph encodings (presentation forms, split letters): NFKC-normalise and keep the most frequent form per standard label
    import unicodedata
    raw["ar_norm"] = raw.label_ar.map(lambda s: re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s)).strip() if isinstance(s, str) and s else "")
    canon = raw[raw.ar_norm != ""].groupby(["section", "std_label"]).ar_norm.agg(lambda x: x.value_counts().index[0]).to_dict()
    ar_city, ar_sector = arabic_names()
    raw["ar_canon"] = [(ar_city.get(b) if a == "city" else ar_sector.get(b)) or canon.get((a, b)) for a, b in zip(raw.section, raw.std_label)]
    unk = sorted(set(raw[(raw.section == "sector") & (~raw.label.isin(SECTOR_STD))].label))
    if unk: print("UNMAPPED weekly sector labels:", unk)
    raw["last_week_end"] = raw.file.map(fs.last_week_end)
    raw["entity"] = np.where(raw.role == "child", raw.parent + " > " + raw.std_label, raw.std_label)
    odd = (raw.week_end - raw.week_start).map(lambda x: x.days) != 6
    if odd.any():
        CHECKS.append(("weekly_week_definition", "source typo", "rows whose published week span != 7 days (start reset to end-6d)", int(odd.sum()),
                       "; ".join(sorted({f"{f}: {a:%Y-%m-%d}..{b:%Y-%m-%d}" for f, a, b in zip(raw[odd].file, raw[odd].week_start, raw[odd].week_end)}))))
        raw.loc[odd, "week_start"] = raw.loc[odd, "week_end"] - pd.Timedelta(days=6) if False else raw.loc[odd, "week_end"].map(lambda d: d - dt.timedelta(days=6))
    # sanity: week definition
    wd = raw.week_start.map(lambda d: d.weekday()).value_counts().to_dict(); wd2 = raw.week_end.map(lambda d: d.weekday()).value_counts().to_dict()
    CHECKS.append(("weekly_week_definition", "all reports", "weekday(start) counts (Mon=0..Sun=6)", json.dumps(wd), "Sunday start = 6"))
    CHECKS.append(("weekly_week_definition", "all reports", "weekday(end) counts", json.dumps(wd2), "Saturday end = 5"))
    span = (raw.week_end - raw.week_start).map(lambda x: x.days).value_counts().to_dict()
    CHECKS.append(("weekly_week_definition", "all reports", "week length in days (end-start)", json.dumps(span), "6 = 7-day week"))
    # vintages: one value per (section, scheme, entity, week) from the most recent report containing it
    key = ["section", "scheme", "entity", "week_start"]
    raw = raw.sort_values(key + ["last_week_end"])
    grp = raw.groupby(key)
    nv = grp.file.transform("nunique"); raw["n_vintages"] = nv
    rev = raw[raw.n_vintages > 1].groupby(key).agg(first_v=("value_k", "first"), last_v=("value_k", "last"), n=("value_k", "size"))
    rev["pct"] = (rev.last_v / rev.first_v - 1) * 100
    CHECKS.append(("weekly_revisions", "overlapping reports", "share of (series,week) with >1 vintage", round(float((raw.groupby(key).size() > 1).mean()), 4), "each week appears in up to 4 consecutive reports"))
    CHECKS.append(("weekly_revisions", "overlapping reports", "max |first vs last vintage value diff| %", round(float(rev.pct.abs().max()), 4) if len(rev) else 0, "value_k"))
    CHECKS.append(("weekly_revisions", "overlapping reports", "share of vintages differing by >0.5%", round(float((rev.pct.abs() > 0.5).mean()), 4) if len(rev) else 0, "first vs last vintage"))
    final = grp.tail(1).copy()
    final["url"] = final.file.map(url_of); final["pub"] = final.file.map(pub_of)
    return raw, final, fs

def weekly_series_rows(final):
    rows = []
    for r in final.itertuples():
        base = dict(source="SAMA", freq="W", period_start=r.week_start, period_end=r.week_end, source_url=r.url, source_file="weekly_pos_pdf/" + r.file,
                    retrieved_at=r.file_mtime, table_id="weekly_pos", scheme=r.scheme, period_label_raw=f"{r.week_start:%d %b,%y} - {r.week_end:%d %b,%y}")
        if r.section == "city":
            dtp, dval, city, sector, parent = "city", r.std_label, r.std_label, None, None
        else:
            dtp = "total" if r.role == "total" else "sector"; dval = r.std_label; city = None; sector = r.std_label; parent = r.parent
        sid_ent = slug(r.entity) if r.section == "sector" else "city_" + slug(r.std_label)
        for meas, val, unit, short in (("value_sar_mn", r.value_k / 1000.0, "SAR million (published: SAR thousand)", "val"), ("count_k", r.number_k, "thousand transactions", "cnt")):
            rows.append({**base, "series_id": f"sama_pos_w__{r.scheme}__{sid_ent}__{short}", "dimension_type": dtp, "dimension_value": dval, "dimension_value_ar": r.ar_canon,
                         "measure": meas, "value": val, "unit": unit, "city": city, "sector": sector, "sector_parent": parent, "role": r.role if r.section == "sector" else "city"})
    return rows

# ----------------------------------------------------------------------------- portal (monthly)
def portal_rows():
    rows = []
    ar_city, ar_sector = arabic_names()
    url = "https://www.sama.gov.sa/en-US/Publications/EconomicReports/Pages/report.aspx?cid=116"
    for f in sorted((RAW_SAMA / "portal_pos").glob("city_*.grid.html")):
        meta, fn, out = tidy_portal.parse_horizontal(f)
        city_raw = meta["label"].replace("city_", ""); city = std_city(city_raw)
        for o in out:
            meas, val, unit, short = (("value_sar_mn", o["value"] / 1000.0, "SAR million (published: SAR thousand)", "val") if o["measure_label"].startswith("Value") else ("count_k", o["value"], "thousand transactions", "cnt"))
            name = SECTOR_STD.get(o["sector_raw"], (o["sector_raw"], None))[0]
            tot = o["role"] == "total"
            y, m = o["year"], o["month"]
            ent = "total" if tot else slug(name if o["role"] != "child" else o["parent"] + "_" + name)
            rows.append(dict(series_id=f"sama_pos_m__city_x_sector__{slug(city)}__{ent}__{short}", source="SAMA", freq="M", period_start=dt.date(y, m, 1), period_end=dt.date(y, m, calendar.monthrange(y, m)[1]),
                             dimension_type="city" if tot else "sector", dimension_value=city if tot else name, dimension_value_ar=ar_city.get(city) if tot else ar_sector.get(name), measure=meas, value=val, unit=unit,
                             source_url=url, source_file="portal_pos/" + f.name, retrieved_at=iso_mtime(f), table_id="portal_pos_city_sector", scheme="W3", period_label_raw=f"{y}-{m:02d}",
                             city=city, sector=None if tot else name, sector_parent=o["parent"], role="city_total" if tot else o["role"]))
    for f in sorted((RAW_SAMA / "portal_pos").glob("hist_Points_of_Sale_Transactions_by_*.grid.html")):
        meta, fn, cols, out = tidy_portal.parse_vertical(f)
        bysector = "Sectors" in f.name
        for o in out:
            g, s = o["group"], o["sub"]
            if s.startswith("Number of Trans"): meas, val, unit, short = "count_k", o["value"], "thousand transactions", "cnt"
            elif s == "Sales": meas, val, unit, short = "value_sar_mn", o["value"] / 1000.0, "SAR million (published: SAR thousand)", "val"
            elif "Terminal" in s: meas, val, unit, short = "count", o["value"], "terminals", "term"
            else: continue
            y, m = o["year"], o["month"]
            if bysector:
                name = SECTOR_STD.get(g, (g, None))[0]; tot = name == "Total"
                rows.append(dict(series_id=f"sama_pos_m__hist_sector__{slug(name)}__{short}", source="SAMA", freq="M", period_start=dt.date(y, m, 1), period_end=dt.date(y, m, calendar.monthrange(y, m)[1]),
                                 dimension_type="total" if tot else "sector", dimension_value=name, dimension_value_ar=ar_sector.get(name), measure=meas, value=val, unit=unit, source_url=url, source_file="portal_pos/" + f.name,
                                 retrieved_at=iso_mtime(f), table_id="portal_pos_hist_sector", scheme="W1", period_label_raw=f"{y}-{m:02d}", city=None, sector=name, sector_parent=None, role="total" if tot else "flat"))
            else:
                city = std_city(g)
                rows.append(dict(series_id=f"sama_pos_m__hist_city__{slug(city)}__{short}", source="SAMA", freq="M", period_start=dt.date(y, m, 1), period_end=dt.date(y, m, calendar.monthrange(y, m)[1]),
                                 dimension_type="city", dimension_value=city, dimension_value_ar=ar_city.get(city), measure=meas, value=val, unit=unit, source_url=url, source_file="portal_pos/" + f.name,
                                 retrieved_at=iso_mtime(f), table_id="portal_pos_hist_city", scheme="H", period_label_raw=f"{y}-{m:02d}", city=city, sector=None, sector_parent=None, role="city"))
    return rows

# ----------------------------------------------------------------------------- bulletin
TABLE11 = {("11", 3): "Demand Deposits - Total", ("11", 4): "Demand Deposits - Business & Individuals", ("11", 5): "Demand Deposits - Government Entities",
           ("11", 6): "Time & Savings Deposits - Total", ("11", 7): "Time & Savings Deposits - Business & Individuals", ("11", 8): "Time & Savings Deposits - Government Entities",
           ("11", 10): "Foreign-Currency Deposits - Total", ("11", 11): "Foreign-Currency Deposits - Business & Individuals", ("11", 12): "Foreign-Currency Deposits - Government Entities"}

RENAME_56 = {"RR": "Repo rate (RR)", "RRR": "Reverse repo rate (RRR)", "Monthly Avg. - 3M SAIBOR": "3M SAIBOR (monthly average)", "1 week": "SAMA bills average yield 1 week", "4 weeks": "SAMA bills average yield 4 weeks",
             "13 weeks": "SAMA bills average yield 13 weeks", "26 weeks": "SAMA bills average yield 26 weeks", "52 weeks": "SAMA bills average yield 52 weeks"}

_MONTH_YEAR = re.compile(r"(?i)(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[_\- ]?((?:19|20)\d\d)")
_MON_NUM = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}

def latest_bulletin(files):
    """AUDIT-B: newest bulletin by the month-year in its file name (e.g. ..._Oct2026.xlsx), not alphabetical order
    (sorted() puts 'Oct2026' after 'Nov2026' and 'Jan2027', so a refresh that keeps the old file would silently reuse it).
    Falls back to file mtime if any name has no month-year."""
    files = list(files)
    if not files:
        raise FileNotFoundError("no Monthly_Statistical_Bulletin*.xlsx in data/raw/sama/bulletin")
    keys = {}
    for p in files:
        m = _MONTH_YEAR.search(p.stem)
        keys[p] = (int(m.group(2)), _MON_NUM[m.group(1).lower()]) if m else None
    if all(keys.values()):
        f = max(files, key=lambda p: keys[p])
    else:
        f = max(files, key=lambda p: p.stat().st_mtime)
        print("WARNING: bulletin file name without month-year; newest by mtime chosen:", f.name)
    if len(files) > 1:
        print(f"bulletin: {len(files)} files, using {f.name}")
    return f

def bulletin_rows():
    f = latest_bulletin((RAW_SAMA / "bulletin").glob("Monthly_Statistical_Bulletin*.xlsx"))
    wb = openpyxl.load_workbook(f, data_only=True)
    url = SAMA + "/en-US/Statistics/MonthlyStatistics/" + f.name
    rows = []; issues_all = []
    for sheet, spec in tidy_bulletin.TABLES.items():
        out, names, issues, title = tidy_bulletin.tidy_sheet(wb, sheet, "", url, f.name)
        issues_all += issues
        for o in out:
            nm = re.sub(r"^\d+\s+\d+[a-z]?:\s*\|?\s*", "", o["col_name"])
            nm = re.sub(r"\s*\|\s*", " " if sheet in ("3", "11", "12d", "8-1") else " - ", nm).strip(" -")
            nm = nm.replace("Quasi- Money", "Quasi-Money").replace("Quasi- - Money", "Quasi-Money")
            nm = TABLE11.get((sheet, o["col_idx"]), nm)
            nm = RENAME_56.get(nm, nm) if sheet == "5-6" else nm
            src = "GASTAT" if sheet == "8-1" else "SAMA"
            rows.append(dict(series_id=f"sama_bull_{sheet}__{slug(nm, 140)}__{o['measure']}", source=src, freq=o["freq"], period_start=o["period_start"], period_end=o["period_end"], dimension_type=o["dim_type"],
                             dimension_value=nm, dimension_value_ar=None, measure=o["measure"], value=o["value"], unit=o["unit"], source_url=url, source_file="bulletin/" + f.name,
                             retrieved_at=iso_mtime(f), table_id=sheet, scheme=None, period_label_raw=o["period_label_raw"], city=None, sector=None, sector_parent=None, role=None))
    out, iss = tidy_bulletin.tidy_30de(wb, "")
    issues_all += iss
    for o in out:
        nm = SECTOR_STD.get(o["activity"], (o["activity"], None))[0]
        tot = o["role"] == "total"
        short = "val" if o["measure"] == "value_sar_mn" else "cnt"
        ent = "total" if tot else slug(o["activity"] if o["role"] != "child" else o["parent"] + "_" + o["activity"])
        rows.append(dict(series_id=f"sama_bull_{o['table']}__pos_activity__{ent}__{short}", source="SAMA", freq=o["freq"], period_start=o["period_start"], period_end=o["period_end"],
                         dimension_type="total" if tot else "sector", dimension_value=nm, dimension_value_ar=o["activity_ar"] or None, measure=o["measure"], value=o["value"], unit=o["unit"], source_url=url,
                         source_file="bulletin/" + f.name, retrieved_at=iso_mtime(f), table_id=o["table"], scheme="W3", period_label_raw=o["period_label_raw"], city=None, sector=nm if not tot else None,
                         sector_parent=o["parent"], role=o["role"]))
    CHECKS.append(("bulletin_date_anomalies", "bulletin xlsx", "cells whose date label needed repair", len(issues_all), "; ".join(f"{a} r{b} {c}" for a, b, c, d in issues_all[:6])))
    return rows, wb

def gastat_rows():
    """GASTAT Hajj totals found in the 10-row API sample files (partial: whatever years the sample happened to contain)."""
    from sama_common import RAW_GASTAT
    rows = []; seen = set()
    for f in sorted((RAW_GASTAT / "api_sample").glob("report_*.xlsx")):
        try: df = pd.read_excel(f, sheet_name="Sample Data")
        except Exception: continue
        if "CL INDICATORS HAJJ EN" not in df.columns: continue
        d = df[df["CL INDICATORS HAJJ EN"].astype(str).str.strip().str.lower() == "total number of pilgrims"].copy()
        na = [c for c in d.columns if c.endswith(" EN") and c not in ("CL INDICATORS HAJJ EN", "CL SEX GEN EN", "CL UNIT GEN EN")]
        for c in na: d = d[d[c].astype(str).str.upper().str.replace(" ", "_").isin(["NOT_APPLICABLE", "NAN"])]
        for r in d.itertuples(index=False):
            rd = r._asdict() if hasattr(r, "_asdict") else {}
        for _, r in d.iterrows():
            sex = str(r["CL SEX GEN EN"]).strip().title(); y = int(r["PERIOD"])
            if sex not in ("Total", "Male", "Female"): continue
            key = (y, sex)
            if key in seen: continue
            seen.add(key)
            rows.append(dict(series_id=f"gastat_hajj__total_pilgrims__{sex.lower()}__count", source="GASTAT", freq="A", period_start=dt.date(y, 1, 1), period_end=dt.date(y, 12, 31),
                             dimension_type="total" if sex == "Total" else "component", dimension_value=f"Total number of pilgrims ({sex})", dimension_value_ar=None, measure="count", value=float(r["OBS VALUE"]),
                             unit="pilgrims", source_url="https://database.stats.gov.sa/Build_Reports/reportapi/reports/sample-data/" + f.stem.split("_")[1], source_file="api_sample/" + f.name,
                             retrieved_at=iso_mtime(f), table_id="gastat_hajj_api_sample", scheme=None, period_label_raw=str(y), city=None, sector=None, sector_parent=None, role=None))
    return rows

def pct(a, b):
    return (a / b - 1.0) * 100.0

def add_check(name, scope, metric, value, note=""):
    CHECKS.append((name, scope, metric, value if not isinstance(value, float) else round(value, 4), note))

def run_checks(S, raw):
    W = S[S.table_id == "weekly_pos"]
    # --- weekly: total vs sum of sectors, parents vs children, sectors vs cities
    for meas in ("value_sar_mn", "count_k"):
        x = W[(W.measure == meas) & (W.dimension_type.isin(["sector", "total"]))]
        for sch, g in x.groupby("scheme"):
            tot = g[g.role == "total"].set_index("period_start").value
            top = g[g.role.isin(["flat", "parent"])].groupby("period_start").value.sum()
            d = pct(top.reindex(tot.index), tot).dropna()
            add_check("weekly_sum_of_sectors_vs_total", f"{sch} {meas}", "mean % diff (sum of top-level sectors vs Total)", float(d.mean()), f"n_weeks={len(d)}; max|diff|={d.abs().max():.4f}%; min={d.min():.4f}% max={d.max():.4f}%")
            if sch == "W3":
                ch = g[g.role == "child"].groupby(["period_start", "sector_parent"]).value.sum()
                par = g[g.role == "parent"].set_index(["period_start", "sector"]).value; par.index.names = ["period_start", "sector_parent"]
                d2 = pct(ch.reindex(par.index), par).dropna()
                add_check("weekly_children_vs_parent", f"{sch} {meas}", "mean % diff (sum of children vs parent)", float(d2.mean()), f"n={len(d2)}; max|diff|={d2.abs().max():.4f}%")
        cty = W[(W.measure == meas) & (W.dimension_type == "city")]
        for sch, g in cty.groupby("scheme"):
            cs = g.groupby("period_start").value.sum()
            tot = x[(x.scheme == sch) & (x.role == "total")].set_index("period_start").value
            d3 = pct(cs.reindex(tot.index), tot).dropna()
            add_check("weekly_sum_of_cities_vs_sector_total", f"{sch} {meas}", "mean % diff (sum of all city rows vs sector Total)", float(d3.mean()), f"n_weeks={len(d3)}; max|diff|={d3.abs().max():.4f}%")
    # --- portal city x sector: sum of top-level sectors vs city total
    P = S[S.table_id == "portal_pos_city_sector"]
    for meas in ("value_sar_mn", "count_k"):
        x = P[P.measure == meas]
        tot = x[x.role == "city_total"].set_index(["city", "period_start"]).value
        top = x[x.role.isin(["flat", "parent"])].groupby(["city", "period_start"]).value.sum()
        d = pct(top.reindex(tot.index), tot).dropna()
        add_check("portal_sum_of_sectors_vs_city_total", meas, "mean % diff", float(d.mean()), f"n={len(d)}; max|diff|={d.abs().max():.4f}%")
        ch = x[x.role == "child"].groupby(["city", "period_start", "sector_parent"]).value.sum()
        par = x[x.role == "parent"].set_index(["city", "period_start", "sector"]).value; par.index.names = ["city", "period_start", "sector_parent"]
        d2 = pct(ch.reindex(par.index), par).dropna()
        add_check("portal_children_vs_parent", meas, "mean % diff", float(d2.mean()), f"n={len(d2)}; max|diff|={d2.abs().max():.4f}%")
        # sum over downloaded cities vs national (bulletin 30d/30e total)
        nat = S[(S.table_id == ("30e" if meas == "value_sar_mn" else "30d")) & (S.freq == "M") & (S.role == "total")].set_index("period_start").value
        cs = tot[tot.index.get_level_values("city") != "Total"].groupby(level="period_start").sum()  # "Total" = Kingdom-wide pseudo-city node, excluded
        d4 = pct(cs.reindex(nat.index), nat).dropna()
        ncity = x[x.city != "Total"].city.nunique()
        add_check("portal_sum_of_cities_vs_national", meas, "mean % diff (sum of downloaded cities vs bulletin national total)", float(d4.mean()), f"cities_in_sum={ncity}; n_months={len(d4)}; min={d4.min():.3f}% max={d4.max():.3f}%")
    # --- historical sector grid vs bulletin 30c totals; sector sum vs total
    H = S[S.table_id == "portal_pos_hist_sector"]
    for meas, col in (("value_sar_mn", "Total Points of Sale Transactions - Sales"), ("count_k", "Total Points of Sale Transactions - Number of - Transactions")):
        x = H[H.measure == meas]
        tot = x[x.role == "total"].set_index("period_start").value
        top = x[x.role != "total"].groupby("period_start").value.sum()
        d = pct(top.reindex(tot.index), tot).dropna()
        add_check("hist_sum_of_sectors_vs_total", meas, "mean % diff", float(d.mean()), f"n={len(d)}; max|diff|={d.abs().max():.4f}%")
        b = S[(S.table_id == "30c") & (S.freq == "M") & (S.dimension_value.str.startswith("Total Points of Sale Transactions - " + ("Sales" if meas == "value_sar_mn" else "Number of")))& (S.measure == meas)].set_index("period_start").value
        b = b[~b.index.duplicated()]
        d5 = pct(tot.reindex(b.index), b).dropna()
        add_check("hist_total_vs_bulletin_30c", meas, "mean % diff (portal hist total vs bulletin 30c)", float(d5.mean()), f"n={len(d5)}; max|diff|={d5.abs().max():.4f}%")
    # --- weekly -> monthly (day-weighted) vs bulletin 30c monthly
    wt = W[(W.role == "total") & (W.measure == "value_sar_mn")].copy()
    wt = wt.sort_values("period_start").drop_duplicates(["period_start", "scheme"], keep="last")
    wt = wt.drop_duplicates("period_start", keep="last")
    acc = collections.defaultdict(float); days = collections.defaultdict(int)
    for r in wt.itertuples():
        for k in range(7):
            d0 = (r.period_start + pd.Timedelta(days=k)); acc[(d0.year, d0.month)] += r.value / 7.0; days[(d0.year, d0.month)] += 1
    dim = {k: calendar.monthrange(*k)[1] for k in acc}
    mon = pd.Series({pd.Timestamp(y, m, 1): v for (y, m), v in acc.items() if days[(y, m)] == dim[(y, m)]})
    b = S[(S.table_id == "30c") & (S.freq == "M") & (S.dimension_value == "Total Points of Sale Transactions - Sales") & (S.measure == "value_sar_mn")].set_index("period_start").value
    d6 = pct(mon.reindex(b.index), b).dropna()
    add_check("weekly_vs_monthly_total", "value_sar_mn", "mean % diff (day-weighted weekly sum vs bulletin 30c monthly sales)", float(d6.mean()), f"n_months={len(d6)}; mean|diff|={d6.abs().mean():.3f}%; max|diff|={d6.abs().max():.3f}%; weekly series gets day-weighted allocation (weeks straddle months)")
    # --- bulletin periodicity consistency
    for sheet, nm, kind in (("3", "Money Supply M3", "stock"), ("11", "Total Deposits", "stock"), ("12d", "Total", "stock"), ("30c", "Total Points of Sale Transactions - Sales", "flow")):
        B = S[(S.table_id == sheet) & (S.dimension_value == nm) & (S.measure.isin(["value_sar_mn"]))]
        a = B[B.freq == "A"].set_index(B[B.freq == "A"].period_start.dt.year).value
        q = B[B.freq == "Q"]; qq = q.groupby(q.period_start.dt.year)
        if kind == "stock":
            q4 = q[q.period_start.dt.month == 10].set_index(q[q.period_start.dt.month == 10].period_start.dt.year).value
            d = pct(q4.reindex(a.index), a).dropna(); lab = "Q4 value vs annual"
        else:
            sq = qq.value.agg(["sum", "count"]); sq = sq[sq["count"] == 4]["sum"]
            d = pct(sq.reindex(a.index), a).dropna(); lab = "sum of 4 quarters vs annual"
        add_check("bulletin_internal_consistency", f"table {sheet} {nm}", f"mean % diff ({lab})", float(d.mean()) if len(d) else float("nan"), f"n_years={len(d)}; max|diff|={d.abs().max():.4f}%" if len(d) else "")
        m = B[B.freq == "M"]; q = B[B.freq == "Q"]
        if kind == "stock":
            me = m[m.period_start.dt.month.isin([3, 6, 9, 12])].set_index("period_end").value; qe = q.set_index("period_end").value
            d = pct(me.reindex(qe.index), qe).dropna(); lab2 = "quarter-end month vs quarterly row"
        else:
            ms = m.groupby(m.period_start.dt.to_period("Q")).value.agg(["sum", "count"]); ms = ms[ms["count"] == 3]["sum"]
            qv = q.set_index(q.period_start.dt.to_period("Q")).value
            d = pct(ms.reindex(qv.index), qv).dropna(); lab2 = "sum of 3 months vs quarterly row"
        add_check("bulletin_internal_consistency", f"table {sheet} {nm}", f"mean % diff ({lab2})", float(d.mean()) if len(d) else float("nan"), f"n={len(d)}; max|diff|={d.abs().max():.4f}%" if len(d) else "")
    # --- duplicates
    dup = S.duplicated(["series_id", "freq", "period_start", "measure"]).sum()
    add_check("no_duplicate_periods", "series.parquet", "duplicate (series_id,freq,period_start,measure) rows", int(dup), "must be 0")

def make_catalog(S):
    def expected(fq, a, b):
        if fq == "W": return len(pd.date_range(a, b, freq="7D"))
        if fq == "M": return len(pd.period_range(a, b, freq="M"))
        if fq == "Q": return len(pd.period_range(a, b, freq="Q"))
        return b.year - a.year + 1
    rows = []
    for (sid, fq, meas), g in S.groupby(["series_id", "freq", "measure"], sort=False):
        a, b = g.period_start.min(), g.period_start.max(); n = g.period_start.nunique()
        exp = expected(fq, a, b)
        r0 = g.iloc[0]
        rows.append(dict(series_id=sid, name=series_name(r0), source=r0.source, freq=fq, measure=meas, unit=r0.unit, dimension_type=r0.dimension_type, dimension_value=r0.dimension_value,
                         city=r0.city, sector=r0.sector, table_id=r0.table_id, scheme=r0.scheme, first_period=a.date(), last_period=g.period_end.max().date(), n_obs=int(n), expected_obs=int(exp), gaps=int(exp - n),
                         n_missing_values_note="", notes=series_note(r0), source_url=r0.source_url, source_file=r0.source_file))
    return pd.DataFrame(rows)

TABLE_NAMES = {"weekly_pos": "SAMA weekly POS transactions", "portal_pos_city_sector": "SAMA monthly POS by city x sector (portal)", "portal_pos_hist_sector": "SAMA monthly POS by sector 2016-2023 (portal)",
               "portal_pos_hist_city": "SAMA monthly POS by main city 2016-2023 (portal)", "3": "Money supply", "11": "Bank deposits by type", "12d": "Bank credit by economic activity", "30a": "ATM statistics",
               "30c": "POS & e-commerce totals", "30d": "POS by activity - number (national)", "30e": "POS by activity - value (national)", "5-6": "Interest rates / monetary indicators", "8-1": "CPI by expenditure division (2023=100)", "gastat_hajj_api_sample": "GASTAT Hajj pilgrims (API 10-row sample only)"}
def series_name(r):
    base = TABLE_NAMES.get(r.table_id, r.table_id)
    bits = [r.city] if isinstance(r.city, str) else []
    bits.append(r.dimension_value if not (isinstance(r.city, str) and r.dimension_type == "city") else "total")
    return f"{base}: " + " / ".join(b for b in bits if b) + f" [{r.measure}]"
def series_note(r):
    n = []
    if r.table_id == "weekly_pos":
        n.append("Week = Sunday-Saturday; value published in SAR thousand, count in thousand transactions; most recent report vintage kept")
        if r.scheme == "W1": n.append("sector scheme W1 (2020-May..2024-Nov): 16 flat sectors incl. 'Miscellaneous Goods and Services', 'Other'")
        if r.scheme == "W2": n.append("sector scheme W2 (2024-Nov..2025-Jul): same sectors as W1, renamed (& for 'and')")
        if r.scheme == "W3": n.append("sector scheme W3 (2025-Jun onward, 'By Activities'): 3 parent groups + 28 activities; NOT comparable to W1/W2 (see sector_map.csv)")
        if r.dimension_type == "city": n.append("city scheme: 11 cities incl. 'Other cities' until Jul-2025; all ~63 cities from Jun-2025")
    if r.table_id == "portal_pos_city_sector": n.append("monthly from Jan-2024; sector scheme W3; Nov-2026 last published month at download")
    if r.table_id.startswith("portal_pos_hist"): n.append("Jan-2016..Dec-2023; sector scheme W1 (restaurants/hotels split Apr-2019 per SAMA footnote)")
    if r.table_id == "8-1": n.append("GASTAT CPI republished by SAMA bulletin; base 2023=100 (rebased series)")
    if r.table_id in ("30d", "30e"): n.append("monthly+quarterly+annual national POS by activity from Jan-2024 (scheme W3)")
    if r.table_id in ("3", "11", "12d"): n.append("end-of-period stock")
    return "; ".join(n)

W2_TO_W3 = {"Beverage & Food": "Food & Beverages", "Clothing & Footwear": "Apparel, Clothing & Accessories", "Construction & Building Materials": "Construction & Building Materials",
            "Education": "Education", "Electronic & Electric Devices": "Electronic & Electric Devices", "Furniture": "Furniture & Home Supplies", "Gas Stations": "Gas Stations", "Health": "Health",
            "Hotels": "Hotels", "Jewelry": "Jewelry", "Public Utilities": "Public Utilities & Services", "Recreation & Culture": "Recreation & Culture", "Restaurants & Cafés": "Restaurants & Cafés",
            "Telecommunication": "Telecommunication", "Transportation": "Transportation", "Total": "Total"}

def overlap_ratio(S, a_scheme, b_scheme, mapping, dim="sector"):
    """mean over overlapping weeks of value(b)/value(a) for mapped label pairs (a_label -> b_label)."""
    W = S[(S.table_id == "weekly_pos") & (S.measure == "value_sar_mn")]
    W = W[W.dimension_type == "city"] if dim == "city" else W[(W.dimension_type != "city") & (W.role != "child")]
    A = W[W.scheme == a_scheme].pivot_table(index="period_start", columns="dimension_value", values="value")
    B = W[W.scheme == b_scheme].pivot_table(index="period_start", columns="dimension_value", values="value")
    ov = A.index.intersection(B.index); out = {}
    for a, b in mapping.items():
        if a in A.columns and b in B.columns and len(ov):
            out[a] = float((B.loc[ov, b] / A.loc[ov, a]).mean())
    return out, len(ov)

def make_maps(S, raw):
    W = S[S.table_id == "weekly_pos"]
    r23, n23 = overlap_ratio(S, "W2", "W3", W2_TO_W3)
    w1w2 = {k: k for k in set(W[(W.scheme == "W1") & (W.dimension_type != "city")].dimension_value)}
    # W1 -> W2 labels were only renamed ('and' -> '&'); compare via std labels (already identical after standardisation)
    r12, n12 = overlap_ratio(S, "W1", "W2", {k: k for k in w1w2})
    rows = []
    sec = raw[raw.section == "sector"].copy()
    for (scheme, lab, std, role, parent), g in sec.groupby(["scheme", "label", "std_label", "role", "parent"], dropna=False):
        row = dict(scheme=scheme, raw_label=lab, std_sector=std, role=role, parent=parent, first_week=pd.Timestamp(g.week_start.min()).date(), last_week=pd.Timestamp(g.week_start.max()).date(), n_reports=g.file.nunique(),
                   arabic=(g.ar_canon.dropna().iloc[0] if g.ar_canon.notna().any() else None), source="weekly PDF")
        row["harmonized_group"] = SECTOR_STD.get(lab, (None, None))[1]
        row["overlap_ratio_next_scheme"] = r12.get(std) if scheme == "W1" else (r23.get(std) if scheme == "W2" else None)
        rows.append(row)
    m = pd.DataFrame(rows)
    # portal / bulletin labels
    P = S[S.table_id.isin(["portal_pos_hist_sector", "portal_pos_city_sector", "30d", "30e"]) & S.sector.notna()]
    for (tb, sc, std), g in P.groupby(["table_id", "scheme", "sector"]):
        m = pd.concat([m, pd.DataFrame([dict(scheme=sc, raw_label=std, std_sector=std, role=g.role.iloc[0], parent=g.sector_parent.iloc[0], first_week=g.period_start.min().date(), last_week=g.period_start.max().date(),
                                             n_reports=None, arabic=(g.dimension_value_ar.dropna().iloc[0] if g.dimension_value_ar.notna().any() else None), source=tb,
                                             harmonized_group=None, overlap_ratio_next_scheme=None)])])
    def comp(r):
        if r.source == "portal_pos_hist_sector":
            return "2016-2023 portal grid = scheme W1 sectors, but there is no separate 'Gas Stations' column: its 'Others' = W1 'Others' + 'Gas Stations' (verified, see checks.csv)" if r.std_sector == "Others" else "same definition as scheme W1 (weekly W1 matches this grid within ~0.1% on monthly totals)"
        if r.source in ("30d", "30e", "portal_pos_city_sector"): return "scheme W3 (Jan-2024 onward)"
        if r.scheme == "W1" and r.overlap_ratio_next_scheme is not None and not pd.isna(r.overlap_ratio_next_scheme):
            return "W1->W2 rename only (ratio=%.4f)" % r.overlap_ratio_next_scheme if abs(r.overlap_ratio_next_scheme - 1) < 0.005 else "W1->W2 changed (ratio=%.4f)" % r.overlap_ratio_next_scheme
        if r.scheme == "W2":
            if r.overlap_ratio_next_scheme is None or pd.isna(r.overlap_ratio_next_scheme): return "no W3 equivalent: merchant categories re-cut in W3 (Misc/Others split into Professional & Business, Laundry, Bakeries, Personal Care ...)"
            return ("W2->W3 identical (ratio=%.4f)" % r.overlap_ratio_next_scheme) if abs(r.overlap_ratio_next_scheme - 1) < 0.005 else ("W2->W3 REDEFINED (W3/W2 = %.3f over %d overlap weeks)" % (r.overlap_ratio_next_scheme, n23))
        return ""
    # 2nd, longer bridge between schemes: bulletin 30e monthly (W3 definitions, from Jan-2024) vs weekly W1/W2 aggregated to months (day-weighted), full months only
    E = S[(S.table_id == "30e") & (S.freq == "M")].pivot_table(index="period_start", columns="dimension_value", values="value")
    Wb = W[(W.scheme.isin(["W1", "W2"])) & (W.measure == "value_sar_mn") & (W.dimension_type != "city")].drop_duplicates(["dimension_value", "period_start", "scheme"])
    Wb = Wb.drop_duplicates(["dimension_value", "period_start"], keep="last")
    accb = collections.defaultdict(float); cntb = collections.Counter()
    for r in Wb.itertuples():
        for k in range(7):
            d0 = r.period_start + pd.Timedelta(days=k); accb[(r.dimension_value, d0.year, d0.month)] += r.value / 7.0
    for ps in Wb.period_start.unique():
        for k in range(7):
            d0 = pd.Timestamp(ps) + pd.Timedelta(days=k); cntb[(d0.year, d0.month)] += 1
    nlab = max(1, Wb.dimension_value.nunique())
    fullb = {k for k, n in cntb.items() if n == calendar.monthrange(*k)[1]}
    br = {}
    for a, b in W2_TO_W3.items():
        rs = [E.loc[pd.Timestamp(y, mm, 1), b] / v for (lab, y, mm), v in accb.items() if lab == a and (y, mm) in fullb and pd.Timestamp(y, mm, 1) in E.index and b in E.columns and 2024 <= y and (y, mm) <= (2025, 5)]
        if rs: br[a] = (float(np.mean(rs)), float(np.std(rs)), len(rs))
    m["ratio_bulletin30e_W3_to_weekly_W1W2_2024_01_to_2025_05"] = m.apply(lambda r: br.get(r.std_sector, (None,))[0] if r.scheme in ("W1", "W2") and r.role != "child" else None, axis=1)
    m["ratio_n_months"] = m.apply(lambda r: br.get(r.std_sector, (None, None, None))[2] if r.scheme in ("W1", "W2") and r.role != "child" else None, axis=1)
    for a, (mu, sd, n) in br.items():
        add_check("sector_scheme_bridge_W1W2_to_W3", a, "mean ratio (bulletin 30e W3 monthly / weekly W1-W2 monthly), Jan-2024..May-2025", mu, f"n_months={n}; sd={sd:.4f}; W3 label={W2_TO_W3[a]}")
    m["comparability_note"] = m.apply(comp, axis=1)
    m = m.sort_values(["scheme", "role", "std_sector"]).reset_index(drop=True)
    m.to_csv(PROC / "sector_map.csv", index=False, encoding="utf-8-sig")
    # city map
    c = raw[raw.section == "city"]
    rc, nc = overlap_ratio(S, "W2", "W3", {v: v for v in set(S[(S.table_id == "weekly_pos") & (S.dimension_type == "city") & (S.scheme == "W2")].dimension_value)}, dim="city")
    crow = []
    for (scheme, lab, std), g in c.groupby(["scheme", "label", "std_label"]):
        crow.append(dict(source="weekly PDF", scheme=scheme, raw_label=lab, std_city=std, first_week=pd.Timestamp(g.week_start.min()).date(), last_week=pd.Timestamp(g.week_start.max()).date(),
                         arabic=(g.ar_canon.dropna().iloc[0] if g.ar_canon.notna().any() else None), overlap_ratio_W3_to_W2=rc.get(std) if scheme == "W2" else None))
    for tb, sc in (("portal_pos_city_sector", "W3"), ("portal_pos_hist_city", "H")):
        P = S[(S.table_id == tb) & (S.city.notna())]
        for city, g in P.groupby("city"):
            crow.append(dict(source=tb, scheme=sc, raw_label=city, std_city=city, first_week=g.period_start.min().date(), last_week=g.period_start.max().date(), arabic=None, overlap_ratio_W3_to_W2=None))
    cm = pd.DataFrame(crow)
    cm["note"] = np.where(cm.std_city == "Other cities", "residual group: W1/W2 'OTHER' = every city outside the 10 listed; W3 'Others' = every city outside the ~62 listed (NOT comparable)", "")
    cm.to_csv(PROC / "city_map.csv", index=False, encoding="utf-8-sig")
    # check: W1 weekly aggregated to months vs hist monthly by sector
    Hh = S[(S.table_id == "portal_pos_hist_sector") & (S.measure == "value_sar_mn")].pivot_table(index="period_start", columns="dimension_value", values="value")
    Wk = W[(W.scheme == "W1") & (W.measure == "value_sar_mn") & (W.dimension_type != "city")]
    Wk = Wk.drop_duplicates(["dimension_value", "period_start"])
    acc = collections.defaultdict(float); days = collections.defaultdict(int)
    for r in Wk.itertuples():
        for k in range(7):
            d0 = r.period_start + pd.Timedelta(days=k); acc[(r.dimension_value, d0.year, d0.month)] += r.value / 7.0
    cnt = collections.Counter()
    for ps in Wk.period_start.unique():
        for k in range(7):
            d0 = pd.Timestamp(ps) + pd.Timedelta(days=k); cnt[(d0.year, d0.month)] += 1
    out = {}
    for (lab, y, mth), v in acc.items():
        if cnt[(y, mth)] // max(1, Wk.dimension_value.nunique()) == calendar.monthrange(y, mth)[1] or True:
            pass
    for (lab, y, mth) in list(acc):
        if lab == "Others": acc[("Others + Gas Stations", y, mth)] = acc[("Others", y, mth)] + acc.get(("Gas Stations", y, mth), 0.0)
    Hh["Others + Gas Stations"] = Hh["Others"]   # 2016-2023 portal grid has no separate Gas Stations column: its 'Others' includes fuel stations
    ratios = collections.defaultdict(list)
    full = {k for k, n in cnt.items() if n == calendar.monthrange(*k)[1] * 1}
    for (lab, y, mth), v in acc.items():
        if (y, mth) in full and pd.Timestamp(y, mth, 1) in Hh.index and lab in Hh.columns:
            ratios[lab].append(v / Hh.loc[pd.Timestamp(y, mth, 1), lab])
    for lab, rs in ratios.items():
        add_check("weekly_W1_vs_hist_monthly_by_sector", lab, "mean ratio (day-weighted weekly sum / portal monthly), full months 2020-2023", float(np.mean(rs)), f"n_months={len(rs)}; sd={np.std(rs):.3f}")
    return m, cm

if __name__ == "__main__":
    raw, final, fs = build_weekly()
    rows = weekly_series_rows(final)
    rows += portal_rows()
    b, wb = bulletin_rows(); rows += b
    rows += gastat_rows()
    S = pd.DataFrame(rows)
    S["period_start"] = pd.to_datetime(S.period_start); S["period_end"] = pd.to_datetime(S.period_end)
    bul = S.series_id.str.startswith("sama_bull_") | S.series_id.str.startswith("gastat_hajj")
    S.loc[bul, "series_id"] = S.loc[bul, "series_id"] + "__" + S.loc[bul, "freq"].str.lower()   # one series_id = one frequency
    # AUDIT-B: removed the write-only debug dumps S.to_pickle(interim/series_stage1.pkl) and raw.to_pickle(interim/weekly_all_vintages.pkl)
    # (CWE-502 pickle pattern; nothing reads them; S is not parquet-safe before period_label_raw is cast to str below;
    #  all weekly vintages are already in interim/weekly_parsed.parquet)
    run_checks(S, raw)
    make_maps(S, raw)
    cols = ["series_id", "source", "freq", "period_start", "period_end", "dimension_type", "dimension_value", "dimension_value_ar", "measure", "value", "unit", "source_url", "source_file", "retrieved_at",
            "city", "sector", "sector_parent", "role", "table_id", "scheme", "period_label_raw"]
    S["period_label_raw"] = S.period_label_raw.astype(str)
    S = S[cols].sort_values(["series_id", "freq", "period_start", "measure"]).reset_index(drop=True)
    S.to_parquet(PROC / "series.parquet", index=False)
    cat = make_catalog(S); cat.to_csv(PROC / "catalog.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(CHECKS, columns=["check", "scope", "metric", "value", "note"]).to_csv(PROC / "checks.csv", index=False, encoding="utf-8-sig")
    print(len(S), "rows;", S.series_id.nunique(), "series")
    print(pd.DataFrame(CHECKS, columns=["check", "scope", "metric", "value", "note"]).to_string())
