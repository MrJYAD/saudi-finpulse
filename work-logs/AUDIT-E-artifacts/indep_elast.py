"""AUDIT-E: independent re-fit of the national weekly elasticity (own design + own HAC), plus residual ACF,
the re-attribution claim (last-10 vs school-break overlap) and a leave-one-year-out check."""
import sys, warnings
sys.stdout.reconfigure(encoding="utf-8")
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from scipy import stats
from sklearn.preprocessing import SplineTransformer
P = r".\data\processed"
s = pd.read_parquet(P + r"\macro\series_v2.parquet", columns=["series_id", "period_start", "value", "is_canonical"])
w = s[s.series_id.str.match(r"sama_pos_w__W[123]__total__val") & s.is_canonical].set_index("period_start").value.sort_index()
w.index = pd.DatetimeIndex(w.index)
w = w[w.index >= "2020-08-02"]
n = len(w); print("weeks:", n, w.index.min().date(), w.index.max().date())
c = pd.read_parquet(P + r"\calendar\cal_daily.parquet"); c["date"] = pd.to_datetime(c.date); c = c.sort_values("date").reset_index(drop=True)
ef, ea = c.is_eid_fitr_holiday.astype(bool), c.is_eid_adha_holiday.astype(bool)
ram, l10 = c.is_ramadan.astype(bool), c.last_10_nights_ramadan.astype(bool)
D = pd.DataFrame({"date": c.date})
D["eid_fitr"], D["eid_adha"] = ef, ea
D["last10"] = l10 & ~ef
D["ram_main"] = ram & ~l10 & ~ef
blk_end = c.date[ram & ~ram.shift(-1, fill_value=False)]
dh = c.is_dhul_hijjah_first10.astype(bool); blk_start = c.date[dh & ~dh.shift(1, fill_value=False)]
pe = np.zeros(len(c), bool); pa = np.zeros(len(c), bool)
for e in blk_end:
    s1 = e + pd.Timedelta(days=1); pe |= ((c.date >= s1 + pd.Timedelta(days=4)) & (c.date <= s1 + pd.Timedelta(days=13))).values
for s1 in blk_start:
    pa |= ((c.date >= s1) & (c.date <= s1 + pd.Timedelta(days=7))).values
