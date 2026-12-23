"""AUDIT-B: build data/processed/macro/series_v2.parquet = series.parquet + audited corrections (NO value changes).
Inputs : series.parquet (read-only), scratch re-parse of all 324 weekly PDFs made with the Unicode-minus fix
         (row-for-row identical to the patched scripts/tidy_weekly.py), weekly_pos_index.csv.
Outputs: series_v2.parquet, series_v2_changelog.csv (every changed cell). No pickle files are read.
Changes:
  C1 provenance: weekly W1 rows of week 2024-10-20 whose latest vintage is the 16th_Nov_2024 report (lines silently
     dropped by the old parser) -> source_file/source_url/retrieved_at point to that report. Values asserted identical.
  C2 sector_parent 'Recreation and Culture' -> 'Recreation & Culture' (portal city x sector children), matching the parent.
  C3 weekly W3 city label "Al-Majma'a" -> "Al-Majmaa" (dimension_value, city) to match the portal; series_id unchanged.
  N1 is_canonical  : weekly rows -> True iff the row comes from the latest report scheme that covers that week; others True.
  N2 n_vintages    : weekly rows -> number of weekly reports that printed this (scheme, week); NA elsewhere.
  N3 may_be_revised: weekly rows -> week will re-appear in future weekly reports (after first week of latest report).
  N4 value_flag    : 'rounded_to_zero' for portal city x sector cells published as 0 (integers in thousands).
"""
import sys, re, pathlib
import numpy as np, pandas as pd
R = pathlib.Path(r".")
sys.path.insert(0, str(R / "scripts"))
from tidy_macro import SECTOR_STD, std_city, OLD_CITIES, slug   # project dictionaries (no side effects beyond mkdir)
P = R / "data/processed/macro"
# usage: build_series_v2.py <dir holding weekly_reparsed_unicode_minus.parquet> [output dir, default data/processed/macro]
#   the re-parse file is kept in work-logs/AUDIT-B-backup/ (scratch copies may be cleaned)
SCR = pathlib.Path(sys.argv[1])
OUT = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else P
S0 = pd.read_parquet(P / "series.parquet")
S = S0.copy()
log = []

def change(mask, col, new, why):
    old = S.loc[mask, col]
    newv = pd.Series(new, index=old.index)
    diff = old.astype(object).ne(newv.astype(object))
    for i in old.index[diff]:
        log.append(dict(change_id=why, series_id=S.at[i, "series_id"], period_start=S.at[i, "period_start"].date(), column=col, old=old[i], new=newv[i]))
    S.loc[old.index[diff], col] = newv[diff]
    return int(diff.sum())

# ---------------------------------------------------------------- re-parsed weekly rows (with fix) + scheme per file
NP = pd.read_parquet(SCR / "weekly_reparsed_unicode_minus.parquet")
NP["label"] = NP.label.str.replace(r"\s+", " ", regex=True).str.strip()
NP["week_start"] = pd.to_datetime(NP.week_start); NP["week_end"] = pd.to_datetime(NP.week_end)
labs = NP.groupby("file").label.apply(set)
sch = labs.apply(lambda s: "W3" if "Airlines" in s else ("W2" if "Clothing & Footwear" in s else ("W1" if "Clothing and Footwear" in s else None)))
assert sch.notna().all(), "every file must be classifiable after the fix"
NP["scheme"] = NP.file.map(sch)
per_file = NP.groupby("file").agg(scheme=("scheme", "first"), n=("label", "size"))
assert ((per_file.scheme.isin(["W1", "W2"]) & (per_file.n == 116)) | ((per_file.scheme == "W3") & (per_file.n == 368))).all(), "every report must parse completely"

# ---------------------------------------------------------------- C1 provenance for week 2024-10-20
F16 = "Weekly_Points_of_Sale_Transactions_Report_16th_Nov_2024.pdf"
idx = pd.read_csv(R / "data/raw/sama/weekly_pos_index.csv"); idx["file"] = idx.file_ref.str.split("/").str[-1]
url16 = "https://www.sama.gov.sa" + idx.set_index("file").file_ref[F16]
ret16 = S[(S.table_id == "weekly_pos") & (S.source_file == "weekly_pos_pdf/" + F16)].retrieved_at.iloc[0]
wk = pd.Timestamp("2024-10-20")
r16 = NP[(NP.file == F16) & (NP.week_start == wk)]
assert len(r16) == 29
# the 16th_Nov report is the latest W1 report containing 2024-10-20?
w1files = NP[(NP.scheme == "W1") & (NP.week_start == wk)].groupby("file").week_end.max()
last_end = NP[NP.scheme == "W1"].groupby("file").week_end.max()
assert last_end[w1files.index].idxmax() == F16
m_c1 = pd.Series(False, index=S.index)
for r in r16.itertuples():
    ent = ("city_" + slug(std_city(r.label))) if (r.label in OLD_CITIES) else slug(SECTOR_STD[r.label][0])
    for suf, v in (("__val", r.value_k / 1000.0), ("__cnt", r.number_k)):
        m = (S.series_id == f"sama_pos_w__W1__{ent}{suf}") & (S.period_start == wk)
        assert m.sum() == 1, (ent, suf)
        assert abs(S.loc[m, "value"].iloc[0] - v) < 1e-9, ("value would change", ent, suf)
        m_c1 |= m
