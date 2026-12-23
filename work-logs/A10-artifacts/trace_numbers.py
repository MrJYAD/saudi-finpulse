"""A10 number trace: every on-screen number -> Space table -> source mart -> independent recompute / source file -> audit.

Run from the project root:  .venv\\Scripts\\python.exe -I <this file> [--space space/data] [--out trace.csv]
Prints counts and numbers only (never review or law text).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path.cwd()
ap = argparse.ArgumentParser()
ap.add_argument("--space", default="space/data")
ap.add_argument("--out", default=None)
args = ap.parse_args()
SPACE = ROOT / args.space
MARTS = ROOT / "data" / "processed" / "marts"
FC = ROOT / "data" / "processed" / "forecast"
A6 = ROOT / "models" / "a6" / "20261223-071506"


_IDENT = __import__("re").compile(r"^(?:mart|space)_[a-z0-9_]+$")


def con_for(folder: Path) -> duckdb.DuckDBPyConnection:
    """In-memory views over local Parquet files. View names come from file stems and must be plain identifiers
    (DDL identifiers cannot be bound as parameters); the path literal is quote-escaped."""
    c = duckdb.connect(":memory:")
    for p in sorted(folder.glob("*.parquet")):
        if not _IDENT.match(p.stem):
            continue
        c.read_parquet(p.as_posix()).create_view(p.stem, replace=True)  # relational API: no SQL text built
    return c


SP, MA = con_for(SPACE), con_for(MARTS)


def both(sql: str):
    """Same SQL on the Space copy and on the source mart; returns (space_df, mart_df)."""
    a, b = SP.execute(sql).df(), MA.execute(sql).df()
    return a, b


def wilson(k, n, z=1.959963984540054):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, c - h, c + h


ROWS: list[dict] = []


def rec(tab, item, screen, space, mart, indep, audit, ok, n, definition, source):
    ROWS.append(dict(tab=tab, item=item, screen=screen, space_value=space, mart_value=mart, independent=indep,
                     audit=audit, match=bool(ok), n=n, definition=definition, source=source))


def close(a, b, tol=1e-9):
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol


# ------------------------------------------------------------------ independent review-side recompute
rv = pd.read_parquet(ROOT / "data/processed/reviews/reviews.parquet",
                     columns=["review_uid", "app_key", "store", "review_date", "rating", "lang_flag", "is_low_content", "app_version"])
pr = pd.read_parquet(A6 / "out/predictions/a6_corpus_predictions.parquet")
d = pd.to_datetime(rv.review_date)
win = rv[(rv.store == "play") & (rv.lang_flag == "ar") & (~rv.is_low_content.astype(bool))
         & (d >= "2025-03-01") & (d <= "2026-11-30")]
W = win.merge(pr, on="review_uid", how="inner", validate="1:1")
n_win = len(W)
W["quit"] = W["churn_intent__active_quit"] > 0.75
W["complaint"] = 1.0 - W["friction__no_problem"]
by_app = W.groupby("app_key").agg(n=("review_uid", "size"), q=("quit", "sum"))
need_any = (W["unmet_need"] != "none").mean()

# 1 window n
sc_m = both("SELECT n_reviews, value, value_ci_lo, value_ci_hi FROM mart_review_app_scorecard "
            "WHERE scope='market_pooled' AND \"group\"='summary' AND measure='quit'")
rec("Churn", "Common-window reviews", "62,559 (masthead, tiles, limits)", int(sc_m[0].n_reviews[0]), int(sc_m[1].n_reviews[0]), n_win,
    "A8b CONFIG: 62,559", int(sc_m[0].n_reviews[0]) == int(sc_m[1].n_reviews[0]) == n_win == 62559, n_win,
    "Play + Arabic + usable + 2025-03-01..2026-11-30, with a corpus prediction", "mart_review_app_scorecard / reviews.parquet + A6 predictions")
# 2 rage-quit index
p, lo, hi = wilson(int(W.quit.sum()), n_win)
rec("Churn", "Rage-quit index (tile R1)", "1.23% [1.15, 1.32]", round(sc_m[0].value[0] * 100, 4), round(sc_m[1].value[0] * 100, 4),
    f"{100*p:.4f} [{100*lo:.2f}, {100*hi:.2f}] ({int(W.quit.sum())} reviews)", "A8b R1: 1.23% [1.15%, 1.32%], 771 reviews",
    close(sc_m[0].value[0], p) and close(sc_m[1].value[0], p) and f"{100*p:.2f}" == "1.23" and int(W.quit.sum()) == 771
    and f"{100*sc_m[0].value_ci_lo[0]:.2f}" == "1.15" and f"{100*sc_m[0].value_ci_hi[0]:.2f}" == "1.32", n_win,
    "share of reviews with P(active_quit) > 0.75, Wilson 95% CI", "mart_review_app_scorecard (scope market_pooled, measure quit)")
# 3/4 range across apps
ap_sql = ("SELECT app_key, app_name, n_reviews, value, value_ci_lo, value_ci_hi FROM mart_review_app_scorecard "
          "WHERE scope='app' AND \"group\"='summary' AND measure='quit' ORDER BY value")
a_s, a_m = both(ap_sql)
for idx, label, audit in ((0, "lowest", "A8b R2: ANB 0.2% [0.1%, 0.9%] (n = 814)"), (-1, "highest", "A8b R2: tiqmo 5.4% [3.4%, 8.4%] (n = 316)")):
    r = a_s.iloc[idx]
    k, n = int(by_app.loc[r.app_key, "q"]), int(by_app.loc[r.app_key, "n"])
    p, lo, hi = wilson(k, n)
    rec("Churn", f"Rage-quit range, {label} app", f"{r.app_name} {100*r.value:.1f}% [{100*r.value_ci_lo:.1f}, {100*r.value_ci_hi:.1f}], n = {int(r.n_reviews)}",
        round(100 * r.value, 4), round(100 * a_m.iloc[idx].value, 4), f"{100*p:.4f} [{100*lo:.2f}, {100*hi:.2f}] n={n}", audit,
        close(r.value, p) and int(r.n_reviews) == n and close(a_m.iloc[idx].value, p), n, "per-app share with P(active_quit) > 0.75, Wilson CI",
        "mart_review_app_scorecard (scope app, measure quit)")
# 5 per-app n range printed on 3 cards
nr = SP.execute("SELECT min(n_reviews), max(n_reviews), arg_max(app_name, n_reviews) FROM mart_review_app_scorecard WHERE scope='app'").fetchone()
rec("Churn", "Per-app n range (scorecard, friction, needs cards)", "n = 316 to 13,929 reviews per app (post-fix; was 13,950 hard-coded)", f"{nr[0]} to {nr[1]} ({nr[2]})", "",
    f"{int(by_app.n.min())} to {int(by_app.n.max())}", "A8b R2: Al Rajhi n = 13,929", int(nr[0]) == 316 and int(nr[1]) == 13929, None,
    "smallest and largest app n in the window", "tab_churn.py _per_app_n() (was hard-coded); mart_review_app_scorecard")
# 6-9 verified lists (counts only)
esc = pd.read_csv(ROOT / "data/processed/labeling/verified_candidates/escalation_sama_verified.csv", usecols=["review_uid", "app_key", "verdict"])
mig = pd.read_csv(ROOT / "data/processed/labeling/verified_candidates/migration_competitor_verified.csv",
                  usecols=["review_uid", "app_key", "verdict", "verified_key", "reason_code"])
apps18 = set(by_app.index)
e_conf = int((esc.verdict == "confirmed").sum())
m_conf = mig[mig.verdict == "confirmed"]
named = m_conf[m_conf.verified_key.isin(apps18)]
moves_named = int((named.reason_code == "moving_to").sum())
t = SP.execute("SELECT (SELECT sum(verified_count) FROM mart_review_migration_sankey WHERE level='app'), "
               "(SELECT sum(verified_move_count) FROM mart_review_migration_sankey WHERE level='app'), "
               "(SELECT sum(sama_verified_count) FROM mart_review_escalation_monthly)").fetchone()
tm = MA.execute("SELECT (SELECT sum(verified_count) FROM mart_review_migration_sankey WHERE level='app'), "
                "(SELECT sum(verified_move_count) FROM mart_review_migration_sankey WHERE level='app'), "
                "(SELECT sum(sama_verified_count) FROM mart_review_escalation_monthly)").fetchone()
rec("Churn", "Compared with or moving to: verified named flows", "431 reviews", int(t[0]), int(tm[0]), f"{len(named)} confirmed with an 18-app destination",
    "A8b R4: 431 named flows", int(t[0]) == int(tm[0]) == len(named) == 431, len(named), "Claude-verified candidates naming one of the 18 apps",
    "mart_review_migration_sankey (level app) / migration_competitor_verified.csv")
rec("Churn", "Stated moves among named flows", "76 state a move", int(t[1]), int(tm[1]), f"{moves_named} (reason_code moving_to)",
    "A8b R4: 76 of them stated moves", int(t[1]) == int(tm[1]) == moves_named == 76, len(named), "confirmed reviews whose reason is a stated move",
    "mart_review_migration_sankey / migration_competitor_verified.csv")
mp = SP.execute("SELECT verified_precision_from, verified_precision_from_ci_lo, verified_precision_from_ci_hi FROM mart_review_migration_matrix "
                "WHERE from_app='ALL_APPS' LIMIT 1").fetchone()
p, lo, hi = wilson(int((mig.verdict == "confirmed").sum()), len(mig))
rec("Churn", "Migration verified precision", "89.7% [86.7, 92.0]", f"{100*mp[0]:.2f} [{100*mp[1]:.2f}, {100*mp[2]:.2f}]", "",
    f"{(mig.verdict=='confirmed').sum()}/{len(mig)} = {100*p:.2f} [{100*lo:.2f}, {100*hi:.2f}]", "A8b §4: 442/493 = 89.7% [86.7%, 92.0%]",
    close(mp[0], p) and f"{100*mp[1]:.1f}" == f"{100*lo:.1f}" and f"{100*mp[2]:.1f}" == f"{100*hi:.1f}", len(mig),
    "confirmed / candidates read (strict), Wilson CI", "mart_review_migration_matrix")
ep = SP.execute("SELECT any_value(sama_verified_precision_overall), any_value(sama_verified_precision_ci_lo), any_value(sama_verified_precision_ci_hi), "
                "count(*) FILTER (WHERE flag_level='red'), count(*) FILTER (WHERE tested), count(*) FILTER (WHERE flag_level='amber'), "
                "count(DISTINCT month_start), sum(n_reviews) FROM mart_review_escalation_monthly").fetchone()
rec("Churn", "Verified complaints to SAMA / an authority", "87 verified reviews", int(t[2]), int(tm[2]), f"{e_conf} confirmed of {len(esc)}",
    "A8b R6: 87 (127 candidates)", int(t[2]) == int(tm[2]) == e_conf == 87, len(esc), "reviewer's own complaint to SAMA or a named outside body, Claude-verified",
    "mart_review_escalation_monthly / escalation_sama_verified.csv")
p, lo, hi = wilson(e_conf, len(esc))
rec("Churn", "Escalation verified precision", "68.5% [60.0, 75.9]", f"{100*ep[0]:.2f} [{100*ep[1]:.2f}, {100*ep[2]:.2f}]", "",
    f"{e_conf}/{len(esc)} = {100*p:.2f} [{100*lo:.2f}, {100*hi:.2f}]", "A8b §4: 68.5% [60.0%, 75.9%]",
    close(ep[0], p, 5e-4) and f"{100*ep[0]:.1f}" == f"{100*p:.1f}" and f"{100*ep[1]:.1f}" == f"{100*lo:.1f}" and f"{100*ep[2]:.1f}" == f"{100*hi:.1f}", len(esc), "strict precision, Wilson CI (mart stores it rounded to 3 dp)",
    "mart_review_escalation_monthly")
# tested app-months recomputed: covered month and n >= 20
cov = pd.read_csv(ROOT / "data/processed/reviews/app_coverage.csv")
cov = cov[cov.store == "play"].copy()
cov["first_full_month"] = pd.to_datetime(cov.first_full_month.astype(str) + "-01")
W["month"] = pd.to_datetime(W.review_date).dt.to_period("M").dt.to_timestamp()
cell = W.groupby(["app_key", "month"]).size()
months = pd.period_range("2025-03", "2026-11", freq="M").to_timestamp()
ffm_col = [c for c in cov.columns if "first_full_month" in c]
tested_ind = None
if ffm_col:
    ffm = cov.set_index("app_key")[ffm_col[0]]
    tested_ind = 0
    for app in apps18:
        f = pd.Timestamp(ffm.get(app)) if pd.notna(ffm.get(app)) else pd.Timestamp("2025-03-01")
        for m in months:
            if m >= f and cell.get((app, m), 0) >= 20:
                tested_ind += 1
rec("Churn", "Red app-months of tested", "26 red app-months of 294 tested", f"{ep[3]} of {ep[4]} (amber {ep[5]})", "",
    f"tested recomputed: {tested_ind}", "A8b R6: 26 red, 39 amber, 294 tested", ep[3] == 26 and ep[4] == 294 and ep[5] == 39 and tested_ind in (None, 294),
    int(ep[4]), "red = cluster (BH q < 0.05, >= 5 severe) with >= 1 verified outside-body complaint that month", "mart_review_escalation_monthly")
rec("Churn", "Escalation grid months / n", "21 months; n = 62,559", f"{ep[6]} months, n {int(ep[7])}", "", f"{len(months)} months", "A8b: 18 apps x 21 months",
    ep[6] == 21 and int(ep[7]) == n_win, int(ep[7]), "calendar months 2025-03..2026-11", "mart_review_escalation_monthly")
# post-update
pu = SP.execute("SELECT mean_change, mean_change_ci_lo, mean_change_ci_hi, n_events, n_apps FROM mart_review_post_update_summary "
                "WHERE metric='complaint' AND basis='common_window' AND scope='market_pooled'").fetchone()
pui = SP.execute("SELECT n_events, n_apps FROM mart_review_post_update_summary WHERE metric='complaint' AND basis='common_window_isolated' "
                 "AND scope='market_pooled'").fetchone()
rec("Churn", "After an app update (tile)", "−0.53 pts [−2.48, 0.82]; 383 releases of 14 apps", f"{pu[0]:+.4f} [{pu[1]:+.2f}, {pu[2]:+.2f}] n={pu[3]}/{pu[4]}", "", "",
    "A8b R3: −0.53 pts [−2.48, +0.82], 383 releases of 14 apps", f"{pu[0]:.2f}" == "-0.53" and f"{pu[1]:.2f}" == "-2.48" and f"{pu[2]:.2f}" == "0.82"
    and pu[3] == 383 and pu[4] == 14, int(pu[3]), "mean change in complaint probability, 14 days after vs 30 days before, cluster bootstrap over apps",
    "mart_review_post_update_summary")
rec("Churn", "Isolated releases (post-update note)", "only 11 releases are isolated", int(pui[0]), "", "", "A8b R3: 11 releases of 5 apps",
    pui[0] == 11 and pui[1] == 5, int(pui[0]), "releases with no other release in either window", "mart_review_post_update_summary")
# weekly n
wk = SP.execute("SELECT sum(n_reviews), count(*) FROM mart_review_ragequit_weekly WHERE scope='market_fixed_weight'").fetchone()
ws = pd.to_datetime(W.review_date) - pd.to_timedelta(((pd.to_datetime(W.review_date).dt.day_of_week + 1) % 7), unit="D")
in_full = ws.between("2025-03-02", "2026-11-22")
rec("Churn", "Weekly rage-quit chart n", "n = 62,242 reviews · 91 Sun–Sat weeks", f"{int(wk[0])} / {wk[1]} weeks", "", f"{int(in_full.sum())} in the 91 full weeks",
    "A8b R7: 62,242 reviews", int(wk[0]) == int(in_full.sum()) == 62242 and wk[1] == 91, int(wk[0]), "reviews in the 91 full Sun–Sat weeks of the window",
    "mart_review_ragequit_weekly")
# unmet needs: clear top needs, any need
un = SP.execute("SELECT count(*) FILTER (WHERE is_top_specific_need AND top_specific_need_is_clear AND scope='app'), "
                "(SELECT prevalence FROM mart_review_unmet_needs WHERE scope='market_pooled' AND need='any_need') FROM mart_review_unmet_needs").fetchone()
rec("Churn", "Clear top named need", "10 of 18 apps", int(un[0]), "", f"any need {100*need_any:.2f}% (argmax != none)", "A8b R5: 10 of 18; any need 8.3%",
    un[0] == 10 and close(un[1], need_any), 18, "top specific need whose 95% CI lies above the runner-up's", "mart_review_unmet_needs")
# complaint market
cm = SP.execute("SELECT value FROM mart_review_app_scorecard WHERE scope='market_pooled' AND measure='complaint'").fetchone()[0]
rec("Churn", "Market complaint (scorecard 'All 18 apps' row)", "48.7%", f"{100*cm:.3f}", "", f"{100*W.complaint.mean():.3f}", "A8b R8: market 48.7%",
    close(cm, W.complaint.mean(), 1e-6) and f"{100*cm:.1f}" == "48.7", n_win, "mean calibrated P(any of the 8 problem classes) = 1 - P(no_problem)",
    "mart_review_app_scorecard")

# ------------------------------------------------------------------ POS engine
hs = pd.read_csv(FC / "holdout_scores.csv")
ht = pd.read_csv(FC / "holdout_tests.csv")
best = json.loads((FC / "best_models.json").read_text(encoding="utf-8"))


def ho(tid, role):
    return SP.execute("SELECT mase, mase_snaive, n, vs_snaive_mae_change_pct, vs_snaive_dm_p, vs_twin_mae_change_pct, vs_twin_dm_p, model_label "
                      "FROM mart_pos_scorecard WHERE target_id=? AND evaluation='holdout_rolling_frozen' AND subset='all' AND model_role=?",
                      [tid, role]).fetchone()


wb, mb, mt = ho("national_weekly", "best"), ho("national_monthly", "best"), ho("national_monthly", "no_calendar_twin")
bw = hs[(hs.target_id == "national_weekly") & hs.is_best & (hs.subset == "all")].iloc[0]
bm = hs[(hs.target_id == "national_monthly") & hs.is_best & (hs.subset == "all")].iloc[0]
tw = ht[(ht.target_id == "national_weekly") & (ht.vs == "snaive") & (ht.subset == "all") & (ht.model == bw.model)].iloc[0]
tmo = ht[(ht.target_id == "national_monthly") & (ht.vs == "snaive") & (ht.subset == "all") & (ht.model == bm.model)].iloc[0]
twin_w = ht[(ht.target_id == "national_weekly") & (ht.vs != "snaive") & (ht.subset == "all") & (ht.model == bw.model)].iloc[0]
rec("POS", "Weekly holdout MASE (tile)", "MASE 0.39 vs 0.85; 54% lower MAE (p = 0.002); 32% vs twin (p = 0.024); n = 52",
    f"{wb[0]:.4f} vs {wb[1]:.4f}; {wb[3]:.1f}% p={wb[4]:.4f}; twin {wb[5]:.1f}% p={wb[6]:.4f}; n={wb[2]}", "",
    f"holdout_scores {bw.mase:.4f} vs {bw.mase_snaive:.4f}; tests {tw.mae_change_pct:.1f}% p={tw.dm_p:.4f}; twin {twin_w.mae_change_pct:.1f}% p={twin_w.dm_p:.4f}",
    "AUDIT-E #3: 0.39 vs 0.85, 54% lower (p=0.002), 32% (p=0.024)",
    close(wb[0], bw.mase) and f"{wb[0]:.2f}" == "0.39" and f"{wb[1]:.2f}" == "0.85" and f"{abs(wb[3]):.0f}" == "54" and f"{wb[4]:.3f}" == "0.002"
    and f"{abs(wb[5]):.0f}" == "32" and f"{wb[6]:.3f}" == "0.024" and wb[2] == 52, int(wb[2]),
    "MASE vs in-sample seasonal-naive scale, rolling frozen holdout; MAE change and Diebold–Mariano p", "mart_pos_scorecard / holdout_scores.csv, holdout_tests.csv")
rec("POS", "Monthly holdout MASE (tile)", "MASE 0.365 vs 0.662; 45% lower (p = 0.029); no-calendar 0.320; n = 12",
    f"{mb[0]:.4f} vs {mb[1]:.4f}; {mb[3]:.1f}% p={mb[4]:.4f}; twin {mt[0]:.4f}; n={mb[2]}", "",
    f"holdout_scores {bm.mase:.4f} vs {bm.mase_snaive:.4f}; tests {tmo.mae_change_pct:.1f}% p={tmo.dm_p:.4f}",
    "AUDIT-E #3/#4 + V9: 0.3647 / 0.3196 / 0.6624; −44.9% p=0.029",
    close(mb[0], bm.mase) and f"{mb[0]:.3f}" == "0.365" and f"{mb[1]:.3f}" == "0.662" and f"{mt[0]:.3f}" == "0.320" and f"{abs(mb[3]):.0f}" == "45"
    and f"{mb[4]:.3f}" == "0.029" and mb[2] == 12, int(mb[2]), "as above, monthly", "mart_pos_scorecard / holdout_scores.csv")
abl = pd.read_csv(FC / "ablation.csv")
hl = SP.execute("SELECT headline_id, value, ci_lo, ci_hi, p_value, n FROM mart_pos_headlines ORDER BY headline_id").df().set_index("headline_id")
h1 = hl.loc["H1_weekly_ramadan_hijri"]
a1 = abl[(abl.target_id == "national_weekly") & (abl.fold_design == "dense_4w") & (abl.learner == "ridge") & (abl.ablation.str.startswith("A2"))
         & (abl.subset == "ramadan_eid")]
rec("POS", "Ramadan & Eid weeks (tile H1)", "68% lower error [53, 76], p = 0.009, n = 22 weeks",
    f"{h1.value:.2f} [{h1.ci_lo:.2f}, {h1.ci_hi:.2f}] p={h1.p_value:.4f} n={int(h1.n)}", "",
    "; ".join(f"{r.covid}: {r.mae_reduction_vs_A0_pct:.2f} [{r.mae_reduction_vs_A0_ci_lo:.1f}, {r.mae_reduction_vs_A0_ci_hi:.1f}] p={r.dm_p_vs_A0:.4f}" for r in a1.itertuples()),
    "AUDIT-E #1/V7: −67.78% [52.7, 75.8], p=0.0086, 22 weeks",
    any(close(r.mae_reduction_vs_A0_pct, h1.value, 1e-6) for r in a1.itertuples()) and f"{h1.value:.0f}" == "68" and int(h1.n) == 22
    and f"{h1.p_value:.3f}" == "0.009", int(h1.n), "MAE reduction of +Hijri vs no calendar, dense weekly backtest, Ramadan/Eid weeks", "mart_pos_headlines / ablation.csv")
h2 = hl.loc["H2_weekly_normal_payday"]
rec("POS", "Normal weeks, payday terms (tile H2)", "30% lower error [18, 44], p = 0.0004, n = 130 weeks",
    f"{h2.value:.2f} [{h2.ci_lo:.2f}, {h2.ci_hi:.2f}] p={h2.p_value:.5f} n={int(h2.n)}", "", "", "AUDIT-E #2/V7: −29.9% [18, 44], p=0.0004",
    f"{h2.value:.0f}" == "30" and f"{h2.ci_lo:.0f}" == "18" and f"{h2.ci_hi:.0f}" == "44" and f"{h2.p_value:.4f}" == "0.0004" and int(h2.n) == 130,
    int(h2.n), "MAE reduction of +payday/back-to-school vs +Hijri level, normal weeks", "mart_pos_headlines / ablation.csv")
fn = pd.read_parquet(FC / "forecast_next.parquet")
fm = fn[fn.target_id == "national_monthly"].sort_values("period_start")
h6 = hl.loc["H6_next6_national_forecast"]
may = fm[fm.period_start == pd.Timestamp("2027-05-01")].iloc[0]
rec("POS", "Next month national forecast (tile H6)", "64.6 bn SAR (61.7–67.7); May 2027 65.9 bn (62.0–69.9); n = 127",
    f"{h6.value/1000:.2f} ({h6.ci_lo/1000:.2f}–{h6.ci_hi/1000:.2f}) n={int(h6.n)}", "",
    f"forecast_next Dec {fm.iloc[0].p50/1000:.2f} ({fm.iloc[0].p10/1000:.2f}–{fm.iloc[0].p90/1000:.2f}); May {may.p50/1000:.2f} ({may.p10/1000:.2f}–{may.p90/1000:.2f})",
    "AUDIT-E #6: Dec 64.6 (61.7–67.7) … May 65.9 (62.0–69.9)",
    close(h6.value, fm.iloc[0].p50, 1e-6) and f"{may.p50/1000:.1f}" == "65.9" and f"{may.p10/1000:.1f}" == "62.0" and f"{may.p90/1000:.1f}" == "69.9"
    and int(h6.n) == 127, int(h6.n), "SARIMAX median and 80% interval, SAR mn / 1000", "mart_pos_headlines / forecast_next.parquet")
cs = SP.execute("SELECT scenario, share_now, share_2030, n_fit_months FROM mart_pos_cashless_summary WHERE basis='value_pos' ORDER BY scenario").df().set_index("scenario")
cf = pd.read_parquet(FC / "cashless_scenarios.parquet")
cv = cf[(cf.basis == "value_pos")]
last_obs = cv[cv.scenario == "observed"].sort_values("period_start").iloc[-1]
y2030 = {s: cv[(cv.scenario == s) & (cv.period_start == pd.Timestamp("2030-12-01"))].share.iloc[0] for s in ("slowdown", "trend", "acceleration")}
rec("POS", "Cashless scenarios (tile H7)", "59% → 64% / 69% / 73% by 2030; n = 58",
    f"{100*cs.loc['trend'].share_now:.1f} → {100*cs.loc['slowdown'].share_2030:.1f}/{100*cs.loc['trend'].share_2030:.1f}/{100*cs.loc['acceleration'].share_2030:.1f} n={int(cs.loc['trend'].n_fit_months)}", "",
    f"file: obs {last_obs.period_start:%Y-%m} {100*last_obs.share:.1f}; 2030-12 {100*y2030['slowdown']:.1f}/{100*y2030['trend']:.1f}/{100*y2030['acceleration']:.1f}",
    "AUDIT-E #7: 59% → 64/69/73% by Dec-2030",
    f"{100*cs.loc['trend'].share_now:.0f}" == "59" and [f"{100*y2030[s]:.0f}" for s in ("slowdown", "trend", "acceleration")] == ["64", "69", "73"]
    and close(cs.loc["trend"].share_2030, y2030["trend"], 1e-9) and int(cs.loc["trend"].n_fit_months) == 58, 58,
    "card / (card + ATM cash withdrawals), 12-month rolling; logit-linear trend scenarios", "mart_pos_cashless_summary / cashless_scenarios.parquet")
fan = SP.execute("SELECT count(*) FILTER (WHERE row_type='actual'), count(*) FILTER (WHERE row_type='forecast'), any_value(backtest_n), any_value(backtest_mase), "
                 "any_value(backtest_cover80), any_value(holdout_mase), any_value(holdout_cover80), min(period_start) FILTER (WHERE row_type='actual') "
                 "FROM mart_pos_fan_chart WHERE target_id='national_weekly'").fetchone()
rec("POS", "Fan chart, national weekly", "333 observed weeks + 8 forecast · backtest n = 96 · backtest MASE 0.321 (82%) · holdout 0.390 (83%)",
    f"{fan[0]} + {fan[1]}; bt n={fan[2]} mase={fan[3]:.3f} cov={100*fan[4]:.0f}%; ho={fan[5]:.3f} cov={100*fan[6]:.0f}%; first {fan[7]:%Y-%m-%d}", "", "",
    "AUDIT-E V4 (weekly 2020-08..; holdout n=52)", fan[0] == 333 and fan[1] == 8 and fan[2] == 96 and f"{fan[3]:.3f}" == "0.321" and f"{fan[5]:.3f}" == "0.390",
    int(fan[0]), "weekly Sun–Sat national POS value from 2020-08-02", "mart_pos_fan_chart")
mon = SP.execute("SELECT count(*) FILTER (WHERE row_type='actual'), min(period_start) FILTER (WHERE row_type='actual'), max(period_start) FILTER (WHERE row_type='actual') "
                 "FROM mart_pos_fan_chart WHERE target_id='national_monthly'").fetchone()
rec("POS", "Monthly span (POS tiles card)", "monthly 2016-01 to 2026-11 (131 months)", f"{mon[0]} months {mon[1]:%Y-%m}..{mon[2]:%Y-%m}", "", "", "A2/AUDIT-B: monthly 2016..2026-11",
    mon[0] == 131 and f"{mon[1]:%Y-%m}" == "2016-01" and f"{mon[2]:%Y-%m}" == "2026-11", int(mon[0]), "observed national monthly POS value", "mart_pos_fan_chart")
sch = abl[(abl.target_id == "national_weekly") & (abl.ablation.str.startswith("A4")) & (abl.subset == "all") & (abl.learner == "ridge")]
rec("POS", "+school-holidays step (ablation note)", "−3.5% MAE (p = 0.29) quarterly; −7% (p ≈ 0.08) dense", "", "",
    "; ".join(f"{r.fold_design}: {r.mae_reduction_vs_prev_pct:.2f}% p={r.dm_p_vs_prev:.3f}" for r in sch.itertuples()),
    "AUDIT-E V7: quarterly −3.49% p=0.286; dense −7.22% p=0.079",
    any(f"{r.mae_reduction_vs_prev_pct:.1f}" in ("3.5", "-3.5") and f"{r.dm_p_vs_prev:.2f}" == "0.29" for r in sch.itertuples())
    and any(f"{r.mae_reduction_vs_prev_pct:.0f}" in ("7", "-7") and f"{r.dm_p_vs_prev:.2f}" == "0.08" for r in sch.itertuples()), None,
    "MAE change of +school holidays vs the previous level (weekly ridge)", "hard-coded in tab_pos.py; ablation.csv")
h5 = SP.execute("SELECT statement FROM mart_pos_headlines WHERE headline_id LIKE 'H5%'").fetchone()[0]
el = SP.execute("SELECT effect, uplift_convention_pct, uplift_convention_pct_ci_lo, uplift_convention_pct_ci_hi FROM mart_pos_elasticity_sector_weekly "
                "WHERE is_national_benchmark AND effect IN ('payday_week','post_payday_week','ramadan_last10','pre_adha','eid_fitr','eid_adha')").df()
rec("POS", "National weekly calendar effects (H5)", "salary week +23% [21, 25]; after payday +12%; last-10 +27% [16, 38]",
    "; ".join(f"{r.effect} {r.uplift_convention_pct:+.1f} [{r.uplift_convention_pct_ci_lo:.0f}, {r.uplift_convention_pct_ci_hi:.0f}]" for r in el.itertuples()), "", "",
    "AUDIT-E #5: +23 [21,25], +12 [10,13], +27 [16,38], +23 [15,32], −18, −25",
    ("+23% [21, 25]" in h5 and "+12% [10, 13]" in h5 and "+27% [16, 38]" in h5 and "-18%" in h5 and "-25%" in h5), 333,
    "exp(c) − 1 per event day vs an ordinary day of the same season and trend; whole week for salary weeks", "mart_pos_headlines / mart_pos_elasticity_sector_weekly")

# ------------------------------------------------------------------ Peak-load bridge
bt = SP.execute("SELECT contrast, scope, model_spec, estimate, ci_lo, ci_hi, p_value, n_app_weeks, n_weeks_in FROM mart_review_bridge_peak_test "
                "WHERE method='binomial_glm_logit'").df()


def gl(c, sc, spec):
    return bt[(bt.contrast == c) & (bt.scope == sc) & bt.model_spec.str.startswith(spec)].iloc[0]


post, pay, ram, post_s = gl("post_salary_week", "pooled_model", "month_fe"), gl("salary_week", "pooled_model", "month_fe"), \
    gl("ramadan_week", "pooled_model", "spline"), gl("post_salary_week", "pooled_model_sensitivity", "month_fe")
man = json.loads((MARTS / "_manifest_a8b.json").read_text(encoding="utf-8"))
loo = man["checks"]["bridge_leave_one_app_out"]["post_salary_week [month_fe]"]
rec("Bridge", "Week after payday OR (warning)", "OR 1.17 [1.04, 1.31], p = 0.009", f"{post.estimate:.4f} [{post.ci_lo:.3f}, {post.ci_hi:.3f}] p={post.p_value:.4f}", "", "",
    "A8b R7: OR 1.17 [1.04, 1.31], p = 0.009", f"{post.estimate:.2f}" == "1.17" and f"{post.ci_lo:.2f}" == "1.04" and f"{post.ci_hi:.2f}" == "1.31"
    and f"{post.p_value:.3f}" == "0.009", int(post.n_app_weeks), "binomial quasi-likelihood GLM, app + month FE, cluster-robust by week", "mart_review_bridge_peak_test")
rec("Bridge", "Leave Barq out", "with Barq left out, p = 0.66; 17 of 18 fits", f"p_max {loo['p_max']:.3f} ({loo['app_dropped_at_p_max']}); {loo['n_fits_p_below_alpha']} of {loo['n_fits']}",
    "", "", "A8b R7: 17 of 18, without barq p = 0.66", f"{loo['p_max']:.2f}" == "0.66" and loo["app_dropped_at_p_max"] == "barq" and loo["n_fits_p_below_alpha"] == 17,
    18, "leave-one-app-out refits", "_manifest_a8b.json -> space_bridge_leave_one_out")
rec("Bridge", "Payday week OR", "OR 1.11, p = 0.074", f"{pay.estimate:.3f} p={pay.p_value:.4f}", "", "", "A8b R7: 1.11 [0.99, 1.26], p = 0.074",
    f"{pay.estimate:.2f}" == "1.11" and f"{pay.p_value:.3f}" == "0.074", int(pay.n_app_weeks), "as above", "mart_review_bridge_peak_test")
rec("Bridge", "Ramadan weeks OR", "OR 0.99 [0.86, 1.14]", f"{ram.estimate:.3f} [{ram.ci_lo:.3f}, {ram.ci_hi:.3f}] p={ram.p_value:.3f}", "", "", "A8b R7: 0.99 [0.86, 1.14], p = 0.90",
    f"{ram.estimate:.2f}" == "0.99" and f"{ram.ci_lo:.2f}" == "0.86" and f"{ram.ci_hi:.2f}" == "1.14", int(ram.n_app_weeks), "spline model", "mart_review_bridge_peak_test")
rec("Bridge", "Without the two highest weeks", "OR 1.08 (p = 0.15)", f"{post_s.estimate:.3f} p={post_s.p_value:.3f}", "", "", "A8b R7: 1.08 [0.97, 1.21], p = 0.15",
    f"{post_s.estimate:.2f}" == "1.08" and f"{post_s.p_value:.2f}" == "0.15", int(post_s.n_app_weeks), "sensitivity fit", "hard-coded in tab_bridge.py; mart_review_bridge_peak_test")
rec("Bridge", "App-weeks in the GLM", "n = 1,562 app-weeks", int(post.n_app_weeks), "", "", "A8b R7: 1,562 app-weeks", int(post.n_app_weeks) == 1562, int(post.n_app_weeks),
    "app-weeks with reviews", "mart_review_bridge_peak_test")
pa = SP.execute("SELECT sum(n_reviews_in), count(*) FROM mart_review_bridge_peak_test WHERE scope='app_descriptive' AND contrast='post_salary_week'").fetchone()
W["ws"] = ws
cal = pd.read_parquet(MARTS / "mart_bridge_calendar_weeks.parquet", columns=["week_start", "bridge_event", "post_payday_week"] if "post_payday_week" in
                      pd.read_parquet(MARTS / "mart_bridge_calendar_weeks.parquet").columns else ["week_start", "bridge_event"])
rec("Bridge", "Reviews in post-payday weeks (app panel)", "n = 15,783 reviews", int(pa[0]), "", "", "A8b (per-app descriptive rows)", int(pa[0]) == 15783 and pa[1] == 18,
    int(pa[0]), "sum over 18 apps of reviews in weeks after payday", "mart_review_bridge_peak_test")

# ------------------------------------------------------------------ Methodology
summ = json.loads((A6 / "out/metrics/summary.json").read_text(encoding="utf-8"))
post_hoc = json.loads((A6 / "out/metrics/posthoc_finetuned_vs_zeroshot.json").read_text(encoding="utf-8"))
cvt = json.loads((A6 / "out/metrics/cv_thin.json").read_text(encoding="utf-8"))["thin_classes"]
mq = SP.execute("SELECT row_kind, head_id, test_macro_f1, f1_ci_lo, f1_ci_hi, zeroshot_macro_f1, gain_vs_zeroshot, gain_ci_lo, gain_ci_hi, n_test, "
                "ece_before, ece_after FROM space_model_quality").df()
hlq = mq[mq.row_kind == "headline_5_heads"].iloc[0]
m4 = mq[mq.row_kind == "mean_4_heads"].iloc[0]
te = summ["final_run_metrics"]["test"]
rec("Method", "Headline macro-F1 (5 questions)", "0.767 [0.720, 0.879]", f"{hlq.test_macro_f1:.4f} [{hlq.f1_ci_lo:.3f}, {hlq.f1_ci_hi:.3f}]", "",
    f"summary.json {te['headline']:.4f} {te['headline_ci']}", "A6 §11.4 / AUDIT-F: 0.7666 [0.720, 0.879]",
    close(hlq.test_macro_f1, te["headline"]) and f"{hlq.test_macro_f1:.3f}" == "0.767" and f"{hlq.f1_ci_lo:.3f}" == "0.720" and f"{hlq.f1_ci_hi:.3f}" == "0.879",
    int(hlq.n_test), "mean macro-F1 over 5 heads on test_silver (Claude-silver references)", "space_model_quality / summary.json")
mean4 = np.mean([te["heads"][h]["macro_f1"] for h in ("friction", "churn_intent", "competitor", "unmet_need")])
rec("Method", "Mean of 4 questions", "0.834 [0.775, 0.874]", f"{m4.test_macro_f1:.4f} [{m4.f1_ci_lo:.3f}, {m4.f1_ci_hi:.3f}]", "", f"recomputed mean {mean4:.4f}",
    "AUDIT-F §2: 0.834 [0.775, 0.874]", close(m4.test_macro_f1, mean4) and f"{mean4:.3f}" == "0.834" and f"{m4.f1_ci_lo:.3f}" == "0.775", int(m4.n_test),
    "mean of friction, churn, competitor, unmet macro-F1", "space_model_quality / summary.json + AUDIT-F")
ph = post_hoc["all_rows"]["headline"]
rec("Method", "Gain over zero-shot", "+0.609 [0.562, 0.724]; zero-shot 0.158", f"{hlq.gain_vs_zeroshot:.4f} [{hlq.gain_ci_lo:.3f}, {hlq.gain_ci_hi:.3f}] zs {hlq.zeroshot_macro_f1:.3f}", "",
    f"posthoc {ph['diff']:.4f} {ph['diff_ci95']} zs {ph['zeroshot']:.4f}", "A6 §11.5: +0.609 [0.562, 0.724]; zero-shot 0.158",
    close(hlq.gain_vs_zeroshot, ph["diff"]) and f"{hlq.gain_vs_zeroshot:.3f}" == "0.609" and f"{hlq.zeroshot_macro_f1:.3f}" == "0.158", int(hlq.n_test),
    "paired bootstrap, same 250 rows", "space_model_quality / posthoc_finetuned_vs_zeroshot.json")
heads = mq[mq.row_kind == "head"].set_index("head_id")
want = {"friction": "0.782", "churn_intent": "0.935", "competitor": "0.905", "unmet_need": "0.712", "sharia_fee_transparency": "0.498"}
rec("Method", "Per-question F1 (dumbbell)", "friction 0.782 · churn 0.935 · competitor 0.905 · unmet 0.712 · sharia 0.498",
    "; ".join(f"{h} {heads.loc[h].test_macro_f1:.3f}" for h in want), "", "", "A6 §11.4 table", all(f"{heads.loc[h].test_macro_f1:.3f}" == v for h, v in want.items()),
    250, "per-head macro-F1 on test_silver", "space_model_quality")
ece = {"friction": ("0.089", "0.049"), "churn_intent": ("0.048", "0.032"), "unmet_need": ("0.040", "0.034")}
rec("Method", "ECE before → after (dumbbell)", "friction 0.089→0.049, churn 0.048→0.032, unmet 0.040→0.034",
    "; ".join(f"{h} {heads.loc[h].ece_before:.3f}→{heads.loc[h].ece_after:.3f}" for h in ece), "", "", "A6 §11.4 ECE column",
    all(f"{heads.loc[h].ece_before:.3f}" == a and f"{heads.loc[h].ece_after:.3f}" == b for h, (a, b) in ece.items()), 250, "top-label ECE", "space_model_quality")
esc_cv = cvt.get("escalation:mentions_sama_or_formal_complaint")
rec("Method", "Escalation CV F1 (note)", "5-fold CV F1 0.775 [0.680, 0.860]", "", "", f"cv_thin {esc_cv['f1']:.3f} {esc_cv['f1_ci']}", "A6 §11.6: 0.775 [0.680, 0.860]",
    f"{esc_cv['f1']:.3f}" == "0.775" and [f"{x:.3f}" for x in esc_cv["f1_ci"]] == ["0.680", "0.860"], int(esc_cv["support"]), "stratified 5-fold CV over train+val",
    "hard-coded note; cv_thin.json")
pipe = dict(reviews=len(rv), preds=len(pr))
silver_n = len(pd.read_parquet(ROOT / "data/processed/labeling/splits.parquet").query("split in ['train_label_set','val','test_silver']"))
rec("Method", "Pipeline counts", "302,426 reviews · 4,850 silver labels · 142,603 predictions", f"{pipe['reviews']} / {silver_n} / {pipe['preds']}", "", "",
    "A1 302,426; A5d 4,850; A6 142,603", pipe["reviews"] == 302426 and silver_n == 4850 and pipe["preds"] == 142603, None, "row counts", "hard-coded in tab_method.py")
cp = SP.execute("SELECT count(DISTINCT changepoint_id), count(*) FROM mart_changepoint_law_attribution").fetchone()
rec("Method", "Changepoints and law events", "11 changepoints · 62 law-event matches (59 distinct events)", f"{cp[0]} / {cp[1]}", "", "", "A8a: 62 × 50, 11 changepoints", cp == (11, 62), int(cp[1]),
    "changepoint × dated law event inside [T−1, T]", "mart_changepoint_law_attribution")

out = pd.DataFrame(ROWS)
pd.set_option("display.width", 250)
pd.set_option("display.max_colwidth", 90)
print(out[["tab", "item", "match"]].to_string())
print(f"\n{int(out.match.sum())} of {len(out)} traced items match")
if args.out:
    out.to_csv(args.out, index=False, encoding="utf-8-sig")
for r in out[~out.match].itertuples():
    print("MISMATCH:", r.item, "| screen:", r.screen, "| space:", r.space_value, "| indep:", r.independent, "| audit:", r.audit)
