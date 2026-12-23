"""AUDIT-E independent re-computation of the DM / bootstrap headline numbers (no import of sigtests)."""
import sys
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np, pandas as pd
from scipy import stats
P = r".\data\processed"
cal = pd.read_parquet(P + r"\calendar\cal_daily.parquet")
cal["date"] = pd.to_datetime(cal.date)
# independent Ramadan/Eid week flag: Sun-Sat week containing any Ramadan or Eid-holiday day
cal["ws"] = cal.date - pd.to_timedelta((cal.date.dt.dayofweek + 1) % 7, unit="D")
flag_w = (cal.is_ramadan | cal.is_eid_fitr_holiday | cal.is_eid_adha_holiday).groupby(cal.ws).max()
cal["ms"] = cal.date.dt.to_period("M").dt.to_timestamp()
flag_m = (cal.is_ramadan | cal.is_eid_fitr_holiday | cal.is_eid_adha_holiday).groupby(cal.ms).max()

def my_dm(d, L):
    d = np.asarray(d, float); n = len(d); e = d - d.mean()
    g = [e @ e / n] + [(e[j:] @ e[:-j]) / n for j in range(1, L + 1)]
    lrv = g[0] + 2 * sum((1 - j / (L + 1)) * g[j] for j in range(1, L + 1))
    stat = d.mean() / np.sqrt(lrv / n)
    h = L + 1
    k = (n + 1 - 2 * h + h * (h - 1) / n) / n
    stat_hln = stat * np.sqrt(k)
    return 2 * stats.t.sf(abs(stat_hln), n - 1), stat_hln, lrv / g[0]

def my_boot(a, b, block, B=2000, seed=7):
    n = len(a); rng = np.random.default_rng(seed)
    nb = int(np.ceil(n / block)); out = np.empty(B)
    for i in range(B):
        st = rng.integers(0, n - block + 1, nb)
        idx = np.concatenate([np.arange(s, s + block) for s in st])[:n]
        out[i] = 100 * (a[idx].sum() / b[idx].sum() - 1)
    return np.percentile(out, [2.5, 97.5])

