"""AUDIT-B: re-parse every weekly PDF with tidy_weekly.parse_pdf, but with a NUM regex that also accepts
unicode minus/hyphen signs (U+2010..U+2015, U+2212) and normalises them to '-'. Writes scratch parquet only."""
import sys, re, pathlib, datetime as dt
R = pathlib.Path(r".")
sys.path.insert(0, str(R / "scripts"))
import pandas as pd
import tidy_weekly as tw

MINUS = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
tw.NUM = re.compile(r"^[-" + MINUS + r"]?[\d,]+(\.\d+)?$")
_orig_float = float
# parse_pdf does float(t.replace(",", "")) on the tail tokens -> patch via a wrapper on the module's builtins
import builtins
class _F(float):
    pass
def ffloat(x=0.0):
    if isinstance(x, str):
        x = x.translate({ord(c): "-" for c in MINUS})
    return _orig_float(x)
tw.float = ffloat   # module-level name lookup hits this before builtins

idx = pd.read_csv(R / "data/raw/sama/weekly_pos_index.csv")
idx["file"] = idx.file_ref.str.split("/").str[-1]
idx["pub"] = pd.to_datetime(idx.publish_date.str.replace("\\u002f", "/", regex=False), format="%d/%m/%Y")
pub_of = {f: p.date() for f, p in zip(idx.file, idx.pub)}
rows = []
for f in sorted((R / "data/raw/sama/weekly_pos_pdf").glob("*.pdf")):
    r = tw.parse_pdf(f, pub_of.get(f.name))
    for x in r: x["file"] = f.name
    rows += r
df = pd.DataFrame(rows)
out = pathlib.Path(sys.argv[1]); df.to_parquet(out)
print("rows", len(df), "files", df.file.nunique())
