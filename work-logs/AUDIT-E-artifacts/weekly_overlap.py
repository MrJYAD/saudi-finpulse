import sys
sys.stdout.reconfigure(encoding="utf-8")
import pandas as pd, numpy as np
P = r".\data\processed"
s = pd.read_parquet(P + r"\macro\series_v2.parquet")
print([c for c in s.columns])
w = s[s.series_id.isin(["sama_pos_w__W1__total__val", "sama_pos_w__W2__total__val", "sama_pos_w__W3__total__val"])]
p = w.pivot_table(index="period_start", columns="series_id", values="value")
p.columns = [c.split("__")[1] for c in p.columns]
ov = p.dropna(thresh=2)
print(ov.round(1).to_string())
c = w[w.is_canonical].groupby("period_start").series_id.first().str.split("__").str[1]
print(c.value_counts().to_dict(), "first", c.index.min(), "last", c.index.max())
mr = w[w.is_canonical & w.may_be_revised.fillna(False).astype(bool)][["period_start", "series_id", "value"]]
print("may_be_revised canonical:", mr.to_string(index=False))
# sector weekly W2 vs W3 on overlap, e.g. food and restaurants
for sl in ("restaurants_caf_s", "food_beverages", "beverage_food", "hotels"):
    q = s[s.series_id.str.match(rf"sama_pos_w__W[123]__{sl}__val")].pivot_table(index="period_start", columns="series_id", values="value")
    print(sl, q.dropna(thresh=2).round(1).head(8).to_string() if len(q.columns) > 1 else list(q.columns))