def headline(bt, design, model_a, model_b, subset, H, flag):
    g = bt[bt.fold_design == design] if "fold_design" in bt else bt
    a = g[g.model == model_a].set_index(["fold", "k"])
    b = g[g.model == model_b].set_index(["fold", "k"])
    j = a[["target_date", "abs_err", "is_ramadan_eid"]].join(b[["abs_err"]].rename(columns={"abs_err": "abs_err_b"}), how="inner")
    # independent flag check
    fl = j.target_date.map(flag).astype(int)
    mism = int((fl != j.is_ramadan_eid).sum())
    if subset != "all":
        j = j[fl == (1 if subset == "ramadan_eid" else 0)]
    t = j.groupby("target_date")[["abs_err", "abs_err_b"]].mean().sort_index()
    n = len(t)
    rule = int(np.floor(4 * (n / 100) ** (2 / 9)))
    L = min(max(H - 1, rule), n // 3)
    p, s, vr = my_dm((t.abs_err - t.abs_err_b).values, L)
    lo, hi = my_boot(t.abs_err.values, t.abs_err_b.values, L + 1)
    chg = 100 * (t.abs_err.sum() / t.abs_err_b.sum() - 1)
    yrs = t.groupby(t.index.year)[["abs_err", "abs_err_b"]].sum()
    seasons = f"{int((yrs.abs_err < yrs.abs_err_b).sum())}/{len(yrs)}"
    # naive (not deduped, independence) for contrast
    dd = (j.abs_err - j.abs_err_b).values
    p_naive = 2 * stats.t.sf(abs(dd.mean() / (dd.std(ddof=1) / np.sqrt(len(dd)))), len(dd) - 1)
    return dict(n_forecasts=len(j), n_targets=n, L=L, mae_change_pct=round(chg, 2), reduction_ci=(round(-hi, 1), round(-lo, 1)),
                dm_p=round(p, 4), lrv_over_g0=round(vr, 3), seasons=seasons, p_naive_iid=round(p_naive, 5), flag_mismatches=mism)

w = pd.read_parquet(P + r"\forecast\_bt_weekly.parquet")
m = pd.read_parquet(P + r"\forecast\_bt_monthly_national.parquet").assign(fold_design="quarterly")
rows = [
 ("W dense Hijri vs none, RE", w, "dense_4w", "ridge|A2_+hijri|exclude", "ridge|A0_none|exclude", "ramadan_eid", 8, flag_w),
 ("W dense payday vs none, normal", w, "dense_4w", "ridge|A3_+payday|exclude", "ridge|A0_none|exclude", "normal", 8, flag_w),
 ("W dense school vs payday, all", w, "dense_4w", "ridge|A4_+school|exclude", "ridge|A3_+payday|exclude", "all", 8, flag_w),
 ("W dense official vs school, all", w, "dense_4w", "ridge|A5_+official|exclude", "ridge|A4_+school|exclude", "all", 8, flag_w),
 ("W quarterly school vs payday, all", w, "quarterly", "ridge|A4_+school|exclude", "ridge|A3_+payday|exclude", "all", 8, flag_w),
 ("M SARIMAX Hijri vs none, RE (mask)", m, "quarterly", "sarimax|A2_+hijri|mask", "sarimax|A0_none|mask", "ramadan_eid", 3, flag_m),
 ("M SARIMAX payday vs none, all (mask)", m, "quarterly", "sarimax|A3_+payday|mask", "sarimax|A0_none|mask", "all", 3, flag_m),
 ("M SARIMAX school vs payday, normal", m, "quarterly", "sarimax|A4_+school|mask", "sarimax|A3_+payday|mask", "normal", 3, flag_m),
]
for name, bt, d, a, b, sub, H, fl in rows:
    print(name, headline(bt, d, a, b, sub, H, fl))
# ablation.csv values for the same rows
ab = pd.read_csv(P + r"\forecast\ablation.csv")
def arow(tid, design, learner, covid, lvl, subset):
    r = ab[(ab.target_id == tid) & (ab.fold_design == design) & (ab.learner == learner) & (ab.covid == covid) & (ab.ablation == lvl) & (ab.subset == subset)]
    return r[["n", "n_targets", "mase", "mae_reduction_vs_A0_pct", "mae_reduction_vs_A0_ci_lo", "mae_reduction_vs_A0_ci_hi", "dm_p_vs_A0",
              "seasons_improved_vs_A0", "n_seasons", "mae_reduction_vs_prev_pct", "mae_reduction_vs_prev_ci_lo", "mae_reduction_vs_prev_ci_hi", "dm_p_vs_prev"]].round(4).to_dict("records")
print("ablation.csv W RE A2:", arow("national_weekly", "dense_4w", "ridge", "exclude", "A2_+hijri", "ramadan_eid"))
print("ablation.csv W normal A3:", arow("national_weekly", "dense_4w", "ridge", "exclude", "A3_+payday", "normal"))
print("ablation.csv W all A4:", arow("national_weekly", "dense_4w", "ridge", "exclude", "A4_+school", "all"))
print("ablation.csv W all A5:", arow("national_weekly", "dense_4w", "ridge", "exclude", "A5_+official", "all"))
print("ablation.csv Wq all A4:", arow("national_weekly", "quarterly", "ridge", "exclude", "A4_+school", "all"))
print("ablation.csv M RE A2:", arow("national_monthly", "quarterly", "sarimax", "mask", "A2_+hijri", "ramadan_eid"))
print("ablation.csv M all A3:", arow("national_monthly", "quarterly", "sarimax", "mask", "A3_+payday", "all"))
print("ablation.csv M normal A4:", arow("national_monthly", "quarterly", "sarimax", "mask", "A4_+school", "normal"))
