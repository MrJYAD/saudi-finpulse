"""Task 8 + assembly of backtest outputs.

1. Collect backtests -> backtest_results.parquet (long: target x model x fold x h x metric),
   backtest_predictions.parquet (wide, one row per forecast) and ablation.csv.
2. Best model per target = lowest mean backtest MASE (all h pooled). Ties within 1% -> the
   simpler model (SARIMAX < ridge < lgbm), to avoid picking noise.
3. Holdout: fit ONCE on all pre-holdout data, freeze parameters, roll the state through the
   last 12 months / 52 weeks with the backtest leads -> holdout_scores.csv. Scored for the best
   model, its own no-calendar (A0) twin, and seasonal naive.
4. Refit the best model on everything and forecast the next 6 months (8 weeks for weekly)
   with 80% intervals -> forecast_next.parquet.
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import json

import numpy as np
import pandas as pd
from scipy import stats

import backtest_monthly as BM
import backtest_weekly as BW
import common as C
import engine as E

SIMPLICITY = {"snaive": 0, "ets": 1, "sarimax": 2, "ridge": 3, "lgbm": 4}


def load_backtests():
    parts = [pd.read_parquet(C.OUT / "_bt_monthly_national.parquet"),
             pd.read_parquet(C.OUT / "_bt_monthly_secondary.parquet")]
    w = pd.read_parquet(C.OUT / "_bt_weekly.parquet")
    for p in parts:
        p["fold_design"] = "quarterly"
    df = pd.concat(parts + [w], ignore_index=True)
    df["freq"] = np.where(df.target_id == "national_weekly", "W", "M")
    return df


def dm_test(e1, e2, h=1):
    """Diebold-Mariano on absolute errors (e1 vs e2), HAC variance with h-1 lags, HLN small-sample fix."""
    d = np.abs(e1) - np.abs(e2)
    n = len(d)
    if n < 5:
        return np.nan
    dbar = d.mean()
    g = [np.mean((d[k:] - dbar) * (d[:n - k] - dbar)) for k in range(h)]
    v = (g[0] + 2 * sum(g[1:])) / n
    if v <= 0:  # HAC estimate can go negative in tiny samples -> fall back to the lag-0 variance
        h, v = 1, g[0] / n
    if v <= 0:
        return np.nan
    dm = dbar / np.sqrt(v)
    dm *= np.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    return float(2 * stats.t.sf(abs(dm), df=n - 1))


def _wilcox(a, b):
    d = a - b
    if len(d) < 5 or np.allclose(d, 0):
        return np.nan
    return float(stats.wilcoxon(a, b).pvalue)


def ablation_table(bt):
    rows = []
    q = bt[bt.learner.isin(["sarimax", "ridge", "lgbm"])]
    q = q[q.target_id.isin(["national_monthly", "national_weekly"])]
    for (tid, design, learner, covid), g in q.groupby(["target_id", "fold_design", "learner", "covid"]):
        base = g[g.ablation == "A0_none"].set_index(["fold", "k"])
        greg = g[g.ablation == "A1_gregorian"].set_index(["fold", "k"])
        for lvl, gl in g.groupby("ablation"):
            gl = gl.set_index(["fold", "k"])
            j = gl.join(base[["abs_err", "mase"]], rsuffix="_a0", how="inner").join(
                greg[["abs_err"]].rename(columns={"abs_err": "abs_err_a1"}), how="inner")
            for subset, s in (("all", j), ("ramadan_eid", j[j.is_ramadan_eid == 1]), ("normal", j[j.is_ramadan_eid == 0])):
                if s.empty:
                    continue
                rows.append(dict(target_id=tid, fold_design=design, learner=learner, covid=covid, ablation=lvl,
                                 subset=subset, n=len(s),
                                 mase=s.mase.mean(), smape=s.smape.mean(), cover80=s.cover80.mean(),
                                 pinball_avg=(s.pinball10 + s.pinball50 + s.pinball90).mean() / 3,
                                 mae_reduction_vs_A0_pct=100 * (1 - s.abs_err.sum() / s.abs_err_a0.sum()),
                                 mae_reduction_vs_A1_pct=100 * (1 - s.abs_err.sum() / s.abs_err_a1.sum()),
                                 dm_p_vs_A0=dm_test(s.abs_err.values, s.abs_err_a0.values, 3),
                                 dm_p_vs_A1=dm_test(s.abs_err.values, s.abs_err_a1.values, 3),
                                 wilcoxon_p_vs_A0=_wilcox(s.abs_err.values, s.abs_err_a0.values)))
    return pd.DataFrame(rows)


def pick_best(summary):
    s = summary.copy()
    s["learner"] = s.model.str.split("|").str[0]
    s["simp"] = s.learner.map(SIMPLICITY)
    best = {}
    for tid, g in s.groupby("target_id"):
        m = g.mase.min()
        cand = g[g.mase <= m * 1.01].sort_values(["simp", "mase"])
        best[tid] = cand.iloc[0].model
    return best


def factory_for(tid, name):
    if tid == "national_monthly":
        meta = json.loads((C.OUT / "_bt_monthly_national_meta.json").read_text())
        o, so = meta["national_sarima_order"]
        return BM.national_factories(tuple(o), tuple(so))[name]
    if tid == "national_weekly":
        return BW.factories()[name]
    return BM.secondary_factories()[name]


def target_series(tid):
    if tid == "national_monthly":
        y = C.national_monthly()
        return y[y.index >= C.TRAIN_START_M], "M", C.cal_monthly_features(), "ramadan_eid_month", C.TRAIN_START_M, C.COVID_PULSE
    if tid == "national_weekly":
        return C.weekly_total(), "W", C.cal_weekly_features(), "ramadan_eid_week", C.WEEKLY_TRAIN_START, ()
    kind, name = tid.split(":", 1)
    y, _ = C.sector_monthly(name) if kind == "sector" else C.city_monthly(name)
    t0 = pd.Timestamp("2016-01-01")
    return y[y.index >= t0], "M", C.cal_monthly_features(), "ramadan_eid_month", t0, C.COVID_PULSE


def twin_a0(name):
    p = name.split("|")
    return "|".join([p[0], "A0_none", p[2]]) if len(p) == 3 else None


def forecast_next(tid, name, n):
    y, freq, cal, flag, t0, pulse = target_series(tid)
    fac, extra = factory_for(tid, name)
    ly = np.log(y[y.index >= t0])
    mdl = fac()
    ks = list(range(1, n + 1))
    if hasattr(mdl, "learner"):
        mdl.fit(ly, cal, ks=ks)
    else:
        mdl.fit(ly, cal)
    p = mdl.predict(ly, ly.index.max(), ks)
    p = p.assign(target_id=tid, model=name, origin=ly.index.max(), freq=freq,
                 p10=np.exp(p.q10), p50=np.exp(p.q50), p90=np.exp(p.q90))
    p["is_ramadan_eid"] = cal[flag].reindex(p.target).values
    return p.drop(columns=["q10", "q50", "q90"]).rename(columns={"target": "period_start", "k": "lead"}), mdl


def write_targets():
    """Task 1: exact series ids of every target -> targets.csv; stitched weekly table with is_canonical."""
    rows = [dict(target_id="national_monthly", role="primary", freq="M",
                 series_ids=f"{C.NATIONAL_M} (2016-01..2026-10) + {C.NATIONAL_M_EXT} (2026-11 only)",
                 splice_ratio=1.0, train_start=str(C.TRAIN_START_M.date())),
             dict(target_id="national_weekly", role="secondary", freq="W",
                  series_ids=" + ".join(C.WEEKLY_TOTAL.values()) + " (deduplicated, latest scheme canonical)",
                  splice_ratio=1.0, train_start=str(C.WEEKLY_TRAIN_START.date()))]
    for s in C.SECTORS:
        y, m = C.sector_monthly(s)
        rows.append(dict(target_id="sector:" + s, role="secondary", freq="M",
                         series_ids=f"{m['hist_id']} x ratio (2016-01..2023-12) + {m['w3_id']} (2024-01..)",
                         splice_ratio=m["splice_ratio_w3_over_w1"], train_start="2016-01-01"))
    for c in C.CITIES:
        y, m = C.city_monthly(c)
        rows.append(dict(target_id="city:" + c, role="secondary", freq="M",
                         series_ids=f"{m['hist_id']} (2016-01..2023-12) + {m['w3_id']} (2024-01..)",
                         splice_ratio=1.0, train_start="2016-01-01"))
    pd.DataFrame(rows).to_csv(C.OUT / "targets.csv", index=False)
    w = C.weekly_stitched_table()
    w["week_start"] = w.week_start.astype("datetime64[ms]")
    w.to_parquet(C.OUT / "weekly_national_stitched.parquet", index=False)


def main():
    write_targets()
    bt = load_backtests()
    q = bt[bt.fold_design == "quarterly"]
    summ = E.summarize(q, ("target_id", "model"))
    summ_re = E.summarize(q, ("target_id", "model", "is_ramadan_eid"))
    summ.to_csv(C.OUT / "backtest_summary.csv", index=False)
    summ_re.to_csv(C.OUT / "backtest_summary_by_regime.csv", index=False)
    pred_cols = ["target_id", "model", "learner", "ablation", "covid", "fold_design", "fold", "h", "k", "target_date",
                 "y", "p10", "p50", "p90", "scale", "is_ramadan_eid"]
    bt[pred_cols].to_parquet(C.OUT / "backtest_predictions.parquet", index=False)
    keep = ["target_id", "freq", "model", "learner", "ablation", "covid", "fold_design", "fold", "h", "k",
            "target_date", "is_ramadan_eid"]
    mets = ["mase", "smape", "pinball10", "pinball50", "pinball90", "cover80", "abs_err", "width80_pct"]
    long = bt.melt(id_vars=keep, value_vars=mets, var_name="metric", value_name="value")
    long.to_parquet(C.OUT / "backtest_results.parquet", index=False)

    abl = ablation_table(bt)
    abl.to_csv(C.OUT / "ablation.csv", index=False)

    best = pick_best(summ)
    (C.OUT / "best_models.json").write_text(json.dumps(best, indent=1))
    print("best:", best)

    hold, fc = [], []
    for tid, name in best.items():
        y, freq, cal, flag, t0, pulse = target_series(tid)
        names = [name, "snaive"] + ([twin_a0(name)] if twin_a0(name) and twin_a0(name) != name else [])
        if tid in ("national_monthly", "national_weekly") and len(name.split("|")) == 3:
            fam, _, cov = name.split("|")
            names += [f"{fam}|{lvl}|{cov}" for lvl in C.ABLATIONS]
        for nm in dict.fromkeys(names):
            fac, extra = factory_for(tid, nm)
            h, P = E.run_holdout(tid, y, freq, nm, fac, extra, cal, flag, t0, pulse)
            h["is_best"] = nm == name
            hold.append(h)
        n = 6 if freq == "M" else 8
        f, _ = forecast_next(tid, name, n)
        fc.append(f)
    H = pd.concat(hold, ignore_index=True)
    H.to_parquet(C.OUT / "holdout_predictions.parquet", index=False)
    rows = []
    for (tid, nm, mode), g in H.groupby(["target_id", "model", "mode"]):
        for subset, s in (("all", g), ("ramadan_eid", g[g.is_ramadan_eid == 1]), ("normal", g[g.is_ramadan_eid == 0])):
            if s.empty:
                continue
            rows.append(dict(target_id=tid, model=nm, is_best=bool(g.is_best.iloc[0]), mode=mode, subset=subset,
                             n=len(s), mase=s.mase.mean(), smape=s.smape.mean(), cover80=s.cover80.mean(),
                             pinball10=s.pinball10.mean(), pinball50=s.pinball50.mean(), pinball90=s.pinball90.mean(),
                             holdout=f"{g.target_date.min():%Y-%m-%d}..{g.target_date.max():%Y-%m-%d}"))
    hs = pd.DataFrame(rows)
    sn = hs[hs.model == "snaive"][["target_id", "mode", "subset", "mase"]].rename(columns={"mase": "mase_snaive"})
    hs = hs.merge(sn, on=["target_id", "mode", "subset"], how="left")
    hs["mase_ratio_vs_snaive"] = hs.mase / hs.mase_snaive
    hs.to_csv(C.OUT / "holdout_scores.csv", index=False)
    F = pd.concat(fc, ignore_index=True)
    F["period_start"] = F.period_start.astype("datetime64[ms]")
    F["origin"] = F.origin.astype("datetime64[ms]")
    F["unit"] = "SAR mn"
    F["interval"] = "80% (p10-p90)"
    F.to_parquet(C.OUT / "forecast_next.parquet", index=False)
    return summ, abl, hs, F


if __name__ == "__main__":
    pd.set_option("display.width", 220)
    s, a, h, f = main()
    print(h[h["mode"] == "rolling_frozen"].round(3).to_string())
    print(f.round(1).to_string())
