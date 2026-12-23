import sys, re
import numpy as np, pandas as pd
sys.stdout.reconfigure(encoding="utf-8")
R = "./"
S = pd.read_parquet(R + "data/processed/macro/series_v2.parquet")
S["period_start"] = pd.to_datetime(S["period_start"])

def get(sid):
    d = S[S.series_id == sid]
    return d.set_index("period_start")["value"].sort_index()

def day_weight(w):
    """allocate each Sun-Sat week to calendar months by days"""
    out = {}
    for ws, v in w.items():
        for k in range(7):
            d = ws + pd.Timedelta(days=k)
            m = pd.Timestamp(d.year, d.month, 1)
            out[m] = out.get(m, 0.0) + v / 7.0
    s = pd.Series(out).sort_index()
    first, last = w.index.min(), w.index.max() + pd.Timedelta(days=6)
    full = [m for m in s.index if m >= first and (m + pd.offsets.MonthEnd(0)) <= last]
    return s.loc[full]

# (a) hist total vs 30c
for meas, b in [("val", "sama_bull_30c__total_points_of_sale_transactions_sales__value_sar_mn__m"),
                ("cnt", "sama_bull_30c__total_points_of_sale_transactions_number_of_transactions__count_k__m")]:
    h = get(f"sama_pos_m__hist_sector__total__{meas}") if (S.series_id == f"sama_pos_m__hist_sector__total__{meas}").any() else None
    if h is None:
        cands = sorted(S[S.series_id.str.startswith("sama_pos_m__hist_sector__") & S.series_id.str.endswith("__" + meas)].series_id.unique())
        print("hist sector ids:", cands); continue
    bb = get(b)
    j = pd.concat([h, bb], axis=1, keys=["h", "b"]).dropna()
    pct = (j.h / j.b - 1) * 100
    print(f"(a) hist total vs 30c {meas}: n={len(j)} max|%|={pct.abs().max():.5f}")

# (c) canonical weekly total vs 30c monthly, day-weighted
wt = S[(S.series_id.str.match(r"sama_pos_w__W[123]__total__val$")) & (S.is_canonical)]
wt = wt.groupby("period_start")["value"].sum().sort_index()
print("weekly canonical total weeks:", len(wt), wt.index.min().date(), wt.index.max().date(), "contiguous:", (wt.index.to_series().diff().dropna() == pd.Timedelta(days=7)).all())
m = day_weight(wt)
bb = get("sama_bull_30c__total_points_of_sale_transactions_sales__value_sar_mn__m")
j = pd.concat([m, bb], axis=1, keys=["w", "b"]).dropna()
pct = (j.w / j.b - 1) * 100
print(f"(c) weekly(day-weighted) vs 30c value: n_months={len(j)} mean={pct.mean():.3f}% mean|.|={pct.abs().mean():.3f}% max|.|={pct.abs().max():.3f}% at {pct.abs().idxmax().date()}")

# (b) W1 sectors vs hist sectors (value), day-weighted
hist_ids = sorted(S[S.series_id.str.startswith("sama_pos_m__hist_sector__") & S.series_id.str.endswith("__val")].series_id.unique())
w1_ids = sorted(S[S.series_id.str.startswith("sama_pos_w__W1__") & S.series_id.str.endswith("__val") & ~S.series_id.str.contains("__city_")].series_id.unique())
key = lambda s: re.sub(r"^sama_pos_(m__hist_sector|w__W1)__|__val$", "", s)
hk = {key(s): s for s in hist_ids}; wk = {key(s): s for s in w1_ids}
print("hist keys:", sorted(hk)); print("W1 keys not in hist:", sorted(set(wk) - set(hk)), "| hist not in W1:", sorted(set(hk) - set(wk)))
rows = []
for k_ in sorted(set(hk) & set(wk)):
    mw = day_weight(get(wk[k_]))
    j = pd.concat([mw, get(hk[k_])], axis=1, keys=["w", "h"]).dropna()
    r = j.w / j.h
    rows.append((k_, len(j), r.mean(), r.std()))
if "others" in hk and "gas_stations" in wk:
    mw = day_weight(get(wk["others"]) + get(wk["gas_stations"]))
    j = pd.concat([mw, get(hk["others"])], axis=1, keys=["w", "h"]).dropna(); r = j.w / j.h
    rows.append(("others+gas_stations", len(j), r.mean(), r.std()))
for r_ in rows: print(f"(b) {r_[0]:40s} n={r_[1]} mean_ratio={r_[2]:.4f} sd={r_[3]:.4f}")
