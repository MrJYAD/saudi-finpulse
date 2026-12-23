import sys
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np, pandas as pd
from scipy import stats
P = r".\data\processed"
s = pd.read_parquet(P + r"\macro\series_v2.parquet", columns=["series_id", "period_start", "value", "unit", "is_canonical", "may_be_revised"])
def g(i):
    x = s[s.series_id == i].set_index("period_start").value.sort_index(); x.index = pd.DatetimeIndex(x.index); return x.asfreq("MS")
ids = dict(pos="sama_bull_30c__total_points_of_sale_transactions_sales__value_sar_mn__m",
           atm="sama_bull_30a__cash_withdrawals_total__value_sar_mn__m",
           ecom="sama_bull_30c__e_commerce_transactions_using_mada_cards_sales__value_sar_mn__m",
           posn="sama_bull_30c__total_points_of_sale_transactions_number_of_transactions__count_k__m",
           atmn1="sama_bull_30a__no_of_transactions_banks_cash_withdrawals__count_k__m",
           atmn2="sama_bull_30a__no_of_transactions_mada_cash_withdrawals__count_k__m",
           atmn_tot="sama_bull_30a__no_of_transactions_total__count_k__m")
X = {k: g(v) for k, v in ids.items()}
for k, v in ids.items():
    u = s[s.series_id == v].unit.unique(); print(f"{k:<9} {X[k].index.min():%Y-%m}..{X[k].index.max():%Y-%m} n={X[k].notna().sum()} unit={list(u)} last={X[k].dropna().iloc[-1]:.1f}")
r = lambda x: x.rolling(12, min_periods=12).sum()
share = {"value_pos": r(X["pos"]) / (r(X["pos"]) + r(X["atm"])),
         "value_pos_ecom": (r(X["pos"]) + r(X["ecom"])) / (r(X["pos"]) + r(X["ecom"]) + r(X["atm"])),
         "count_pos": r(X["posn"]) / (r(X["posn"]) + r(X["atmn1"] + X["atmn2"]))}
cs = pd.read_parquet(P + r"\forecast\cashless_scenarios.parquet")
for b, sh in share.items():
    sh = sh.dropna(); fit = sh[sh.index >= "2022-01-01"]
    lg = np.log(fit / (1 - fit)); t = np.arange(len(fit)) / 12
    A = np.column_stack([np.ones(len(t)), t]); beta = np.linalg.lstsq(A, lg.values, rcond=None)[0]; u = lg.values - A @ beta
    n = len(u); xu = A * u[:, None]; S = xu.T @ xu
    for j in range(1, 13):
        G_ = xu[j:].T @ xu[:-j]; S += (1 - j / 13) * (G_ + G_.T)
    XtXi = np.linalg.inv(A.T @ A); V = XtXi @ S @ XtXi * n / (n - 2); se = np.sqrt(V[1, 1]); tq = stats.t.ppf(0.975, n - 2)
    last = fit.index.max(); yrs = (pd.Timestamp("2030-12-01").to_period("M") - last.to_period("M")).n / 12
    l0 = lg.iloc[-1]; inv = lambda z: 1 / (1 + np.exp(-z))
    mine = {sc: inv(l0 + m * beta[1] * yrs) for sc, m in (("slowdown", .5), ("trend", 1), ("acceleration", 1.5))}
    band = (inv(l0 + (beta[1] - tq * se) * yrs), inv(l0 + (beta[1] + tq * se) * yrs))
    f = cs[(cs.basis == b) & (cs.period_start == "2030-12-01")].set_index("scenario")
    print(f"{b:<15} now({last:%Y-%m})={fit.iloc[-1]:.4f} slope/yr={beta[1]:.4f} se={se:.4f} | 2030-12 mine: " +
          " ".join(f"{k}={v:.4f}" for k, v in mine.items()) + f" band=({band[0]:.4f},{band[1]:.4f})")
    print(" " * 16 + "file: " + " ".join(f"{k}={f.loc[k, 'share']:.4f}" for k in mine) + f" band=({f.loc['trend', 'share_lo']:.4f},{f.loc['trend', 'share_hi']:.4f})"
          + f" slope={f.loc['trend','logit_slope_per_year']:.4f} se={f.loc['trend','logit_slope_se']:.4f}")
# total ATM count vs banks + mada split (does the count basis use all withdrawal transactions?)
print("atm count total vs banks+mada, last 3:", (X["atmn_tot"] - X["atmn1"] - X["atmn2"]).dropna().tail(3).round(1).to_dict())
# history of value share, to judge plausibility of the 2022+ slope
v = share["value_pos"].dropna()
print("value_pos share Dec each year:", {d.year: round(x, 3) for d, x in v[v.index.month == 12].items() if d.year >= 2016})
print("value_pos_ecom Dec:", {d.year: round(x, 3) for d, x in share["value_pos_ecom"].dropna()[lambda z: z.index.month == 12].items()})
print("count_pos Dec:", {d.year: round(x, 3) for d, x in share["count_pos"].dropna()[lambda z: z.index.month == 12].items()})