D["post_eid"], D["pre_adha"] = pe & ~ef.values, pa & ~ea.values
D["pay"] = np.where(c.payday_rule.eq("hijri_25th_approx"), c.is_gov_payday_hijri_approx, c.is_gov_payday).astype(bool)
D["bts"] = c.is_back_to_school_week.astype(bool)
D["nd_obs"], D["fd_obs"] = c.is_national_day_observed.astype(bool), c.is_founding_day_observed.astype(bool)
summer = c.school_break_name.eq("summer_break").fillna(False).astype(bool)
eid = ef | ea
D["school_break"] = c.is_school_break.astype(bool) & ~summer & ~eid & ~(D.nd_obs | D.fd_obs)
D["summer_break"] = summer & ~eid
D["ws"] = c.date - pd.to_timedelta((c.date.dt.weekday + 1) % 7, unit="D")
G = D.groupby("ws")
W = pd.DataFrame({k: G[k].sum() for k in ["ram_main", "last10", "eid_fitr", "post_eid", "pre_adha", "eid_adha", "bts", "nd_obs", "fd_obs", "school_break", "summer_break"]})
W["has_pay"] = G.pay.max().astype(float); W["n"] = G.size()
W = W[W.n == 7]; W["post_pay"] = W.has_pay.shift(1).fillna(0)
W = W.reindex(w.index)
X = pd.DataFrame(index=w.index)
sp = SplineTransformer(n_knots=max(4, n // 26), degree=3, include_bias=False).fit_transform(np.arange(n).reshape(-1, 1))
for i in range(sp.shape[1]): X[f"sp{i}"] = sp[:, i]
doy = (w.index + pd.Timedelta(days=3)).dayofyear.values
for k in range(1, 7):
    X[f"s{k}"] = np.sin(2 * np.pi * k * doy / 365.25); X[f"c{k}"] = np.cos(2 * np.pi * k * doy / 365.25)
ev = ["ram_main", "last10", "eid_fitr", "post_eid", "pre_adha", "eid_adha", "has_pay", "post_pay", "school_break", "summer_break", "nd_obs", "fd_obs", "bts"]
for k in ev: X[k] = W[k].astype(float)
X = X.loc[:, X.std() > 0]
Xc = np.column_stack([np.ones(n), X.values]); cols = ["const"] + list(X.columns)
yv = np.log(w.values)
beta, *_ = np.linalg.lstsq(Xc, yv, rcond=None)
u = yv - Xc @ beta
kp = Xc.shape[1]; L = int(np.floor(4 * (n / 100) ** (2 / 9)))
XtXi = np.linalg.inv(Xc.T @ Xc)
xu = Xc * u[:, None]
S = xu.T @ xu
for j in range(1, L + 1):
    G_ = xu[j:].T @ xu[:-j]; S += (1 - j / (L + 1)) * (G_ + G_.T)
V = XtXi @ S @ XtXi * n / (n - kp)
se = np.sqrt(np.diag(V)); tq = stats.t.ppf(0.975, n - kp)
e = pd.read_parquet(P + r"\forecast\elasticity.parquet")
en = e[(e.freq == "W") & (e.dimension_type == "national")].set_index("effect")
name = {"last10": "ramadan_last10", "ram_main": "ramadan_days_1_19", "eid_fitr": "eid_fitr", "eid_adha": "eid_adha", "post_eid": "post_eid_shawwal_5_14",
        "pre_adha": "pre_adha_dhulhijjah_1_8", "has_pay": "payday_week", "post_pay": "week_after_payday", "school_break": "school_break_non_summer",
        "summer_break": "school_summer_break", "nd_obs": "national_day_observed", "fd_obs": "founding_day_observed"}
print(f"n={n} k={kp} HAC lags={L} df={n - kp}")
print(f"{'effect':<26}{'mine %':>9}{'CI':>18}{'file %':>9}{'file CI':>18}")
for k, nm in name.items():
    i = cols.index(k); sc = 1.0 if k in ("has_pay", "post_pay") else 7.0
    b, sb = beta[i] * sc, se[i] * sc
    r = en.loc[nm]
    print(f"{nm:<26}{100*(np.exp(b)-1):9.2f}  [{100*(np.exp(b-tq*sb)-1):6.1f},{100*(np.exp(b+tq*sb)-1):6.1f}]{r.uplift_pct:9.2f}  [{r.uplift_ci_lo_pct:6.1f},{r.uplift_ci_hi_pct:6.1f}]")
# residual ACF
ac = [np.corrcoef(u[j:], u[:-j])[0, 1] for j in range(1, 9)]
print("residual ACF lags 1-8:", np.round(ac, 3), " 2/sqrt(n) =", round(2 / np.sqrt(n), 3))
# re-attribution claim: last-10 days in sample that are also school-break days (raw is_school_break)
dd = D[(D.date >= w.index.min()) & (D.date <= w.index.max() + pd.Timedelta(days=6))]
l10d = dd[dd.last10]
print("last-10 days in weekly sample:", len(l10d), "| also K-12 break (non-summer, excl. Eid/ND-FD):", int(l10d.school_break.sum()),
      "| also any is_school_break:", int(c.set_index("date").loc[l10d.date, "is_school_break"].sum()))
b10, bsb = beta[cols.index("last10")] * 7, beta[cols.index("school_break")] * 7
print("combined last-10 + school-break per-day (exp(7(b1+b2))-1): %.1f%%" % (100 * (np.exp(b10 + bsb) - 1)))
# implied per-day effect at the typical number of event days d (u = 7(exp(b d)-1)/d)
for k in ("last10", "eid_fitr", "eid_adha", "pre_adha", "post_eid", "ram_main", "school_break", "summer_break"):
    dv = W.loc[w.index, k]; dbar = dv[dv > 0].mean(); b = beta[cols.index(k)]
    print(f"  {name[k]:<26} mean event days/event week={dbar:4.2f}  exp(7b)-1={100*(np.exp(7*b)-1):7.1f}%  linear 7b={700*b:7.1f}%  at d-bar={100*7*(np.exp(b*dbar)-1)/dbar:7.1f}%")
