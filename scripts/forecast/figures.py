"""Figures for the R2 module -> reports/figures/forecast/ (PNG; plotly HTML where hover helps).

Palette: reference categorical slots in fixed order (blue, orange, aqua, ...), blue<->red
diverging with a gray midpoint for signed uplifts. One y-axis per chart.
A7v2: six ablation levels (+school holidays, +official Eid windows), new calendar components,
figure 10 (sector splice methods, AUDIT-B D2) and figure 11 (holdout MASE, v1 vs v2).
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _P

_sys.path.insert(0, str(_P(__file__).resolve().parent))  # python -I drops the script dir

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

import common as C  # noqa: E402

S = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
DIV = LinearSegmentedColormap.from_list("div", ["#ec4647", "#efefef", "#257de0"])
plt.rcParams.update({"font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 130,
                     "axes.titleweight": "bold", "axes.titlesize": 11, "lines.linewidth": 2})
F = C.FIG
O = C.OUT


def save(fig, name):
    fig.tight_layout()
    fig.savefig(F / f"{name}.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def ramadan_spans(start, end):
    d = C.cal_daily()
    d = d[(d.date >= start) & (d.date <= end) & d.is_ramadan]
    g = (d.date.diff() != pd.Timedelta(days=1)).cumsum()
    return [(x.date.min(), x.date.max()) for _, x in d.groupby(g)]


# 1 ------------------------------------------------------------------------- #
def fig_history():
    y = C.national_monthly()
    y = y[y.index >= "2016-01-01"] / 1000
    fig, ax = plt.subplots(figsize=(10, 4))
    for a, b in ramadan_spans(y.index.min(), y.index.max() + pd.offsets.MonthEnd()):
        ax.axvspan(a, b, color=S[3], alpha=0.25, lw=0)
    ax.axvspan(pd.Timestamp("2020-03-01"), pd.Timestamp("2020-06-30"), color=INK2, alpha=0.12, lw=0)
    ax.plot(y.index, y.values, color=S[0])
    ax.text(pd.Timestamp("2020-03-15"), y.max() * 0.95, "COVID pulse\n(masked)", color=INK2, fontsize=8)
    ax.text(pd.Timestamp("2016-07-01"), y.max() * 0.95, "shaded = Ramadan", color=INK2, fontsize=8)
    ax.set_title("National POS spending, monthly (SAR bn) - Ramadan drifts ~11 days earlier every year")
    ax.set_ylabel("SAR bn / month")
    save(fig, "01_national_pos_history")
    fh = go.Figure(go.Scatter(x=y.index, y=y.values, mode="lines", line=dict(color=S[0], width=2),
                              hovertemplate="%{x|%b %Y}: %{y:.1f} SAR bn<extra></extra>"))
    for a, b in ramadan_spans(y.index.min(), y.index.max() + pd.offsets.MonthEnd()):
        fh.add_vrect(x0=a, x1=b, fillcolor=S[3], opacity=0.25, line_width=0)
    fh.update_layout(title="National POS spending (SAR bn/month); shaded = Ramadan", template="simple_white",
                     hovermode="x unified")
    fh.write_html(F / "01_national_pos_history.html", include_plotlyjs="cdn")


# 2 ------------------------------------------------------------------------- #
def fig_ablation():
    a = pd.read_csv(O / "ablation.csv")
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4), sharey=False)
    panels = [("national_monthly", "sarimax", "mask", "quarterly"), ("national_weekly", "ridge", "exclude", "dense_4w")]
    levels = list(C.ABLATIONS)
    for ax, (tid, learner, cov, design) in zip(axes, panels):
        g = a[(a.target_id == tid) & (a.learner == learner) & (a.covid == cov) & (a.fold_design == design)]
        for j, (sub, col) in enumerate([("normal", S[0]), ("ramadan_eid", S[1]), ("all", INK2)]):
            s_ = g[g.subset == sub].set_index("ablation").reindex(levels)
            x = np.arange(len(levels)) + (j - 1) * 0.22
            ax.vlines(x, 0, s_.mase, color=col, lw=2)
            nt = int(s_.n_targets.dropna().iloc[0]) if s_.n_targets.notna().any() else 0
            lab = {"normal": "normal periods", "ramadan_eid": "Ramadan/Eid periods", "all": "all"}[sub]
            ax.plot(x, s_.mase, "o", color=col, ms=8, label=f"{lab} (n={nt})")
            if sub == "ramadan_eid":  # selective direct labels: the subset the calendar terms are for
                off = 0.03 * float(g.mase.max())
                for xi, v in zip(x, s_.mase):
                    ax.text(xi, v + off, f"{v:.2f}", ha="center", fontsize=7, color=INK)
        tick = {"A0_none": "none", "A1_gregorian": "+Gregorian", "A2_+hijri": "+Hijri/\nRamadan",
                "A3_+payday": "+payday/\nback-to-school", "A4_+school": "+school\nholidays",
                "A5_+official": "+official\nEid windows"}
        ax.set_xticks(range(len(levels)), [tick.get(l, C.ABLATION_LABEL[l]) for l in levels], fontsize=7)
        ax.set_ylabel("backtest MASE (lower is better)")
        ax.set_title(f"{'Monthly' if tid.endswith('monthly') else 'Weekly'} national, {learner.upper()} "
                     f"({'quarterly origins' if design == 'quarterly' else '4-week origins'})", fontsize=10)
        ax.set_ylim(0, None)
        ax.legend(frameon=False, fontsize=7, loc="upper right")
    fig.suptitle("Calendar ablation: each step adds a feature group (nested)", fontweight="bold", fontsize=11)
    save(fig, "02_calendar_ablation")


# 3 ------------------------------------------------------------------------- #
def fig_fan():
    best = json.loads((O / "best_models.json").read_text())["national_monthly"]
    H = pd.read_parquet(O / "holdout_predictions.parquet")
    H = H[(H.target_id == "national_monthly") & (H.model == best) & (H["mode"] == "static_path")]
    Fc = pd.read_parquet(O / "forecast_next.parquet")
    Fc = Fc[Fc.target_id == "national_monthly"]
    y = C.national_monthly()
    y = y[y.index >= "2023-01-01"] / 1000
    fig, ax = plt.subplots(figsize=(10, 4.2))
    for a, b in ramadan_spans(pd.Timestamp("2023-01-01"), pd.Timestamp("2027-05-31")):
        ax.axvspan(a, b, color=S[3], alpha=0.22, lw=0)
    ax.plot(y.index, y.values, color=INK, lw=1.6, label="actual")
    ax.fill_between(H.target_date, H.p10 / 1000, H.p90 / 1000, color=S[0], alpha=0.2, lw=0)
    ax.plot(H.target_date, H.p50 / 1000, color=S[0], ls="--", label="holdout: 12-month path from the Nov-2025 origin (80% band)")
    ax.fill_between(Fc.period_start, Fc.p10 / 1000, Fc.p90 / 1000, color=S[1], alpha=0.25, lw=0)
    ax.plot(Fc.period_start, Fc.p50 / 1000, color=S[1], marker="o", ms=4, label="next 6 months (80% band)")
    ax.set_title(f"National POS fan chart - best model {best} (shaded = Ramadan)")
    ax.set_ylabel("SAR bn / month")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    save(fig, "03_fan_chart_national")
    fh = go.Figure()
    fh.add_trace(go.Scatter(x=y.index, y=y.values, name="actual", line=dict(color=INK, width=2)))
    for d, col, nm in ((H.rename(columns={"target_date": "period_start"}), S[0], "holdout path"), (Fc, S[1], "next 6 months")):
        fh.add_trace(go.Scatter(x=list(d.period_start) + list(d.period_start[::-1]),
                                y=list(d.p90 / 1000) + list(d.p10[::-1] / 1000), fill="toself", fillcolor=col,
                                opacity=0.2, line=dict(width=0), name=nm + " 80%", hoverinfo="skip"))
        fh.add_trace(go.Scatter(x=d.period_start, y=d.p50 / 1000, name=nm, line=dict(color=col, width=2, dash="dash")))
    fh.update_layout(title="National POS fan chart (SAR bn/month)", template="simple_white", hovermode="x unified")
    fh.write_html(F / "03_fan_chart_national.html", include_plotlyjs="cdn")


# 4 ------------------------------------------------------------------------- #
def fig_regime_box():
    p = pd.read_parquet(O / "backtest_predictions.parquet")
    p = p[(p.target_id == "national_monthly")]
    best = json.loads((O / "best_models.json").read_text())["national_monthly"]
    cov = best.split("|")[2] if "|" in best else "mask"
    lvl = best.split("|")[1] if "|" in best else "A4_+school"
    models = ["snaive", "ets", f"sarimax|A0_none|{cov}", best, "ridge|A4_+school|mask", "lgbm|A4_+school|mask"]
    labels = ["seasonal\nnaive", "ETS", "SARIMA\n(no calendar)", f"best\n{best.split('|')[0]} {C.ABLATION_LABEL.get(lvl, '')}",
              "Ridge\n+calendar (A4)", "LightGBM\n+calendar (A4)"]
    p["ape"] = 100 * (p.p50 - p.y).abs() / p.y
    fig, ax = plt.subplots(figsize=(10, 4.2))
    for j, (flag, col, lab) in enumerate([(0, S[0], "normal months"), (1, S[1], "Ramadan/Eid months")]):
        data = [p[(p.model == m) & (p.is_ramadan_eid == flag)].ape.values for m in models]
        bp = ax.boxplot(data, positions=np.arange(len(models)) + (j - 0.5) * 0.35, widths=0.3, patch_artist=True,
                        showfliers=True, medianprops=dict(color=INK), flierprops=dict(markersize=3))
        for b in bp["boxes"]:
            b.set(facecolor=col, alpha=0.55, edgecolor=col)
        ax.plot([], [], "s", color=col, alpha=0.6, label=lab)
    ax.set_xticks(range(len(models)), labels, fontsize=8)
    ax.set_ylabel("absolute % error (backtest, h=1..3)")
    ax.set_title("Error by regime: calendar terms mainly fix Ramadan/Eid months")
    ax.legend(frameon=False, fontsize=8)
    save(fig, "04_error_by_regime")


# 5 ------------------------------------------------------------------------- #
def fig_elasticity():
    e = pd.read_parquet(O / "elasticity.parquet")
    e = e[e.freq == "W"]
    order = ["ramadan_days_1_19", "ramadan_last10", "eid_fitr", "post_eid_shawwal_5_14", "pre_adha_dhulhijjah_1_8",
             "eid_adha", "payday_week", "week_after_payday", "school_break_non_summer", "school_summer_break"]
    nice = ["Ramadan\nd1-19", "Ramadan\nlast 10", "Eid al-Fitr\nholiday", "post-Eid\n(Shawwal 5-14)",
            "pre-Adha\n(DhH 1-8)", "Eid al-Adha\nholiday", "salary\nweek", "week after\nsalary",
            "school break\n(non-summer)", "school\nsummer break"]
    for dt in ("sector", "city"):
        g = e[e.dimension_type.isin([dt, "national"])]
        piv = g.pivot_table(index="dimension_value", columns="effect", values="uplift_pct").reindex(columns=order)
        sig = g.pivot_table(index="dimension_value", columns="effect", values="q_value_bh").reindex(columns=order)
        piv = piv.sort_values("ramadan_last10", ascending=False)
        sig = sig.reindex(piv.index)
        v = np.clip(piv.values, -100, 100)
        fig, ax = plt.subplots(figsize=(12, 0.42 * len(piv) + 1.6))
        im = ax.imshow(v, cmap=DIV, vmin=-100, vmax=100, aspect="auto")
        for i in range(v.shape[0]):
            for j in range(v.shape[1]):
                q = sig.values[i, j]
                t = f"{piv.values[i, j]:+.0f}%" + ("" if q < 0.05 else " (ns)")
                ax.text(j, i, t, ha="center", va="center", fontsize=7, color=INK if abs(v[i, j]) < 70 else "white")
        ax.set_xticks(range(len(order)), nice, fontsize=8)
        ax.set_yticks(range(len(piv)), [("NATIONAL" if x == "Total" else x) for x in piv.index], fontsize=8)
        ax.grid(False)
        ax.set_title(f"Weekly calendar uplift by {dt} (per event day vs ordinary day; salary = whole week)\n"
                     "2020-08..2026-12, HAC OLS (t, small-sample corr.); (ns) = BH q >= 0.05; colour clipped at +/-100%")
        fig.colorbar(im, ax=ax, shrink=0.7, label="uplift %")
        save(fig, f"05_elasticity_weekly_{dt}")
        hov = [[f"{piv.index[i]} | {order[j]}: {piv.values[i, j]:+.1f}% (q={sig.values[i, j]:.3f})"
                for j in range(len(order))] for i in range(len(piv))]
        fh = go.Figure(go.Heatmap(z=v, x=[n.replace("\n", " ") for n in nice], y=list(piv.index), zmin=-100, zmax=100,
                                  colorscale=[[0, "#ec4647"], [0.5, "#efefef"], [1, "#257de0"]], text=hov,
                                  hoverinfo="text"))
        fh.update_layout(title=f"Weekly calendar uplift by {dt} (%)", template="simple_white")
        fh.write_html(F / f"05_elasticity_weekly_{dt}.html", include_plotlyjs="cdn")


# 6 ------------------------------------------------------------------------- #
def fig_peaks():
    p = pd.read_parquet(O / "peak_weeks.parquet")
    p = p[(p.week_start >= "2024-06-01") & p.pos_value_sar_mn.notna()]
    base = p.pos_value_sar_mn / (1 + p.observed_uplift)
    fig, ax = plt.subplots(figsize=(11, 4.2))
    ax.plot(p.week_start, p.pos_value_sar_mn / 1000, color=INK, lw=1.4, label="actual weekly POS")
    ax.plot(p.week_start, base / 1000, color=INK2, lw=1.2, ls=":", label="model baseline (no calendar events)")
    types = [("salary_week", S[0], "salary week"), ("ramadan_last10", S[1], "Ramadan last 10"),
             ("post_salary_week", S[2], "week after salary"), ("pre_eid_adha", S[6], "pre-Eid al-Adha"),
             ("summer_break", S[3], "school summer break"), ("school_break", S[4], "school break")]
    types = [t for t in types if (p.peak_type == t[0]).any()]
    for t, col, lab in types:
        q = p[p.peak_type == t]
        ax.plot(q.week_start, q.pos_value_sar_mn / 1000, "o", color=col, ms=8, mec="white", mew=1.5, label=lab)
    q = p[p.is_trough]
    ax.plot(q.week_start, q.pos_value_sar_mn / 1000, "v", color=S[7], ms=8, mec="white", mew=1.5, label="Eid holiday / post-Eid trough")
    ax.set_ylabel("SAR bn / week")
    ax.set_title("Peak-load weeks: salary weeks and Ramadan's last 10 nights carry the load (national weekly POS)")
    ax.legend(frameon=False, fontsize=8, ncol=3, loc="upper left")
    save(fig, "06_peak_weeks")
    fh = go.Figure()
    fh.add_trace(go.Scatter(x=p.week_start, y=p.pos_value_sar_mn / 1000, name="actual", line=dict(color=INK, width=2),
                            customdata=np.c_[p.peak_type, 100 * p.expected_uplift, 100 * p.observed_uplift],
                            hovertemplate="%{x|%d %b %Y}: %{y:.2f} SAR bn<br>%{customdata[0]}<br>expected %{customdata[1]:+.0f}%"
                                          " / observed %{customdata[2]:+.0f}%<extra></extra>"))
    fh.add_trace(go.Scatter(x=p.week_start, y=base / 1000, name="baseline", line=dict(color=INK2, dash="dot")))
    fh.update_layout(title="Weekly POS with calendar peaks", template="simple_white")
    fh.write_html(F / "06_peak_weeks.html", include_plotlyjs="cdn")


# 7 ------------------------------------------------------------------------- #
def fig_changepoints():
    r = pd.read_parquet(O / "best_model_residuals.parquet")
    cp = pd.read_parquet(O / "changepoints.parquet")
    fig, axes = plt.subplots(2, 1, figsize=(10, 5.5))
    for ax, sid in zip(axes, ["national_monthly", "national_weekly"]):
        x = r[r.series_id == sid]
        ax.axhline(0, color=INK2, lw=0.8)
        ax.vlines(x.period_start, 0, 100 * x.resid_log, color=S[0], lw=1.5 if sid.endswith("monthly") else 0.8)
        c = cp[cp.series_id == sid]
        for _, row in c[c.kind.isin(["mean_shift", "variance_shift"])].iterrows():
            ax.axvline(row.period_start, color=S[1] if row.kind == "mean_shift" else S[6], lw=1.5,
                       ls="--" if row.tier == "confirmed" else ":")
            ax.text(row.period_start, ax.get_ylim()[1] * 0.85,
                    f" {'mean' if row.kind == 'mean_shift' else 'sd'} {row.magnitude_pct:+.0f}%", color=INK, fontsize=7)
        for _, row in c[(c.kind == "impulse") & (c.tier == "confirmed")].iterrows():
            ax.plot(row.period_start, 100 * row.magnitude_log, "o", color=S[7], ms=6)
        ax.set_ylabel("one-step residual (%)")
        ax.set_title(f"{sid}: residuals of best model; orange = mean shift, violet = volatility shift\n(dashed = confirmed, dotted = candidate), red dot = |z|>3 impulse", fontsize=9)
    save(fig, "07_residual_changepoints")


# 8 ------------------------------------------------------------------------- #
def fig_cashless():
    d = pd.read_parquet(O / "cashless_scenarios.parquet")
    fig, ax = plt.subplots(figsize=(10, 4.2))
    names = {"value_pos": "value: POS vs ATM cash", "value_pos_ecom": "value: POS+mada e-com vs ATM cash",
             "count_pos": "count: POS tx vs ATM withdrawals"}
    for (b, lab), col in zip(names.items(), S[:3]):
        g = d[d.basis == b]
        o = g[g.scenario == "observed"]
        ax.plot(o.period_start, 100 * o.share, color=col, label=lab)
        t = g[g.scenario == "trend"]
        ax.fill_between(t.period_start, 100 * t.share_lo, 100 * t.share_hi, color=col, alpha=0.15, lw=0)
        for sc, ls in (("trend", "--"), ("slowdown", ":"), ("acceleration", "-.")):
            s = g[g.scenario == sc]
            ax.plot(s.period_start, 100 * s.share, color=col, ls=ls, lw=1.4)
            if b == "count_pos" and sc != "trend":
                continue  # the three count scenarios sit within 2 pts: one label avoids collisions
            ax.text(s.period_start.iloc[-1], 100 * s.share.iloc[-1], f" {sc} {100 * s.share.iloc[-1]:.0f}%", fontsize=7,
                    color=INK, va="center")
    ax.set_ylabel("card share of card+cash (12-mo rolling, %)")
    ax.set_ylim(0, 100)
    ax.set_xlim(pd.Timestamp("2016-01-01"), pd.Timestamp("2032-12-31"))
    ax.set_title("Cashless scenarios to 2030 (scenarios, not forecasts; ATM withdrawals = cash proxy)")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    save(fig, "08_cashless_scenarios")
    fh = go.Figure()
    for (b, lab), col in zip(names.items(), S[:3]):
        g = d[d.basis == b]
        for sc, dash in (("observed", "solid"), ("trend", "dash"), ("slowdown", "dot"), ("acceleration", "dashdot")):
            s = g[g.scenario == sc]
            fh.add_trace(go.Scatter(x=s.period_start, y=100 * s.share, name=f"{lab} - {sc}",
                                    line=dict(color=col, dash=dash, width=2)))
    fh.update_layout(title="Card share of card+cash (%), observed and scenarios", template="simple_white",
                     yaxis=dict(range=[0, 100]))
    fh.write_html(F / "08_cashless_scenarios.html", include_plotlyjs="cdn")


# 9 ------------------------------------------------------------------------- #
def fig_leaderboard():
    s = pd.read_csv(O / "backtest_summary.csv")
    h = pd.read_csv(O / "holdout_scores.csv")
    h = h[(h["mode"] == "rolling_frozen") & (h.subset == "all")]
    best = json.loads((O / "best_models.json").read_text())
    rows = []
    for tid, m in best.items():
        a = s[(s.target_id == tid) & (s.model == m)].mase.iloc[0]
        n = s[(s.target_id == tid) & (s.model == "snaive")].mase.iloc[0]
        hb = h[(h.target_id == tid) & (h.model == m)].mase
        hn = h[(h.target_id == tid) & (h.model == "snaive")].mase
        rows.append((tid, m, a, n, hb.iloc[0] if len(hb) else np.nan, hn.iloc[0] if len(hn) else np.nan))
    d = pd.DataFrame(rows, columns=["target", "model", "bt_best", "bt_snaive", "ho_best", "ho_snaive"]).sort_values("ho_best")
    fig, ax = plt.subplots(figsize=(9, 0.33 * len(d) + 1.5))
    yy = np.arange(len(d))
    ax.hlines(yy, d.ho_best, d.ho_snaive, color=GRID, lw=3)
    ax.plot(d.ho_snaive, yy, "o", color=S[1], ms=8, label="seasonal naive (holdout)")
    ax.plot(d.ho_best, yy, "o", color=S[0], ms=8, label="best backtest model (holdout)")
    ax.set_yticks(yy, [f"{t.replace('national_', 'NATIONAL ')}  [{m.split('|')[0]}{'+' + m.split('|')[1][:2] if '|' in m else ''}]"
                       for t, m in zip(d.target, d.model)], fontsize=8)
    ax.set_xlabel("holdout MASE (last 12 months / 52 weeks)")
    ax.set_title("Holdout accuracy per target: best model vs seasonal naive")
    ax.legend(frameon=False, fontsize=8)
    save(fig, "09_holdout_leaderboard")


# 10 ------------------------------------------------------------------------ #
def fig_splice():
    """AUDIT-B D2: pre-2024 sector level implied by each splice ratio, relative to the seam-year ratio."""
    t = pd.read_csv(O / "sector_splice_v2.csv")
    t = t[t.sector != "Restaurants, Cafes & Bakeries"].copy()  # composition fix, ratio ~1 by construction
    t = t.sort_values("a7_vs_seam_year_pct")
    yy = np.arange(len(t))
    fig, ax = plt.subplots(figsize=(9, 0.42 * len(t) + 1.6))
    se2 = 2 * t.seam_year_se_pct.values
    ax.barh(yy, 2 * se2, left=-se2, height=0.5, color=GRID, lw=0, label="seam-year ratio +/- 2 s.e.")
    ax.axvline(0, color=INK2, lw=0.8)
    for col, key, lab in ((S[1], "a7_vs_seam_year_pct", "A7 (17-month mean 2024-01..2025-05)"),
                          (S[0], "q1_vs_seam_year_pct", "2024-Q1 mean")):
        ax.plot(t[key], yy, "o", color=col, ms=8, mec="white", mew=1.5, label=lab)
    jf = 100 * (t.ratio_jan_feb_2024 / t.ratio_seam_year - 1)
    ax.plot(jf, yy, "D", color=S[2], ms=6, mec="white", mew=1.2, label="Jan-Feb 2024 mean")
    for y_, v in zip(yy, t.a7_vs_seam_year_pct):
        ax.text(v + (0.15 if v >= 0 else -0.15), y_ + 0.22, f"{v:+.1f}%", ha="left" if v >= 0 else "right",
                fontsize=7, color=INK)
    ax.set_yticks(yy, t.sector, fontsize=8)
    ax.set_xlabel("pre-2024 level vs the seam-year splice (%)")
    ax.set_title("Sector splice (AUDIT-B D2): A7's ratio overstated pre-2024 Furniture by ~1.4%\n"
                 "ratio W3/W1 measured on different windows, relative to the chosen seam-year ratio\n"
                 "(Restaurants omitted: its change is a definition fix, +15.8%, not a ratio choice)", fontsize=10)
    ax.legend(frameon=False, fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=2)
    save(fig, "10_sector_splice_methods")


# 11 ------------------------------------------------------------------------ #
def fig_v1_v2():
    d = pd.read_csv(O / "compare_v1_v2" / "holdout_mase.csv").sort_values("v2_mase_best")
    fig, ax = plt.subplots(figsize=(9, 0.33 * len(d) + 1.6))
    yy = np.arange(len(d))
    ax.hlines(yy, d.v1_mase_best, d.v2_mase_best, color=GRID, lw=3)
    ax.plot(d.v1_mase_best, yy, "o", color=INK2, ms=7, label="A7 v1 best model")
    ax.plot(d.v2_mase_best, yy, "o", color=S[0], ms=8, label="A7v2 best model")
    ax.plot(d.v2_mase_snaive, yy, "|", color=S[1], ms=12, mew=2, label="seasonal naive (v2 protocol)")
    ax.set_yticks(yy, [t.replace("national_", "NATIONAL ") for t in d.target_id], fontsize=8)
    ax.set_xlabel("holdout MASE (last 12 months / 52 weeks; lower is better)")
    ax.set_title("Holdout accuracy, A7 (v1) vs A7v2", fontsize=10)
    ax.legend(frameon=False, fontsize=7, loc="lower right")
    save(fig, "11_holdout_v1_vs_v2")


def main():
    for f in (fig_history, fig_ablation, fig_fan, fig_regime_box, fig_elasticity, fig_peaks, fig_changepoints,
              fig_cashless, fig_leaderboard, fig_splice, fig_v1_v2):
        f()
        print("ok", f.__name__, flush=True)


if __name__ == "__main__":
    main()
