"""AUDIT-E: independent rebuild of the national monthly holdout (SARIMAX A3 and A0, COVID mask) without the
project's common/engine/models modules. Features are built from cal_daily with my own code."""
import sys, warnings
sys.stdout.reconfigure(encoding="utf-8")
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from statsmodels.tsa.statespace.sarimax import SARIMAX
P = r".\data\processed"
s = pd.read_parquet(P + r"\macro\series_v2.parquet", columns=["series_id", "period_start", "value"])
bul = s[s.series_id == "sama_bull_30c__total_points_of_sale_transactions_sales__value_sar_mn__m"].set_index("period_start").value.sort_index()
tot = s[s.series_id == "sama_pos_m__city_x_sector__total__total__val"].set_index("period_start").value.sort_index()
bul.index = pd.DatetimeIndex(bul.index); tot.index = pd.DatetimeIndex(tot.index)
ov = bul.index.intersection(tot.index)
print("bulletin vs portal Total overlap months:", len(ov), "max abs diff:", float((bul[ov] - tot[ov]).abs().max()))
y = pd.concat([bul, tot[tot.index > bul.index.max()]]).loc["2016-01-01":]
y = y.asfreq("MS"); assert y.notna().all()
print("y:", y.index.min().date(), y.index.max().date(), len(y))

c = pd.read_parquet(P + r"\calendar\cal_daily.parquet"); c["date"] = pd.to_datetime(c.date); c = c.sort_values("date").reset_index(drop=True)
ef, ea = c.is_eid_fitr_holiday.astype(bool), c.is_eid_adha_holiday.astype(bool)
ram, l10 = c.is_ramadan.astype(bool), c.last_10_nights_ramadan.astype(bool)
cat = pd.DataFrame({"date": c.date})
cat["eid_fitr"] = ef; cat["eid_adha"] = ea
cat["last10"] = l10 & ~ef
cat["ram_main"] = ram & ~l10 & ~ef
# 1 Shawwal = day after each Ramadan block ends; 1 DhH = start of each first-10 block
blk_end = c.date[ram & ~ram.shift(-1, fill_value=False)]
dh = c.is_dhul_hijjah_first10.astype(bool)
blk_start = c.date[dh & ~dh.shift(1, fill_value=False)]
pe = np.zeros(len(c), bool); pa = np.zeros(len(c), bool)
for e in blk_end:
    s1 = e + pd.Timedelta(days=1); pe |= ((c.date >= s1 + pd.Timedelta(days=4)) & (c.date <= s1 + pd.Timedelta(days=13))).values
for s1 in blk_start:
    pa |= ((c.date >= s1) & (c.date <= s1 + pd.Timedelta(days=7))).values
cat["post_eid"] = pe & ~ef.values
cat["pre_adha"] = pa & ~ea.values
pay = np.where(c.payday_rule.eq("hijri_25th_approx"), c.is_gov_payday_hijri_approx, c.is_gov_payday).astype(bool)
cat["pay"] = pay
cat["pay_shift"] = c.payday_weekend_shift.astype(bool) & c.payday_rule.eq("gregorian_27th")
cat["wkend"] = c.is_weekend_ksa.astype(bool)
cat["bts"] = c.is_back_to_school_week.astype(bool)
cat["fd"] = c.is_founding_day.astype(bool)
cat["m"] = c.date.dt.to_period("M").dt.to_timestamp()
cat["post_pay"] = cat.groupby("m").pay.cumsum() > 0
g = cat.groupby("m")
F = pd.DataFrame({
    "weekend_share": g.wkend.mean(), "days_in_month": g.size().astype(float), "founding_in_month": g.fd.max().astype(float),
    "ram_main_share": g.ram_main.mean(), "last10_share": g.last10.mean(), "eid_fitr_share": g.eid_fitr.mean(),
    "post_eid_share": g.post_eid.mean(), "pre_adha_share": g.pre_adha.mean(), "eid_adha_share": g.eid_adha.mean(),
    "n_paydays": g.pay.sum().astype(float), "post_payday_share": g.post_pay.mean(), "payday_shift": g.pay_shift.max().astype(float),
    "school_share": g.bts.mean()})
A3 = list(F.columns)
# compare with the project's feature builder (only as a cross-check, after building my own)
sys.path.insert(0, r".\scripts\forecast")
import common as C
Fp = C.cal_monthly_features()
d = (F[A3] - Fp.reindex(F.index)[A3]).abs().max()
print("max |my features - project features| per column:\n", d[d > 0].to_string() if (d > 0).any() else "  all identical")

ly = np.log(y)
COVID = pd.date_range("2020-03-01", "2020-06-01", freq="MS")
def endog(x):
    x = x.copy(); x[x.index.isin(COVID)] = np.nan; x.index = pd.DatetimeIndex(x.index, freq="MS"); return x
hold_start, last = pd.Timestamp("2025-12-01"), y.index.max()
fit_end = hold_start - pd.DateOffset(months=2)
origins = [fit_end + pd.DateOffset(months=3 * i) for i in range(4)]
tr = y.loc[:fit_end]
dd = (tr - tr.shift(12)).dropna()
bad = dd.index.isin(COVID) | (dd.index - pd.DateOffset(months=12)).isin(COVID)
scale = dd[~bad].abs().mean()
print("fit_end", fit_end.date(), "origins", [o.strftime("%Y-%m") for o in origins], "scale", round(scale, 2))
def run(cols):
    yt = endog(ly.loc[:fit_end]); X = F.reindex(yt.index)[cols]
    keep = [k for k in cols if X.loc[yt.notna(), k].std() > 1e-9]
    res = SARIMAX(yt, exog=X[keep] if keep else None, order=(1, 1, 1), seasonal_order=(0, 1, 0, 12),
                  enforce_stationarity=False, enforce_invertibility=False).fit(disp=False, maxiter=200)
    rows = []
    for T in origins:
        yo = endog(ly.loc[:T]); Xo = F.reindex(yo.index)[keep] if keep else None
        r = res.apply(yo, exog=Xo, refit=False)
        fidx = pd.date_range(T + pd.DateOffset(months=1), periods=4, freq="MS")
        fc = r.get_forecast(steps=4, exog=F.reindex(fidx)[keep] if keep else None)
        for k in (2, 3, 4):
            t = fidx[k - 1]
            if t > last: continue
            rows.append((T, k, t, y[t], float(np.exp(fc.predicted_mean.iloc[k - 1]))))
    df = pd.DataFrame(rows, columns=["origin", "k", "target", "y", "p50"])
    return df, keep, res
for name, cols in (("A3 (+payday)", A3), ("A0 (none)", [])):
    df, keep, res = run(cols)
    mase = (df.y - df.p50).abs().mean() / scale
    print(f"{name}: n={len(df)} holdout MASE={mase:.4f}  (dropped zero-variance cols: {sorted(set(cols) - set(keep))})")
    if name.startswith("A3"):
        hp = pd.read_parquet(P + r"\forecast\holdout_predictions.parquet")
        pr = hp[(hp.target_id == "national_monthly") & (hp.model == "sarimax|A3_+payday|mask") & (hp["mode"] == "rolling_frozen")].sort_values("target_date")
        print("  max |my p50 - project p50| / y:", float(((df.sort_values("target").p50.values - pr.p50.values) / pr.y.values).__abs__().max()))
sn = pd.DataFrame({"t": pd.date_range(hold_start, last, freq="MS")}); sn["y"] = y[sn.t].values; sn["p"] = [y[t - pd.DateOffset(months=12)] for t in sn.t]
print("snaive holdout MASE:", round((sn.y - sn.p).abs().mean() / scale, 4))
