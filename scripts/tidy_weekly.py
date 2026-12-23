"""Parse SAMA 'Weekly Points of Sale Transactions' PDFs into long records (one per report x table x label x week x measure)."""
import re, datetime as dt, glob, pathlib, sys
import pdfplumber

AR = re.compile(r"[\u0600-\u06FF\uFB50-\uFDFF\uFE70-\uFEFF\u0750-\u077F]+")
# AUDIT-B fix (2026-12-23): some reports print negative weekly changes with a Unicode hyphen/minus (e.g. U+2010 in
# 16th_Nov_2024), which made NUM fail and silently dropped every line with a negative change. Accept them and
# normalise to ASCII '-' before float().
MINUS = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
NUM = re.compile(r"^[-" + MINUS + r"]?[\d,]+(\.\d+)?$")
_MINUS_TT = {ord(c): "-" for c in MINUS}

def _num(t):
    return float(t.replace(",", "").translate(_MINUS_TT))
DR = re.compile(r"(\d{1,2}) ([A-Za-z]{3}),? ?(\d{2}) *[-\u2010\u2011\u2012\u2013\u2014] *(\d{1,2}) ([A-Za-z]{3}),? ?(\d{2})")
DASH = "[-\u2010\u2011\u2012\u2013\u2014]"
DR_NY = re.compile(r"(?<![\d,])(\d{1,2})(?: ([A-Za-z]{3}))? *" + DASH + r" *(\d{1,2}) ([A-Za-z]{3})(?![,\d])")   # 2020 reports: no year printed, e.g. '28 Jun - 4 Jul', '21 - 27 Jun'
DR_NY_ORDER = ("d1", "m1", "d2", "m2")
MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

def ar_fix(s):
    toks = s.split()
    words = [t[::-1] for t in reversed(toks)]
    out = []
    for w in words:
        if len(w) == 1 and out: out[-1] += w
        else: out.append(w)
    return " ".join(out)

def _date(d, m, y):
    return dt.date(2000 + int(y), MON[m.lower()], int(d))

def section_of(line_en):
    l = line_en.strip().lower()
    if re.search(r"by (cities)", l) or l in ("cities", "city"): return "city"
    if re.search(r"by (sectors|activities)", l) or l in ("sectors", "sector", "activity", "activities"): return "sector"
    m = re.match(r"^(sector|sectors|city|cities|activity)\b", l)
    if m and len(l.split()) <= 2: return "city" if m.group(1).startswith("cit") else "sector"
    return None

def _infer_year_ranges(ms, pub):
    """2020 reports print 'dd Mon - dd Mon' without a year: pick the year so that the last week ends on/just before the publication date."""
    out = []
    for (d1, m1, d2, m2) in ms:
        m1 = m1 or m2
        e = None
        for y in (pub.year, pub.year - 1):
            try: cand = dt.date(y, MON[m2.lower()], int(d2))
            except ValueError: continue
            if cand <= pub + dt.timedelta(days=3): e = cand; break
        if e is None: return None
        s_y = e.year if MON[m1.lower()] <= MON[m2.lower()] else e.year - 1
        out.append((dt.date(s_y, MON[m1.lower()], int(d1)), e))
    return out

