"""Print a compact coverage summary of data/processed/macro/series.parquet (for work log)."""
import sys, pathlib
import pandas as pd
sys.stdout.reconfigure(encoding="utf-8")
P = pathlib.Path(__file__).resolve().parent.parent / "data" / "processed" / "macro"
S = pd.read_parquet(P / "series.parquet"); C = pd.read_csv(P / "catalog.csv")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 200)
print("rows", len(S), "series", S.series_id.nunique(), "cols", list(S.columns))
print(C.groupby(["table_id", "freq", "scheme"], dropna=False).agg(series=("series_id", "size"), first=("first_period", "min"), last=("last_period", "max"), max_n=("n_obs", "max"), gaps=("gaps", "sum")).to_string())
pc = S[S.table_id == "portal_pos_city_sector"]
print("portal city x sector: cities", pc.city.nunique(), "months", pc.period_start.nunique(), pc.period_start.min().date(), pc.period_start.max().date())
cs = pc[pc.role == "city_total"].groupby("city").period_start.agg(["min", "max", "nunique"])
print(cs[(cs["min"] != pc.period_start.min()) | (cs["nunique"] < pc.period_start.nunique())])
w = S[S.table_id == "weekly_pos"]
print("weekly weeks", w.period_start.nunique(), w.period_start.min().date(), w.period_end.max().date())