n1 = change(m_c1, "source_file", "weekly_pos_pdf/" + F16, "C1")
change(m_c1, "source_url", url16, "C1"); change(m_c1, "retrieved_at", ret16, "C1")
print("C1 rows re-pointed to", F16, ":", n1)

# ---------------------------------------------------------------- C2 sector_parent naming
n2 = change((S.table_id == "portal_pos_city_sector") & (S.sector_parent == "Recreation and Culture"), "sector_parent", "Recreation & Culture", "C2")
print("C2 sector_parent normalised:", n2)

# ---------------------------------------------------------------- C3 city spelling: weekly W3 "Al-Majma'a" == portal "Al-Majmaa" (same Arabic name, monthly ratio 1.0000)
m_c3 = (S.table_id == "weekly_pos") & (S.dimension_value == "Al-Majma'a")
n3 = change(m_c3, "dimension_value", "Al-Majmaa", "C3"); change(m_c3, "city", "Al-Majmaa", "C3")
print("C3 weekly city spelling normalised:", n3)

# ---------------------------------------------------------------- N1 is_canonical
W = (S.table_id == "weekly_pos").values
rank = S.loc[W, "scheme"].map({"W1": 0, "W2": 1, "W3": 2})
latest = rank.groupby(S.loc[W, "period_start"]).transform("max")
S["is_canonical"] = True
S.loc[W, "is_canonical"] = (rank == latest).values
# ---------------------------------------------------------------- N2 n_vintages = reports of the same scheme covering the week
cov = NP.groupby(["scheme", "week_start"]).file.nunique()
S["n_vintages"] = pd.array([pd.NA] * len(S), dtype="Int64")
S.loc[W, "n_vintages"] = [int(cov[(s, p)]) for s, p in zip(S.loc[W, "scheme"], S.loc[W, "period_start"])]
# ---------------------------------------------------------------- N3 may_be_revised
latest_report = NP.groupby("file").week_end.max().idxmax()
first_week_latest = NP[NP.file == latest_report].week_start.min()
S["may_be_revised"] = pd.array([pd.NA] * len(S), dtype="boolean")
S.loc[W, "may_be_revised"] = (S.loc[W, "period_start"] > first_week_latest).values
# ---------------------------------------------------------------- N4 value_flag
S["value_flag"] = pd.Series([None] * len(S), dtype="object")
mz = (S.table_id == "portal_pos_city_sector") & (S.value == 0)
S.loc[mz, "value_flag"] = "rounded_to_zero"

# ---------------------------------------------------------------- integrity
assert len(S) == len(S0)
assert (S.series_id.values == S0.series_id.values).all() and (S.period_start.values == S0.period_start.values).all()
assert np.array_equal(S.value.values, S0.value.values), "values must be unchanged"
assert not S.duplicated(["series_id", "period_start"]).any()
c = S[W & S.is_canonical.values]
assert c.groupby("period_start").scheme.nunique().max() == 1 and c.period_start.nunique() == S[W].period_start.nunique()
OUT.mkdir(parents=True, exist_ok=True)
S.to_parquet(OUT / "series_v2.parquet", index=False)
L = pd.DataFrame(log); L.to_csv(OUT / "series_v2_changelog.csv", index=False, encoding="utf-8-sig")
print("rows", len(S), "| changed cells", len(L), L.groupby(["change_id", "column"]).size().to_dict())
nc = S[~S.is_canonical]
print("is_canonical False rows:", len(nc), nc.groupby("scheme").period_start.agg(lambda x: sorted({d.date().isoformat() for d in x})).to_dict(), "series:", nc.series_id.nunique())
print("n_vintages dist:", S.n_vintages.value_counts(dropna=True).sort_index().to_dict(), "| may_be_revised weeks:", sorted({d.date().isoformat() for d in S.loc[S.may_be_revised.fillna(False).values, "period_start"]}))
print("value_flag rounded_to_zero:", int(mz.sum()), "| latest report:", latest_report)
