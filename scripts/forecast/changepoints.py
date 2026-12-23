"""Changepoints on residuals of the best model (task 6) -> changepoints.parquet (A7; reviewed by A7v2).

The best model (best_models.json) is refitted on ALL data and its one-step-ahead residuals
(log scale; SARIMAX: Kalman innovations, direct models: k=1 in-sample residuals) are scanned:
  * kind='mean_shift': PELT (ruptures, l2 cost, min_size=3) on robust-standardized residuals. A shift in
    the mean of one-step errors = a stretch where the model systematically under/over-predicts,
    i.e. a growth-regime change the model only slowly absorbs.
    Penalty = 3*log(n) (BIC-like, conservative); sensitivity over 2..5*log(n) is recorded.
  * kind='variance_shift': PELT with the 'normal' cost (mean+variance) = volatility regime changes.
  * kind='impulse': single periods with |standardized residual| > 3 (one-off level surprises).
  tier='confirmed' at the main penalty / |z|>3; tier='candidate' at 2*log(n) / 2.5<|z|<=3.
magnitude_pct = exp(mean after - mean before) - 1 for shifts, exp(residual) - 1 for impulses.
A7v2 review: method kept. Note for readers: the best models difference the data (d=1, and D=1
for monthly SARIMAX), so a permanent LEVEL shift shows up as an impulse (monthly: often followed by
an opposite impulse 12 months later), not as a mean shift; `paired_impulse_12m` marks such pairs.
NO attribution to laws/regulations here (a later agent does that).
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import json

import numpy as np
import pandas as pd
import ruptures as rpt

import common as C
import registry as G


def residuals(tid, name):
    ts = G.target_series(tid)
    fac, _ = G.factory(tid, name)
    ly = G.log_y(tid)
    cal, freq, pulse = ts["cal"], ts["freq"], ts["pulse"]
    mdl = fac()
    if hasattr(mdl, "learner"):
        mdl.fit(ly, cal, ks=[1])
        m, cols, *_ = mdl.models[1]
        f, z, bad = mdl._design(ly, cal, 1)
        ok = f.notna().all(axis=1) & z.notna() & ~bad
        r = pd.Series(z[ok].values - m.predict(f[ok][cols].values), index=f.index[ok])
    else:
        mdl.fit(ly, cal)
        r = mdl.res.resid
        burn = 13 if freq == "M" else 2  # differencing burn-in
        r = r.iloc[burn:]
        if freq == "M":
            r[r.index.isin(pulse)] = np.nan
    return r.dropna(), freq


def detect(tid, name, pen_mult=3.0):
    r, freq = residuals(tid, name)
    z = ((r - r.median()) / (1.4826 * (r - r.median()).abs().median())).values  # robust standardization
    n = len(z)
    rows = []
    sens = {}
    for model, kind in (("l2", "mean_shift"), ("normal", "variance_shift")):
        algo = rpt.Pelt(model=model, min_size=(12 if freq == "M" else 26) if model == "normal" else 3, jump=1).fit(z.reshape(-1, 1))
        sens[kind] = {m: len(algo.predict(pen=m * np.log(n))) - 1 for m in (2, 3, 4, 5)}
        confirmed = set(algo.predict(pen=pen_mult * np.log(n))[:-1])
        cand = sorted(set(algo.predict(pen=2 * np.log(n))[:-1]) | confirmed)
        edges = [0] + cand + [n]
        for i, b in enumerate(cand):
            before, after = r.iloc[edges[i]:b], r.iloc[b:edges[i + 2]]
            seg = dict(segment_before=f"{before.index.min():%Y-%m-%d}..{before.index.max():%Y-%m-%d}",
                       segment_after=f"{after.index.min():%Y-%m-%d}..{after.index.max():%Y-%m-%d}",
                       tier="confirmed" if b in confirmed else "candidate")
            if kind == "mean_shift":
                d = after.mean() - before.mean()
                se = np.sqrt(before.var() / len(before) + after.var() / len(after))
                rows.append(dict(kind=kind, period_start=r.index[b], magnitude_log=d, magnitude_pct=100 * (np.exp(d) - 1),
                                 score=abs(d) / se if se > 0 else np.nan, **seg))
            else:  # magnitude = % change in residual s.d. (volatility regime)
                ratio = after.std() / before.std()
                f = ratio ** 2 if ratio >= 1 else 1 / ratio ** 2
                rows.append(dict(kind=kind, period_start=r.index[b], magnitude_log=np.log(ratio),
                                 magnitude_pct=100 * (ratio - 1), score=f, **seg))
    zs = pd.Series(z, index=r.index)
    for i in np.where(np.abs(z) > 2.5)[0]:
        t = r.index[i]
        lag = (t + pd.DateOffset(months=12)) if freq == "M" else (t + pd.Timedelta(weeks=52))
        paired = bool(lag in zs.index and abs(zs[lag]) > 2.0 and np.sign(zs[lag]) == -np.sign(z[i]))
        rows.append(dict(kind="impulse", period_start=t, magnitude_log=r.iloc[i],
                         magnitude_pct=100 * (np.exp(r.iloc[i]) - 1), score=abs(z[i]),
                         segment_before="", segment_after="", tier="confirmed" if abs(z[i]) > 3 else "candidate",
                         paired_impulse_12m=paired))
    out = pd.DataFrame(rows)
    if out.empty:
        out = pd.DataFrame(columns=["kind", "period_start", "magnitude_log", "magnitude_pct", "score"])
    if "paired_impulse_12m" not in out:
        out["paired_impulse_12m"] = False
    out["series_id"] = tid
    out["freq"] = freq
    out["model"] = name
    out["method"] = (f"ruptures PELT on robust-standardized one-step residuals: l2 (mean, min_size=3) and normal "
                     f"(mean+variance, min_size=12 months / 26 weeks); confirmed pen={pen_mult}*log(n), candidate pen=2*log(n); "
                     "impulses |z|>3 confirmed, 2.5-3 candidate; variance_shift magnitude = % change in residual s.d.")
    out["pen_sensitivity"] = json.dumps(sens)
    out["resid_window"] = f"{r.index.min():%Y-%m-%d}..{r.index.max():%Y-%m-%d}"
    return out, r


def main():
    best = json.loads((C.OUT / "best_models.json").read_text())
    outs, resid = [], {}
    for tid in ["national_monthly", "national_weekly"]:
        o, r = detect(tid, best[tid])
        outs.append(o)
        resid[tid] = r
    cp = pd.concat(outs, ignore_index=True).sort_values(["series_id", "period_start"])
    cp["period_start"] = pd.to_datetime(cp.period_start).astype("datetime64[ms]")
    cp["paired_impulse_12m"] = cp.paired_impulse_12m.fillna(False).astype(bool)
    cp.to_parquet(C.OUT / "changepoints.parquet", index=False)
    pd.concat({k: v for k, v in resid.items()}, names=["series_id", "period_start"]).rename("resid_log").reset_index() \
        .to_parquet(C.OUT / "best_model_residuals.parquet", index=False)
    return cp


if __name__ == "__main__":
    pd.set_option("display.width", 220)
    print(main().round(3).to_string())