def parse_pdf(path, pub=None):
    recs = []
    with pdfplumber.open(path) as pdf:
        for pno, page in enumerate(pdf.pages):
            text = page.extract_text() or ""
            lines = text.split("\n")
            weeks = None; section = None; scheme_title = ""
            lines = [re.sub(r"\(cid:\d+\)", "", l) for l in lines]   # unmapped-glyph artefacts in some 2024 files
            for i, line in enumerate(lines):
                ar_parts = AR.findall(line)
                en = re.sub(r"\s+", " ", AR.sub(" ", line)).strip()
                dr = DR.findall(line)
                if len(dr) >= 2:
                    weeks = [(_date(a, b, c), _date(d, e, f)) for a, b, c, d, e, f in dr]; continue
                if pub is not None:
                    dn = DR_NY.findall(line)
                    if len(dn) >= 2:
                        w = _infer_year_ranges(dn, pub)
                        if w: weeks = w; continue
                sec = section_of(en)
                if sec and not any(NUM.match(t.replace(",", "")) or NUM.match(t) for t in en.split()):
                    section = sec; scheme_title = en
                    continue
                toks = en.split()
                if not weeks: continue
                W = len(weeks); need = 2 * W + 2
                k = 0
                while k < len(toks) and NUM.match(toks[-1 - k]): k += 1
                if k < need: continue
                tail = toks[len(toks) - need:]
                label = " ".join(toks[: len(toks) - k]).strip()
                label_ar = ""
                if not re.search(r"[A-Za-z]{2}", label):
                    # english label on the following line(s)
                    label = ""
                    for j in (i + 1, i + 2):
                        if j < len(lines):
                            nxt = re.sub(r"\s+", " ", AR.sub(" ", lines[j])).strip()
                            if nxt and re.search(r"[A-Za-z]{2}", nxt) and not NUM.match(nxt.split()[-1]) and section_of(nxt) is None and not DR.search(lines[j]) and "Transactions" not in nxt and "Table" not in nxt:
                                label = nxt; label_ar = " ".join(AR.findall(lines[j])) or ""
                                if not label_ar and i - 1 >= 0: label_ar = " ".join(AR.findall(lines[i - 1]))
                                break
                    if not label: continue
                else:
                    label_ar = " ".join(ar_parts)
                vals = [_num(t) for t in tail]
                for wi, (ws, we) in enumerate(weeks):
                    recs.append(dict(page=pno + 1, line=i, section=section or "sector", scheme_title=scheme_title, label=label.strip(), label_ar=ar_fix(label_ar) if label_ar else "",
                                     week_start=ws, week_end=we, number_k=vals[2 * wi], value_k=vals[2 * wi + 1], wk_change_number_pct=vals[2 * W], wk_change_value_pct=vals[2 * W + 1]))
    return recs

if __name__ == "__main__":
    d = pathlib.Path(sys.argv[1])
    for f in sorted(d.glob("*.pdf"))[:int(sys.argv[2]) if len(sys.argv) > 2 else 3]:
        r = parse_pdf(f)
        print(f.name, len(r), r[0] if r else None)


PARSER_VERSION = 2   # AUDIT-B: bump whenever parse_pdf changes; cached rows from another version are re-parsed

def parse_all(pdf_dir, cache=None, pub_of=None):
    """Parse every PDF in pdf_dir (cached as parquet keyed on file name+size+parser version)."""
    import pandas as pd
    pdf_dir = pathlib.Path(pdf_dir)
    old = pd.read_parquet(cache) if cache and pathlib.Path(cache).exists() else None
    if old is not None and ("parser_version" not in old.columns or (old.parser_version != PARSER_VERSION).any()):
        print("weekly parse cache was built by another parser version -> re-parsing all PDFs"); old = None
    done = {}
    if old is not None:
        for (f, sz), _ in old.groupby(["file", "file_size"]): done[(f, sz)] = True
    rows = [] if old is None else [old]
    new = []
    for f in sorted(pdf_dir.glob("*.pdf")):
        key = (f.name, f.stat().st_size)
        if key in done: continue
        pub = (pub_of or {}).get(f.name)
        try: r = parse_pdf(f, pub)
        except Exception as e:
            print("PARSE FAIL", f.name, repr(e)[:100]); continue
        if not r: print("EMPTY", f.name); continue
        for x in r: x["file"] = f.name; x["file_size"] = f.stat().st_size; x["file_mtime"] = dt.datetime.fromtimestamp(f.stat().st_mtime, dt.timezone.utc).isoformat(); x["parser_version"] = PARSER_VERSION
        new += r
    if new: rows.append(pd.DataFrame(new))
    df = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    if cache and new: df.to_parquet(cache)
    return df
