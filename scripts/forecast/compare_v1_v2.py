"""Old (A7, data/processed/forecast/_v1) vs new (A7v2) comparison -> data/processed/forecast/compare_v1_v2/.

  holdout_mase.csv        holdout MASE per target (best model, seasonal naive), v1 vs v2
  best_models.csv         best model per target, v1 vs v2
  ablation_headline.csv   headline ablation rows: v1 as published, v1 re-tested with the corrected
                          DM test, v2 (shows how much of the change is the test vs the data/features)
  elasticity_top.csv      national effects + the largest sector/city weekly effects, v1 vs v2
  peak_counts.csv         peak / trough counts by type, v1 vs v2
  peak_changes.csv        every week whose is_peak / is_trough / peak_type changed, with components
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import json

import numpy as np
import pandas as pd

import common as C
import sigtests as S

V1 = C.OUT / "_v1"
DST = C.OUT / "compare_v1_v2"
NAME_MAP = {"sector:" + k: "sector:" + v for k, v in C.V1_SECTOR_NAME.items()}  # v2 -> v1 target ids


def _v1_tid(tid):
    return NAME_MAP.get(tid, tid)


def holdout() -> pd.DataFrame:
    h1 = pd.read_csv(V1 / "holdout_scores.csv")
    h2 = pd.read_csv(C.OUT / "holdout_scores.csv")
    rows = []
    for tid in sorted(h2.target_id.unique()):
        r = dict(target_id=tid, v1_target_id=_v1_tid(tid))
        for tag, h, t in (("v1", h1, _v1_tid(tid)), ("v2", h2, tid)):
            g = h[(h.target_id == t) & (h["mode"] == "rolling_frozen")]
            b = g[g.is_best & (g.subset == "all")]
            sn = g[(g.model == "snaive") & (g.subset == "all")]
            r[f"{tag}_best_model"] = b.model.iloc[0] if len(b) else None
            r[f"{tag}_mase_best"] = b.mase.iloc[0] if len(b) else np.nan
            r[f"{tag}_mase_snaive"] = sn.mase.iloc[0] if len(sn) else np.nan
            br = g[g.is_best & (g.subset == "ramadan_eid")]
            r[f"{tag}_mase_best_ramadan_eid"] = br.mase.iloc[0] if len(br) else np.nan
            r[f"{tag}_cover80"] = b.cover80.iloc[0] if len(b) else np.nan
        r["delta_mase_best"] = r["v2_mase_best"] - r["v1_mase_best"]
        r["v2_beats_snaive"] = r["v2_mase_best"] < r["v2_mase_snaive"]
        r["v1_beats_snaive"] = r["v1_mase_best"] < r["v1_mase_snaive"]
        rows.append(r)
    return pd.DataFrame(rows)


def best_models() -> pd.DataFrame:
    b1 = json.loads((V1 / "best_models.json").read_text())
    b2 = json.loads((C.OUT / "best_models.json").read_text())
    return pd.DataFrame([dict(target_id=t, v1=b1.get(_v1_tid(t)), v2=m, changed=b1.get(_v1_tid(t)) != m)
                         for t, m in sorted(b2.items())])


HEADLINE = [  # (target, design, learner, covid, level, subset)
    ("national_monthly", "quarterly", "sarimax", "mask", "A2_+hijri", "ramadan_eid"),
    ("national_monthly", "quarterly", "sarimax", "mask", "A2_+hijri", "normal"),
    ("national_monthly", "quarterly", "sarimax", "mask", "A2_+hijri", "all"),
    ("national_monthly", "quarterly", "sarimax", "dummy", "A2_+hijri", "ramadan_eid"),
    ("national_monthly", "quarterly", "sarimax", "dummy", "A2_+hijri", "all"),
    ("national_monthly", "quarterly", "sarimax", "mask", "A3_+payday", "ramadan_eid"),   # v2 best monthly model
    ("national_monthly", "quarterly", "sarimax", "mask", "A3_+payday", "normal"),
    ("national_monthly", "quarterly", "sarimax", "mask", "A3_+payday", "all"),
    ("national_weekly", "dense_4w", "ridge", "exclude", "A2_+hijri", "ramadan_eid"),
    ("national_weekly", "dense_4w", "ridge", "exclude", "A3_+payday", "normal"),
    ("national_weekly", "dense_4w", "ridge", "exclude", "A3_+payday", "all"),
    ("national_weekly", "quarterly", "ridge", "exclude", "A2_+hijri", "all"),
    ("national_weekly", "quarterly", "ridge", "exclude", "A3_+payday", "all"),
]


def _retest_v1(bt1, tid, design, learner, covid, lvl, subset):
    g = bt1[(bt1.target_id == tid) & (bt1.fold_design == design) & (bt1.learner == learner) & (bt1.covid == covid)]
    a = g[g.ablation == lvl].set_index(["fold", "k"])
    b = g[g.ablation == "A0_none"].set_index(["fold", "k"])[["abs_err"]].rename(columns={"abs_err": "abs_err_b"})
    j = a.join(b, how="inner").reset_index()
    if subset != "all":
        j = j[j.is_ramadan_eid == (1 if subset == "ramadan_eid" else 0)]
    H = 8 if tid == "national_weekly" else 3
    return S.compare(j, "abs_err", "abs_err_b", H, cluster=j.groupby("target_date").target_date.first().dt.year)


def ablation_headline() -> pd.DataFrame:
    a1 = pd.read_csv(V1 / "ablation.csv")
    a2 = pd.read_csv(C.OUT / "ablation.csv")
    n1 = pd.read_parquet(V1 / "_bt_monthly_national.parquet").assign(fold_design="quarterly")
    bt1 = pd.concat([n1, pd.read_parquet(V1 / "_bt_weekly.parquet")], ignore_index=True)
    rows = []
    for tid, design, learner, covid, lvl, subset in HEADLINE:
        key = (lambda a: a[(a.target_id == tid) & (a.fold_design == design) & (a.learner == learner) &
                           (a.covid == covid) & (a.ablation == lvl) & (a.subset == subset)])
        r1, r2 = key(a1), key(a2)
        rt = _retest_v1(bt1, tid, design, learner, covid, lvl, subset)
        rows.append(dict(
            target_id=tid, fold_design=design, learner=learner, covid=covid, level=lvl, subset=subset,
            v1_n=int(r1.n.iloc[0]) if len(r1) else np.nan, v1_mase=r1.mase.iloc[0] if len(r1) else np.nan,
            v1_mae_reduction_vs_A0_pct=r1.mae_reduction_vs_A0_pct.iloc[0] if len(r1) else np.nan,
            v1_dm_p_published=r1.dm_p_vs_A0.iloc[0] if len(r1) else np.nan,
            v1_n_targets=rt["n_targets"], v1_dm_p_corrected=rt["dm_p"],
            v1_reduction_ci=f"[{-rt['mae_change_ci_hi']:.0f}, {-rt['mae_change_ci_lo']:.0f}]",
            v2_n=int(r2.n.iloc[0]) if len(r2) else np.nan, v2_n_targets=int(r2.n_targets.iloc[0]) if len(r2) else np.nan,
            v2_mase=r2.mase.iloc[0] if len(r2) else np.nan,
            v2_mae_reduction_vs_A0_pct=r2.mae_reduction_vs_A0_pct.iloc[0] if len(r2) else np.nan,
            v2_reduction_ci=(f"[{r2.mae_reduction_vs_A0_ci_lo.iloc[0]:.0f}, {r2.mae_reduction_vs_A0_ci_hi.iloc[0]:.0f}]"
                             if len(r2) else ""),
            v2_dm_p=r2.dm_p_vs_A0.iloc[0] if len(r2) else np.nan,
            v2_seasons=(f"{r2.seasons_improved_vs_A0.iloc[0]:.0f}/{r2.n_seasons.iloc[0]:.0f}" if len(r2) else "")))
    # the new nested step: +school holidays (A4 vs A3) and +official windows (A5 vs A4)
    for tid, design, learner, covid in (("national_monthly", "quarterly", "sarimax", "mask"),
                                        ("national_monthly", "quarterly", "sarimax", "dummy"),
                                        ("national_weekly", "dense_4w", "ridge", "exclude"),
                                        ("national_weekly", "quarterly", "ridge", "exclude")):
        for lvl in ("A4_+school", "A5_+official"):
            for subset in ("all", "ramadan_eid", "normal"):
                r2 = a2[(a2.target_id == tid) & (a2.fold_design == design) & (a2.learner == learner) &
                        (a2.covid == covid) & (a2.ablation == lvl) & (a2.subset == subset)]
                if r2.empty:
                    continue
                rows.append(dict(target_id=tid, fold_design=design, learner=learner, covid=covid, level=lvl,
                                 subset=subset, v2_n=int(r2.n.iloc[0]), v2_n_targets=int(r2.n_targets.iloc[0]),
                                 v2_mase=r2.mase.iloc[0],
                                 v2_mae_reduction_vs_prev_pct=r2.mae_reduction_vs_prev_pct.iloc[0],
                                 v2_reduction_vs_prev_ci=f"[{r2.mae_reduction_vs_prev_ci_lo.iloc[0]:.0f}, "
                                                         f"{r2.mae_reduction_vs_prev_ci_hi.iloc[0]:.0f}]",
                                 v2_dm_p_vs_prev=r2.dm_p_vs_prev.iloc[0],
                                 v2_mae_reduction_vs_A0_pct=r2.mae_reduction_vs_A0_pct.iloc[0],
                                 v2_dm_p=r2.dm_p_vs_A0.iloc[0]))
    return pd.DataFrame(rows)


def elasticity_top() -> pd.DataFrame:
    e1 = pd.read_parquet(V1 / "elasticity.parquet")
    e2 = pd.read_parquet(C.OUT / "elasticity.parquet")
    # v1 "Restaurants & Cafes" (restaurants-only W3 + scaled history) is compared with the harmonised v2 sector
    e1 = e1.assign(dimension_value=e1.dimension_value.replace({v: k for k, v in C.V1_SECTOR_NAME.items()}))
    k = ["freq", "dimension_type", "dimension_value", "effect"]
    j = e2.merge(e1[k + ["uplift_pct", "uplift_ci_lo_pct", "uplift_ci_hi_pct", "q_value_bh"]], on=k, how="outer",
                 suffixes=("_v2", "_v1"))
    j["change_pp"] = j.uplift_pct_v2 - j.uplift_pct_v1
    nat = j[j.dimension_type == "national"]
    top_keys = set()
    for src in ("uplift_pct_v1", "uplift_pct_v2"):
        w = j[(j.freq == "W") & (j.dimension_type != "national")].dropna(subset=[src])
        top_keys |= set(map(tuple, w.reindex(w[src].abs().sort_values(ascending=False).index).head(12)[k].values))
    top = j[j[k].apply(tuple, axis=1).isin(top_keys)]
    cols = k + ["uplift_pct_v1", "uplift_pct_v2", "change_pp", "uplift_ci_lo_pct_v2", "uplift_ci_hi_pct_v2",
                "q_value_bh_v1", "q_value_bh_v2"]
    out = pd.concat([nat.assign(block="national"), top.assign(block="top_weekly_sector_city")])
    return out[["block"] + cols].sort_values(["block", "freq", "dimension_value", "effect"])


def peaks() -> tuple[pd.DataFrame, pd.DataFrame]:
    p1 = pd.read_parquet(V1 / "peak_weeks.parquet")
    p2 = pd.read_parquet(C.OUT / "peak_weeks.parquet")
    c1 = p1.peak_type.value_counts().rename("v1")
    c2 = p2.peak_type.value_counts().rename("v2")
    counts = pd.concat([c1, c2], axis=1).fillna(0).astype(int)
    counts.loc["TOTAL is_peak"] = [int(p1.is_peak.sum()), int(p2.is_peak.sum())]
    counts.loc["TOTAL is_trough"] = [int(p1.is_trough.sum()), int(p2.is_trough.sum())]
    for lo, hi, lab in (("2020-08-02", "2026-12-13", "observed span"), ("2026-12-14", "2027-12-31", "future")):
        m1 = p1.week_start.between(lo, hi)
        m2 = p2.week_start.between(lo, hi)
        counts.loc[f"is_peak ({lab})"] = [int(p1[m1].is_peak.sum()), int(p2[m2].is_peak.sum())]
    counts = counts.reset_index().rename(columns={"index": "peak_type"})
    j = p1.merge(p2, on="week_start", suffixes=("_v1", "_v2"))
    ch = j[(j.is_peak_v1 != j.is_peak_v2) | (j.is_trough_v1 != j.is_trough_v2) | (j.peak_type_v1 != j.peak_type_v2)]
    ch = ch[["week_start", "peak_type_v1", "peak_type_v2", "is_peak_v1", "is_peak_v2", "is_trough_v1", "is_trough_v2",
             "expected_uplift_v1", "expected_uplift_v2", "expected_uplift_ci_lo_v2", "components_v1", "components_v2"]]
    return counts, ch


def main():
    DST.mkdir(parents=True, exist_ok=True)
    holdout().to_csv(DST / "holdout_mase.csv", index=False)
    best_models().to_csv(DST / "best_models.csv", index=False)
    ablation_headline().to_csv(DST / "ablation_headline.csv", index=False)
    elasticity_top().to_csv(DST / "elasticity_top.csv", index=False)
    counts, ch = peaks()
    counts.to_csv(DST / "peak_counts.csv", index=False)
    ch.to_csv(DST / "peak_changes.csv", index=False)


if __name__ == "__main__":
    main()
