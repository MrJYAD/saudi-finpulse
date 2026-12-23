"""Forecast models with one interface, used for monthly (m=12) and weekly (m=52) targets.
(A7; reviewed by A7v2: no leakage found in the model code. v2 changes: LightGBM single-threaded and
deterministic; `pulse` lists are per target (COVID months + flagged outliers).)

All models work on log(value). Every model exposes
    fit(ly_train, cal)                 -> self   (ly_train: log series up to fit end, NaN = masked)
    predict(ly_upto_origin, origin, ks) -> DataFrame[k, target, q10, q50, q90] (log scale)
`predict` may be called with an origin later than the fit end: parameters stay frozen
and only the state/features are updated with data <= origin (used for the holdout).

Leakage rules enforced here:
  * calendar features are deterministic (A3 calendar), so their future values are known;
  * direct models for lead k only use observations at <= t-k (and t-m, m >= k);
  * scalers / ridge penalty / LightGBM fit inside the training window only;
  * prediction intervals of direct models come from inner time-series-CV residuals
    computed on the training window only.
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.exponential_smoothing.ets import ETSModel
from statsmodels.tsa.statespace.sarimax import SARIMAX

import common as C


def _off(freq):
    return (lambda n: pd.DateOffset(months=n)) if freq == "M" else (lambda n: pd.Timedelta(weeks=n))


def _targets(origin, ks, freq):
    o = _off(freq)
    return [origin + o(k) for k in ks]


def _impute_pulse(ly: pd.Series, pulse, m: int) -> pd.Series:
    """For models that cannot take NaN: masked pulse months -> ly[t-m] + mean YoY of the
    two months either side of the window. Only used by ETS."""
    ly = ly.copy()
    pulse = [p for p in pulse if p in ly.index]
    if not pulse:
        return ly.interpolate(limit_direction="both")
    lo, hi = min(pulse), max(pulse)
    o = pd.DateOffset(months=1) if m == 12 else pd.Timedelta(weeks=1)
    yoy = ly - ly.shift(m)
    nb = [lo - o, lo - 2 * o, hi + o, hi + 2 * o]
    g = np.nanmean([yoy.get(x, np.nan) for x in nb])
    for p in pulse:
        base = ly.get(p - (pd.DateOffset(months=m) if m == 12 else pd.Timedelta(weeks=m)), np.nan)
        ly[p] = base + g
    return ly.interpolate(limit_direction="both")


# --------------------------------------------------------------------------- #
class SNaive:
    name = "snaive"

    def __init__(self, freq="M", pulse=()):
        self.freq, self.m, self.pulse = freq, (12 if freq == "M" else 52), pd.DatetimeIndex(pulse)

    def fit(self, ly, cal=None):
        lag = ly.shift(self.m)
        d = (ly - lag).dropna()
        bad = d.index.isin(self.pulse) | pd.DatetimeIndex(d.index - _off(self.freq)(self.m)).isin(self.pulse)
        d = d[~bad]
        c = d - d.median()
        self.q10, self.q90 = np.quantile(c, 0.1), np.quantile(c, 0.9)
        return self

    def predict(self, ly, origin, ks):
        rows = []
        ly = ly.loc[:origin]  # A7v2: never read past the origin (A7 read the full series; leak if k > m)
        for k, t in zip(ks, _targets(origin, ks, self.freq)):
            b = ly.get(t - _off(self.freq)(self.m), np.nan)
            rows.append((k, t, b + self.q10, b, b + self.q90))
        return pd.DataFrame(rows, columns=["k", "target", "q10", "q50", "q90"])


# --------------------------------------------------------------------------- #
class ETS:
    name = "ets"

    def __init__(self, freq="M", pulse=()):
        self.freq, self.pulse = freq, pd.DatetimeIndex(pulse)
        self.seasonal = "add" if freq == "M" else None
        self.sp = 12 if freq == "M" else None

    def _model(self, ly):
        x = _impute_pulse(ly, self.pulse, 12 if self.freq == "M" else 52)
        x = x.copy()
        x.index = pd.DatetimeIndex(x.index, freq="MS" if self.freq == "M" else "7D")
        return ETSModel(x, error="add", trend="add", damped_trend=True, seasonal=self.seasonal,
                        seasonal_periods=self.sp)

    def fit(self, ly, cal=None):
        self.res = self._model(ly).fit(disp=False, maxiter=2000)
        return self

    def predict(self, ly, origin, ks):
        r = self._model(ly.loc[:origin]).smooth(self.res.params)
        n = max(ks)
        fc = r.get_prediction(start=len(r.model.endog), end=len(r.model.endog) + n - 1)
        sf = fc.summary_frame(alpha=0.2)
        rows = []
        for k, t in zip(ks, _targets(origin, ks, self.freq)):
            row = sf.iloc[k - 1]
            rows.append((k, t, row["pi_lower"], row["mean"], row["pi_upper"]))
        return pd.DataFrame(rows, columns=["k", "target", "q10", "q50", "q90"])


# --------------------------------------------------------------------------- #
class SarimaxCal:
    """(S)ARIMA(X) on log value with deterministic calendar regressors.
    covid='mask' -> pulse months set to NaN (Kalman filter skips them);
    covid='dummy' -> one pulse dummy per pulse month."""

    def __init__(self, cols, freq="M", order=(0, 1, 1), sorder=(0, 1, 1, 12), covid="mask",
                 pulse=(), extra_steps=(), name=None):
        self.cols, self.freq, self.order, self.sorder = list(cols), freq, order, sorder
        self.covid, self.pulse, self.extra_steps = covid, pd.DatetimeIndex(pulse), list(extra_steps)
        self.name = name or "sarimax"

    def _exog(self, cal, idx):
        X = cal.reindex(idx)[self.cols].astype(float).copy() if self.cols else pd.DataFrame(index=idx)
        if self.covid == "dummy":
            for p in self.pulse:
                X[f"pulse_{p:%Y%m}"] = (idx == p).astype(float)
        for s in self.extra_steps:
            X[f"step_{s:%Y%m}"] = (idx >= s).astype(float)
        return X

    def _endog(self, ly):
        y = ly.copy()
        if self.covid == "mask":
            y[y.index.isin(self.pulse)] = np.nan
        y.index = pd.DatetimeIndex(y.index, freq="MS" if self.freq == "M" else "7D")
        return y

    def fit(self, ly, cal):
        y = self._endog(ly)
        X = self._exog(cal, y.index)
        obs = y.notna()
        keep = [c for c in X.columns if X.loc[obs, c].std() > 1e-9]
        self.keep = keep
        Xk = X[keep] if keep else None
        mod = SARIMAX(y, exog=Xk, order=self.order, seasonal_order=self.sorder,
                      enforce_stationarity=False, enforce_invertibility=False)
        self.res = mod.fit(disp=False, maxiter=200)
        self.cal = cal
        return self

    def predict(self, ly, origin, ks):
        y = self._endog(ly.loc[:origin])
        X = self._exog(self.cal, y.index)
        res = self.res
        if len(y) != self.res.nobs or y.index[-1] != self.res.model._index[-1]:
            res = self.res.apply(y, exog=X[self.keep] if self.keep else None, refit=False)
        n = max(ks)
        fidx = pd.DatetimeIndex(_targets(origin, list(range(1, n + 1)), self.freq))
        Xf = self._exog(self.cal, fidx)
        fc = res.get_forecast(steps=n, exog=Xf[self.keep] if self.keep else None)
        mu, ci = fc.predicted_mean.values, fc.conf_int(alpha=0.2).values
        rows = [(k, t, ci[k - 1, 0], mu[k - 1], ci[k - 1, 1]) for k, t in zip(ks, _targets(origin, ks, self.freq))]
        return pd.DataFrame(rows, columns=["k", "target", "q10", "q50", "q90"])


def select_sarima_order(ly, cal, freq="M", pulse=()):
    """Small AIC grid on the INITIAL training window only (no peeking at test folds)."""
    best = None
    grid = []
    for p in (0, 1, 2):
        for q in (0, 1, 2):
            for P in (0, 1):
                for Q in (0, 1):
                    grid.append(((p, 1, q), (P, 1, Q, 12)))
    out = []
    for o, so in grid:
        try:
            m = SarimaxCal([], freq, o, so, "mask", pulse).fit(ly, cal)
            aic = m.res.aic
        except Exception:  # noqa: BLE001
            continue
        out.append((o, so, aic))
        if best is None or aic < best[2]:
            best = (o, so, aic)
    return best, pd.DataFrame(out, columns=["order", "seasonal_order", "aic"])


# --------------------------------------------------------------------------- #
class Direct:
    """Direct multi-horizon regression (one model per lead k).

    Monthly ('yoy' design): target z_t = ly_t - ly_{t-12}; features = anchor YoY momentum at
    T=t-k, calendar deltas (cal_t - cal_{t-12}) and the anchor's own calendar deltas (so the
    model can de-contaminate the momentum term).
    Weekly ('anchor' design): target z_t = ly_t - mean(ly_{T-3..T}); features = momentum,
    last year's corresponding move, calendar of target minus anchor (this year and last year).
    """

    def __init__(self, cols, learner="ridge", freq="M", covid="mask", pulse=(), breaks=(), name=None):
        self.cols, self.learner, self.freq, self.covid = list(cols), learner, freq, covid
        self.pulse, self.breaks = pd.DatetimeIndex(pulse), list(breaks)
        self.m = 12 if freq == "M" else 52
        self.name = name or learner

    # ----- design --------------------------------------------------------- #
    def _design(self, ly, cal, k):
        idx = cal.index
        ly = ly.reindex(idx)
        cal = cal[self.cols].astype(float) if self.cols else pd.DataFrame(index=idx)
        m = self.m
        f = pd.DataFrame(index=idx)
        P = pd.Series(idx.isin(self.pulse).astype(float), index=idx)
        if self.freq == "M":
            zz = ly - ly.shift(m)
            target = zz
            f["z_anchor"] = zz.shift(k)
            f["zbar3_anchor"] = zz.rolling(3).mean().shift(k)
            for c in cal.columns:
                dc = cal[c] - cal[c].shift(m)
                f[c + "_d"] = dc
                f[c + "_da"] = dc.rolling(3).mean().shift(k)
            flags = {"tgt": P, "base": P.shift(m), "anc": P.rolling(3).max().shift(k),
                     "ancb": P.rolling(3).max().shift(k + m)}
        else:
            anc = ly.rolling(4).mean().shift(k)
            target = ly - anc
            f["mom4"] = (ly - ly.shift(4)).shift(k)
            f["mom13"] = (ly.rolling(4).mean() - ly.rolling(4).mean().shift(13)).shift(k)
            f["seas_move"] = ly.shift(m) - ly.rolling(4).mean().shift(k + m)
            for c in cal.columns:
                ca = cal[c].rolling(4).mean().shift(k)
                f[c + "_d"] = cal[c] - ca
                f[c + "_dly"] = cal[c].shift(m) - cal[c].rolling(4).mean().shift(k + m)
            flags = {"tgt": P, "base": P.shift(m), "anc": P.rolling(4).max().shift(k),
                     "ancb": P.rolling(4).max().shift(k + m)}
        flagdf = pd.DataFrame(flags).fillna(0)
        if self.covid == "dummy":
            for p in self.pulse:
                f[f"cov_tgt_{p:%Y%m}"] = (idx == p).astype(float)
                f[f"cov_base_{p:%Y%m}"] = pd.Series((idx == p).astype(float), index=idx).shift(m).fillna(0)
            f["cov_anchor"] = flagdf[["anc", "ancb"]].max(axis=1)
            contaminated = pd.Series(False, index=idx)
        else:
            contaminated = flagdf.max(axis=1) > 0
        for b in self.breaks:  # data-vintage scheme break (spliced sector/city series)
            tb = pd.Series(idx >= b, index=idx)
            f[f"brk_{b:%Y%m}"] = (tb & ~tb.shift(m).fillna(False).astype(bool)).astype(float)
            f[f"brk_anc_{b:%Y%m}"] = (tb.shift(k).fillna(False).astype(bool) & ~tb.shift(k + m).fillna(False).astype(bool)).astype(float)
        return f, target, contaminated

    def _learner(self):
        if self.learner == "ridge":
            # penalty chosen by efficient LOO (GCV) inside the training window
            return make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 26)))
        import lightgbm as lgb
        # v2: single-threaded + deterministic (backtests run in parallel processes)
        return lgb.LGBMRegressor(n_estimators=300, learning_rate=0.03, num_leaves=7, min_child_samples=6,
                                 subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0,
                                 random_state=C.SEED, verbose=-1, n_jobs=1, deterministic=True,
                                 force_row_wise=True)

    def fit(self, ly, cal, ks=None):
        self.cal, self.fit_end = cal, ly.dropna().index.max()
        self.models = {}
        ks = ks or ([1, 2, 3, 4, 5, 6] if self.freq == "M" else list(range(1, 10)))
        for k in ks:
            f, y, bad = self._design(ly, cal, k)
            ok = f.notna().all(axis=1) & y.notna() & ~bad & (f.index <= self.fit_end)
            X, Y = f[ok], y[ok]
            mdl = self._learner().fit(X.values, Y.values)
            # inner time-series CV residuals for the 80% interval (training window only)
            res = []
            for tr, te in TimeSeriesSplit(n_splits=5).split(X):
                if len(tr) < 24:
                    continue
                mm = self._learner().fit(X.values[tr], Y.values[tr])
                res.extend(Y.values[te] - mm.predict(X.values[te]))
            res = np.asarray(res) if len(res) >= 10 else Y.values - mdl.predict(X.values)
            self.models[k] = (mdl, list(f.columns), np.quantile(res, 0.1), np.quantile(res, 0.9), int(ok.sum()))
        return self

    def predict(self, ly, origin, ks):
        lyo = ly.copy()
        lyo[lyo.index > origin] = np.nan
        rows = []
        for k, t in zip(ks, _targets(origin, ks, self.freq)):
            mdl, cols, r10, r90, _ = self.models[k]
            f, _, _ = self._design(lyo, self.cal, k)
            x = f.loc[[t], cols]
            if x.isna().any(axis=None):
                rows.append((k, t, np.nan, np.nan, np.nan))
                continue
            z = float(mdl.predict(x.values)[0])
            if self.freq == "M":
                base = lyo.get(t - pd.DateOffset(months=12))
            else:
                base = lyo.loc[:origin].iloc[-4:].mean()
            rows.append((k, t, base + z + r10, base + z, base + z + r90))
        return pd.DataFrame(rows, columns=["k", "target", "q10", "q50", "q90"])

    def coef_table(self, k):
        mdl, cols, *_ = self.models[k]
        if self.learner != "ridge":
            return pd.Series(mdl.feature_importances_, index=cols)
        sc, rg = mdl[0], mdl[-1]
        return pd.Series(rg.coef_ / sc.scale_, index=cols)
