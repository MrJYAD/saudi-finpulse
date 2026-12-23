"""Task 8 + assembly of backtest outputs (A7; revised by A7v2).

1. Collect backtests -> backtest_results.parquet (long: target x model x fold x h x metric),
   backtest_predictions.parquet (wide, one row per forecast) and ablation.csv.
2. Best model per target = lowest mean backtest MASE (quarterly design, all h pooled). Ties within
   1% -> the simpler model (snaive < ETS < SARIMAX < ridge < lgbm). The holdout is never used.
3. Holdout: fit ONCE with data up to the first holdout origin, freeze parameters, roll the state
   through the last 12 months / 52 weeks with the backtest leads -> holdout_scores.csv. Scored for
   the best model, its no-calendar (A0) twin, seasonal naive and (national) every ablation level.
4. Refit the best model on everything and forecast the next 6 months (8 weeks for weekly) with
   80% intervals -> forecast_next.parquet.
v2: significance via sigtests.compare (target-collapsed DM with Newey-West lags, block-bootstrap CI,
seasons improved); nested '+school holidays' (A4) and '+official Eid windows' (A5) steps.
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import json

import numpy as np
import pandas as pd

import common as C
import engine as E
import registry as G
import sigtests as S

SIMPLICITY = {"snaive": 0, "ets": 1, "sarimax": 2, "ridge": 3, "lgbm": 4}
LEVELS = list(C.ABLATIONS)


def load_backtests():
    parts = [pd.read_parquet(C.OUT / "_bt_monthly_national.parquet"),
             pd.read_parquet(C.OUT / "_bt_monthly_secondary.parquet"),
             pd.read_parquet(C.OUT / "_bt_weekly.parquet")]
    df = pd.concat(parts, ignore_index=True)
    df["freq"] = np.where(df.target_id == "national_weekly", "W", "M")
    return df


def _horizons(tid):
    return len(C.H_W) if tid == "national_weekly" else len(C.H_M)


def _pair(g, lvl_a, lvl_b):
    a = g[g.ablation == lvl_a].set_index(["fold", "k"])
    b = g[g.ablation == lvl_b].set_index(["fold", "k"])[["abs_err"]].rename(columns={"abs_err": "abs_err_b"})
    return a.join(b, how="inner").reset_index()


def ablation_table(bt):
    rows = []
    q = bt[bt.learner.isin(["sarimax", "ridge", "lgbm"]) & bt.target_id.isin(list(G.NATIONAL_TARGETS))]
    for (tid, design, learner, covid), g in q.groupby(["target_id", "fold_design", "learner", "covid"]):
        H = _horizons(tid)
        for i, lvl in enumerate(LEVELS):
            if not (g.ablation == lvl).any():
                continue
            j0 = _pair(g, lvl, "A0_none")
            j1 = _pair(g, lvl, "A1_gregorian")
            prev = LEVELS[i - 1] if i > 0 else None
            jp = _pair(g, lvl, prev) if prev else None
            for subset in ("all", "ramadan_eid", "normal"):
                sel = (lambda j: j if subset == "all" else j[j.is_ramadan_eid == (1 if subset == "ramadan_eid" else 0)])
                s0 = sel(j0)
                if s0.empty:
                    continue
                cl = s0.groupby("target_date").target_date.first().dt.year
                r0 = S.compare(s0, "abs_err", "abs_err_b", H, cluster=cl) if lvl != "A0_none" else {}
                s1 = sel(j1)
                r1 = S.compare(s1, "abs_err", "abs_err_b", H) if lvl not in ("A0_none", "A1_gregorian") else {}
                rp = S.compare(sel(jp), "abs_err", "abs_err_b", H) if prev else {}
                rows.append(dict(
                    target_id=tid, fold_design=design, learner=learner, covid=covid, ablation=lvl,
                    ablation_label=C.ABLATION_LABEL[lvl], subset=subset, n=len(s0),
                    n_targets=int(s0.target_date.nunique()),
                    mase=s0.mase.mean(), smape=s0.smape.mean(), cover80=s0.cover80.mean(),
                    pinball_avg=(s0.pinball10 + s0.pinball50 + s0.pinball90).mean() / 3,
                    mae_reduction_vs_A0_pct=-r0.get("mae_change_pct", 0.0) if r0 else 0.0,
                    mae_reduction_vs_A0_ci_lo=-r0["mae_change_ci_hi"] if r0 else np.nan,
                    mae_reduction_vs_A0_ci_hi=-r0["mae_change_ci_lo"] if r0 else np.nan,
                    dm_p_vs_A0=r0.get("dm_p", np.nan), nw_lag=r0.get("nw_lag", np.nan),
                    seasons_improved_vs_A0=r0.get("clusters_improved", np.nan), n_seasons=r0.get("n_clusters", np.nan),
                    wilcoxon_p_vs_A0=r0.get("wilcoxon_p", np.nan),
                    mae_reduction_vs_A1_pct=-r1["mae_change_pct"] if r1 else np.nan,
                    dm_p_vs_A1=r1.get("dm_p", np.nan),
                    prev_level=prev or "", mae_reduction_vs_prev_pct=-rp["mae_change_pct"] if rp else np.nan,
                    mae_reduction_vs_prev_ci_lo=-rp["mae_change_ci_hi"] if rp else np.nan,
                    mae_reduction_vs_prev_ci_hi=-rp["mae_change_ci_lo"] if rp else np.nan,
                    dm_p_vs_prev=rp.get("dm_p", np.nan)))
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


def forecast_next(tid, name, n):
    ts = G.target_series(tid)
    fac, extra = G.factory(tid, name)
    ly = G.log_y(tid)
    mdl = fac()
    ks = list(range(1, n + 1))
    if hasattr(mdl, "learner"):
        mdl.fit(ly, ts["cal"], ks=ks)
    else:
        mdl.fit(ly, ts["cal"])
    p = mdl.predict(ly, ly.index.max(), ks)
    p = p.assign(target_id=tid, model=name, origin=ly.index.max(), freq=ts["freq"],
                 p10=np.exp(p.q10), p50=np.exp(p.q50), p90=np.exp(p.q90))
    p["is_ramadan_eid"] = ts["cal"][ts["flag"]].reindex(p.target).values
    return p.drop(columns=["q10", "q50", "q90"]).rename(columns={"target": "period_start", "k": "lead"}), mdl


def write_targets():
    """Task 1: exact series ids, splice method/ratio, flagged outliers -> targets.csv;
    stitched weekly table with is_canonical / may_be_revised."""
    rows = [dict(target_id="national_monthly", role="primary", freq="M",
                 series_ids=f"{C.NATIONAL_M} (2016-01..2026-10) + {C.NATIONAL_M_EXT} (2026-11 only; portal national "
                            "node, guarded = sum of the 61 real city nodes)",
                 splice_method="none", splice_ratio=1.0, train_start=str(C.TRAIN_START_M.date()),
                 outliers_masked="2020-03..2020-06 (COVID pulse)"),
             dict(target_id="national_weekly", role="secondary", freq="W",
                  series_ids=" + ".join(C.WEEKLY_TOTAL.values()) + " (series_v2 is_canonical rows)",
                  splice_method="none", splice_ratio=1.0, train_start=str(C.WEEKLY_TRAIN_START.date()),
                  outliers_masked="weeks before 2020-08-02 excluded; preliminary (may_be_revised): "
                                  + ", ".join(f"{t:%Y-%m-%d}" for t in C.weekly_preliminary_weeks()))]
    for s in C.SECTORS:
        y, m = C.sector_monthly(s)
        f = m["splice_factors"]
        rows.append(dict(target_id="sector:" + s, role="secondary", freq="M",
                         series_ids=f"{m['hist_id']} x ratio (2016-01..2023-12) + {m['w3_id']} (2024-01..)",
                         splice_method=m["splice_method"], splice_ratio=m["splice_ratio_w3_over_w1"],
                         splice_ratio_a7_bridge17=f["a7_bridge17"], splice_ratio_q1_2024=f["q1_2024"],
                         splice_ratio_jan_feb_2024=f["jan_feb_2024"], splice_ratio_se_pct=m["r1_2024_se_pct"],
                         train_start="2016-01-01",
                         outliers_masked="; ".join(["2020-03..2020-06 (COVID pulse)"] +
                                                   [f"{t:%Y-%m} ({why})" for t, why in C.OUTLIERS.get("sector:" + s, {}).items()])))
    for c in C.CITIES:
        y, m = C.city_monthly(c)
        rows.append(dict(target_id="city:" + c, role="secondary", freq="M",
                         series_ids=f"{m['hist_id']} (2016-01..2023-12) + {m['w3_id']} (2024-01..)",
                         splice_method=m["splice_method"], splice_ratio=1.0, train_start="2016-01-01",
                         outliers_masked="2020-03..2020-06 (COVID pulse)"))
    pd.DataFrame(rows).to_csv(C.OUT / "targets.csv", index=False)
    w = C.weekly_stitched_table()
    w["week_start"] = w.week_start.astype("datetime64[ms]")
    w.to_parquet(C.OUT / "weekly_national_stitched.parquet", index=False)


def holdout_tests(H: pd.DataFrame) -> pd.DataFrame:
    """DM / bootstrap on the holdout (rolling_frozen): best vs seasonal naive and vs its A0 twin."""
    rows = []
    for tid, g in H[H["mode"] == "rolling_frozen"].groupby("target_id"):
        best = g[g.is_best].model.iloc[0]
        for other in ["snaive", G.twin_a0(best)]:
            if other is None or other == best or not (g.model == other).any():
                continue
            a = g[g.model == best].set_index("target_date")
            b = g[g.model == other].set_index("target_date")[["abs_err"]].rename(columns={"abs_err": "abs_err_b"})
            j = a.join(b, how="inner").reset_index()
            for subset in ("all", "ramadan_eid", "normal"):
                s = j if subset == "all" else j[j.is_ramadan_eid == (1 if subset == "ramadan_eid" else 0)]
                if len(s) < 3:
                    continue
                r = S.compare(s, "abs_err", "abs_err_b", _horizons(tid))
                rows.append(dict(target_id=tid, model=best, vs=other, subset=subset, n_targets=r["n_targets"],
                                 mae_change_pct=r["mae_change_pct"], ci_lo=r["mae_change_ci_lo"],
                                 ci_hi=r["mae_change_ci_hi"], dm_p=r["dm_p"], nw_lag=r["nw_lag"]))
    return pd.DataFrame(rows)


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
    print("best:", best, flush=True)

    hold, fc = [], []
    for tid, name in best.items():
        ts = G.target_series(tid)
        names = [name, "snaive"] + ([G.twin_a0(name)] if G.twin_a0(name) and G.twin_a0(name) != name else [])
        if tid in G.NATIONAL_TARGETS and len(name.split("|")) == 3:
            fam, _, cov = name.split("|")
            names += [f"{fam}|{lvl}|{cov}" for lvl in C.ABLATIONS]
        for nm in dict.fromkeys(names):
            fac, extra = G.factory(tid, nm)
            h, P = E.run_holdout(tid, ts["y"], ts["freq"], nm, fac, extra, ts["cal"], ts["flag"], ts["t0"], ts["pulse"])
            h["is_best"] = nm == name
            hold.append(h)
        n = 6 if ts["freq"] == "M" else 8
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
                             holdout=f"{g.target_date.min():%Y-%m-%d}..{g.target_date.max():%Y-%m-%d}",
                             params_frozen_at=f"{g.fold.min():%Y-%m-%d}" if mode == "rolling_frozen" else ""))
    hs = pd.DataFrame(rows)
    sn = hs[hs.model == "snaive"][["target_id", "mode", "subset", "mase"]].rename(columns={"mase": "mase_snaive"})
    hs = hs.merge(sn, on=["target_id", "mode", "subset"], how="left")
    hs["mase_ratio_vs_snaive"] = hs.mase / hs.mase_snaive
    hs.to_csv(C.OUT / "holdout_scores.csv", index=False)
    holdout_tests(H).to_csv(C.OUT / "holdout_tests.csv", index=False)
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
