"""Forecast-comparison tests that respect the dependence in pooled rolling-origin errors (A7v2).

A7's DM test pooled all (fold, h) rows and used a rectangular HAC with a fixed 2 lags, which
  (a) ignores the 8-step dependence of the weekly forecasts (h = 1..8 share an origin),
  (b) counts each target twice in the dense (4-week origin) design, and
  (c) can give a negative variance (patched by a fallback to the lag-0 variance).
Here:
  1. the loss differential is averaged per target period, so every target appears once;
  2. Diebold-Mariano with a Newey-West (Bartlett) long-run variance, lag L = max(H - 1, NW rule),
     capped at n // 3, Harvey-Leybourne-Newbold correction with h = L + 1, t(n - 1) reference;
  3. a moving-block bootstrap (block = L + 1) 95% CI for the % change in MAE;
  4. 'seasons improved': per Gregorian target year (one Ramadan/Eid season per year), how many
     years show a lower MAE -- a cluster-level sanity check that does not assume independence.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats


def nw_lag(n: int, horizons: int) -> int:
    rule = int(np.floor(4 * (n / 100) ** (2 / 9)))
    return int(max(0, min(max(horizons - 1, rule), n // 3)))


def lrv_bartlett(d: np.ndarray, L: int) -> float:
    d = np.asarray(d, float)
    n = len(d)
    e = d - d.mean()
    v = e @ e / n
    for j in range(1, L + 1):
        w = 1 - j / (L + 1)
        v += 2 * w * (e[j:] @ e[:-j]) / n
    return float(v)


def dm_test(d: np.ndarray, L: int) -> tuple[float, float]:
    """Two-sided DM p-value and statistic for mean(d) = 0 (d = loss_a - loss_b, time-ordered)."""
    d = np.asarray(d, float)
    n = len(d)
    if n < 5 or np.allclose(d, 0):
        return np.nan, np.nan
    v = lrv_bartlett(d, L)
    if v <= 0:
        return np.nan, np.nan
    dm = d.mean() / np.sqrt(v / n)
    h = L + 1
    corr = (n + 1 - 2 * h + h * (h - 1) / n) / n
    if corr > 0:
        dm *= np.sqrt(corr)
    return float(2 * stats.t.sf(abs(dm), df=n - 1)), float(dm)


def block_bootstrap_ratio(la: np.ndarray, lb: np.ndarray, block: int, B: int = 2000, seed: int = 7):
    """95% CI of sum(la)/sum(lb) - 1 (in %) by a moving-block bootstrap over the paired sequence."""
    la, lb = np.asarray(la, float), np.asarray(lb, float)
    n = len(la)
    if n < 5:
        return np.nan, np.nan
    block = max(1, min(block, n))
    rng = np.random.default_rng(seed)
    nb = int(np.ceil(n / block))
    starts = rng.integers(0, n - block + 1, size=(B, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(B, -1)[:, :n]
    r = 100 * (la[idx].sum(axis=1) / lb[idx].sum(axis=1) - 1)
    return float(np.percentile(r, 2.5)), float(np.percentile(r, 97.5))


def compare(df: pd.DataFrame, col_a: str, col_b: str, horizons: int, cluster: pd.Series | None = None) -> dict:
    """df: one row per forecast with target_date and the two loss columns (same forecast pairs).
    Returns n_forecasts, n_targets, MAE change %, DM p, bootstrap CI and the cluster win count."""
    g = df.groupby("target_date")
    la, lb = g[col_a].mean().sort_index(), g[col_b].mean().sort_index()
    d = (la - lb).values
    n = len(d)
    L = nw_lag(n, horizons)
    p, stat = dm_test(d, L)
    lo, hi = block_bootstrap_ratio(la.values, lb.values, L + 1)
    out = dict(n_forecasts=len(df), n_targets=n, nw_lag=L, mae_change_pct=100 * (la.sum() / lb.sum() - 1),
               dm_p=p, dm_stat=stat, mae_change_ci_lo=lo, mae_change_ci_hi=hi)
    if cluster is not None:
        cl = cluster.reindex(la.index) if isinstance(cluster, pd.Series) else pd.Series(cluster, index=la.index)
        w = pd.DataFrame({"a": la, "b": lb, "c": cl.values}).groupby("c")[["a", "b"]].sum()
        out["clusters_improved"] = int((w.a < w.b).sum())
        out["n_clusters"] = int(len(w))
    # indicative only (assumes independent targets)
    out["wilcoxon_p"] = (float(stats.wilcoxon(la.values, lb.values).pvalue)
                         if n >= 5 and not np.allclose(d, 0) else np.nan)
    return out
